"""One locked date at a time. No ingestion, asset execution or event writes."""

from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs import paths
from orchestrator.defs.asset_guards.stock_daily import (
    assert_silver_stock_basic_fresh_for_stock_daily,
)
from orchestrator.defs.bootstrap import stock_daily_history_checks as checks
from orchestrator.defs.bootstrap.stock_daily_history_plan import ASSET, read_json
from orchestrator.defs.corrections.stock_daily_trading import VERSION
from orchestrator.defs.io import stock_silver_publication as publisher
from orchestrator.defs.sensors.readiness import (
    silver_stock_identity_map_ready_for_trade_date,
)


def required_version(path):
    version = publisher._identity(path)
    if version is None:
        raise FileNotFoundError(path)
    return version


def files(root, day):
    return {
        "raw": paths.raw_stock_daily_path(root, day),
        "old": paths.silver_stock_daily_path(root, day),
        "stops": paths.silver_stock_suspend_daily_path(root, day),
        "life": paths.silver_stock_lifecycle_path(root),
        "basic": paths.silver_stock_basic_path(root),
    }


def receipt_path(staging, target, operation):
    return (
        publisher.stock_silver_directory(staging, ASSET, target, operation)
        / "receipt.json"
    )


def read_receipt(staging, target, operation, plan_sha, day):
    path = receipt_path(staging, target, operation)
    publisher._check_path(path)
    if not path.exists():
        return None
    value = read_json(path)
    if (
        value["target"] != str(target)
        or value["history"]["plan"] != plan_sha
        or value["history"]["day"] != day
    ):
        raise ValueError(f"{day} 发布回执归属冲突")
    return value


def verify_target(receipt):
    target = Path(receipt["target"])
    current = required_version(target)
    if current != receipt["after"] and (
        current[:4] != receipt["after"][:4]
        or not receipt.get("sha256")
        or publisher._digest(target) != receipt["sha256"]
        or current != required_version(target)
    ):
        raise ValueError(f"{target} 已被其他写者修改")
    return current


@dataclass
class Snapshots:
    db: object
    instance: object
    last_day: str
    versions: dict = field(default_factory=dict)
    reads: dict = field(default_factory=dict)

    def load(self, name, path, expected):
        if self.versions.get(name) == expected:
            return
        if name == "basic":
            assert_silver_stock_basic_fresh_for_stock_daily(
                self.instance, self.last_day
            )
        else:
            if name == "identity":
                if not silver_stock_identity_map_ready_for_trade_date(
                    self.instance, self.last_day
                ).ready:
                    raise ValueError("股票身份映射未就绪")
                query = f"""SELECT source_ts_code, latest_ts_code, valid_from, valid_to
                    FROM {sql.read_parquet(path, hive_partitioning=False)}
                    WHERE source_ts_code='839680.BJ' AND valid_from<=DATE '{self.last_day}'"""
            else:
                query = sql.silver_cny_stock_lifecycle_select(path)
            self.db.execute(f"CREATE OR REPLACE TEMP TABLE repair_{name} AS {query}")
            self.reads[name] = self.reads.get(name, 0) + 1
        if required_version(path) != expected:
            raise ValueError(f"快照读取中换版 {path}")
        self.versions[name] = expected


@dataclass
class RepairDay:
    root: Path
    day: str
    item: dict
    plan: str
    fragment: Path
    fragment_version: list
    batch: Snapshots
    registered: set
    today: str
    previous_event: dict
    cancel: object
    preview_versions: dict | None = None

    def __post_init__(self):
        self.db = self.batch.db
        self.paths = files(self.root, self.day)
        self.mapping = paths.silver_stock_identity_map_path(self.root)
        self.mapping_version = None
        self.result = {}
        self.reads = {}
        self.started = monotonic()
        self.projection = None

    def completed(self, receipt, target, before):
        saved = receipt["history"]
        if (
            saved["plan"] != self.plan
            or saved["day"] != self.day
            or receipt["target"] != str(target)
        ):
            raise ValueError("历史发布回执归属冲突")
        if receipt["status"] in ("promoted", "equivalent"):
            verify_target(receipt)
            return True
        if (
            receipt["status"] == "promoting"
            and before[:4] == receipt["candidate_identity"][:4]
        ):
            if (
                publisher._digest(target) != receipt["sha256"]
                or required_version(target) != before
            ):
                raise ValueError("替换后目标摘要不一致")
            return True
        if saved["previous"] != self.previous_event:
            raise ValueError("发布中断后上游或原物化已变化")
        return False

    def resume_paths(self, source_paths, receipt):
        return (
            (*source_paths, self.mapping)
            if str(self.mapping) in receipt["sources"]
            else source_paths
        )

    def prepare(self, sources):
        if sources[str(self.fragment)] != self.fragment_version:
            raise ValueError("清单片段已改变")
        for name in ("basic", "life"):
            path = self.paths[name]
            self.batch.load(name, path, sources[str(path)])
        if self.projection is not None:
            return self.projection
        projection = self.db.execute(
            """
            SELECT sha256(coalesce(string_agg(ts_code,',' ORDER BY ts_code),''))
            FROM repair_life WHERE list_date<=?::DATE AND (delist_date IS NULL OR ?::DATE<delist_date)
            """,
            [self.day, self.day],
        ).fetchone()[0]
        self.projection = {
            "plan": self.plan,
            "day": self.day,
            "facts": VERSION,
            "previous": self.previous_event,
            "listed": projection,
        }
        return self.projection

    def compare_projection(self, receipt, sources):
        for name in ("raw", "stops"):
            key = str(self.paths[name])
            if sources[key] != receipt["sources"][key]:
                raise ValueError(f"{self.day} 当日来源换版 {key}")
        if self.prepare(sources) != receipt["history"]:
            raise ValueError(f"{self.day} 股票生命周期有效名单已变化")
        if str(self.mapping) in sources:
            # The only admissible old-code projection is the same unique successor.
            self.identity_sql()
            matches = self.db.execute(
                """SELECT latest_ts_code FROM repair_identity
                WHERE source_ts_code='839680.BJ' AND valid_from<=?::DATE
                AND (valid_to IS NULL OR ?::DATE<valid_to) LIMIT 2""",
                [self.day, self.day],
            ).fetchmany(2)
            if matches != [("920680.BJ",)]:
                raise ValueError(f"{self.day} 身份映射已变化")

    def identity_sql(self):
        self.mapping_version = required_version(self.mapping)
        self.batch.load("identity", self.mapping, self.mapping_version)
        return "SELECT * FROM repair_identity"

    def freeze_sources(self, receipt):
        if self.mapping_version is not None:
            receipt["sources"][str(self.mapping)] = self.mapping_version

    def before_replace(self, receipt):
        self.cancel()
        if any(required_version(Path(p)) != v for p, v in receipt["sources"].items()):
            raise ValueError("提交前输入版本变化")

    def _decode(self, name, table, path):
        if name in self.reads:
            raise ValueError(f"{self.day} 重复打开 {name}")
        self.reads[name] = required_version(path)[2]
        self.db.execute(
            f"CREATE TEMP TABLE {table} AS SELECT * FROM {sql.read_parquet(path, hive_partitioning=False)}"
        )

    def build(self, candidate):
        for name, table in (
            ("raw", "repair_raw"),
            ("old", "repair_old"),
            ("stops", "daily_stops"),
        ):
            self._decode(name, table, self.paths[name])
        equivalent = checks.reconstruct(self.db, self.day, self.item)
        self.result.update(
            equivalent=equivalent, codes=[] if equivalent else self.item["codes"]
        )
        if equivalent:
            self.validate(None)
        else:
            self.result.update(downstream=checks.downstream(self.db, self.day))
            self.cancel()
            self.db.execute(
                sql.copy_query_to_parquet(
                    "SELECT * FROM repair_new ORDER BY trade_date, ts_code", candidate
                )
            )
        return self.result

    def validate(self, candidate):
        if candidate is not None:
            self.candidate_version = required_version(candidate)
            self._decode("candidate", "repair_candidate", candidate)
        self.result.update(
            checks.verify_candidate(
                self.db,
                self.day,
                self.paths["old"],
                self.paths["life"],
                self.paths["stops"],
                self.identity_sql,
                self.registered,
                self.today,
                equivalent=candidate is None,
            )
        )
        if (
            candidate is not None
            and required_version(candidate) != self.candidate_version
        ):
            raise ValueError("候选验证期间文件变化")
        self.result.update(
            file_sizes=self.reads,
            decodes=len(self.reads),
            elapsed_sql=monotonic() - self.started,
            sql_groups=["load", "reconstruct", "diff", "six_checks"],
            snapshots=dict(self.batch.reads),
        )

    def publish(self, operation):
        self.cancel()
        try:
            return publisher.publish_stock_silver_file(
                lake_root=self.root,
                asset=ASSET,
                partition=self.day,
                operation_id=operation,
                source_paths=(
                    *[path for name, path in self.paths.items() if name != "old"],
                    self.fragment,
                ),
                build=self.build,
                validate=self.validate,
                history=self,
            )
        finally:
            if self.reads:
                for name in ("raw", "old", "norm", "keys", "new", "added", "candidate"):
                    self.db.execute(f"DROP TABLE IF EXISTS repair_{name}")
                self.db.execute("DROP TABLE IF EXISTS daily_stops")
