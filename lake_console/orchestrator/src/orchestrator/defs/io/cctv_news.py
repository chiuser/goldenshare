"""CCTV transcript candidate generation and recoverable daily file publication."""

import fcntl
import json
import os
import shutil
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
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
    silver_cctv_news_path,
)
from orchestrator.defs.run_contracts.asset_column_schemas import SILVER_CCTV_NEWS_SCHEMA
from orchestrator.defs.run_contracts.cctv_news import broadcast_day
from orchestrator.tushare_download.contracts.cctv_news import (
    CCTV_NEWS_DATASET,
    CCTV_NEWS_FIELDS,
)
from orchestrator.tushare_download.download_models import (
    DownloadControl,
    DownloadMode,
    DownloadTask,
)


class CctvNewsError(RuntimeError):
    """A CCTV capture or delivery could not be safely completed."""


FILE_FIELDS = (*CCTV_NEWS_FIELDS, "row_key_hash")
_SCHEMA = tuple((column.name, column.type) for column in SILVER_CCTV_NEWS_SCHEMA)
_WHITESPACE = (
    "\x09\x0a\x0b\x0c\x0d\x1c\x1d\x1e\x1f\x20\x85\xa0"
    "\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
    "\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)


def _continue() -> None:
    return None


def require_safe_path(path: Path) -> Path:
    if path.resolve() != path:
        raise CctvNewsError(f"CCTV path contains a symbolic link: {path}")
    return path


def fingerprint(path: Path) -> str | None:
    require_safe_path(path)
    if not path.exists():
        return None
    if not path.is_file():
        raise CctvNewsError(f"CCTV target is not a regular file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def sync_path(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_replace(candidate: Path, target: Path) -> None:
    sync_path(candidate)
    os.replace(candidate, target)
    sync_path(target.parent)


def save_record(path: Path, state: dict) -> None:
    require_safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(state, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
            sync_path(path.parent)
        finally:
            temp.unlink(missing_ok=True)


def read_record(path: Path) -> dict | None:
    require_safe_path(path)
    if not path.exists():
        return None
    return json.loads(path.read_text())


def transcript_frame(rows: Sequence[tuple]) -> pd.DataFrame:
    # Transport only. All parsing, filtering, hashing and deduplication are SQL.
    return pd.DataFrame.from_records(rows, columns=CCTV_NEWS_FIELDS).astype("string")


def fetch_transcript_batches(
    downloader,
    day: str,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> Iterator[pd.DataFrame]:
    broadcast_day(day)
    task = DownloadTask(CCTV_NEWS_DATASET, DownloadMode.BY_POINT, points=(day,))
    with downloader.download(task, control=DownloadControl(cancelled)) as session:
        for unit in session:
            if (
                unit.unit.point != day
                or not unit.termination.all_scopes_complete
                or unit.observed_field_sets != (CCTV_NEWS_FIELDS,)
            ):
                raise CctvNewsError(
                    f"CCTV source did not deliver the declared date and columns: {day}"
                )
            yield transcript_frame(tuple(record.values for record in unit.records))
        if not session.download_complete:
            raise CctvNewsError(f"CCTV source did not finish the requested date: {day}")


@dataclass(frozen=True)
class CctvNewsStore:
    root: Path
    staging: Path

    @classmethod
    def for_lake(cls, root: Path):
        staging = (
            Path(DEFAULT_LAKE_STAGING_ROOT)
            if root == Path(DEFAULT_LAKE_ROOT)
            else root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
        )
        return cls(root, staging)

    def __post_init__(self):
        require_safe_path(self.root)
        require_safe_path(self.staging)
        if "goldenshare-tushare-lake" in (*self.root.parts, *self.staging.parts):
            raise CctvNewsError("CCTV history requires the current lake roots")
        if self.root == self.staging or self.root in self.staging.parents:
            raise CctvNewsError("CCTV staging must be outside the formal lake")
        formal = Path(DEFAULT_LAKE_ROOT)
        formal_staging = Path(DEFAULT_LAKE_STAGING_ROOT)
        if (self.root == formal or self.staging == formal_staging) and (
            self.root != formal or self.staging != formal_staging
        ):
            raise CctvNewsError("CCTV formal lake requires its matching staging root")
        if formal in self.root.parents or formal_staging in self.staging.parents:
            raise CctvNewsError(
                "CCTV cannot use a child of a formal root as an alternate root"
            )

    def check_volume(self, required_bytes: int = 0) -> None:
        require_safe_path(self.root)
        require_safe_path(self.staging)
        if self.root == Path(DEFAULT_LAKE_ROOT) and not os.path.ismount(
            self.root.parent
        ):
            raise CctvNewsError("CCTV formal lake volume is not mounted")
        if not self.root.is_dir() or not self.staging.is_dir():
            raise CctvNewsError("CCTV lake and staging directories must be available")
        if self.root.stat().st_dev != self.staging.stat().st_dev:
            raise CctvNewsError("CCTV lake and staging must share a filesystem")
        if not all(os.access(p, os.W_OK) for p in (self.root, self.staging)):
            raise CctvNewsError("CCTV lake and staging must be writable")
        if shutil.disk_usage(self.staging).free <= required_bytes:
            raise CctvNewsError("Insufficient CCTV staging space")

    def target(self, day: str) -> Path:
        return silver_cctv_news_path(self.root, day)

    def work(self, *parts: str) -> Path:
        if any(
            not part or Path(part).name != part or part in (".", "..") for part in parts
        ):
            raise CctvNewsError("Invalid CCTV execution path")
        return require_safe_path(self.staging.joinpath(CCTV_NEWS_DATASET, *parts))

    @contextmanager
    def lock(self, token: str):
        self.check_volume()
        path = self.work("locks", f"{token}.lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    @contextmanager
    def connection(self, directory: Path):
        self.check_volume()
        require_safe_path(directory)
        if self.work() not in directory.parents:
            raise CctvNewsError(
                "CCTV compute directory must stay inside its staging root"
            )
        with connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=directory / "spill", threads=1)
        ) as connection:
            connection.execute("SET autoinstall_known_extensions=false")
            connection.execute("SET autoload_known_extensions=false")
            yield connection

    def capture(
        self,
        directory: Path,
        batches: Iterator[pd.DataFrame],
        *,
        check=_continue,
    ) -> dict:
        receipt = directory / "capture.json"
        sealed = read_record(receipt)
        if sealed is not None:
            self.capture_files(directory, sealed)
            return sealed

        files: dict[str, str] = {}
        total = 0
        with closing(batches), self.connection(directory) as connection:
            for index, frame in enumerate(batches):
                check()
                if frame.empty:
                    continue
                self.check_volume(int(frame.memory_usage(deep=True).sum()))
                candidate = directory / f"capture-{index:04d}.partial"
                path = candidate.with_suffix(".parquet")
                connection.register("transport_batch", frame)
                try:
                    connection.execute(
                        """
                        COPY (SELECT CAST(date AS VARCHAR) AS date,
                                     CAST(title AS VARCHAR) AS title,
                                     CAST(content AS VARCHAR) AS content
                              FROM transport_batch) TO ? (FORMAT PARQUET)
                        """,
                        [str(candidate)],
                    )
                finally:
                    connection.unregister("transport_batch")
                check()
                durable_replace(candidate, path)
                files[path.name] = fingerprint(path)
                total += len(frame)
        check()
        sealed = {
            "row_count": total,
            "files": files,
            "captured_at": datetime.now(UTC).isoformat(),
        }
        save_record(receipt, sealed)
        return sealed

    def capture_files(self, directory: Path, capture: dict) -> list[str]:
        paths = []
        files = capture["files"]
        for name, expected in files.items():
            path = directory / name
            if Path(name).name != name or not expected or fingerprint(path) != expected:
                raise CctvNewsError(f"Invalid CCTV sealed capture: {directory.name}")
            paths.append(str(path))
        return paths

    def normalize(
        self,
        connection,
        directory: Path,
        capture: dict,
        days: tuple[str, ...],
        *,
        tushare: bool,
    ) -> tuple[dict[str, dict[str, int]], int]:
        files = self.capture_files(directory, capture)
        if not files:
            connection.execute(
                "CREATE TEMP TABLE transcripts (date DATE, title VARCHAR, content VARCHAR)"
            )
            return {}, 0
        parse = (
            "CASE WHEN regexp_full_match(date, '[0-9]{8}') "
            "THEN CAST(TRY_STRPTIME(date, '%Y%m%d') AS DATE) END"
            if tushare
            else "TRY_CAST(date AS DATE)"
        )
        connection.execute(
            f"""
            CREATE TEMP TABLE parsed AS
            SELECT {parse} AS date, nullif(trim(title, ?), '') AS title,
                   nullif(trim(content, ?), '') AS content
            FROM read_parquet(?, hive_partitioning=false)
            """,
            [_WHITESPACE, _WHITESPACE, files],
        )
        count, invalid_date = connection.execute(
            "SELECT count(*), count(*) FILTER "
            "(WHERE date IS NULL OR NOT date = ANY(CAST(? AS DATE[]))) FROM parsed",
            [days],
        ).fetchone()
        if count != capture["row_count"] or invalid_date:
            raise CctvNewsError(
                f"CCTV capture has an invalid or out-of-range broadcast date: {invalid_date}"
            )
        rejected: dict[str, dict[str, int]] = {}
        for day, reason, number in connection.execute(
            """
            SELECT CAST(date AS VARCHAR), CASE
                WHEN title IS NULL AND content IS NULL THEN 'empty_title_and_content'
                WHEN title IS NULL THEN 'empty_title'
                ELSE 'empty_content'
            END AS reason, count(*) FROM parsed
            WHERE title IS NULL OR content IS NULL GROUP BY date, reason
            """
        ).fetchall():
            rejected.setdefault(day, {})[reason] = number
        connection.execute(
            "CREATE TEMP TABLE transcripts AS SELECT * FROM parsed "
            "WHERE title IS NOT NULL AND content IS NOT NULL"
        )
        return rejected, count

    def prepare(
        self, connection, directory: Path, day: str, before: str | None
    ) -> dict:
        current = self.target(day)
        if fingerprint(current) != before:
            raise CctvNewsError(f"CCTV target changed before build: {day}")
        source_rows = connection.execute(
            "SELECT count(*) FROM transcripts WHERE date = ?", [day]
        ).fetchone()[0]
        if not source_rows:
            return {
                "day": day,
                "before": before,
                "candidate": None,
                "row_count": None,
                "state": "existing" if before else "missing",
            }

        candidate = directory / f"{day}.parquet"
        data = "SELECT date, title, content FROM transcripts WHERE date = $day"
        params = {"day": day, "candidate": str(candidate)}
        if before:
            self.audit_file(connection, current, day)
            data += (
                " UNION SELECT date, title, content "
                "FROM read_parquet($existing, hive_partitioning=false)"
            )
            params["existing"] = str(current)
        self.check_volume()
        connection.execute(
            f"""
            COPY (
                SELECT DISTINCT date, title, content,
                    sha256(to_json(list_value(CAST(date AS VARCHAR), title, content))) AS row_key_hash
                FROM ({data}) ORDER BY row_key_hash
            ) TO $candidate (FORMAT PARQUET, COMPRESSION ZSTD)
            """,
            params,
        )
        rows = self.audit_file(connection, candidate, day)
        return {
            "day": day,
            "before": before,
            "candidate": fingerprint(candidate),
            "row_count": rows,
            "state": "prepared",
        }

    @staticmethod
    def audit_file(connection, path: Path, day: str) -> int:
        require_safe_path(path)
        read = "read_parquet(?, hive_partitioning=false)"
        schema = connection.execute(
            f"DESCRIBE SELECT * FROM {read}", [str(path)]
        ).fetchall()
        if tuple((row[0], row[1]) for row in schema) != _SCHEMA:
            raise CctvNewsError(f"Invalid CCTV candidate schema: {day}")
        count, distinct, invalid = connection.execute(
            f"""
            SELECT count(*), count(DISTINCT row_key_hash),
                   count(*) FILTER (
                       WHERE date IS DISTINCT FROM CAST(? AS DATE)
                       OR nullif(title, '') IS NULL OR nullif(content, '') IS NULL
                       OR row_key_hash IS DISTINCT FROM
                          sha256(to_json(list_value(CAST(date AS VARCHAR), title, content)))
                   )
            FROM {read}
            """,
            [day, str(path)],
        ).fetchone()
        if not count or count != distinct or invalid:
            raise CctvNewsError(f"Invalid CCTV candidate rows: {day}")
        return count

    def publish(self, directory: Path, record: dict, *, check=_continue) -> dict:
        day = record["day"]
        target = self.target(day)
        status = record["state"]
        expected = record["candidate"]
        before = record["before"]
        old = fingerprint(target)
        if status in ("missing", "existing"):
            if old != before:
                raise CctvNewsError(f"CCTV target changed after build: {day}")
            return record
        if status not in ("prepared", "committed") or not expected:
            raise CctvNewsError(f"Invalid CCTV delivery state: {day}")
        if old == expected:
            return {**record, "state": "committed"}
        if status == "committed" or old != before:
            raise CctvNewsError(f"CCTV delivery conflicts with the current file: {day}")
        source = directory / f"{day}.parquet"
        if fingerprint(source) != expected:
            raise CctvNewsError(f"CCTV candidate changed after build: {day}")
        self.check_volume()
        target.parent.mkdir(parents=True, exist_ok=True)
        check()
        durable_replace(source, target)
        return {**record, "state": "committed"}


def update_transcript_day(
    store: CctvNewsStore,
    downloader,
    day: str,
    run_id: str,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> dict:
    def check():
        if cancelled is not None and cancelled():
            raise CctvNewsError("CCTV update cancelled")

    directory = store.work("update", run_id)
    receipt = directory / "delivery.json"
    with store.lock(day):
        state = read_record(receipt)
        if state is None:
            before = fingerprint(store.target(day))
            captured = store.capture(
                directory,
                fetch_transcript_batches(downloader, day, cancelled=cancelled),
                check=check,
            )
            with store.connection(directory) as connection:
                rejected, count = store.normalize(
                    connection, directory, captured, (day,), tushare=True
                )
                reasons = rejected.get(day, {})
                if count and sum(reasons.values()) == count:
                    raise CctvNewsError(f"Every CCTV source row was rejected: {day}")
                state = store.prepare(connection, directory, day, before)
            state |= {
                "source_rows": count,
                "rejected_rows": sum(reasons.values()),
                "reject_reasons": reasons,
                "captured_at": captured["captured_at"],
            }
            save_record(receipt, state)
        if state["day"] != day:
            raise CctvNewsError("CCTV run receipt is bound to a different date")
        check()
        state = store.publish(directory, state, check=check)
        save_record(receipt, state)
        return state
