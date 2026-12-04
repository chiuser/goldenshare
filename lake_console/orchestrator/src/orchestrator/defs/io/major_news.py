"""Long-form news downloads, normalization, staged files and daily delivery."""

import fcntl
import json
import os
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.paths import (
    DEFAULT_LAKE_ROOT,
    DEFAULT_LAKE_STAGING_ROOT,
    silver_major_news_path,
)
from orchestrator.defs.run_contracts.major_news import date_keys
from orchestrator.tushare_download import (
    DownloadCancelled,
    DownloadControl,
    DownloadMode,
    DownloadProgressEvent,
    DownloadTask,
    ObjectTimeRange,
    TimeRange,
)
from orchestrator.tushare_download.contracts.major_news import (
    MAJOR_NEWS_DATASET,
    MAJOR_NEWS_FIELDS,
    MAJOR_NEWS_PAGE_SIZE,
)

FILE_FIELDS = (*MAJOR_NEWS_FIELDS, "row_key_hash")
_PHYSICAL_TYPES = (
    "VARCHAR",
    "TIMESTAMP WITH TIME ZONE",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
)
_COLUMNS = ", ".join(FILE_FIELDS)
_DAY = "CAST(timezone('Asia/Shanghai', pub_time) AS DATE)"
_KEY = """sha256(to_json(list_value(
    src, strftime(timezone('UTC', pub_time), '%Y-%m-%dT%H:%M:%S.%fZ'), title, content, url
)))"""
_WHITESPACE = "".join(chr(code) for code in range(0x3100) if chr(code).isspace())


class MajorNewsError(RuntimeError):
    """The requested news window or file cannot be safely delivered."""


def require_safe_path(path: Path) -> Path:
    if path.resolve() != path:
        raise MajorNewsError(f"Major news path contains a symbolic link: {path}")
    return path


def fingerprint(path: Path) -> str | None:
    require_safe_path(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise MajorNewsError(f"Major news expected a regular file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _sync(path: Path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_replace(source: Path, target: Path):
    _sync(source)
    os.replace(source, target)
    _sync(target.parent)


def save_record(path: Path, record: dict):
    require_safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(record, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            _sync(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def read_record(path: Path):
    require_safe_path(path)
    return json.loads(path.read_text()) if path.is_file() else None


def news_frame(rows) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows, columns=MAJOR_NEWS_FIELDS).astype("string")


def download_window(downloader, source, start, stop, *, cancelled=None):
    span = TimeRange(
        start.strftime("%Y-%m-%d %H:%M:%S"),
        (stop - timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"),
    )
    task = DownloadTask(
        MAJOR_NEWS_DATASET,
        DownloadMode.BY_OBJECT_RANGE,
        object_ranges=(ObjectTimeRange(source, span),),
    )
    saturated = None

    def progress(event):
        nonlocal saturated
        position = event.page_position
        if (
            event.event == DownloadProgressEvent.PAGE_COMPLETED
            and event.page_row_count == MAJOR_NEWS_PAGE_SIZE
            and position.time_range.start == position.time_range.end
        ):
            saturated = position.time_range.start
            raise DownloadCancelled()

    try:
        with downloader.download(
            task,
            control=DownloadControl(cancelled),
            on_progress=progress,
        ) as session:
            (result,) = session
            if (
                not session.download_complete
                or not result.termination.all_scopes_complete
                or result.unit.object_code != source
                or result.unit.time_range != span
                or not result.observed_field_sets
                or any(
                    not set(MAJOR_NEWS_FIELDS).issubset(fields)
                    for fields in result.observed_field_sets
                )
            ):
                raise MajorNewsError(
                    f"Major news incomplete response or missing columns: {source} {span}"
                )
    except DownloadCancelled:
        if saturated is None:
            raise
        raise MajorNewsError(
            f"Major news source exceeded one second: {source} {saturated}"
        ) from None
    positions = {
        fields: tuple(fields.index(field) for field in MAJOR_NEWS_FIELDS)
        for fields in result.observed_field_sets
    }
    return news_frame(
        tuple(record.values[index] for index in positions[record.fields])
        for record in result.records
    )


def _copy(connection, relation, path):
    connection.execute(
        f"COPY ({relation}) TO $path (FORMAT PARQUET, COMPRESSION ZSTD)",
        {"path": str(require_safe_path(path))},
    )
    _sync(path)
    return fingerprint(path)


@dataclass(frozen=True)
class MajorNewsStore:
    root: Path
    staging: Path

    @classmethod
    def for_lake(cls, root: Path):
        formal = Path(DEFAULT_LAKE_ROOT)
        staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if root != formal:
            staging = root.parent / staging.name
        return cls(root, staging)

    def __post_init__(self):
        root, staging = require_safe_path(self.root), require_safe_path(self.staging)
        formal_root = Path(DEFAULT_LAKE_ROOT)
        formal_staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if (root == formal_root) != (staging == formal_staging):
            raise MajorNewsError(
                "Major news formal Lake requires its formal staging root"
            )
        if (
            root == staging
            or root in staging.parents
            or staging in root.parents
            or any(
                formal in path.parents
                for formal in (formal_root, formal_staging)
                for path in (root, staging)
            )
            or "goldenshare-tushare-lake" in (*root.parts, *staging.parts)
        ):
            raise MajorNewsError(
                "Major news requires current, separate Lake and staging roots"
            )

    def check_volume(self):
        require_safe_path(self.root)
        require_safe_path(self.staging)
        if self.root == Path(DEFAULT_LAKE_ROOT) and not os.path.ismount(
            self.root.parent
        ):
            raise MajorNewsError("Major news Lake volume is not mounted")
        if not all(
            path.is_dir() and os.access(path, os.W_OK)
            for path in (self.root, self.staging)
        ):
            raise MajorNewsError("Major news Lake and staging must be writable")
        if self.root.stat().st_dev != self.staging.stat().st_dev:
            raise MajorNewsError("Major news Lake and staging must share a filesystem")
        if shutil.disk_usage(self.staging).free <= 0:
            raise MajorNewsError("Major news staging is full")

    def target(self, day):
        return silver_major_news_path(self.root, day)

    def work(self, *parts):
        if any(Path(part).name != part or part in ("", ".", "..") for part in parts):
            raise ValueError("Invalid major news staging path")
        return require_safe_path(self.staging.joinpath(MAJOR_NEWS_DATASET, *parts))

    @contextmanager
    def lock(self, name):
        self.check_volume()
        lock = self.work("locks", f"{name}.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    @contextmanager
    def connection(self, directory):
        self.check_volume()
        if self.work() not in require_safe_path(directory).parents:
            raise MajorNewsError("Major news compute must use its staging directory")
        with connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=directory / "spill", threads=1)
        ) as connection:
            connection.execute("SET autoinstall_known_extensions=false")
            connection.execute("SET autoload_known_extensions=false")
            connection.execute("SET TimeZone='UTC'")
            yield connection

    @staticmethod
    def normalize(connection, input_relation, start, stop, *, source=None):
        # The input relation is a registered frame or a verified Parquet view.
        connection.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE parsed AS
            SELECT nullif(trim(src, $space), '') AS src,
                   CASE WHEN regexp_matches(trim(pub_time), '[ T][0-9]{{2}}:[0-9]{{2}}.*(Z|[+-][0-9]{{2}}(:?[0-9]{{2}})?)$')
                        THEN try_cast(trim(pub_time) AS TIMESTAMPTZ)
                        ELSE timezone('Asia/Shanghai', try_cast(trim(pub_time) AS TIMESTAMP))
                   END AS pub_time,
                   nullif(trim(title, $space), '') AS title,
                   nullif(trim(content, $space), '') AS content,
                   nullif(trim(url, $space), '') AS url
            FROM {input_relation}
            """,
            {"space": _WHITESPACE},
        )
        total, out_of_scope = connection.execute(
            """
            SELECT count(*), count(*) FILTER (WHERE (isfinite(pub_time) AND (pub_time < $start OR pub_time >= $stop))
                OR ($source IS NOT NULL AND src IS NOT NULL AND src <> $source))
            FROM parsed
            """,
            {"start": start, "stop": stop, "source": source},
        ).fetchone()
        if out_of_scope:
            raise MajorNewsError(
                f"Major news data outside declared source or window: {source} {start} {stop}"
            )
        rejected = dict(
            connection.execute(
                """
            SELECT reason, count(*) FROM (
                SELECT CASE WHEN src IS NULL THEN 'missing_source'
                            WHEN pub_time IS NULL OR NOT isfinite(pub_time) THEN 'invalid_publication_time'
                            WHEN title IS NULL AND content IS NULL THEN 'empty_title_and_content'
                       END AS reason
                FROM parsed
            )
            WHERE reason IS NOT NULL GROUP BY reason
            """
            ).fetchall()
        )
        if total and sum(rejected.values()) == total:
            raise MajorNewsError(
                f"All major news rows were rejected: {source} {start} {stop} {rejected}"
            )
        observed_days = {
            row[0]
            for row in connection.execute(
                f"SELECT DISTINCT CAST({_DAY} AS VARCHAR) FROM parsed WHERE isfinite(pub_time)"
            ).fetchall()
        }
        unassigned = connection.execute(
            "SELECT count(*) FROM parsed WHERE pub_time IS NULL OR NOT isfinite(pub_time)"
        ).fetchone()[0]
        if unassigned:
            observed_days.update(date_keys(start, stop))
        connection.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE incoming AS
            SELECT DISTINCT src, pub_time, title, content, url, {_KEY} AS row_key_hash
            FROM parsed WHERE src IS NOT NULL AND isfinite(pub_time)
                AND (title IS NOT NULL OR content IS NOT NULL)
            """
        )
        connection.execute("DROP TABLE parsed")
        return {
            "source_rows": total,
            "rejected": rejected,
            "observed_days": sorted(observed_days),
        }

    @staticmethod
    def audit_file(connection, path, day):
        path = require_safe_path(path)
        physical = connection.execute(
            "DESCRIBE SELECT * FROM read_parquet(?, hive_partitioning=false)",
            [str(path)],
        ).fetchall()
        if tuple((row[0], row[1]) for row in physical) != tuple(
            zip(FILE_FIELDS, _PHYSICAL_TYPES)
        ):
            raise MajorNewsError(f"Invalid major news physical schema: {day}")
        count, keys, bad = connection.execute(
            f"""
            SELECT count(*), count(DISTINCT row_key_hash), count(*) FILTER (WHERE
                {_DAY} IS DISTINCT FROM CAST(? AS DATE) OR nullif(src, '') IS NULL
                OR (title IS NULL AND content IS NULL) OR row_key_hash IS DISTINCT FROM {_KEY}
            )
            FROM read_parquet(?, hive_partitioning=false)
            """,
            [day, str(path)],
        ).fetchone()
        if count != keys or bad:
            raise MajorNewsError(f"Invalid major news candidate rows: {day}")
        return count

    def prepare(self, connection, directory, day, before, *, empty=False):
        target = self.target(day)
        if fingerprint(target) != before:
            raise MajorNewsError(f"Major news target changed since planning: {day}")
        connection.execute(
            f"CREATE OR REPLACE TEMP TABLE additions AS SELECT * FROM incoming WHERE {_DAY} = ?",
            [day],
        )
        if before is not None:
            count = self.audit_file(connection, target, day)
            connection.read_parquet(str(target), hive_partitioning=False).create_view(
                "old_news", replace=True
            )
            connection.execute(
                "DELETE FROM additions WHERE row_key_hash IN (SELECT row_key_hash FROM old_news)"
            )
        else:
            count = 0
        additions = connection.execute("SELECT count(*) FROM additions").fetchone()[0]
        record = {
            "day": day,
            "before": before,
            "candidate": None,
            "rows": count,
            "state": "existing" if before else "missing",
        }
        if additions or (empty and not before):
            query = f"SELECT {_COLUMNS} FROM additions"
            if before:
                query += f" UNION ALL SELECT {_COLUMNS} FROM old_news"
            candidate = directory / f"{day}.parquet"
            digest = _copy(connection, query + " ORDER BY row_key_hash", candidate)
            record |= {
                "state": "prepared",
                "candidate": digest,
                "rows": count + additions,
            }
        return record

    def audit(self, connection, directory, record):
        day = record["day"]
        current = fingerprint(self.target(day))
        candidate = record["candidate"]
        if candidate is None:
            if current != record["before"]:
                raise MajorNewsError(f"Major news untouched target changed: {day}")
            return
        if current == candidate:
            path = self.target(day)
        elif current == record["before"] and record["state"] == "prepared":
            path = directory / f"{day}.parquet"
        else:
            raise MajorNewsError(f"Major news file changed after capture: {day}")
        if (
            fingerprint(path) != candidate
            or self.audit_file(connection, path, day) != record["rows"]
        ):
            raise MajorNewsError(f"Major news candidate failed readback: {day}")

    def promote(self, directory, record):
        day = record["day"]
        target = self.target(day)
        current = fingerprint(target)
        candidate = record["candidate"]
        if candidate is None:
            if current != record["before"]:
                raise MajorNewsError(f"Major news untouched target changed: {day}")
            return record
        if current == candidate:
            return {**record, "state": "committed"}
        if current != record["before"] or record["state"] != "prepared":
            raise MajorNewsError(
                f"Major news delivery conflicts with current file: {day}"
            )
        path = directory / f"{day}.parquet"
        if fingerprint(path) != candidate:
            raise MajorNewsError(
                f"Major news candidate changed before promotion: {day}"
            )
        self.check_volume()
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_replace(path, target)
        return {**record, "state": "committed"}

    def write_capture(self, connection, directory, frame, filename):
        directory.mkdir(parents=True, exist_ok=True)
        connection.register("news_capture", frame)
        try:
            return _copy(connection, "SELECT * FROM news_capture", directory / filename)
        finally:
            connection.unregister("news_capture")

    @staticmethod
    def seal_source_file(connection, directory):
        path = directory / "accepted.parquet"
        return path.name, _copy(connection, "SELECT * FROM incoming", path)

    @staticmethod
    def capture_relation(connection, directory, files, view, *, normalized):
        paths = []
        for name, digest in files.items():
            path = require_safe_path(directory / name)
            if (
                directory not in path.parents
                or not digest
                or fingerprint(path) != digest
            ):
                raise MajorNewsError(f"Major news capture changed: {path}")
            paths.append(str(path))
        if paths:
            connection.read_parquet(paths, hive_partitioning=False).create_view(
                view, replace=True
            )
        else:
            fields = FILE_FIELDS if normalized else MAJOR_NEWS_FIELDS
            values = ", ".join(
                f"CAST(NULL AS {'TIMESTAMPTZ' if normalized and f == 'pub_time' else 'VARCHAR'}) AS {f}"
                for f in fields
            )
            connection.execute(
                f"CREATE OR REPLACE TEMP VIEW {view} AS SELECT {values} WHERE false"
            )
