"""Preview the frozen index daily-indicator year and prepare its Raw candidates."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from time import monotonic

import dagster as dg

from orchestrator.defs.index_daily_basic_contract import (
    INDEX_DAILY_BASIC_CHECKS,
    INDEX_DAILY_BASIC_COLUMN_TYPES,
    INDEX_DAILY_BASIC_FIELDS,
    INDEX_DAILY_BASIC_START,
    IndexDailyBasicError,
    index_daily_basic_history_indices,
    index_daily_basic_iso_day,
    index_daily_basic_range_params,
    index_daily_basic_source_day,
)
from orchestrator.defs.io.index_daily_basic_raw import (
    INDEX_DAILY_BASIC_KEY,
    download_index_daily_basic_day,
    download_index_daily_basic_units,
    index_daily_basic_evidence_matches,
    index_daily_basic_file_sha,
    index_daily_basic_history_delivery_codes,
    index_daily_basic_history_identity,
    index_daily_basic_open_days,
    index_daily_basic_receipt_complete,
    index_daily_basic_staging_root,
    read_index_daily_basic_checkpoint,
    read_index_daily_basic_history_plan,
    save_index_daily_basic_record,
    validate_index_daily_basic_rows,
    verify_index_daily_basic_staging,
    write_index_daily_basic_candidate,
)
from orchestrator.defs.paths import (
    index_daily_basic_history_staging_path,
    raw_index_daily_basic_path,
    raw_index_daily_basic_staging_path,
)
from orchestrator.defs.resources import DuckDBResource
from orchestrator.defs.tushare_api_io import write_verified_tushare_raw_candidate
from orchestrator.tushare_download.contract_registry import content_digest
from orchestrator.tushare_download.download_models import (
    DownloadMode,
    DownloadProgressEvent,
    DownloadTask,
    ObjectTimeRange,
    TimeRange,
)


def index_daily_basic_checked_materializations(instance, requested):
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        INDEX_DAILY_BASIC_KEY,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(requested),
    )
    succeeded = {day: set() for day in ids}
    if ids:
        for info in instance.event_log_storage.get_asset_check_partition_info(
            [
                dg.AssetCheckKey(INDEX_DAILY_BASIC_KEY, name)
                for name in INDEX_DAILY_BASIC_CHECKS
            ],
            partition_keys=list(ids),
        ):
            if (
                info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id
                == ids[info.partition_key]
            ):
                succeeded[info.partition_key].add(info.check_key.name)
    matching = [
        ids[day]
        for day, names in succeeded.items()
        if names == set(INDEX_DAILY_BASIC_CHECKS)
    ]
    records = (
        instance.fetch_materializations(
            dg.AssetRecordsFilter(
                asset_key=INDEX_DAILY_BASIC_KEY, storage_ids=matching
            ),
            limit=len(matching),
        ).records
        if matching
        else []
    )
    return ids, {
        record.partition_key: record.asset_materialization.metadata
        for record in records
    }


def _delivery_status(instance, requested, lake_root, indices):
    ids, checked = index_daily_basic_checked_materializations(instance, requested)
    ready, conflicts, missing = [], [], []
    for day in requested:
        target = raw_index_daily_basic_path(lake_root, day)
        metadata = checked.get(day, {})
        if (
            index_daily_basic_evidence_matches(
                metadata,
                day,
                [code for code, listed in indices.items() if listed <= day],
                historical=True,
            )
            and index_daily_basic_file_sha(target)
            == metadata["goldenshare/file_sha256"].value
        ):
            ready.append(day)
        elif target.exists() or day in ids:
            conflicts.append(day)
        else:
            missing.append(day)
    return ready, conflicts, missing


def plan_index_daily_basic_history(
    *, instance, connection, lake_root, year, through, partitions
):
    through = index_daily_basic_iso_day(through)
    if type(year) is not int or not 2020 <= year <= 9999:
        raise IndexDailyBasicError("指数每日指标补录年份必须从 2020 年开始")
    start, end = (
        max(f"{year}-01-01", INDEX_DAILY_BASIC_START),
        min(f"{year}-12-31", through),
    )
    requested = sorted(index_daily_basic_iso_day(day) for day in partitions)
    if not requested or len(requested) != len(set(requested)):
        raise IndexDailyBasicError("年度补录日期清单必须非空且无重复")
    if not start <= requested[0] <= requested[-1] <= end:
        raise IndexDailyBasicError("待补日期不能跨年或超出获批截止日")
    open_days = index_daily_basic_open_days(connection, lake_root, start, end)
    if not set(requested).issubset(open_days):
        raise IndexDailyBasicError("历史计划包含非开市日")
    indices = index_daily_basic_history_indices()
    ready, conflicts, dates = _delivery_status(instance, requested, lake_root, indices)
    expected = {
        day: [code for code, listed in indices.items() if listed <= day]
        for day in dates
    }
    ranges = {
        code: [max(start, listed), end]
        for code, listed in indices.items()
        if dates and listed <= dates[-1]
    }
    return {
        "year": year,
        "through": through,
        "identity": index_daily_basic_history_identity(),
        "requested_dates": requested,
        "dates": dates,
        "open_days": list(open_days),
        "ready": ready,
        "conflicts": conflicts,
        "expected_codes": expected,
        "ranges": ranges,
        "original_targets": dict.fromkeys(dates),
    }


def _load_sources(root, plan):
    sources = {}
    for code, (start, end) in plan["ranges"].items():
        path = root / "units" / code / "source.parquet"
        checkpoint = path.with_name("checkpoint.json")
        if checkpoint.is_file():
            facts = json.loads(checkpoint.read_text(encoding="utf-8"))
            if (
                facts["params"] != index_daily_basic_range_params(code, start, end)
                or not index_daily_basic_receipt_complete(facts)
                or not facts["file_sha256"]
                or index_daily_basic_file_sha(path) != facts["file_sha256"]
            ):
                raise IndexDailyBasicError(f"{code} 已保存年度结果与区间或指纹不符")
            sources[code] = (path, facts)
    return sources


def _save_unit(connection, duckdb, root, code, rows, facts):
    path = root / "units" / code / "source.parquet"
    write_verified_tushare_raw_candidate(
        duckdb=duckdb,
        rows=rows,
        fields=INDEX_DAILY_BASIC_FIELDS,
        column_types=INDEX_DAILY_BASIC_COLUMN_TYPES,
        target_path=path,
        connection=connection,
    )
    facts = {
        **facts,
        "file_sha256": index_daily_basic_file_sha(path),
        "rows": len(rows),
        "dates": sorted(row["trade_date"] for row in rows),
    }
    save_index_daily_basic_record(path.with_name("checkpoint.json"), facts)
    return path, facts


def _download_year(
    connection, duckdb, root, plan, sources, budget, is_cancelled, report
):
    missing = {
        code: bounds for code, bounds in plan["ranges"].items() if code not in sources
    }
    if not missing:
        return 0
    task = DownloadTask(
        "index_daily_basic",
        DownloadMode.BY_OBJECT_RANGE,
        object_ranges=tuple(
            ObjectTimeRange(code, TimeRange(start, end))
            for code, (start, end) in missing.items()
        ),
    )
    sends = 0

    def observe(event):
        if event.event in (
            DownloadProgressEvent.PAGE_COMPLETED,
            DownloadProgressEvent.RETRY_SCHEDULED,
        ):
            report(
                "download",
                code=event.current_scope.object_code,
                offset=event.page_position.offset,
                page_rows=event.page_row_count,
                sends=event.request_count,
                completed_units=len(sources),
            )

    for params, rows, receipt in download_index_daily_basic_units(
        task, max_requests=budget, is_cancelled=is_cancelled, on_progress=observe
    ):
        code = params["ts_code"]
        start, end = missing.pop(code)
        if params != index_daily_basic_range_params(code, start, end):
            raise IndexDailyBasicError(f"{code} 源请求与冻结区间不符")
        validate_index_daily_basic_rows(
            rows,
            {
                index_daily_basic_source_day(day)
                for day in plan["open_days"]
                if start <= day <= end
            },
            code,
        )
        sources[code] = _save_unit(
            connection, duckdb, root, code, rows, {**receipt, "params": params}
        )
        sends += receipt["request_count"]
        report("unit_saved", code=code, sends=sends, completed_units=len(sources))
    if missing:
        raise IndexDailyBasicError("仍有指数年度区间未完成")
    return sends


def _annual_rows(connection, dates, sources):
    by_day = {index_daily_basic_source_day(day): {} for day in dates}
    if by_day:
        rows = connection.execute(
            """SELECT * FROM read_parquet(?, hive_partitioning=false)
               WHERE trade_date IN (SELECT unnest(?))""",
            [[str(path) for path, _ in sources.values()], list(by_day)],
        ).fetchall()
        for row in rows:
            values = dict(zip(INDEX_DAILY_BASIC_FIELDS, row, strict=True))
            by_day[values["trade_date"]][values["ts_code"]] = values
    return by_day


def _complete_gap(root, day, rows, missing, allow_read, budget, is_cancelled):
    checkpoint = root / "gaps" / day / "checkpoint.json"
    supplements, receipts = {}, []
    if checkpoint.is_file():
        saved = json.loads(checkpoint.read_text(encoding="utf-8"))
        receipts = saved["receipts"]
        restored = [
            {
                key: Decimal(value)
                if key in INDEX_DAILY_BASIC_FIELDS[2:] and value is not None
                else value
                for key, value in item.items()
            }
            for item in saved["rows"]
        ]
        source_day = index_daily_basic_source_day(day)
        validate_index_daily_basic_rows(restored, {source_day})
        supplements = {item["ts_code"]: item for item in restored}
        if (
            not supplements.keys() <= missing
            or any(
                receipt["params"] != {"trade_date": source_day} for receipt in receipts
            )
            or any(
                not index_daily_basic_receipt_complete(receipt) for receipt in receipts
            )
        ):
            raise IndexDailyBasicError(f"{day} 缺口复核记录与冻结缺口不符")
        rows.update(supplements)
    if not allow_read or missing <= supplements.keys():
        return receipts, 0
    retrieved, receipt = download_index_daily_basic_day(
        day,
        allow_empty=True,
        max_requests=budget,
        is_cancelled=is_cancelled,
    )
    supplements.update(
        {
            item["ts_code"]: item
            for item in retrieved
            if item["ts_code"] in missing - supplements.keys()
        }
    )
    rows.update(supplements)
    receipts.append(receipt)
    save_index_daily_basic_record(
        checkpoint,
        {
            "receipts": receipts,
            "rows": [
                {
                    key: str(value)
                    if key in INDEX_DAILY_BASIC_FIELDS[2:] and value is not None
                    else value
                    for key, value in item.items()
                }
                for item in supplements.values()
            ],
        },
    )
    return receipts, receipt["request_count"]


def prepare_index_daily_basic_history(
    *,
    instance,
    duckdb,
    connection,
    lake_root,
    year,
    through,
    partitions,
    batch_id,
    max_requests,
    gap_days=(),
    confirmed_source_gaps=None,
    is_cancelled=None,
    on_progress=None,
):
    staging = index_daily_basic_staging_root(lake_root)
    root = index_daily_basic_history_staging_path(staging, batch_id)
    plan_path = root / "plan.json"
    resuming = plan_path.is_file()
    if resuming:
        plan = read_index_daily_basic_history_plan(root, batch_id)
        if (plan["year"], plan["through"], plan["requested_dates"]) != (
            year,
            through,
            sorted(partitions),
        ):
            raise IndexDailyBasicError("输入和原历史计划不符")
        ids, checked = index_daily_basic_checked_materializations(
            instance, plan["requested_dates"]
        )
    else:
        plan = plan_index_daily_basic_history(
            instance=instance,
            connection=connection,
            lake_root=lake_root,
            year=year,
            through=through,
            partitions=partitions,
        )
        if content_digest(plan) != batch_id:
            raise IndexDailyBasicError("历史批次号与冻结清单不符")
        ids, checked = {}, {}
    if plan["conflicts"]:
        raise IndexDailyBasicError(f"冻结范围有冲突：{plan['conflicts']}")
    if not set(gap_days).issubset(plan["dates"]):
        raise IndexDailyBasicError("缺口复核日期必须属于冻结的待补清单")
    confirmed_source_gaps = confirmed_source_gaps or {}
    for day, codes in confirmed_source_gaps.items():
        expected = plan["expected_codes"].get(day, [])
        if (
            day in gap_days
            or len(codes) != len(set(codes))
            or not set() < set(codes) < set(expected)
        ):
            raise IndexDailyBasicError(
                f"{day} 已确认缺口不属于冻结清单或与单日复核冲突"
            )

    if resuming:
        indices = index_daily_basic_history_indices()
        for day in plan["ready"]:
            metadata = checked.get(day, {})
            target = raw_index_daily_basic_path(lake_root, day)
            if (
                not index_daily_basic_evidence_matches(
                    metadata,
                    day,
                    [code for code, listed in indices.items() if listed <= day],
                    historical=True,
                )
                or index_daily_basic_file_sha(target)
                != metadata["goldenshare/file_sha256"].value
            ):
                raise IndexDailyBasicError(f"{day} 已验收文件或物化检查发生变化")
    prepared = {}
    completed = set()
    recovered = set()
    for day in plan["dates"]:
        target = raw_index_daily_basic_path(lake_root, day)
        candidate = raw_index_daily_basic_staging_path(
            staging, day, history_batch_id=batch_id
        )
        verify_index_daily_basic_staging(lake_root, staging, target)
        if candidate.with_name("checkpoint.json").is_file():
            facts = read_index_daily_basic_checkpoint(
                candidate,
                target,
                day,
                batch_id,
                history_plan=plan,
                confirmed_missing_codes=sorted(confirmed_source_gaps.get(day, [])),
            )
            target_sha = index_daily_basic_file_sha(target)
            if target_sha == facts["file_sha256"]:
                metadata = checked.get(day, {})
                if index_daily_basic_evidence_matches(
                    metadata, day, facts["codes"], target_sha
                ):
                    completed.add(day)
                else:
                    recovered.add(day)
            elif (
                day in ids
                or facts["published"]
                or target_sha is not None
                or index_daily_basic_file_sha(candidate) != facts["file_sha256"]
            ):
                raise IndexDailyBasicError(f"{day} 已保存候选或正式文件发生变化")
            prepared[day] = facts
        elif target.exists() or day in ids:
            raise IndexDailyBasicError(f"{day} 已出现 Raw 文件，须先核对目标")
    if not resuming:
        save_index_daily_basic_record(plan_path, plan)
    remaining = [day for day in plan["dates"] if day not in prepared]
    started = monotonic()

    def report(stage, **facts):
        if on_progress is not None:
            on_progress(
                {
                    "year": year,
                    "stage": stage,
                    "elapsed_seconds": round(monotonic() - started, 3),
                    **facts,
                }
            )

    sends = 0
    sources = {}
    pending = {}
    if remaining:
        sources = _load_sources(root, plan)
        sends = _download_year(
            connection,
            duckdb,
            root,
            plan,
            sources,
            max_requests,
            is_cancelled,
            report,
        )
        report("download_complete", sends=sends, completed_units=len(sources))
    by_day = _annual_rows(connection, remaining, sources)
    for day in remaining:
        if is_cancelled is not None and is_cancelled():
            raise IndexDailyBasicError("指数每日指标历史准备已取消")
        rows = by_day[index_daily_basic_source_day(day)]
        expected = plan["expected_codes"][day]
        missing = set(expected) - rows.keys()
        confirmed = sorted(confirmed_source_gaps.get(day, []))
        gap_receipts = []
        if missing:
            gap_receipts, gap_sends = _complete_gap(
                root,
                day,
                rows,
                missing,
                day in gap_days,
                max_requests - sends,
                is_cancelled,
            )
            sends += gap_sends
        required = expected
        if confirmed:
            required = index_daily_basic_history_delivery_codes(
                day,
                expected,
                {"confirmed_missing_codes": confirmed, "gap_receipts": gap_receipts},
            )
            if required is None or set(required) != rows.keys():
                raise IndexDailyBasicError(
                    f"{day} 已确认缺口与年度源数据或单日复核证据不符"
                )
        if set(required) != rows.keys():
            pending[day] = sorted(set(required) - rows.keys())
        else:
            source = {
                "units": {
                    code: {
                        key: sources[code][1][key]
                        for key in (
                            "download_id",
                            "unit_id",
                            "params",
                            "file_sha256",
                            "pages",
                            "page_count",
                            "request_count",
                            "termination",
                        )
                    }
                    for code in expected
                }
            }
            if gap_receipts:
                source["gap_receipts"] = gap_receipts
            if confirmed:
                source["confirmed_missing_codes"] = confirmed
            prepared[day] = write_index_daily_basic_candidate(
                duckdb,
                connection,
                raw_index_daily_basic_staging_path(
                    staging, day, history_batch_id=batch_id
                ),
                raw_index_daily_basic_path(lake_root, day),
                day,
                list(rows.values()),
                source,
                original_sha=plan["original_targets"][day],
                batch_id=batch_id,
            )
        report(
            "staging",
            date=day,
            prepared=len(prepared),
            total=len(plan["dates"]),
            pending=len(pending),
            sends=sends,
            completed_units=len(sources),
        )
    if remaining:
        report(
            "staging_complete",
            prepared=len(prepared),
            pending=len(pending),
            sends=sends,
        )
    return {
        "plan": plan,
        "facts": prepared,
        "completed": completed,
        "recovered": recovered,
        "pending": pending,
        "sends": sends,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="只读预演指数每日指标年度补录清单。")
    parser.add_argument("--lake-root", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--through", required=True)
    parser.add_argument("--partition-file", type=Path, required=True)
    args = parser.parse_args()
    if not args.lake_root.is_absolute():
        parser.error("--lake-root 必须为绝对路径")
    days = tuple(
        value
        for line in args.partition_file.read_text(encoding="utf-8").splitlines()
        if (value := line.strip())
    )
    with dg.DagsterInstance.get() as instance, DuckDBResource().connect() as connection:
        plan = plan_index_daily_basic_history(
            instance=instance,
            connection=connection,
            lake_root=args.lake_root,
            year=args.year,
            through=args.through,
            partitions=days,
        )
    print(
        json.dumps(
            {"batch_id": content_digest(plan), "requests": len(plan["ranges"]), **plan},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
