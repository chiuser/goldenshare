"""Offline review of the eight late-list failures in the DC board LLD §19."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

import dagster as dg
import sqlalchemy as sa
from dagster._core.definitions.asset_checks.asset_check_evaluation import (
    AssetCheckEvaluationTargetMaterializationData,
)
from dagster._core.storage.asset_check_execution_record import AssetCheckExecutionRecord
from dagster._core.storage.event_log.schema import AssetCheckExecutionsTable as Checks
from dagster._core.storage.event_log.schema import SqlEventLogStorageTable as Events

from orchestrator.defs import partitions, paths
from orchestrator.defs.asset_guards.dc_board_quote_coverage import (
    quote_coverage_metadata,
)
from orchestrator.defs.asset_guards.dc_board_relations import quote_gap_codes
from orchestrator.defs.asset_guards.dc_board_silver_lake_readiness import (
    batch_silver_dc_board_lake_readiness,
)
from orchestrator.defs.assets.dc_board_silver import _SPECS, _schema_mismatches
from orchestrator.defs.bootstrap import stock_suspend_confirmed_events as storage
from orchestrator.defs.bootstrap.stock_daily_downstream_events import scoped_evidence
from orchestrator.defs.bootstrap.stock_daily_history_plan import digest
from orchestrator.defs.checks.daily_audit_coverage import (
    BOARD_CLASSIFICATION_FILE_VERSION,
    stat_version,
)
from orchestrator.defs.daily_data_audit.evidence import (
    metadata,
    occupied_runless_checks,
)
from orchestrator.defs.duckdb_connection import connect_configured_duckdb
from orchestrator.defs.duckdb_sql import read_parquet
from orchestrator.defs.io.stock_silver_publication import _digest
from orchestrator.defs.run_contracts import dc_board
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata

# (trade date, dataset) -> Raw publication, Silver publication, original failed check.
TARGETS = {
    ("2026-09-11", "dc_daily"): (7345765, 7345824, 1575606),
    ("2026-10-21", "dc_daily"): (7713477, 7713536, 1661193),
    ("2026-11-20", "dc_daily"): (8294596, 8294805, 1861306),
    ("2026-12-02", "dc_member"): (8592726, 8592754, 1929554),
    ("2026-12-03", "dc_member"): (8599141, 8599169, 1930023),
    ("2026-12-03", "dc_daily"): (8599197, 8599225, 1930025),
    ("2026-12-07", "dc_daily"): (8632446, 8632530, 1938732),
    ("2026-12-09", "dc_daily"): (8647096, 8647124, 1939726),
}
PILOT = "2026-12-03"
INDEX = "silver_dc_index"
NAMES = {
    INDEX: dc_board.SILVER_DC_INDEX_CHECKS,
    "silver_dc_member": dc_board.SILVER_DC_MEMBER_CHECKS,
    "silver_dc_daily": dc_board.SILVER_DC_DAILY_CHECKS,
    "raw_tushare_dc_member": dc_board.RAW_DC_MEMBER_CHECKS,
    "raw_tushare_dc_daily": dc_board.RAW_DC_DAILY_CHECKS,
}
PARTITIONS = {
    "dc_index": partitions.cn_a_dc_index_trade_days,
    "dc_member": partitions.cn_a_dc_member_trade_days,
    "dc_daily": partitions.cn_a_dc_daily_trade_days,
}


def _batch(day):
    return "pilot" if day == PILOT else "remaining"


def _scope(keys):
    scope = defaultdict(dict)
    for day, dataset in keys:
        for asset in (INDEX, "raw_tushare_" + dataset, "silver_" + dataset):
            scope[day][asset] = NAMES[asset]
    return scope


def _check(bundle, asset):
    return bundle.checks.get(NAMES[asset][0])


def _events(instance, keys):
    scope = _scope(keys)
    prior = {}
    if PILOT not in scope:
        prior = {"silver_" + ds: ids for (d, ds), ids in TARGETS.items() if d == PILOT}
        scope[PILOT] = {a: NAMES[a] for a in prior}
    live = scoped_evidence(instance, scope)
    for asset, (_, mid, failed_id) in prior.items():
        record = _check(live[asset, PILOT], asset)
        if (
            not record
            or not record.evaluation.passed
            or live[asset, PILOT].materialization.storage_id != mid
            or metadata(record.evaluation).get("original_check_execution") != failed_id
        ):
            raise ValueError("12 月 3 日首批尚未通过")
    occupied = occupied_runless_checks(
        instance, {(a, d, NAMES[a][0]) for d, ds in keys for a in ["silver_" + ds]}
    )
    return live, occupied


def _originals(instance, keys):
    # After a successful correction the original failure is no longer the latest.
    ids = [TARGETS[key][2] for key in keys]
    with instance.event_log_storage.index_connection() as con:
        rows = (
            con.execute(sa.select(Checks).where(Checks.c.id.in_(ids))).mappings().all()
        )
    originals = {}
    for row in rows:
        key = dg.AssetCheckKey(
            dg.AssetKey.from_db_string(row["asset_key"]), row["check_name"]
        )
        originals[row["id"]] = AssetCheckExecutionRecord.from_db_row(row, key)
    return originals


def _state(key, live, occupied, originals):
    day, dataset = key
    raw, silver = "raw_tushare_" + dataset, "silver_" + dataset
    raw_id, silver_id, failed_id = TARGETS[key]
    source, target, index = (live[a, day] for a in (raw, silver, INDEX))
    if not all(b.materialization for b in (source, target, index)):
        return "missing_materialization"
    latest = _check(target, silver)
    failed = originals.get(failed_id)
    if not all((latest, failed, _check(source, raw), _check(index, INDEX))):
        return "missing_check"
    mat = target.materialization
    pointer = (mat.asset_materialization.tags or {}).get(
        "dagster/input_event_pointer/" + raw
    )
    if (
        raw_id != source.materialization.storage_id
        or silver_id != mat.storage_id
        or pointer != str(raw_id)
        or not _check(source, raw).evaluation.passed
        or not _check(index, INDEX).evaluation.passed
    ):
        return "conflict"
    event = failed.evaluation
    if (
        not event
        or event.passed
        or event.partition != day
        or event.asset_key != dg.AssetKey(silver)
        or event.check_name != NAMES[silver][0]
    ):
        return "conflict"
    ref = event.target_materialization_data
    fields = metadata(event)
    if (
        not ref
        or ref.storage_id != silver_id
        or ref.run_id != mat.run_id
        or fields["failed_rules"] != ["same_day_board_relation_integrity"]
        or [x["reason_code"] for x in fields["failure_samples"]]
        != ["index_partition_missing"]
    ):
        return "conflict"
    if latest.evaluation.passed:
        return "passed"
    if latest.id != failed_id or (silver, day, NAMES[silver][0]) in occupied:
        return "conflict"
    return "pending"


def _file(db, path, schema, asset, bundle, original):
    version = stat_version(path)
    if not version or _schema_mismatches(db, path, schema)["mismatch"]:
        raise ValueError(f"文件缺失或字段不符 {path}")
    published = metadata(bundle.materialization.asset_materialization)
    checked = metadata(original.evaluation)
    # The daily check's board version describes its dependency, not its own file.
    version_key = (
        BOARD_CLASSIFICATION_FILE_VERSION if asset == INDEX else "audit_file_version"
    )
    sha = _digest(path)
    for fields in (published, checked):
        if (
            fields.get(version_key, version) != version
            or fields.get("file_sha256", sha) != sha
        ):
            raise ValueError(f"文件版本不符 {path}")
    if published["dagster/uri"] != str(path):
        raise ValueError(f"物化路径不符 {path}")
    return {
        "path": str(path),
        "version": version,
        "sha256": sha,
        "rows": published["dagster/row_count"],
        "materialization": bundle.materialization.storage_id,
        "check": original.id,
        "recorded_version": version_key in published or version_key in checked,
    }


def _compare(db, spec, raw, target):
    normalized = spec.normalized_sql_builder(Path(raw["path"]))
    silver = read_parquet(Path(target["path"]))
    counts = db.execute(f"""
        WITH a AS ({normalized}), b AS (SELECT * FROM {silver})
        SELECT (SELECT count(*) FROM a),
          (SELECT count(*) FROM (SELECT * FROM a EXCEPT ALL SELECT * FROM b)),
          (SELECT count(*) FROM (SELECT * FROM b EXCEPT ALL SELECT * FROM a))
    """).fetchone()
    if counts != (raw["rows"], 0, 0):
        raise ValueError(f"原始层与标准层不一致 {target['path']} {counts}")


def _inputs(root, db, instance, keys, live, originals):
    files, coverage = {}, {}
    days = defaultdict(list)
    for day, ds in keys:
        if day not in days["dc_index"]:
            days["dc_index"].append(day)
        days[ds].append(day)
    for ds, dates in days.items():
        spec = _SPECS[ds]
        asset = "silver_" + ds
        for day in dates:
            path = spec.silver_path_builder(root, day)
            bundle = live[asset, day]
            original = (
                _check(bundle, asset)
                if ds == "dc_index"
                else originals[TARGETS[day, ds][2]]
            )
            files[asset, day] = _file(
                db, path, spec.silver_schema, asset, bundle, original
            )
            if ds == "dc_daily" and quote_gap_codes(
                db, source_path=path, index_path=paths.silver_dc_index_path(root, day)
            ):
                raise ValueError(f"{day} 行情覆盖变化，停止并单独核实")
        result = batch_silver_dc_board_lake_readiness(
            connection=db,
            lake_root=root,
            dataset=ds,
            expected_trade_dates=dates,
            registered_trade_days=instance.get_dynamic_partitions(PARTITIONS[ds].name),
        )
        for day, status in result.statuses_by_trade_date.items():
            target = files[asset, day]
            if (
                not status.ready
                or status.summary["checked_row_count"] != target["rows"]
            ):
                raise ValueError(f"{day} {ds} 标准层复核未通过 {status.reason}")
            if ds == "dc_index":
                continue
            raw_asset = "raw_tushare_" + ds
            source = live[raw_asset, day]
            raw = _file(
                db,
                spec.raw_path_builder(root, day),
                spec.raw_schema,
                raw_asset,
                source,
                _check(source, raw_asset),
            )
            files[raw_asset, day] = raw
            _compare(db, spec, raw, target)
            coverage[day, ds] = quote_coverage_metadata(status.summary)
    _unchanged(files.values())
    return {
        key: {
            "day": key[0],
            "dataset": key[1],
            "raw": files["raw_tushare_" + key[1], key[0]],
            "silver": files["silver_" + key[1], key[0]],
            "index": files[INDEX, key[0]],
            "coverage": coverage[key],
        }
        for key in keys
    }


def _unchanged(files):
    for item in files:
        if stat_version(Path(item["path"])) != item["version"]:
            raise ValueError(f"复核期间文件变更 {item['path']}")


def _event(item, mat, confirmation):
    ds, day = item["dataset"], item["day"]
    asset = "silver_" + ds
    target = item["silver"]
    version = (
        {"audit_file_version": target["version"]}
        if ds == "dc_member"
        else {BOARD_CLASSIFICATION_FILE_VERSION: item["index"]["version"]}
    )
    return dg.AssetCheckEvaluation(
        asset_key=dg.AssetKey(asset),
        check_name=NAMES[asset][0],
        partition=day,
        passed=True,
        blocking=True,
        metadata=build_check_metadata(
            check_scope=CheckScope.RECONCILIATION,
            file_path=target["path"],
            checked_row_count=target["rows"],
            failed_row_count=0,
            extra_metadata={
                **item["coverage"],
                **version,
                "partition_key": day,
                "reason_code": "ready",
                "failed_rules": [],
                "failure_samples": [],
                "source_method": "dc_board_late_index_review",
                "original_check_execution": target["check"],
                "review_digest": digest(item),
                "batch_digest": confirmation,
                "file_sha256": target["sha256"],
                "index_materialization": item["index"]["materialization"],
                "raw_materialization": item["raw"]["materialization"],
            },
        ),
        target_materialization_data=AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
    )


def _classify(keys, live, occupied, originals, items):
    states = {}
    for key in keys:
        state = _state(key, live, occupied, originals)
        day, ds = key
        if state == "passed" and key in items:
            asset = "silver_" + ds
            record = _check(live[asset, day], asset)
            fields = metadata(record.evaluation)
            if fields.get("source_method") == "dc_board_late_index_review":
                if (
                    record.run_id
                    or fields["original_check_execution"] != TARGETS[key][2]
                    or fields["review_digest"] != digest(items[key])
                ):
                    raise ValueError(f"{key} 已补检查与本次输入不同")
                state = "verified"
        states[key] = state
    return states


def _report(states, items, start):
    return {
        "counts": dict(Counter(states.values())),
        "results": [
            {"day": d, "dataset": ds, "failed_check": TARGETS[d, ds][2], "state": state}
            for (d, ds), state in states.items()
        ],
        "confirmations": {
            batch: start
            + "-"
            + digest([start, *[v for (d, _), v in items.items() if _batch(d) == batch]])
            for batch in sorted({_batch(d) for d, _ in items})
        },
        "inputs": list(items.values()),
    }


def _review(instance, db, root, keys):
    live, occupied = _events(instance, keys)
    originals = _originals(instance, keys)
    states = _classify(keys, live, occupied, originals, {})
    if set(states.values()) - {"passed", "pending"}:
        return states, {}
    items = _inputs(root, db, instance, keys, live, originals)
    return _classify(keys, live, occupied, originals, items), items


def preview(instance, db, root):
    with instance.event_log_storage.index_connection() as con:
        start = str(con.scalar(sa.select(sa.func.max(Events.c.id))))
    return _report(*_review(instance, db, root, TARGETS), start)


def _check_recording(instance, live, keys, start, confirmation):
    # Postgres commits event_logs before asset_check_executions. Never send
    # again after an interruption between those commits.
    expected = sum(
        metadata(_check(live["silver_" + ds, day], "silver_" + ds).evaluation).get(
            "batch_digest"
        )
        == confirmation
        for day, ds in keys
    )
    query = (
        sa.select(sa.func.count())
        .select_from(Events)
        .where(
            Events.c.id > int(start),
            Events.c.run_id == "",
            Events.c.dagster_event_type == "ASSET_CHECK_EVALUATION",
            Events.c.event.contains(confirmation),
        )
    )
    with instance.event_log_storage.index_connection() as con:
        if con.scalar(query) != expected:
            raise ValueError("检查事件未完整登记，停止并核实原批次")


def _writers(instance, keys):
    scope = _scope(keys)
    active = dg.RunsFilter(
        statuses=[
            dg.DagsterRunStatus.QUEUED,
            dg.DagsterRunStatus.STARTING,
            dg.DagsterRunStatus.STARTED,
            dg.DagsterRunStatus.CANCELING,
        ]
    )
    for run in instance.get_runs(filters=active):
        for day, assets in scope.items():
            if run.tags.get("dagster/partition", day) != day:
                continue
            if any(
                k.to_user_string() in assets for k in run.asset_selection or ()
            ) or any(
                run.job_name in (asset + "_update_job", asset + "_repair_job")
                for asset in assets
            ):
                raise ValueError(f"{day} 存在写入运行 {run.run_id}")


def _assert_bound(items, live):
    for (day, ds), item in items.items():
        for field, asset in (
            ("silver", "silver_" + ds),
            ("raw", "raw_tushare_" + ds),
            ("index", INDEX),
        ):
            bundle = live[asset, day]
            if (
                not bundle.materialization
                or bundle.materialization.storage_id != item[field]["materialization"]
            ):
                raise ValueError(f"{asset} {day} 物化变化")
            if field != "silver" and _check(bundle, asset).id != item[field]["check"]:
                raise ValueError(f"{asset} {day} 上游检查变化")


def apply(instance, db, root, batch, confirmation):
    start = confirmation.partition("-")[0]
    keys = [k for k in TARGETS if _batch(k[0]) == batch]
    states, items = _review(instance, db, root, keys)
    if (
        not items
        or _report(states, items, start)["confirmations"][batch] != confirmation
    ):
        raise ValueError(f"预演范围或输入变化 {states}")
    _writers(instance, keys)
    live, occupied = _events(instance, keys)
    _assert_bound(items, live)
    if states != _classify(keys, live, occupied, _originals(instance, keys), items):
        raise ValueError("预演后检查发生变化")
    _check_recording(instance, live, keys, start, confirmation)
    written = 0
    for (day, ds), item in items.items():
        if states[day, ds] != "pending":
            continue
        _unchanged(item[k] for k in ("raw", "silver", "index"))
        mat = live["silver_" + ds, day].materialization
        instance.report_runless_asset_event(_event(item, mat, confirmation))
        written += 1
    live = scoped_evidence(instance, _scope(keys))
    _assert_bound(items, live)
    after = _classify(keys, live, set(), _originals(instance, keys), items)
    if any(
        state != ("passed" if states[k] == "passed" else "verified")
        for k, state in after.items()
    ):
        raise ValueError(f"补记读回不符 {after}")
    if batch == "pilot":
        for f in {
            v[k]["path"]: v[k]
            for v in items.values()
            for k in ("raw", "silver", "index")
        }.values():
            if _digest(Path(f["path"])) != f["sha256"]:
                raise ValueError("首批文件摘要变化")
    return {**_report(after, items, start), "written": written}


def verify(instance, db, root):
    report = preview(instance, db, root)
    if report["counts"] != {"verified": len(TARGETS)}:
        raise ValueError(f"仍有未核实的检查 {report['results']}")
    return report


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--storage", required=True, help="Existing local Postgres URL without password"
    )
    commands = parser.add_subparsers(dest="stage", required=True)
    commands.add_parser("preview")
    commands.add_parser("verify")
    write = commands.add_parser("apply")
    write.add_argument("--batch", choices=("pilot", "remaining"), required=True)
    write.add_argument("--confirm", required=True)
    return parser.parse_args(argv)


def main():
    args = parse()
    plan = SimpleNamespace(
        instance_home=storage._INSTANCE_HOME,
        storage_identity=dict.fromkeys(
            ("event", "run", "schedule"), storage._storage_identity(args.storage)
        ),
    )
    started = monotonic()
    with (
        storage.existing_event_instance(plan=plan) as instance,
        connect_configured_duckdb(temp_policy="existing_no_spill") as db,
    ):
        root = Path(paths.DEFAULT_LAKE_ROOT)
        if args.stage == "apply":
            report = apply(instance, db, root, args.batch, args.confirm)
        elif args.stage == "verify":
            report = verify(instance, db, root)
        else:
            report = preview(instance, db, root)
    print(
        json.dumps({**report, "elapsed_s": monotonic() - started}, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
