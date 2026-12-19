"""Validate an online fund daily audit before offering any facts for registration."""

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from orchestrator.defs.confirmed_business_facts import (
    ConfirmedFactsError,
    validate_etf_code,
)
from orchestrator.defs.fund_daily_exchange_evidence import (
    SSE_DAYK,
    SZSE_REPORT,
    SZSE_SNAPSHOT,
    Finding,
    FundBasicNames,
    classify_response,
    exchange_request,
    registered_trade_status,
)
from orchestrator.defs.io.etf_daily_raw_writer import FUND_DAILY_RAW_SPEC
from orchestrator.defs.io.etf_daily_silver_writer import (
    FUND_DAILY_SILVER_SPEC,
    validate_etf_daily_basic_reference,
)
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.defs.run_contracts.etf_basic import EtfBasicSilverSnapshotReference
from orchestrator.maintenance.etf_daily_no_trade_audit import (
    _matches_request,
    _target_response,
)
from orchestrator.maintenance.etf_daily_no_trade_inputs import (
    AuditDuckDB,
    assert_file_versions,
    read_fund_basic_names,
)


def _codes(values: list[str]) -> set[str]:
    if not isinstance(values, list) or len(values) != len(set(values)):
        raise ValueError("代码清单缺失或重复")
    return {validate_etf_code(value) for value in values}


def _read_capture(
    root: Path, day: date, code: str, entry: dict, attempt: dict,
    basic_names: FundBasicNames | None, *, recheck: bool,
):
    source = entry["source"]
    lookback = -entry["request_params"]["begin"] if source == SSE_DAYK else 0
    request = exchange_request(source, code, day, lookback)
    receipt_path = (root / attempt["receipt"]).resolve()
    if (
        attempt["status"] != "received"
        or not receipt_path.is_relative_to(root / "responses")
        or not _matches_request(request, entry)
        or entry["publisher"] != request.publisher
        or entry["schema_version"] != 1
    ):
        raise ValueError("交易所响应与原请求不一致")
    receipt = json.loads(receipt_path.read_bytes())
    identity = (
        "schema_version",
        "source",
        "publisher",
        "url",
        "request_params",
        "ts_code",
        "trade_date",
        "queried_at",
        "received_at",
        "response_path",
        "response_sha256",
    )
    if any(receipt[key] != entry[key] for key in identity):
        raise ValueError("交易所响应与原回执不一致")
    response = _target_response(root, entry)
    if response is None or response.queried_at < datetime.fromisoformat(
        attempt["started_at"]
    ):
        raise ValueError("交易所响应摘要或查询时间无法核实")
    recalculated = {
        **{key: entry[key] for key in identity},
        "source_fields": {},
        "official_date_or_time": None,
    }
    proof = entry["close_proof"]
    archived_names = basic_names if "fund_basic_names" in proof else None
    if "snapshot_close_rule" in proof and archived_names is None:
        raise ValueError("深市快照缺少原冻结基础信息")
    # Verify the original decision first. Only an explicit recheck uses today's rule.
    finding = classify_response(
        request, response, recalculated, basic_names=archived_names,
        snapshot_close_rule=proof.get("snapshot_close_rule"),
    )
    if any(
        recalculated[key] != entry[key]
        for key in (
            "source_fields",
            "official_date_or_time",
            "close_proof",
        )
    ):
        raise ValueError("交易所原值或收市依据与报告不一致")
    if recheck and source == SZSE_SNAPSHOT:
        if basic_names is None or finding.reason != "snapshot_before_close":
            raise ValueError("原快照不是因收市时间待核实的深市候选")
        finding = classify_response(request, response, recalculated, basic_names=basic_names)
    return finding, recalculated


def _candidate_evidence(
    root, day, item, attempts, report_hash,
    basic_names: FundBasicNames | None = None, *, recheck: bool = False,
) -> tuple[dict, ...]:
    code = item["ts_code"]
    source = SSE_DAYK if code.endswith(".SH") else SZSE_REPORT
    entries = item["evidence"]
    expected_sources = [source]
    finding = Finding("unverified", "request_failed")
    verified = []
    for index, entry in enumerate(entries):
        if index >= len(expected_sources) or entry["source"] != expected_sources[index]:
            raise ValueError("交易所响应顺序与收市证据要求不一致")
        finding, evidence = _read_capture(
            root, day, code, entry, attempts[entry["source"]], basic_names, recheck=recheck
        )
        verified.append(evidence)
        if finding.reason == "needs_exact_szse_snapshot":
            expected_sources.append(SZSE_SNAPSHOT)
    if recheck and finding.status != "no_trade":
        raise ValueError("按原回执与基金基础信息复核后仍不能确认零成交")
    if not recheck and finding.status != item["status"]:
        raise ValueError("交易所成交结论与原响应不一致")
    if finding.status == "unverified":
        available = {
            kind
            for kind, attempt in attempts.items()
            if attempt["status"] == "received"
        }
        if available != {entry["source"] for entry in verified}:
            raise ValueError("待核实记录缺少已经收到的响应")
        return ()
    if not recheck and finding.reason != item["reason_code"]:
        raise ValueError("交易所成交原因与原响应不一致")
    result = tuple(
        {
            key: value
            for key, value in entry.items()
            if key not in {"received_at", "response_path"}
        }
        | {"trade_status": finding.status, "report_sha256": report_hash}
        for entry in verified
    )
    if registered_trade_status(
        result, day, code,
        basic_reference_fingerprint=basic_names.reference_fingerprint if basic_names else None,
    ) != finding.status:
        raise ValueError("登记所需的收市证据不完整")
    return result


def _validate_counts(report: dict, raw: set[str], silver: set[str]) -> None:
    counts = report["counts"]
    statuses = Counter(row["status"] for row in report["candidates"])
    zero, traded, pending = (
        statuses[key] for key in ("no_trade", "traded", "unverified")
    )
    expected = counts["expected_before_no_trade"]
    shared = len(raw & silver)
    if (
        type(expected) is not int
        or expected < len(raw | silver)
        or (
            counts["no_trade"],
            counts["traded"],
            counts["unverified"],
            counts["both_missing"],
            counts["expected_after_no_trade"],
        )
        != (zero, traded, pending, shared, expected - zero)
    ):
        raise ValueError("候选分组或覆盖计数不一致")
    for layer, codes in (("raw", raw), ("silver", silver)):
        part = counts[layer]
        single = len(codes) - shared
        if (
            (part["actual"], part["single_layer_missing"], part["confirmed_missing"])
            != (expected - len(codes), single, single + traded)
            or type(part["extra"]) is not int
            or part["extra"] < 0
        ):
            raise ValueError("两层覆盖计数不一致")


def _validate_inputs(inputs: dict) -> EtfBasicSilverSnapshotReference:
    if not all(
        type(inputs[name]) is int and inputs[name] > 0
        for name in (
            "raw_materialization_id",
            "silver_materialization_id",
            "coverage_check_record_id",
        )
    ) or not all(
        re.fullmatch(r"[0-9a-f]{64}", inputs[name])
        for name in ("raw_content_hash", "silver_content_hash")
    ):
        raise ValueError("报告缺少日线发布和内容版本")
    reference = EtfBasicSilverSnapshotReference.model_validate(
        inputs["basic_reference"]
    ).validate_contract()
    if set(inputs["files"]) != {
        inputs["raw_path"],
        inputs["silver_path"],
        reference.raw_uri,
        reference.silver_uri,
    }:
        raise ValueError("报告缺少两份行情和冻结名单的文件身份")
    return reference


def read_fund_trade_report(
    path: Path, day: date, *, lake_root: Path = Path(DEFAULT_LAKE_ROOT), recheck_code: str | None = None,
) -> dict[str, tuple[dict, ...]]:
    """Return validated observations only after checking the entire report."""
    try:
        body = path.read_bytes()
        report = json.loads(body)
        if (
            report["schema_version"] != 1
            or report["run_status"] != "complete"
            or report["trade_date"] != day.isoformat()
            or report["requests"]["mode"] != "online"
        ):
            raise ValueError("需要与目标日匹配、保留原请求记录的完整在线报告")
        inputs = report["inputs"]
        reference = _validate_inputs(inputs)
        raw, silver = (
            _codes(report[f"{layer}_missing_codes"]) for layer in ("raw", "silver")
        )
        candidates = report["candidates"]
        shared = raw & silver
        if _codes([row["ts_code"] for row in candidates]) != shared:
            raise ValueError("候选必须等于两层完整缺码的交集")
        _validate_counts(report, raw, silver)
        # Retries for an interrupted or failed response can precede the final receipt.
        attempts = {}
        for attempt in report["requests"]["attempts"]:
            code, source = attempt["ts_code"], attempt["source"]
            sources = (
                {SSE_DAYK} if code.endswith(".SH") else {SZSE_REPORT, SZSE_SNAPSHOT}
            )
            if code not in shared or source not in sources:
                raise ValueError("原请求包含范围外的证券")
            received = attempts.setdefault(code, {})
            if source in received and received[source]["status"] == "received":
                raise ValueError("同一候选和来源有多个可用回执")
            received[source] = attempt
        report_hash = hashlib.sha256(body).hexdigest()
        root = path.resolve().parent
        name_codes = {
            item["ts_code"] for item in candidates
            if any("fund_basic_names" in entry["close_proof"] for entry in item["evidence"])
        }
        if recheck_code is not None:
            if recheck_code not in shared or not recheck_code.endswith(".SZ"):
                raise ValueError("复核证券必须是原报告中两层共同缺少的深市证券")
            if reference.eligibility_as_of != day.isoformat():
                raise ValueError("单证券复核必须使用目标日冻结的基金基础信息")
            name_codes.add(recheck_code)
        names = {}
        if name_codes:
            for label, spec in (("raw", FUND_DAILY_RAW_SPEC), ("silver", FUND_DAILY_SILVER_SPEC)):
                if Path(inputs[f"{label}_path"]) != spec.target_path_builder(lake_root, day.isoformat()):
                    raise ValueError("报告未绑定目标日的正式日线文件")
            assert_file_versions(inputs)
            duck = AuditDuckDB(root)
            validate_etf_daily_basic_reference(
                lake_root_path=lake_root, duckdb_resource=duck, basic_reference=reference,
            )
            with duck.connect() as db:
                names = read_fund_basic_names(db, reference, name_codes)
        checked = {
            item["ts_code"]: _candidate_evidence(
                root, day, item, attempts.get(item["ts_code"], {}), report_hash,
                names.get(item["ts_code"]),
            )
            for item in candidates
        }
        if recheck_code is not None:
            (selected,) = [item for item in candidates if item["ts_code"] == recheck_code]
            if selected["status"] != "unverified" or selected["reason_code"] != "snapshot_before_close":
                raise ValueError("原报告未将目标证券标为快照时间待核实")
            checked = {recheck_code: _candidate_evidence(
                root, day, selected, attempts[recheck_code], report_hash,
                names[recheck_code], recheck=True,
            )}
        if name_codes:
            assert_file_versions(inputs)
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ConfirmedFactsError(f"成交证据报告核验失败。{exc}") from exc
    return {code: evidence for code, evidence in checked.items() if evidence}
