"""Plan, prepare and reconcile bounded ETF share-size history windows."""

import argparse
import fcntl
import json
import os
import re
import shutil
import sys
from collections import Counter
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import dagster as dg

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    ETF_SHARE_SIZE_FIELDS,
    ETF_SHARE_SIZE_HISTORY_START,
    ETF_SHARE_SIZE_PARTITIONS,
    EtfShareSizeError,
    etf_share_size_iso_day,
)
from orchestrator.defs.io.etf_share_size_raw import (
    _read_json,
    _write_json,
    download_etf_share_size_unit,
    etf_share_size_file_sha256,
    etf_share_size_rows_digest,
    inspect_etf_share_size_file,
    validate_etf_share_size_receipt,
    validate_history_delivery,
    verify_etf_share_size_file,
    write_etf_share_size_candidate,
)
from orchestrator.defs.paths import (
    etf_share_size_staging_root,
    raw_etf_share_size_path,
    silver_trade_calendar_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.sensors.cn_a_trade_day_sensor import (
    load_open_day_keys_through_today,
)
from orchestrator.tushare_download import (
    DownloadControl,
    DownloadError,
    DownloadMode,
    DownloadTask,
    TimeRange,
)
from orchestrator.tushare_download.contract_registry import content_digest
from orchestrator.tushare_download.contracts.etf_share_size import (
    ETF_SHARE_SIZE_CONTRACT,
    ETF_SHARE_SIZE_DATASET,
)

_ASSET = dg.AssetKey(ETF_SHARE_SIZE_ASSET)
_CHECKS = [dg.AssetCheckKey(_ASSET, name) for name in ETF_SHARE_SIZE_CHECKS]


def _windows(open_days, *, targets=None):
    for year, dates in groupby(open_days, key=lambda day: day[:4]):
        days = tuple(dates)
        if targets is not None and targets.isdisjoint(days):
            continue
        chunks = [days[index : index + 5] for index in range(0, len(days), 5)]
        if len(chunks[-1]) == 1:
            if len(chunks) == 1:
                raise EtfShareSizeError(
                    f"{year} 获批范围只有一个开市日，无法生成多日窗口"
                )
            tail = chunks[-2] + chunks[-1]
            chunks[-2:] = [tail[:4], tail[4:]]
        yield from chunks


def _delivery_states(instance, lake_root, days):
    if not days:
        return {}
    ids = instance.event_log_storage.get_latest_storage_id_by_partition(
        _ASSET,
        dg.DagsterEventType.ASSET_MATERIALIZATION,
        partitions=set(days),
    )
    materializations = {}
    checks = {}
    if ids:
        records = instance.fetch_materializations(
            dg.AssetRecordsFilter(asset_key=_ASSET, storage_ids=list(ids.values())),
            limit=len(ids),
        ).records
        materializations = {record.partition_key: record for record in records}
        for info in instance.event_log_storage.get_asset_check_partition_info(
            _CHECKS, partition_keys=list(ids)
        ):
            event = materializations.get(info.partition_key)
            if (
                event is not None
                and info.latest_execution_status.value == "SUCCEEDED"
                and info.latest_target_materialization_storage_id == event.storage_id
                and info.latest_planned_run_id == event.run_id
            ):
                checks.setdefault(info.partition_key, set()).add(info.check_key)
    states = {}
    for day in days:
        path = raw_etf_share_size_path(lake_root, day)
        version = stat_version(path)
        event = materializations.get(day)
        if event is not None and checks.get(day) == set(_CHECKS):
            metadata = event.asset_materialization.metadata
            recorded = metadata.get("goldenshare/audit_file_version")
            uri = metadata.get("dagster/uri")
            if (
                version is not None
                and recorded
                and recorded.value == version
                and uri
                and uri.value == str(path)
            ):
                states[day] = "ready"
                continue
        states[day] = "conflict" if path.exists() or day in ids else "missing"
    return states


def _target_days(plan):
    return [day for window in plan["windows"].values() for day in window["targets"]]


def plan_etf_share_size_history(
    *,
    instance,
    duckdb,
    lake_root,
    start,
    end,
    targets=None,
    previous_end=None,
):
    start, end = etf_share_size_iso_day(start), etf_share_size_iso_day(end)
    if not ETF_SHARE_SIZE_HISTORY_START <= start <= end:
        raise EtfShareSizeError("历史范围早于起点或起止日倒序")
    if previous_end is not None and etf_share_size_iso_day(previous_end) >= start:
        raise EtfShareSizeError("本次续批起点必须晚于上一次历史截止日")
    with duckdb.connect() as connection:
        open_days = load_open_day_keys_through_today(
            connection,
            silver_trade_calendar_path(lake_root),
            end,
            start,
        )
    requested = list(open_days if targets is None else targets)
    if (
        not requested
        or len(set(requested)) != len(requested)
        or not set(requested).issubset(open_days)
    ):
        raise EtfShareSizeError("申报的目标日期必须为范围内不重复的 SSE 开市日")
    requested.sort()
    states = _delivery_states(instance, lake_root, requested)
    missing = {day for day, state in states.items() if state == "missing"}
    windows = {}
    if missing:
        for days in _windows(open_days, targets=missing):
            wanted = [day for day in days if day in missing]
            if wanted:
                windows[f"{days[0]}_{days[-1]}"] = {
                    "days": list(days),
                    "targets": wanted,
                }
    plan = {
        "start_date": start,
        "end_date": end,
        "previous_end": previous_end,
        "contract_version": ETF_SHARE_SIZE_CONTRACT.version,
        "calendar_digest": content_digest(open_days),
        "requested": requested,
        "windows": windows,
    }
    registered = set(instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS))
    return {
        "batch_id": content_digest(plan),
        "plan": plan,
        "already_ready": [day for day in requested if states[day] == "ready"],
        "conflicts": [day for day in requested if states[day] == "conflict"],
        "unregistered": [day for day in _target_days(plan) if day not in registered],
        "available_bytes": shutil.disk_usage(lake_root).free,
        "source_windows": len(windows),
        "estimated_pages_at_two_per_window": 2 * len(windows),
    }


def _batch_path(lake_root, batch_id):
    if not re.fullmatch(r"[0-9a-f]{64}", batch_id):
        raise EtfShareSizeError("历史批次标识必须是冻结清单的 SHA-256")
    return etf_share_size_staging_root(lake_root) / "history" / batch_id


def _load_plan(root, batch_id):
    plan = _read_json(root / "plan.json")
    if (
        content_digest(plan) != batch_id
        or plan["contract_version"] != ETF_SHARE_SIZE_CONTRACT.version
    ):
        raise EtfShareSizeError("历史批次清单摘要或源契约版本不匹配")
    return plan


@contextmanager
def _batch_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "prepare.lock").open("a") as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise EtfShareSizeError("历史批次已有操作在执行") from error
        yield


def freeze_etf_share_size_history(*, instance, duckdb, lake_root, preview):
    plan = preview["plan"]
    batch_id = preview["batch_id"]
    root = _batch_path(lake_root, batch_id)
    if content_digest(plan) != batch_id or preview["conflicts"]:
        raise EtfShareSizeError("预演清单已变更或存在待核实的正式文件")
    if (root / "plan.json").is_file():
        _load_plan(root, batch_id)
        return batch_id
    current = plan_etf_share_size_history(
        instance=instance,
        duckdb=duckdb,
        lake_root=lake_root,
        start=plan["start_date"],
        end=plan["end_date"],
        targets=plan["requested"],
        previous_end=plan["previous_end"],
    )
    if current["batch_id"] != batch_id or current["conflicts"]:
        raise EtfShareSizeError("预演后开市日或已交付状态有变化，请重做预演")
    with _batch_lock(root):
        path = root / "plan.json"
        if path.is_file():
            _load_plan(root, batch_id)
        else:
            _write_json(path, plan)
    return batch_id


def register_etf_share_size_history(*, instance, lake_root, batch_id):
    plan = _load_plan(_batch_path(lake_root, batch_id), batch_id)
    registered = set(instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS))
    missing = [day for day in _target_days(plan) if day not in registered]
    if missing:
        instance.add_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS, missing)
    return missing


def _assert_active(is_cancelled):
    if is_cancelled is not None and is_cancelled():
        raise EtfShareSizeError("历史准备已取消，已封存窗口保留")


def _assert_window(connection, lake_root, days):
    if (
        not 2 <= len(days) <= 5
        or load_open_day_keys_through_today(
            connection,
            silver_trade_calendar_path(lake_root),
            days[-1],
            days[0],
        )
        != days
    ):
        raise EtfShareSizeError("历史窗口与连续 SSE 开市日不符")


def _fetch_window(connection, lake_root, days, diagnostics, is_cancelled):
    _assert_window(connection, lake_root, days)
    _assert_active(is_cancelled)
    return download_etf_share_size_unit(
        DownloadTask(
            ETF_SHARE_SIZE_DATASET,
            DownloadMode.BY_RANGE,
            time_range=TimeRange(days[0], days[-1]),
        ),
        days,
        diagnostics=diagnostics,
        control=DownloadControl(is_cancelled),
    )


def _read_window_rows(connection, path, facts):
    inspected = inspect_etf_share_size_file(connection, path)
    if (
        inspected.row_count != facts["source_row_count"]
        or inspected.source_digest != facts["source_digest"]
        or etf_share_size_file_sha256(path) != facts["file_sha256"]
    ):
        raise EtfShareSizeError(f"历史窗口回包文件与封存证据不符：{path}")
    return connection.execute(
        f"SELECT * FROM {read_parquet(path, hive_partitioning=False)}"
    ).fetchall()


def _source_day(day):
    return day.replace("-", "")


def _reconcile_files(connection, left, right, days):
    first = read_parquet(left, hive_partitioning=False)
    second = read_parquet(right, hive_partitioning=False)
    columns = ", ".join(ETF_SHARE_SIZE_FIELDS)
    return tuple(
        connection.execute(
            f"""WITH before AS (
                SELECT {columns} FROM {first} WHERE trade_date IN (SELECT unnest(?::VARCHAR[]))
            ), after AS (
                SELECT {columns} FROM {second} WHERE trade_date IN (SELECT unnest(?::VARCHAR[]))
            )
            SELECT (SELECT count(*) FROM (SELECT * FROM before EXCEPT ALL SELECT * FROM after)),
                   (SELECT count(*) FROM (SELECT * FROM after EXCEPT ALL SELECT * FROM before))""",
            [[_source_day(day) for day in days]] * 2,
        ).fetchone()
    )


def _checkpoint_current(directory, target, delivery):
    path = directory / "checkpoint.json"
    if not path.is_file():
        return False
    checkpoint = _read_json(path)
    version = stat_version(target)
    return (
        version is not None
        and checkpoint.get("day") == delivery["day"]
        and checkpoint.get("source_digest") == delivery["source"]["source_digest"]
        and checkpoint.get("file_version") == version
    )


def _completed_window(connection, root, lake_root, batch_id, window_id, window, states):
    path = root / "windows" / f"{window_id}.json"
    if not path.is_file():
        return None
    marker = _read_json(path)
    empty = set(marker["empty_days"])
    counts = marker["row_counts"]
    if (
        marker["history_batch_id"] != batch_id
        or marker["window_id"] != window_id
        or not empty.issubset(window["days"])
        or set(marker["day_evidence"]) != set(window["targets"]) - empty
        or set(marker["empty_evidence"]) != empty
        or set(counts) != set(window["days"])
        or {day for day, count in counts.items() if count == 0} != empty
        or sum(counts.values()) != marker["source"]["window_row_count"]
    ):
        raise EtfShareSizeError(f"{window_id} 完成记录与冻结窗口不符")
    validate_etf_share_size_receipt(
        marker["source"], tuple(window["days"]), mode=DownloadMode.BY_RANGE
    )
    confirmed = set()
    for day in marker["day_evidence"]:
        directory = root / f"trade_date={day}"
        delivery = _read_json(directory / "delivery.json")
        validate_history_delivery(delivery, batch_id, window_id, window, marker, day)
        candidate = directory / "part-000.parquet"
        target = raw_etf_share_size_path(lake_root, day)
        if states[day] == "ready" and _checkpoint_current(directory, target, delivery):
            confirmed.add(day)
            continue
        saved = candidate if candidate.is_file() else target
        saved_version = stat_version(saved)
        if saved_version is None or (
            saved_version != delivery.get("candidate_file_version")
            and etf_share_size_file_sha256(saved) != delivery["file_sha256"]
        ):
            raise EtfShareSizeError(f"{day} 封存候选或已提升文件缺失或指纹不符")
        if target.is_file() and saved != target:
            verify_etf_share_size_file(connection, target, day, delivery["source"])
    return {**marker, "ready": confirmed}


def preflight_etf_share_size_history_year(
    *, instance, connection, lake_root, root, batch_id, plan, year
):
    start = max(plan["start_date"], f"{year:04d}-01-01")
    end = min(plan["end_date"], f"{year:04d}-12-31")
    requested = [day for day in plan["requested"] if start <= day <= end]
    if not requested:
        raise EtfShareSizeError(f"{year} 不在获批历史清单内")

    calendar_days = load_open_day_keys_through_today(
        connection, silver_trade_calendar_path(lake_root), end, start
    )
    open_days = set(calendar_days)
    requested_set = set(requested)
    if not requested_set <= open_days:
        raise EtfShareSizeError(f"{year} 获批日期和 SSE 开市日不一致")
    registered = set(instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS))
    missing = sorted(requested_set - registered)
    if missing:
        raise EtfShareSizeError(f"ETF 份额规模分区尚未登记：{', '.join(missing)}")

    states = _delivery_states(instance, lake_root, requested)
    selected_windows = {
        name: window
        for name, window in plan["windows"].items()
        if any(start <= day <= end for day in window["targets"])
    }
    targeted = {
        day for window in selected_windows.values() for day in window["targets"]
    }
    stale = [day for day in requested if day not in targeted and states[day] != "ready"]
    if stale:
        raise EtfShareSizeError(f"预演时已验收的日期发生变化：{', '.join(stale)}")

    pending = []
    for window_id, window in selected_windows.items():
        days = window["days"]
        if (
            not start <= days[0] <= days[-1] <= end
            or tuple(days)
            != tuple(day for day in calendar_days if days[0] <= day <= days[-1])
            or not set(window["targets"]) <= requested_set
        ):
            raise EtfShareSizeError(f"{window_id} 超出本年度批准范围或 SSE 开市日不符")
        marker = _completed_window(
            connection, root, lake_root, batch_id, window_id, window, states
        )
        if marker is None:
            raise EtfShareSizeError(f"{window_id} 还没有封存候选或源为空证据")
        remaining = tuple(
            day
            for day in window["targets"]
            if day not in marker["ready"] and day not in marker["empty_days"]
        )
        if remaining:
            pending.append((window_id, window, marker, remaining))
    return pending


def _seal_day(connection, root, day, rows, receipt, batch_id, window_id):
    directory = root / f"trade_date={day}"
    candidate = directory / "part-000.parquet"
    record = directory / "delivery.json"
    expected = {
        **receipt,
        "source_row_count": len(rows),
        "source_digest": etf_share_size_rows_digest(rows),
    }
    if record.is_file() and candidate.is_file():
        previous = _read_json(record)
        verify_etf_share_size_file(connection, candidate, day, expected)
        fingerprint = etf_share_size_file_sha256(candidate)
        if fingerprint != previous["file_sha256"]:
            raise EtfShareSizeError(f"{day} 已保存的候选文件指纹发生变化")
    else:
        facts = write_etf_share_size_candidate(connection, candidate, rows)
        verify_etf_share_size_file(connection, candidate, day, expected)
        fingerprint = facts["file_sha256"]
    delivery = {
        "day": day,
        "history_batch_id": batch_id,
        "window_id": window_id,
        "file_sha256": fingerprint,
        "candidate_file_version": stat_version(candidate),
        "source": expected,
    }
    _write_json(record, delivery)
    return content_digest(delivery)


def _pending_marker(root, window_id):
    return root / "pending" / window_id / "receipt.json"


def _pending_source(pending_root, receipt):
    download_id = receipt["download_id"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", download_id):
        raise EtfShareSizeError("窗口回包编号无效")
    return pending_root / f"source-{download_id}.parquet"


def _prepare_window(
    connection,
    root,
    lake_root,
    states,
    batch_id,
    window_id,
    window,
    is_cancelled,
    retry,
):
    days = tuple(window["days"])
    pending_path = _pending_marker(root, window_id)
    pending_root = pending_path.parent
    for day in days:
        if states[day] == "conflict":
            raise EtfShareSizeError(f"{day} 已有正式文件或物化待核对")
    pending = _read_json(pending_path) if pending_path.is_file() else None
    empty_evidence = {}
    if pending is not None and not retry:
        missing = set(pending["missing"])
        empty = set(pending["accepted_empty"])
        if missing != empty:
            return None, sorted(missing - empty), 0
        empty_evidence = pending["acceptance_evidence"]
        if set(empty_evidence) != empty:
            raise EtfShareSizeError(f"{window_id} 缺失已确认空日的复核证据")
        receipt = pending["source"]
        validate_etf_share_size_receipt(receipt, days, mode=DownloadMode.BY_RANGE)
        rows = _read_window_rows(
            connection,
            _pending_source(pending_root, receipt),
            pending["file"],
        )
        sends = 0
    else:
        rows, receipt = _fetch_window(
            connection,
            lake_root,
            days,
            pending_root / "failure.json",
            is_cancelled,
        )
        _assert_active(is_cancelled)
        counts = Counter(row[0] for row in rows)
        missing = {day for day in days if not counts[_source_day(day)]}
        empty = set()
        sends = receipt["request_count"]
        if missing:
            evidence = write_etf_share_size_candidate(
                connection,
                _pending_source(pending_root, receipt),
                rows,
            )
            _write_json(
                pending_path,
                {
                    "source": receipt,
                    "file": evidence,
                    "missing": sorted(missing),
                    "accepted_empty": [],
                    "row_counts": {day: counts[_source_day(day)] for day in days},
                },
            )
            return None, sorted(missing), sends

    _assert_active(is_cancelled)
    by_day = {day: [] for day in days}
    for row in rows:
        source_day = row[0]
        by_day[f"{source_day[:4]}-{source_day[4:6]}-{source_day[6:]}"].append(row)
    if {day for day, values in by_day.items() if not values} != empty:
        raise EtfShareSizeError(f"{window_id} 回包日期和已确认空日不符")
    for day in days:
        if states[day] == "ready":
            try:
                verify_etf_share_size_file(
                    connection,
                    raw_etf_share_size_path(lake_root, day),
                    day,
                    {
                        **receipt,
                        "source_row_count": len(by_day[day]),
                        "source_digest": etf_share_size_rows_digest(by_day[day]),
                    },
                )
            except EtfShareSizeError as error:
                _write_json(
                    pending_root / "failure.json",
                    {
                        "source": receipt,
                        "day": day,
                        "reason": str(error),
                    },
                )
                raise
    evidence = {}
    for day in window["targets"]:
        if day not in empty:
            _assert_active(is_cancelled)
            evidence[day] = _seal_day(
                connection,
                root,
                day,
                by_day[day],
                receipt,
                batch_id,
                window_id,
            )
    marker = {
        "history_batch_id": batch_id,
        "window_id": window_id,
        "day_evidence": evidence,
        "empty_days": sorted(empty),
        "empty_evidence": empty_evidence,
        "source": receipt,
        "row_counts": {day: len(by_day[day]) for day in days},
    }
    _assert_active(is_cancelled)
    _write_json(root / "windows" / f"{window_id}.json", marker)
    return marker, [], sends


def prepare_etf_share_size_history(
    *,
    instance,
    duckdb,
    lake_root,
    batch_id,
    retry_windows=(),
    is_cancelled=None,
    on_progress=None,
):
    root = _batch_path(lake_root, batch_id)
    plan = _load_plan(root, batch_id)
    if not set(retry_windows).issubset(plan["windows"]):
        raise EtfShareSizeError("重取范围必须是冻结批次中的窗口")
    result = {"batch_id": batch_id, "completed": [], "pending": {}, "sends": 0}
    all_days = sorted(
        {day for window in plan["windows"].values() for day in window["days"]}
    )
    with _batch_lock(root), duckdb.connect() as connection:
        states = _delivery_states(instance, lake_root, all_days)
        for window_id, window in plan["windows"].items():
            _assert_active(is_cancelled)
            started = monotonic()
            existing = _completed_window(
                connection, root, lake_root, batch_id, window_id, window, states
            )
            if existing is not None:
                result["completed"].append(window_id)
                continue
            _assert_window(connection, lake_root, tuple(window["days"]))
            marker, missing, sends = _prepare_window(
                connection,
                root,
                lake_root,
                states,
                batch_id,
                window_id,
                window,
                is_cancelled,
                retry=window_id in retry_windows,
            )
            result["sends"] += sends
            if marker is None:
                result["pending"][window_id] = missing
            else:
                result["completed"].append(window_id)
            if on_progress is not None:
                on_progress(
                    {
                        "window": window_id,
                        "pending_days": missing,
                        "sends": sends,
                        "elapsed_seconds": round(monotonic() - started, 3),
                    }
                )
    return result


def verify_etf_share_size_gap(
    *,
    duckdb,
    lake_root,
    batch_id,
    window_id,
    start,
    end,
    is_cancelled=None,
):
    start, end = etf_share_size_iso_day(start), etf_share_size_iso_day(end)
    root = _batch_path(lake_root, batch_id)
    plan = _load_plan(root, batch_id)
    if window_id not in plan["windows"]:
        raise EtfShareSizeError("待核窗口不属于冻结计划")
    window = plan["windows"][window_id]
    pending_path = _pending_marker(root, window_id)
    if not plan["start_date"] <= start <= end <= plan["end_date"]:
        raise EtfShareSizeError("缺口复核必须使用覆盖该缺口的获批多日窗口")
    with _batch_lock(root), duckdb.connect() as connection:
        days = load_open_day_keys_through_today(
            connection,
            silver_trade_calendar_path(lake_root),
            end,
            start,
        )
        if not 2 <= len(days) <= len(window["days"]) or (days[0], days[-1]) != (
            start,
            end,
        ):
            raise EtfShareSizeError("缺口复核必须用原区间或不超过原窗口长度的多日区间")
        if (root / "windows" / f"{window_id}.json").exists():
            raise EtfShareSizeError("此窗口已封存")
        pending = _read_json(pending_path)
        if set(days).isdisjoint(pending["missing"]):
            raise EtfShareSizeError("复核窗口没有覆盖待核日期")
        previous = _pending_source(pending_path.parent, pending["source"])
        _read_window_rows(connection, previous, pending["file"])
        verification_id = f"{start}_{end}"
        directory = pending_path.parent / "verify" / verification_id
        _write_json(
            directory / "range.json",
            {
                "days": list(days),
                "reference": pending["source"]["download_id"],
            },
        )
        rows, receipt = _fetch_window(
            connection,
            lake_root,
            days,
            directory / "failure.json",
            is_cancelled,
        )
        _assert_active(is_cancelled)
        observed = _pending_source(directory, receipt)
        observed_facts = write_etf_share_size_candidate(connection, observed, rows)
        _read_window_rows(connection, observed, observed_facts)
        overlap = tuple(day for day in days if day in window["days"])
        differences = _reconcile_files(connection, previous, observed, overlap)
        counts = Counter(row[0] for row in rows)
        result = {
            "verification_id": verification_id,
            "reference": pending["source"]["download_id"],
            "source": receipt,
            "file": observed_facts,
            "differences": list(differences),
            "still_empty": [
                day
                for day in days
                if day in pending["missing"] and not counts[_source_day(day)]
            ],
            "row_counts": {
                day: [pending["row_counts"][day], counts[_source_day(day)]]
                for day in overlap
            },
        }
        _write_json(directory / "result.json", result)
        return result


def accept_etf_share_size_empty_day(
    *, lake_root, batch_id, window_id, verification_id, day
):
    root = _batch_path(lake_root, batch_id)
    plan = _load_plan(root, batch_id)
    if window_id not in plan["windows"] or not re.fullmatch(
        r"[0-9-]+_[0-9-]+", verification_id
    ):
        raise EtfShareSizeError("窗口或复核标识不属于批准范围")
    with _batch_lock(root):
        if (root / "windows" / f"{window_id}.json").exists():
            raise EtfShareSizeError("此窗口已封存")
        path = _pending_marker(root, window_id)
        pending = _read_json(path)
        verify_root = path.parent / "verify" / verification_id
        verified = _read_json(verify_root / "result.json")
        if (
            verified["reference"] != pending["source"]["download_id"]
            or verified["differences"] != [0, 0]
            or day not in verified["still_empty"]
            or day not in pending["missing"]
            or etf_share_size_file_sha256(
                _pending_source(verify_root, verified["source"])
            )
            != verified["file"]["file_sha256"]
        ):
            raise EtfShareSizeError("复核未证明同一回包的该日为空")
        pending["accepted_empty"] = sorted(set(pending["accepted_empty"]) | {day})
        pending.setdefault("acceptance_evidence", {})[day] = content_digest(verified)
        _write_json(path, pending)


def etf_share_size_history_status(*, instance, duckdb, lake_root, batch_id):
    root = _batch_path(lake_root, batch_id)
    plan = _load_plan(root, batch_id)
    dates = plan["requested"]
    physical = _delivery_states(instance, lake_root, dates)
    registered = set(instance.get_dynamic_partitions(ETF_SHARE_SIZE_PARTITIONS))
    by_day = {
        day: {
            "state": physical[day],
            "registered": day in registered,
            "window": None,
            "checkpoint_exists": False,
        }
        for day in dates
    }
    with duckdb.connect() as connection:
        for window_id, window in plan["windows"].items():
            marker = _completed_window(
                connection, root, lake_root, batch_id, window_id, window, physical
            )
            pending_path = _pending_marker(root, window_id)
            pending = (
                _read_json(pending_path)
                if pending_path.is_file() and marker is None
                else None
            )
            for day in window["targets"]:
                directory = root / f"trade_date={day}"
                target = raw_etf_share_size_path(lake_root, day)
                if marker is not None and day in marker["empty_days"]:
                    state = "source_empty"
                elif (marker is None and physical[day] == "ready") or (
                    marker is not None and day in marker["ready"]
                ):
                    state = "ready"
                elif marker is not None:
                    state = "awaiting_checks" if target.is_file() else "prepared"
                elif physical[day] == "conflict":
                    state = "conflict"
                else:
                    state = "pending_review" if pending else "pending"
                by_day[day] = {
                    "state": state,
                    "registered": day in registered,
                    "window": window_id,
                    "checkpoint_exists": (directory / "checkpoint.json").is_file(),
                }
    return {"batch_id": batch_id, "dates": by_day}


class _HistoryDuckDB:
    def __init__(self, directory, *, readonly):
        self.settings = DuckDBConnectionSettings(temp_directory=directory)
        self.temp_policy = "existing_no_spill" if readonly else "managed"

    def connect(self):
        return connect_configured_duckdb(self.settings, temp_policy=self.temp_policy)


def _run_command(args, instance, duckdb):
    options = {"instance": instance, "duckdb": duckdb, "lake_root": args.lake_root}
    if args.command == "plan":
        return plan_etf_share_size_history(
            **options,
            start=args.start,
            end=args.end,
            targets=args.day,
            previous_end=args.previous_end,
        )
    if args.command == "freeze":
        return {
            "batch_id": freeze_etf_share_size_history(
                **options, preview=_read_json(args.preview)
            )
        }
    options["batch_id"] = args.batch_id
    if args.command == "prepare":
        return prepare_etf_share_size_history(
            **options,
            retry_windows=args.retry_window,
            on_progress=lambda item: print(
                json.dumps(item, ensure_ascii=False), file=sys.stderr, flush=True
            ),
        )
    if args.command == "status":
        return etf_share_size_history_status(**options)
    if args.command == "register":
        return {
            "added": register_etf_share_size_history(
                instance=instance,
                lake_root=args.lake_root,
                batch_id=args.batch_id,
            )
        }
    if args.command == "verify":
        return verify_etf_share_size_gap(
            duckdb=duckdb,
            lake_root=args.lake_root,
            batch_id=args.batch_id,
            window_id=args.window,
            start=args.start,
            end=args.end,
        )
    accept_etf_share_size_empty_day(
        lake_root=args.lake_root,
        batch_id=args.batch_id,
        window_id=args.window,
        verification_id=args.verification,
        day=args.day,
    )
    return {"accepted_empty": args.day}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lake-root", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--start", required=True)
    plan.add_argument("--end", required=True)
    plan.add_argument("--day", action="append")
    plan.add_argument("--previous-end")
    sub.add_parser("freeze").add_argument("--preview", type=Path, required=True)
    for command in ("prepare", "status", "register", "verify", "accept-empty"):
        action = sub.add_parser(command)
        action.add_argument("--batch-id", required=True)
        if command == "prepare":
            action.add_argument("--retry-window", action="append", default=[])
        if command in ("verify", "accept-empty"):
            action.add_argument("--window", required=True)
        if command == "verify":
            action.add_argument("--start", required=True)
            action.add_argument("--end", required=True)
        if command == "accept-empty":
            action.add_argument("--verification", required=True)
            action.add_argument("--day", required=True)
    args = parser.parse_args()
    if not args.lake_root.is_absolute():
        parser.error("--lake-root 必须为绝对路径")
    instance_root = os.environ.get("DAGSTER_HOME")
    if not instance_root or not (Path(instance_root) / "dagster.yaml").is_file():
        parser.error("DAGSTER_HOME 必须指向已有配置的 Dagster instance")
    LakeRootResource(root_path=str(args.lake_root)).ensure_available_for_run()
    try:
        with TemporaryDirectory(
            prefix="etf-share-history-", dir="/private/tmp"
        ) as work:
            duckdb = _HistoryDuckDB(
                Path(work), readonly=args.command in ("plan", "status", "freeze")
            )
            with dg.DagsterInstance.get() as instance:
                result = _run_command(args, instance, duckdb)
        print(json.dumps(result, ensure_ascii=False))
        return (
            2
            if result.get("conflicts")
            or result.get("pending")
            or any(result.get("differences", ()))
            else 0
        )
    except (EtfShareSizeError, DownloadError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("已取消，已封存窗口保留", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
