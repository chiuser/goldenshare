"""Read-only daily review of Eastmoney board membership. No publication or scheduling."""

from collections import Counter
from datetime import date, datetime
from hashlib import sha256
from time import monotonic

import dagster as dg

from orchestrator.defs import paths
from orchestrator.defs.checks.daily_audit_coverage import (
    BOARD_CLASSIFICATION_FILE_VERSION,
    stat_version,
    version_string,
)
from orchestrator.defs.daily_data_audit import board_jobs
from orchestrator.defs.daily_data_audit.dc_index_review import REVIEW_VERSION_TAG
from orchestrator.defs.daily_data_audit.dc_member_files import checked_versions
from orchestrator.defs.daily_data_audit.evidence import (
    BUSINESS_DATE_TAG,
    SHANGHAI,
    load_partition_evidence,
    metadata,
)
from orchestrator.defs.daily_data_audit.registry import targets_for_day
from orchestrator.defs.daily_data_audit.summary import (
    _checks_passed,
    materialization_fields,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.dc_board import DC_BOARD_FAILURE_SAMPLE_LIMIT
from orchestrator.tushare_download.contracts.dc_board_review import (
    DC_MEMBER_REVIEW_CONTRACT,
)
from orchestrator.tushare_download.download_api import TushareDownloader
from orchestrator.tushare_download.download_errors import DownloadError

RAW = "raw_tushare_dc_member"
MEMBER = "silver_dc_member"
INDEX = "silver_dc_index"
QUOTES = "silver_stock_daily"
STREAK = "gold_stock_limit_streak"
CONTROL = "BK1050.DC"
META = "dc_member_review"
RULE_VERSION = "dc_member_review_v1"
# §16.3 of the onboarding plan: observed peak including the control board.
MAX_REQUESTS = 112
SAMPLE_LIMIT = DC_BOARD_FAILURE_SAMPLE_LIMIT


class DcMemberReviewConfig(dg.Config):
    business_date: str
    previous_trade_date: str
    review_version: str


def review_inputs(instance, day, previous, observed_at):
    version, versions, _ = _review_publications(instance, day, previous, observed_at)
    return version, versions


def _review_publications(instance, day, previous, observed_at):
    """Read all six publications in one batch, preserving both membership partitions."""
    targets = tuple(
        target
        for dt, keys in (
            (day, (RAW, MEMBER, INDEX, QUOTES)),
            (previous, (MEMBER, STREAK)),
        )
        for target in targets_for_day(dt, {})
        if target.asset_key in keys
    )
    evidence = load_partition_evidence(instance, targets, day, observed_at)
    for target in targets:
        key = target.asset_key, target.partition
        bundle = evidence[key]
        if not bundle.materialization or not _checks_passed(
            target.check_names, bundle.checks
        ):
            raise ValueError(
                f"{target.partition} {target.asset_key} 尚无通过全部检查的交付"
            )

    d, p = day.isoformat(), previous.isoformat()
    raw, current = evidence[RAW, d], evidence[MEMBER, d]
    inputs = materialization_fields(current)
    if inputs.get("raw_sha256"):
        matches = inputs["raw_sha256"] == materialization_fields(raw).get("file_sha256")
    else:
        tags = current.materialization.asset_materialization.tags or {}
        matches = tags.get(f"dagster/input_event_pointer/{RAW}") == str(
            raw.materialization.storage_id
        )
    if not matches:
        raise ValueError(f"{d} 东方财富板块成分标准层与最新原始层不对应")

    def member_version(bundle):
        check = metadata(bundle.checks["silver_dc_member_core_check"].evaluation)
        published = materialization_fields(bundle).get("audit_file_version")
        checked = check.get("audit_file_version")
        if published and checked and checked != published:
            raise ValueError("东方财富板块成分检查与发布版本不一致")
        return published or checked

    index_check = evidence[INDEX, d].checks["silver_dc_index_core_check"]
    versions = {
        "index": metadata(index_check.evaluation).get(
            BOARD_CLASSIFICATION_FILE_VERSION
        ),
        "members": member_version(current),
        "quotes": materialization_fields(evidence[QUOTES, d]).get("audit_file_version"),
        "previous_members": member_version(evidence[MEMBER, p]),
        "streak": materialization_fields(evidence[STREAK, p]).get("audit_file_version"),
    }
    for name, identity in versions.items():
        if not identity:
            raise ValueError(f"复查输入缺少文件版本 {name}")
    payload = [RULE_VERSION, d, p, sorted(versions.items())]
    return sha256(version_string(payload).encode()).hexdigest(), versions, evidence


def _files(root, day, previous):
    return {
        "index": paths.silver_dc_index_path(root, day),
        "members": paths.silver_dc_member_path(root, day),
        "quotes": paths.silver_stock_daily_path(root, day),
        "previous_members": paths.silver_dc_member_path(root, previous),
        "streak": paths.gold_stock_limit_streak_path(root, previous),
    }


def _verify_files(files, versions):
    for name, path in files.items():
        if stat_version(path) != versions[name]:
            raise dg.Failure(f"复查文件与已检查版本不一致 {name}")


def _control_counts(db, relation):
    extra, missing = db.execute(
        f"""
        SELECT count(*) FILTER (WHERE s.con_code IS NULL),
               count(*) FILTER (WHERE m.con_code IS NULL)
        FROM (SELECT con_code FROM {relation} WHERE ts_code = ?) m
        FULL JOIN sealed s USING (con_code)
    """,
        [CONTROL],
    ).fetchone()
    return {"not_confirmed": extra, "absent": missing}


def _screen(db, files, day, previous):
    """Read five files once. Only board aggregates cross back into Python."""
    db.execute(
        f"""
        CREATE TEMP TABLE members AS SELECT ts_code, con_code, name
        FROM {read_parquet(files["members"])} WHERE trade_date = ?::DATE
    """,
        [day],
    )
    db.execute(
        f"""
        CREATE TEMP TABLE sealed AS SELECT ts_code AS con_code
        FROM {read_parquet(files["streak"])}
        WHERE trade_date = ?::DATE AND seal_status = '封板'
    """,
        [previous],
    )
    result = db.execute(
        f"""
        WITH prior AS (
            SELECT ts_code, count(con_code) AS previous_count
            FROM {read_parquet(files["previous_members"])}
            WHERE trade_date = ?::DATE GROUP BY ts_code
        ), stats AS (
            SELECT i.ts_code AS code, i.name, i.idx_type AS category,
                   i.up_num + i.down_num AS reported, count(m.con_code) AS local_count,
                   count(*) FILTER (WHERE q.pct_chg > 0) AS rising,
                   count(*) FILTER (WHERE q.pct_chg < 0) AS falling,
                   count(*) FILTER (WHERE q.pct_chg = 0) AS flat,
                   i.leading_code IS NOT NULL AND
                       count(*) FILTER (WHERE i.leading_code = m.con_code) = 0 AS missing_leader
            FROM {read_parquet(files["index"])} i
            LEFT JOIN members m ON i.ts_code = m.ts_code
            LEFT JOIN {read_parquet(files["quotes"])} q
                ON q.trade_date = i.trade_date AND q.ts_code = m.con_code
            WHERE i.trade_date = ?::DATE
            GROUP BY i.ts_code, i.name, i.idx_type, i.up_num, i.down_num, i.leading_code
        ), screened AS (
            SELECT stats.*, previous_count,
                local_count - rising - falling - flat AS unknown,
                rising + falling > reported AS excess,
                list_filter([
                    CASE WHEN local_count = 0 THEN 'empty' END,
                    CASE WHEN reported > local_count THEN 'too_few' END,
                    CASE WHEN missing_leader THEN 'missing_leader' END,
                    CASE WHEN local_count < previous_count AND reported > local_count - flat
                         THEN 'shrunk' END
                ], x -> x IS NOT NULL) AS reasons
            FROM stats LEFT JOIN prior ON prior.ts_code = stats.code
        )
        SELECT * FROM screened WHERE len(reasons) > 0 OR excess OR code = ?
        ORDER BY code = ? DESC, code
    """,
        [previous, day, CONTROL, CONTROL],
    )
    columns = [item[0] for item in result.description]
    boards = [dict(zip(columns, row)) for row in result.fetchall()]
    suspects = [b for b in boards if b["reasons"]]
    excess = [b["code"] for b in boards if b["excess"]]
    control = {"available": any(b["code"] == CONTROL for b in boards)}
    if control["available"]:
        control["local"] = _control_counts(db, "members")
    plan = (
        [b for b in boards if b["reasons"] or b["code"] == CONTROL] if suspects else []
    )
    if plan:
        db.execute(
            """
            CREATE TEMP TABLE candidates AS SELECT * FROM members
            WHERE ts_code IN (SELECT unnest(?::VARCHAR[])) ORDER BY ts_code, con_code
        """,
            [[item["code"] for item in plan[:MAX_REQUESTS]]],
        )
    return plan, {
        "control": control,
        "counts": {
            "suspected": len(suspects),
            "planned": len(plan),
            "excess": len(excess),
        },
        "reason_counts": dict(
            Counter(reason for b in suspects for reason in b["reasons"])
        ),
        "samples": {"excess": sorted(excess)[:SAMPLE_LIMIT], "differences": []},
        "boards": [],
    }


def _compare(db, board, rows, report):
    # The downloader already checked the date, board, keys and page completeness.
    if any(not isinstance(row["name"], str) or not row["name"].strip() for row in rows):
        raise ValueError("成分股票名称须为非空字符串")
    db.execute(
        """
        CREATE OR REPLACE TEMP TABLE source_members AS
        SELECT r.ts_code, r.con_code, trim(r.name) AS name
        FROM unnest(?::STRUCT(trade_date VARCHAR, ts_code VARCHAR, con_code VARCHAR, name VARCHAR)[]) t(r)
    """,
        [rows],
    )
    code = board["code"]
    if code == CONTROL:
        report["control"]["source"] = _control_counts(db, "source_members")
    changes = {"added": 0, "removed": 0, "renamed": 0}
    samples = report["samples"]["differences"]
    for change, count, examples in db.execute(
        f"""
        WITH delta AS (
            SELECT con_code, m.name AS local_name, s.name AS source_name,
                CASE WHEN m.con_code IS NULL THEN 'added'
                     WHEN s.con_code IS NULL THEN 'removed' ELSE 'renamed' END AS change
            FROM (SELECT * FROM candidates WHERE ts_code = ?) m
            FULL JOIN source_members s USING (con_code)
            WHERE m.name IS DISTINCT FROM s.name
        )
        SELECT change, count(*),
               list(struct_pack(stock := con_code, local_name := local_name,
                                source_name := source_name) ORDER BY con_code)[:{SAMPLE_LIMIT}]
        FROM delta GROUP BY change ORDER BY change
    """,
        [code],
    ).fetchall():
        changes[change] = count
        samples.extend(
            {"code": code, "change": change, **item}
            for item in examples[: SAMPLE_LIMIT - len(samples)]
        )
    if any(changes.values()):
        status = "changed"
    elif board["reasons"] == ["empty"] and board["reported"] == 0:
        status = "both_empty"
    elif board["reasons"]:
        status = "unresolved"
    else:
        status = "same"
    return {**board, "status": status, "source_count": len(rows), **changes}


def _recheck(db, day, plan, report, budget, log):
    if not plan:
        return None
    if reason := budget.next_request_error():
        return reason
    try:
        downloader = TushareDownloader.load()
    except DownloadError as error:
        return str(error)

    started = monotonic()
    for board in plan:
        before = budget.request_count
        try:
            rows = board_jobs.download_checked_rows(
                downloader, DC_MEMBER_REVIEW_CONTRACT, day, board["code"], budget
            )
            item = _compare(db, board, rows, report)
        except ValueError as error:
            if budget.request_count == before:
                return str(error)
            item = {**board, "status": "failed", "reason": str(error)}
        report["boards"].append(item)
        log.info(
            f"成分复查 {day} {board['code']} {item['status']} "
            f"{len(report['boards'])}/{len(plan)}，已请求 {budget.request_count} 次，"
            f"耗时 {monotonic() - started:.2f} 秒"
        )
    return None


def _finish(report, plan, budget, stop_reason):
    results = report["boards"]
    statuses = Counter(b["status"] for b in results)
    remaining = plan[len(results) :]
    report["samples"]["unstarted"] = [b["code"] for b in remaining[:SAMPLE_LIMIT]]
    counts = report["counts"]
    counts.update(
        compared=len(results) - statuses["failed"],
        failed=statuses["failed"],
        unstarted=len(remaining),
        changed=statuses["changed"],
        unresolved=statuses["unresolved"],
        requests=budget.request_count,
        retries=budget.retry_count,
    )
    control = report["control"]
    if remaining or counts["failed"]:
        report.update(status="incomplete", reason=stop_reason or "部分板块核查失败")
    elif counts["changed"] or counts["unresolved"] or counts["excess"]:
        report.update(status="review", reason="成分差异或板块统计仍待核实")
    elif not control["available"] or any(control["local"].values()):
        report.update(status="review", reason="昨日涨停板块无法对照或与封板名单不同")
    else:
        report.update(
            status="checked",
            reason="已核对所列板块" if plan else "本地未发现疑点，未回源",
        )


@dg.op(out=dg.Out(dg.Nothing))
def review_dc_member(
    context: dg.OpExecutionContext,
    config: DcMemberReviewConfig,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
) -> None:
    started = monotonic()
    observed = datetime.now(SHANGHAI)
    budget = board_jobs._RecheckBudget(
        observed + board_jobs._REVIEW_WINDOW, max_requests=MAX_REQUESTS
    )
    day = date.fromisoformat(config.business_date)
    previous = date.fromisoformat(config.previous_trade_date)
    try:
        version, versions, evidence = _review_publications(
            context.instance, day, previous, observed
        )
    except ValueError as error:
        raise dg.Failure(str(error)) from error
    if version != config.review_version:
        raise dg.Failure("东方财富板块成分复查输入已换版")
    context.instance.add_run_tags(
        context.run_id,
        {BUSINESS_DATE_TAG: config.business_date, REVIEW_VERSION_TAG: version},
    )
    root = lake_root.root()
    files = _files(root, config.business_date, config.previous_trade_date)
    with duckdb.connect() as db:
        current = checked_versions(
            context.instance,
            db,
            root,
            files,
            versions,
            evidence,
            day,
            previous,
            observed,
        )
        _verify_files(files, current)
        ready = monotonic()
        plan, report = _screen(db, files, day, previous)
        screened = monotonic()
        context.log.info(f"{day} 东方财富板块成分筛选完成，计划核对 {len(plan)} 个板块")
        stop_reason = _recheck(db, day, plan, report, budget, context.log)
        _finish(report, plan, budget, stop_reason)
    _verify_files(files, current)
    finished = monotonic()
    report.update(
        business_date=config.business_date,
        previous_trade_date=config.previous_trade_date,
        review_version=version,
        rule_version=RULE_VERSION,
        input_versions=versions,
        review_run_id=context.run_id,
        observed_at=observed.isoformat(),
        checked_at=datetime.now(SHANGHAI).isoformat(),
        elapsed_ms={
            "evidence": round((ready - started) * 1000, 3),
            "screen": round((screened - ready) * 1000, 3),
            "recheck": round((finished - screened) * 1000, 3),
            "total": round((finished - started) * 1000, 3),
        },
    )
    context.add_output_metadata({META: dg.MetadataValue.json(report)})


@dg.job(description="只读复查单日东方财富板块成分，记录本地疑点和定点回源差异。")
def silver_dc_member_review_job():
    review_dc_member()
