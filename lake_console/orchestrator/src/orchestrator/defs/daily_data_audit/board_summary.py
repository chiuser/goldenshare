"""Apply versioned Eastmoney board evidence to the existing daily report."""

import json
from datetime import datetime

from orchestrator.defs.checks.daily_audit_coverage import (
    BOARD_CLASSIFICATION_FILE_VERSION,
    version_string,
)
from orchestrator.defs.daily_data_audit.evidence import (
    SHANGHAI,
    latest_mapping_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import DC_CONCEPT_CLASSIFICATION
from orchestrator.seeds.board.eastmoney_dc_concept_classification import (
    APPROVED_VERSIONS,
    load_classification_seed,
)

RAW_CLASSIFICATION = "raw_tushare_dc_index"
SILVER_CLASSIFICATION = "silver_dc_index"
RAW_MONEYFLOW = "raw_tushare_moneyflow_ind_dc"
BOARD_CHECKS = {
    RAW_CLASSIFICATION: "raw_tushare_dc_index_core_check",
    SILVER_CLASSIFICATION: "silver_dc_index_core_check",
    RAW_MONEYFLOW: "raw_tushare_moneyflow_ind_dc_file_contract_check",
}
BOARD_CATEGORIES = ("行业板块", "地域板块", "概念板块")


def _checked_mapping_version(delivery, check):
    published = metadata(delivery.materialization.asset_materialization)
    checked = metadata(check.evaluation)
    version = APPROVED_VERSIONS.get(published.get("baseline_version"))
    if (
        version
        and checked.get("baseline_version") == version.version
        and checked.get("content_sha256") == published.get("content_sha256") == version.content_sha256
        and checked.get("checked_row_count") == published.get("dagster/row_count") == version.row_count
        and published.get("target_file_sha256")
        and checked.get("target_file_sha256") == published["target_file_sha256"]
    ):
        return version
    return None


def _checked_directory(delivery):
    if not delivery or not delivery.materialization:
        return None
    check = delivery.checks.get(BOARD_CHECKS[SILVER_CLASSIFICATION])
    if not check or not check.evaluation.passed or check.run_id != delivery.materialization.run_id:
        return None
    fields = metadata(check.evaluation)
    published = metadata(delivery.materialization.asset_materialization)
    target = (published.get("board_classification_input") or {}).get("target_version")
    parity = fields.get("board_parity") or {}
    boards = fields.get("board_classification_codes")
    if (
        target
        and fields.get(BOARD_CLASSIFICATION_FILE_VERSION) == parity.get("target_version") == target
        and parity.get("status") == "complete"
        and boards
    ):
        current = {b["code"]: b["name"] for b in boards if b["category"] == "概念板块"}
        return check, version_string(target), current
    return None


def apply_concept_mapping(row, evidence):
    """Apply coverage and return the directory check and version used for the comparison."""
    result = row["completeness"]
    result["actual_count"] = None
    delivery = evidence.get(DC_CONCEPT_CLASSIFICATION)
    if not delivery or not delivery.materialization:
        result["reason"] = {"code": "not_verified", "message": "未找到当日适用的板块映射发布记录"}
        return
    check = delivery.checks.get(f"{DC_CONCEPT_CLASSIFICATION}_core_check")
    if not check or not check.evaluation.passed or check.run_id != delivery.materialization.run_id:
        result["reason"] = {"code": "not_verified", "message": "当次板块映射的发布检查缺失或未通过"}
        return
    version = _checked_mapping_version(delivery, check)
    if not version:
        result["reason"] = {"code": "version_mismatch", "message": "板块映射发布与检查或批准版本不符"}
        return
    directory = _checked_directory(evidence.get(SILVER_CLASSIFICATION))
    if directory is None:
        result["reason"] = {"code": "upstream_pending", "message": "暂未确认当日板块目录与原始数据一致"}
        return
    directory_check, target, current = directory
    try:
        approved = {code for code, _, _ in load_classification_seed(version)}
    except (OSError, ValueError):
        result["reason"] = {"code": "not_verified", "message": "无法核实该版本批准的板块分类名单"}
        return
    missing = sorted(current.keys() - approved)
    covered = len(current) - len(missing)
    label = version.version.rsplit(".", 1)[-1]
    message = f"截至 {row['scope']['business_date']}，{label} 映射覆盖 {covered}/{len(current)} 个板块"
    result.update(
        status="pending" if missing else "complete",
        reason={
            "code": "manual_review" if missing else "check_passed",
            "message": message + (f"，{len(missing)} 个代码尚未分类" if missing else ""),
        },
        expected_count=len(current),
        actual_count=covered,
        missing_count=len(missing),
        extra_count=0,
        samples=[{"ts_code": code, "name": current[code]} for code in missing],
    )
    return directory_check, target


def mapping_pending(row):
    return (
        row["scope"]["asset_key"] == DC_CONCEPT_CLASSIFICATION
        and row["completeness"]["status"] == "pending"
        and row["completeness"]["reason"]["code"] == "manual_review"
    )


def mapping_resolved(row):
    return mapping_pending(row) and row.get("mapping_follow_up", {}).get("status") == "resolved"


def mapping_follow_up(row, observed_at, index_connection):
    """Only close original missing codes backed by a later verified release."""
    if not mapping_pending(row) or mapping_resolved(row):
        return row
    day = row["scope"]["business_date"]
    result = row["completeness"]
    codes = {item["ts_code"] for item in result.get("samples", [])}
    if not codes or len(codes) != result["missing_count"] or observed_at.astimezone(SHANGHAI).date().isoformat() <= day:
        return row
    delivery = latest_mapping_evidence(index_connection, observed_at)
    if not delivery or not (publication := delivery.materialization):
        return row
    published = datetime.fromtimestamp(publication.timestamp, SHANGHAI)
    check = delivery.checks.get(f"{DC_CONCEPT_CLASSIFICATION}_core_check")
    if published.date().isoformat() <= day or not check or not check.evaluation.passed or check.run_id != publication.run_id:
        return row
    prior = row.get("mapping_follow_up", {})
    if check.id == prior.get("check_id") or not (version := _checked_mapping_version(delivery, check)):
        return row
    try:
        approved = {code for code, _, _ in load_classification_seed(version)}
    except (OSError, ValueError):
        return row
    resolved = set(prior.get("resolved_codes", []))
    newly = (codes - resolved) & approved
    if not newly:
        return row
    resolved.update(newly)
    remaining = sorted(codes - resolved)
    proof = {
        "version": version.version,
        "published_at": published.isoformat(),
        "checked_at": datetime.fromtimestamp(check.event.timestamp, SHANGHAI).isoformat(),
        "publication_id": publication.storage_id,
        "run_id": publication.run_id,
        "check_id": check.id,
    }
    label = version.version.rsplit(".", 1)[-1]
    message = f"当日有 {len(codes)} 个代码未分类，"
    if remaining:
        message += f"截至 {published.date()}（{label}）已解决 {len(resolved)} 项，仍待分类 {'、'.join(remaining)}"
    else:
        message += f"已于 {published.date()}（{label}）全部解决。"
    return {**row, "mapping_follow_up": {
        **proof, "status": "partial" if remaining else "resolved", "message": message,
        "resolved_codes": sorted(resolved), "remaining_codes": remaining,
        "releases": [*prior.get("releases", []), {**proof, "codes": sorted(newly)}],
    }}


def with_mapping_follow_up(report, observed_at, index_connection, previous=None):
    row = next((r for r in report["rows"] if mapping_pending(r)), None)
    if row is None:
        return report
    current = row
    if previous and "mapping_follow_up" not in row:
        prior = next((r for r in previous["rows"] if mapping_pending(r)), None)
        if (prior and "mapping_follow_up" in prior and prior["version"] == row["version"]
                and prior["completeness"] == row["completeness"]):
            current = {**row, "mapping_follow_up": prior["mapping_follow_up"]}
    updated = mapping_follow_up(current, observed_at, index_connection)
    if updated is row:
        return report
    return {**report, "rows": [updated if r is row else r for r in report["rows"]]}


def _category_codes(boards, category):
    return {board["code"] for board in boards if board["category"] == category}


def _classification_components(current, reference, concept_status):
    components = []
    for category in BOARD_CATEGORIES:
        if category == "概念板块" and concept_status is not None:
            status, code, message = concept_status
        elif reference is None:
            status, code, message = "pending", "reference_missing", "参照标准集缺失"
        else:
            actual = _category_codes(current, category)
            expected = _category_codes(reference, category)
            if actual == expected:
                status, code, message = (
                    "complete",
                    "check_passed",
                    "板块代码与标准集一致",
                )
            else:
                status, code, message = (
                    "gap",
                    "published_coverage",
                    f"缺少 {len(expected - actual)} 个，多出 {len(actual - expected)} 个",
                )
        components.append(
            {
                "name": f"东方财富{category}",
                "status": status,
                "reason": {"code": code, "message": message},
            }
        )
    return components


def _raw_classification(row, review, standard, publication_fields):
    reference = standard or review.get("reference")
    concept_status = None
    if not standard:
        if (review.get("recheck") or {}).get("has_confirmed_gap"):
            concept_status = (
                "gap",
                "published_coverage",
                "Tushare 已确认本地板块名单有缺口",
            )
        elif review.get("reason") == "manual_review":
            concept_status = (
                "pending",
                "manual_review",
                "概念板块名单有增减，需要人工核查"
                if reference
                else "需要确认首份东方财富板块分类标准集",
            )
        elif reference:
            concept_status = "pending", "not_verified", "等待保存当天标准集"
    current = review["current"]
    components = _classification_components(
        current, reference["boards"] if reference else None, concept_status
    )
    _apply_classification(row, components, current, reference)
    if version := publication_fields.get("tushare_source_fingerprint"):
        row["version"]["target_version"] = version


def _apply_classification(row, components, current, reference):
    statuses = {component["status"] for component in components}
    status = (
        "gap"
        if "gap" in statuses
        else "pending"
        if "pending" in statuses
        else "complete"
    )
    reason = next(
        component["reason"] for component in components if component["status"] == status
    )
    row["completeness"].update(
        status=status,
        reason=reason,
        components=components,
        actual_count=len(current),
        expected_count=len(reference["boards"]) if reference else None,
    )
    if reference:
        expected = {(board["category"], board["code"]) for board in reference["boards"]}
        actual = {(board["category"], board["code"]) for board in current}
        row["completeness"].update(
            missing_count=len(expected - actual),
            extra_count=len(actual - expected),
        )


def _silver_classification(row, fields, publication_fields, standard):
    parity = fields.get("board_parity") or {}
    current = fields.get("board_classification_codes")
    target_version = (publication_fields.get("board_classification_input") or {}).get(
        "target_version"
    )
    if not (
        current is not None
        and target_version
        and parity.get("target_version") == target_version
        and parity.get("status") in {"complete", "gap"}
    ):
        return
    if not standard or parity.get("raw_run_id") != standard["raw_run_id"]:
        row["completeness"]["reason"] = {
            "code": "upstream_parity_only",
            "message": "转换已有核对结果，等待同版 Raw 标准集",
        }
        return
    components = _classification_components(current, standard["boards"], None)
    _apply_classification(row, components, current, standard)
    if parity["status"] == "gap":
        row["completeness"].update(
            status="gap",
            reason={
                "code": "published_coverage",
                "message": "板块代码与同版 Raw 的转换结果不一致",
            },
        )
    row["version"]["target_version"] = json.dumps(target_version, separators=(",", ":"))


def _moneyflow(row, fields, delivery, publication_fields, standard):
    proof = fields.get("board_coverage") or {}
    version = publication_fields.get("file_sha256")
    if not (
        standard
        and version
        and proof.get("file_version") == version
        and proof.get("raw_run_id") == delivery.materialization.run_id
        and proof.get("standard_version") == standard["version"]
        and proof.get("status") in {"complete", "gap"}
    ):
        row["completeness"].update(
            status="pending",
            reason={
                "code": "not_verified" if standard else "reference_missing",
                "message": "等待同版东方财富板块资金流向 Check"
                if standard
                else "等待当日板块分类标准集",
            },
        )
        return
    missing = proof.get("missing_codes", [])
    extra = proof.get("extra_codes", [])
    row["completeness"].update(
        status=proof["status"],
        reason={
            "code": "published_coverage",
            "message": "已按同版标准集逐类别核对板块代码",
        },
        expected_count=proof["expected_count"],
        actual_count=proof["actual_count"],
        missing_count=len(missing),
        extra_count=len(extra),
        samples=[
            {"ts_code": code, "change": change}
            for change, codes in (("缺少", missing), ("多出", extra))
            for code in codes[:10]
        ],
    )
    row["version"]["target_version"] = version


def apply_board_rows(rows, evidence, review, changed):
    """Refresh only the selected audit fields, preserving published update states."""
    standard = review["standard"]
    raw = evidence.get(RAW_CLASSIFICATION)
    raw_run_id = raw.materialization.run_id if raw and raw.materialization else None
    if not standard or standard.get("raw_run_id") != raw_run_id:
        standard = None
    if review and review.get("raw_run_id") != raw_run_id:
        review = None
    for key in changed:
        original = rows.get(key)
        if not original or original["completeness"]["status"] == "not_applicable":
            continue
        row = {
            **original,
            "version": dict(original["version"]),
            "completeness": dict(original["completeness"]),
        }
        rows[key] = row
        row["version"].update(
            target_version=None, inputs=[], rule_version="dc_board_standard_v1"
        )
        row["completeness"].update(
            status="pending",
            reason={
                "code": "not_verified",
                "message": "缺少当次产出的同版板块核验结果",
            },
            expected_count=None,
            actual_count=None,
            missing_count=None,
            extra_count=None,
            checked_at=None,
            samples=[],
            evidence=[],
            components=[
                {
                    "name": f"东方财富{category}",
                    "status": "pending",
                    "reason": {
                        "code": "not_verified",
                        "message": "等待同版板块核验结果",
                    },
                }
                for category in BOARD_CATEGORIES
            ]
            if key != RAW_MONEYFLOW
            else [],
        )
        delivery = evidence.get(key)
        if key == RAW_CLASSIFICATION:
            row.pop("board_review", None)
            if review:
                row["board_review"] = review
        if not delivery or not delivery.materialization:
            continue
        check = delivery.checks.get(BOARD_CHECKS[key])
        if not check:
            continue
        fields = metadata(check.evaluation)
        publication_fields = metadata(delivery.materialization.asset_materialization)
        if not check.evaluation.passed:
            row["completeness"]["reason"] = {
                "code": "not_verified",
                "message": "同版生产 Check 未通过",
            }
        elif key == RAW_CLASSIFICATION and review and review["current"]:
            _raw_classification(row, review, standard, publication_fields)
        elif key == SILVER_CLASSIFICATION:
            _silver_classification(row, fields, publication_fields, standard)
        elif key == RAW_MONEYFLOW:
            _moneyflow(row, fields, delivery, publication_fields, standard)
        complete = row["completeness"]
        complete["checked_at"] = datetime.fromtimestamp(
            check.event.timestamp, SHANGHAI
        ).isoformat()
        complete["evidence"] = [
            {
                "type": "check",
                "check_name": BOARD_CHECKS[key],
                "run_id": check.run_id,
                "record_id": check.id,
                "target_version": row["version"]["target_version"],
                "passed": check.evaluation.passed,
                "message": complete["reason"]["message"],
            }
        ]
        if standard:
            row["version"].update(
                inputs=[
                    {
                        "asset_key": RAW_CLASSIFICATION,
                        "target_version": standard["version"],
                    }
                ],
                rule_version="dc_board_standard_v1",
            )
    return standard["version"] if standard else None
