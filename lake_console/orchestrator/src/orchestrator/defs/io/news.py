"""News flash downloads, normalization, staged files and daily delivery."""

import fcntl
import json
import os
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from hashlib import file_digest, sha256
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
    silver_news_path,
)
from orchestrator.defs.run_contracts.news import date_keys
from orchestrator.tushare_download import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
    ObjectTimeRange,
    TimeRange,
)
from orchestrator.tushare_download.contracts.news import (
    NEWS_DATASET,
    NEWS_FIELDS,
    NEWS_PAGE_SIZE,
)

_INPUT_FIELDS = ("src", "news_time", "title", "content", "channels", "score")
FILE_FIELDS = (*_INPUT_FIELDS, "row_key_hash")
_PHYSICAL_TYPES = (
    "VARCHAR",
    "TIMESTAMP WITH TIME ZONE",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
    "VARCHAR",
)
_INPUT_COLUMNS = ", ".join(_INPUT_FIELDS)
_COLUMNS = ", ".join(FILE_FIELDS)
_DAY = "CAST(timezone('Asia/Shanghai', news_time) AS DATE)"
_KEY = """sha256(to_json(list_value(
    src, strftime(timezone('UTC', news_time), '%Y-%m-%dT%H:%M:%S.%fZ'), title, content, channels, score
)))"""
_WHITESPACE = "".join(chr(code) for code in range(0x3100) if chr(code).isspace())


class NewsError(RuntimeError):
    """The requested news window or file cannot be safely delivered."""


def require_safe_path(path: Path) -> Path:
    if path.resolve() != path:
        raise NewsError(f"News flash path contains a symbolic link: {path}")
    return path


def fingerprint(path: Path) -> str | None:
    require_safe_path(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise NewsError(f"News flash expected a regular file: {path}")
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
    return pd.DataFrame.from_records(rows, columns=_INPUT_FIELDS).astype("string")


def _source_text(value):
    # The Prod client decodes JSON fraction/exponent tokens as float.
    if isinstance(value, Decimal):
        value = float(value)
    return str(value or "")


def download_window(downloader, source, start, stop, *, cancelled=None):
    span = TimeRange(
        start.strftime("%Y-%m-%d %H:%M:%S"),
        (stop - timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"),
    )
    task = DownloadTask(
        NEWS_DATASET,
        DownloadMode.BY_OBJECT_RANGE,
        object_ranges=(ObjectTimeRange(source, span),),
    )
    with downloader.download(task, control=DownloadControl(cancelled)) as session:
        (result,) = session
        if (
            not session.download_complete
            or not result.termination.all_scopes_complete
            or result.unit.object_code != source
            or result.unit.time_range != span
            or not result.observed_field_sets
            or any(
                not set(NEWS_FIELDS).issubset(fields)
                for fields in result.observed_field_sets
            )
        ):
            raise NewsError(
                f"News flash incomplete response or missing columns: {source} {span}"
            )
    positions = {
        fields: tuple(fields.index(field) for field in NEWS_FIELDS)
        for fields in result.observed_field_sets
    }

    def values(record):
        return tuple(record.values[index] for index in positions[record.fields])

    # Strategy 2 preserves response order, and every page before the terminal
    # short/empty page is full. Compare pages independent of within-page order.
    seen_pages = set()
    for offset in range(0, len(result.records) - NEWS_PAGE_SIZE + 1, NEWS_PAGE_SIZE):
        rows = result.records[offset : offset + NEWS_PAGE_SIZE]
        row_digests = sorted(
            sha256(repr(values(row)).encode()).digest() for row in rows
        )
        page = sha256(b"".join(row_digests)).digest()
        if page in seen_pages:
            raise NewsError(
                f"News flash repeated full page: {source} {span} offset={offset}"
            )
        seen_pages.add(page)
    return news_frame(
        (source, timestamp, *map(_source_text, fields))
        for timestamp, *fields in map(values, result.records)
    )


def _copy(connection, relation, path):
    connection.execute(
        f"COPY ({relation}) TO $path (FORMAT PARQUET, COMPRESSION ZSTD)",
        {"path": str(require_safe_path(path))},
    )
    _sync(path)
    return fingerprint(path)


@dataclass(frozen=True)
class NewsStore:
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
            raise NewsError("News flash formal Lake requires its formal staging root")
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
            raise NewsError(
                "News flash requires current, separate Lake and staging roots"
            )

    def check_volume(self):
        require_safe_path(self.root)
        require_safe_path(self.staging)
        if self.root == Path(DEFAULT_LAKE_ROOT) and not os.path.ismount(
            self.root.parent
        ):
            raise NewsError("News flash Lake volume is not mounted")
        if not all(
            path.is_dir() and os.access(path, os.W_OK)
            for path in (self.root, self.staging)
        ):
            raise NewsError("News flash Lake and staging must be writable")
        if self.root.stat().st_dev != self.staging.stat().st_dev:
            raise NewsError("News flash Lake and staging must share a filesystem")
        if shutil.disk_usage(self.staging).free <= 0:
            raise NewsError("News flash staging is full")

    def target(self, day):
        return silver_news_path(self.root, day)

    def work(self, *parts):
        if any(Path(part).name != part or part in ("", ".", "..") for part in parts):
            raise ValueError("Invalid news flash staging path")
        return require_safe_path(self.staging.joinpath(NEWS_DATASET, *parts))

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
            raise NewsError("News flash compute must use its staging directory")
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
            SELECT nullif(trim(replace(src, chr(0), ''), $space), '') AS src,
                   CASE WHEN regexp_matches(trim(news_time, $space), '[ T][0-9]{{2}}:[0-9]{{2}}.*(Z|[+-][0-9]{{2}}(:?[0-9]{{2}})?)$')
                        THEN try_cast(replace(trim(news_time, $space), '/', '-') AS TIMESTAMPTZ)
                        ELSE timezone('Asia/Shanghai', try_cast(replace(trim(news_time, $space), '/', '-') AS TIMESTAMP))
                   END AS news_time,
                   nullif(trim(replace(title, chr(0), ''), $space), '') AS title,
                   nullif(trim(replace(content, chr(0), ''), $space), '') AS content,
                   nullif(trim(replace(channels, chr(0), ''), $space), '') AS channels,
                   nullif(trim(replace(score, chr(0), ''), $space), '') AS score
            FROM {input_relation}
            """,
            {"space": _WHITESPACE},
        )
        total, out_of_scope = connection.execute(
            """
            SELECT count(*), count(*) FILTER (WHERE (isfinite(news_time) AND (news_time < $start OR news_time >= $stop))
                OR ($source IS NOT NULL AND src IS NOT NULL AND src <> $source))
            FROM parsed
            """,
            {"start": start, "stop": stop, "source": source},
        ).fetchone()
        if out_of_scope:
            raise NewsError(
                f"News flash data outside declared source or window: {source} {start} {stop}"
            )
        rejected = dict(
            connection.execute(
                """
            SELECT reason, count(*) FROM (
                SELECT CASE WHEN src IS NULL THEN 'missing_source'
                            WHEN news_time IS NULL OR NOT isfinite(news_time) THEN 'invalid_publication_time'
                            WHEN title IS NULL AND content IS NULL THEN 'empty_title_and_content'
                       END AS reason
                FROM parsed
            )
            WHERE reason IS NOT NULL GROUP BY reason
            """
            ).fetchall()
        )
        if total and sum(rejected.values()) == total:
            raise NewsError(
                f"All news flash rows were rejected: {source} {start} {stop} {rejected}"
            )
        observed_days = {
            row[0]
            for row in connection.execute(
                f"SELECT DISTINCT CAST({_DAY} AS VARCHAR) FROM parsed WHERE isfinite(news_time)"
            ).fetchall()
        }
        unassigned = connection.execute(
            "SELECT count(*) FROM parsed WHERE news_time IS NULL OR NOT isfinite(news_time)"
        ).fetchone()[0]
        if unassigned:
            observed_days.update(date_keys(start, stop))
        connection.execute(
            f"""
            CREATE OR REPLACE TEMP TABLE incoming AS
            SELECT DISTINCT {_INPUT_COLUMNS}, {_KEY} AS row_key_hash
            FROM parsed WHERE src IS NOT NULL AND isfinite(news_time)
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
            raise NewsError(f"Invalid news flash physical schema: {day}")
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
            raise NewsError(f"Invalid news flash candidate rows: {day}")
        return count

    def prepare(self, connection, directory, day, before, *, empty=False):
        target = self.target(day)
        if fingerprint(target) != before:
            raise NewsError(f"News flash target changed since planning: {day}")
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
                raise NewsError(f"News flash untouched target changed: {day}")
            return
        if current == candidate:
            path = self.target(day)
        elif current == record["before"] and record["state"] == "prepared":
            path = directory / f"{day}.parquet"
        else:
            raise NewsError(f"News flash file changed after capture: {day}")
        if (
            fingerprint(path) != candidate
            or self.audit_file(connection, path, day) != record["rows"]
        ):
            raise NewsError(f"News flash candidate failed readback: {day}")

    def promote(self, directory, record):
        day = record["day"]
        target = self.target(day)
        current = fingerprint(target)
        candidate = record["candidate"]
        if candidate is None:
            if current != record["before"]:
                raise NewsError(f"News flash untouched target changed: {day}")
            return record
        if current == candidate:
            return {**record, "state": "committed"}
        if current != record["before"] or record["state"] != "prepared":
            raise NewsError(f"News flash delivery conflicts with current file: {day}")
        path = directory / f"{day}.parquet"
        if fingerprint(path) != candidate:
            raise NewsError(f"News flash candidate changed before promotion: {day}")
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
                raise NewsError(f"News flash capture changed: {path}")
            paths.append(str(path))
        if paths:
            connection.read_parquet(paths, hive_partitioning=False).create_view(
                view, replace=True
            )
        else:
            fields = FILE_FIELDS if normalized else _INPUT_FIELDS
            values = ", ".join(
                f"CAST(NULL AS {'TIMESTAMPTZ' if normalized and f == 'news_time' else 'VARCHAR'}) AS {f}"
                for f in fields
            )
            connection.execute(
                f"CREATE OR REPLACE TEMP VIEW {view} AS SELECT {values} WHERE false"
            )
