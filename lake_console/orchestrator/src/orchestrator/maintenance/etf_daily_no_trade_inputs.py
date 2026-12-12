"""Bind a single fund-daily coverage audit to existing publications."""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.confirmed_business_facts import (
    SHANGHAI,
    FactType,
    connect_confirmed_facts,
    read_fact_revisions,
)
from orchestrator.defs.daily_data_audit.evidence import load_evidence, metadata
from orchestrator.defs.daily_data_audit.registry import (
    ETF_COVERAGE_CHECK,
    targets_for_day,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.fund_daily_exchange_evidence import FundBasicNames
from orchestrator.defs.io.etf_daily_raw_writer import (
    FUND_DAILY_RAW_SPEC,
    audit_etf_daily_raw_relation,
)
from orchestrator.defs.io.etf_daily_silver_writer import (
    FUND_DAILY_SILVER_SPEC,
    EtfDailyCoverageAudit,
    audit_etf_daily_basic_coverage,
    audit_etf_daily_silver_relation,
    validate_etf_daily_basic_reference,
)
from orchestrator.defs.run_contracts.etf_basic import EtfBasicSilverSnapshotReference
from orchestrator.defs.run_contracts.etf_daily import (
    ETF_DAILY_COVERAGE_POLICY_REVISION,
    RAW_TUSHARE_FUND_DAILY_ASSET_KEY,
    SILVER_ETF_DAILY_ASSET_KEY,
)
from orchestrator.defs.run_contracts.etf_daily import (
    FUND_DAILY_COVERAGE_VERIFICATION as VERIFICATION,
)

RAW = RAW_TUSHARE_FUND_DAILY_ASSET_KEY
SILVER = SILVER_ETF_DAILY_ASSET_KEY


class CoverageInputError(ValueError):
    """The selected same-day inputs do not have compatible evidence."""


@dataclass(frozen=True)
class AuditInputs:
    identity: dict
    coverage: EtfDailyCoverageAudit
    fund_basic_names: dict[str, FundBasicNames]

    @property
    def candidates(self) -> list[str]:
        return sorted(
            set(self.coverage.raw_missing_codes)
            & set(self.coverage.silver_missing_codes)
        )


def coverage_baseline(fields: dict, day: date) -> tuple[int, int, int, int]:
    """Return the Check's pre-exemption coverage counts."""
    names = (
        "expected_code_count",
        "raw_matching_code_count",
        "missing_expected_code_count",
        "silver_extra_code_count",
    )
    counts = tuple(fields.get(key) for key in names)
    if any(type(n) is not int or n < 0 for n in counts):
        raise CoverageInputError("覆盖 Check 缺少有效计数。")
    expected, matching, missing, extra = counts
    if matching > expected or missing > expected:
        raise CoverageInputError("覆盖 Check 的应有数和差异数不一致。")
    if VERIFICATION not in fields:
        return expected, matching, missing, extra

    info = fields[VERIFICATION]
    if not isinstance(info, dict) or (
        info.get("schema_version") != 1
        or info.get("verification_status") != "evaluated"
        or info.get("trade_date") != day.isoformat()
    ):
        raise CoverageInputError("新版覆盖 Check 未完成同日评估。")
    before = info.get("eligible_before_no_trade_count")
    zero = info.get("no_trade_count")
    if (
        type(before) is not int
        or type(zero) is not int
        or zero < 0
        or before != expected + zero
    ):
        raise CoverageInputError("新版覆盖 Check 的扣除前后计数不一致。")
    return before, matching, missing + zero, extra


def _read_suspension_codes(day: date, references: list[dict]) -> tuple[str, ...]:
    if not references:
        return ()
    expected = {(row["fact_id"], row["revision"]): row["ts_code"] for row in references}
    if len(expected) != len(references):
        raise CoverageInputError("覆盖 Check 的停牌事实版本重复。")
    with connect_confirmed_facts(writable=False) as db:
        records = read_fact_revisions(db, tuple(expected))
    actual = {
        (entry.fact_id, entry.revision): entry.subject_key
        for entry in records
        if entry.subject_type == "etf"
        and entry.fact_type == FactType.FUND_FULL_DAY_SUSPENSION
        and entry.action != "revoke"
        and entry.time_precision == "day"
        and entry.applies_on(day)
    }
    if actual != expected:
        raise CoverageInputError("覆盖 Check 引用的全日停牌事实无法按原版本核实。")
    return tuple(sorted(set(actual.values())))


def _file_versions(paths: tuple[Path, ...]) -> dict:
    versions = {str(path): stat_version(path) for path in paths}
    if any(value is None for value in versions.values()):
        raise CoverageInputError("目标交易日的同版文件不可读。")
    return versions


def _selected_publications(instance, day: date):
    targets = tuple(
        item
        for item in targets_for_day(day, {})
        if item.asset_key in {RAW, SILVER} and item.partition == day.isoformat()
    )
    evidence = load_evidence(instance, targets, day, datetime.now(SHANGHAI))
    raw, silver = evidence.get(RAW), evidence.get(SILVER)
    if not raw or not silver or not raw.materialization or not silver.materialization:
        raise CoverageInputError("目标交易日缺少基金日线 Raw 或 ETF 日线 Silver 物化。")
    check = silver.checks.get(ETF_COVERAGE_CHECK[SILVER])
    if check is None or check.evaluation is None:
        raise CoverageInputError("目标交易日缺少与 ETF 日线 Silver 同版的覆盖 Check。")
    return raw, silver, check


def load_input_identity(instance, day: date, lake_root: Path) -> tuple[dict, dict]:
    raw, silver, check = _selected_publications(instance, day)
    raw_record, silver_record = raw.materialization, silver.materialization
    silver_event = silver_record.asset_materialization
    if (silver_event.tags or {}).get(f"dagster/input_event_pointer/{RAW}") != str(
        raw_record.storage_id
    ):
        raise CoverageInputError(
            "ETF 日线 Silver 的输入引用与当日基金日线 Raw 不匹配。"
        )
    raw_fields = metadata(raw_record.asset_materialization)
    silver_fields = metadata(silver_event)
    check_fields = metadata(check.evaluation)
    reference = EtfBasicSilverSnapshotReference.model_validate(
        silver_fields.get("basic_reference")
    ).validate_contract()
    for key, value in (
        ("basic_reference_fingerprint", reference.reference_fingerprint),
        ("basic_silver_content_hash", reference.silver_content_hash),
    ):
        if silver_fields.get(key) != value or check_fields.get(key) != value:
            raise CoverageInputError("覆盖 Check 与原 ETF 基础信息版本不匹配。")
    raw_hash, silver_hash = (
        raw_fields.get("content_hash"),
        silver_fields.get("content_hash"),
    )
    if (
        not raw_hash
        or not silver_hash
        or check_fields.get("raw_content_hash") != raw_hash
        or check_fields.get("silver_content_hash") != silver_hash
    ):
        raise CoverageInputError(
            "覆盖 Check 缺少同版基金日线 Raw 或 ETF 日线 Silver 指纹。"
        )
    if VERIFICATION in check_fields:
        verification = check_fields[VERIFICATION]
        if not isinstance(verification, dict) or (
            verification.get("raw_materialization_id") != raw_record.storage_id
            or verification.get("silver_materialization_id") != silver_record.storage_id
        ):
            raise CoverageInputError("新版覆盖 Check 与行情物化标识不一致。")
    suspensions = check_fields.get("confirmed_business_fact_versions")
    if not isinstance(suspensions, list):
        raise CoverageInputError("覆盖 Check 未记录全日停牌事实版本。")
    raw_path = FUND_DAILY_RAW_SPEC.target_path_builder(lake_root, day.isoformat())
    silver_path = FUND_DAILY_SILVER_SPEC.target_path_builder(lake_root, day.isoformat())
    parity = silver.checks.get(f"{SILVER}_source_parity_check")
    parity_identity = None
    if parity and parity.evaluation and parity.run_id == silver_record.run_id:
        parity_identity = {
            "record_id": parity.id,
            "run_id": parity.run_id,
            "passed": parity.evaluation.passed,
        }
    identity = {
        "raw_materialization_id": raw_record.storage_id,
        "raw_materialization_run_id": raw_record.run_id,
        "silver_materialization_id": silver_record.storage_id,
        "silver_materialization_run_id": silver_record.run_id,
        "coverage_check_record_id": check.id,
        "coverage_check_run_id": check.run_id,
        "source_parity_check": parity_identity,
        "raw_content_hash": raw_hash,
        "silver_content_hash": silver_hash,
        "raw_path": str(raw_path),
        "silver_path": str(silver_path),
        "basic_reference": reference.model_dump(mode="json"),
        "files": _file_versions(
            (raw_path, silver_path, Path(reference.raw_uri), Path(reference.silver_uri))
        ),
        "confirmed_business_fact_versions": suspensions,
        "coverage_rule_version": ETF_DAILY_COVERAGE_POLICY_REVISION,
    }
    return identity, check_fields


@dataclass(frozen=True)
class AuditDuckDB:
    temp_directory: Path

    def connect(self):
        return connect_configured_duckdb(
            DuckDBConnectionSettings(temp_directory=self.temp_directory),
            temp_policy="existing_no_spill",
        )


def read_fund_basic_names(db, reference: EtfBasicSilverSnapshotReference, candidates) -> dict[str, FundBasicNames]:
    codes = sorted(code for code in candidates if code.endswith(".SZ"))
    if not codes:
        return {}
    rows = db.execute(
        """SELECT ts_code, cname, csname, extname
           FROM read_parquet(?, hive_partitioning=false)
           WHERE ts_code IN (SELECT unnest(?::VARCHAR[]))""",
        [reference.silver_uri, codes],
    ).fetchall()
    if sorted(row[0] for row in rows) != codes:
        raise CoverageInputError("冻结的基金基础信息未覆盖本次深市候选。")
    return {
        code: FundBasicNames(reference.reference_fingerprint, cname, csname, extname)
        for code, cname, csname, extname in rows
    }


def read_coverage(
    instance,
    day: date,
    lake_root: Path,
    output: Path,
    *,
    read_suspensions=_read_suspension_codes,
) -> AuditInputs:
    identity, check_fields = load_input_identity(instance, day, lake_root)
    baseline = coverage_baseline(check_fields, day)
    codes = read_suspensions(day, identity["confirmed_business_fact_versions"])
    duck = AuditDuckDB(output)
    reference = validate_etf_daily_basic_reference(
        lake_root_path=lake_root,
        duckdb_resource=duck,
        basic_reference=EtfBasicSilverSnapshotReference.model_validate(
            identity["basic_reference"]
        ),
    )
    partition = day.isoformat()
    with duck.connect() as db:
        for path_key, table in (
            ("raw_path", "audit_raw"),
            ("silver_path", "audit_silver"),
        ):
            source = read_parquet(Path(identity[path_key]), hive_partitioning=False)
            db.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM {source}")
        raw = audit_etf_daily_raw_relation(
            db,
            relation_sql="audit_raw",
            spec=FUND_DAILY_RAW_SPEC,
            partition_key=partition,
        )
        silver = audit_etf_daily_silver_relation(
            db,
            relation_sql="audit_silver",
            spec=FUND_DAILY_SILVER_SPEC,
            partition_key=partition,
        )
        if (
            raw.error_codes
            or silver.error_codes
            or raw.content_hash != identity["raw_content_hash"]
            or silver.content_hash != identity["silver_content_hash"]
        ):
            raise CoverageInputError("同日日线文件与物化指纹或文件合同不一致。")
        coverage = audit_etf_daily_basic_coverage(
            db,
            raw_relation_sql="audit_raw",
            silver_relation_sql="audit_silver",
            basic_relation_sql=read_parquet(
                Path(reference.silver_uri), hive_partitioning=False
            ),
            partition_key=partition,
            full_day_suspended_codes=codes,
            include_missing_codes=True,
        )
        names = read_fund_basic_names(
            db, reference, set(coverage.raw_missing_codes) & set(coverage.silver_missing_codes)
        )
    if baseline != (
        coverage.expected_code_count,
        coverage.raw_matching_code_count,
        coverage.missing_expected_code_count,
        coverage.silver_extra_code_count,
    ):
        raise CoverageInputError("同版文件重算的扣除前计数与覆盖 Check 不一致。")
    assert_file_versions(identity)
    return AuditInputs(identity, coverage, names)


def assert_file_versions(identity: dict) -> None:
    versions = identity["files"]
    if _file_versions(tuple(map(Path, versions))) != versions:
        raise CoverageInputError("查证期间行情文件或 ETF 基础信息版本发生变化。")
