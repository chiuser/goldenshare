"""Plan both serving copies independently and retain per-date job evidence."""

from datetime import datetime
from time import sleep

import dagster as dg

from orchestrator.defs.asset_guards import market_breadth_lake_readiness as guards
from orchestrator.defs.assets import clickhouse_serving as serving
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_history_events as events

LOCAL = "ch_share_fact_market_breadth_daily"
PROD = "prod_ch_share_fact_market_breadth_daily"
JOBS = {
    LOCAL: "clickhouse_share_fact_market_breadth_update_job",
    PROD: "prod_clickhouse_share_fact_market_breadth_sync_job",
}
REFRESH = {
    LOCAL: "clickhouse_share_fact_market_breadth_check_refresh_job",
    PROD: "prod_clickhouse_share_fact_market_breadth_check_refresh_job",
}
CHECKS = {
    LOCAL: guards.CH_SHARE_FACT_MARKET_BREADTH_LAKE_CHECK_NAMES,
    PROD: guards.PROD_CH_SHARE_FACT_MARKET_BREADTH_LAKE_CHECK_NAMES,
}


def _expected(day, pair):
    row = serving._clickhouse_row_dict(
        serving._build_clickhouse_row(
            partition_key=day,
            breadth_row=pair[gold.BREADTH]["result"]["row"],
            distribution_row=pair[gold.DISTRIBUTION]["result"]["row"],
        )
    )
    del row["updated_at"]
    return row


def _proof(asset, day, bundle):
    mid = events.materialization_id(bundle)
    if not mid:
        return None
    for name in CHECKS[asset]:
        record = bundle.checks.get(name)
        if not record:
            return None
        e = record.evaluation
        if not (
            e.passed
            and e.blocking
            and e.partition == day
            and e.target_materialization_data
            and e.target_materialization_data.storage_id == mid
        ):
            return None
    return {"id": mid, "run": bundle.materialization.run_id}


def _row(day, rows):
    group = rows.get(day, [])
    if (
        len(group) > 1
        or group
        and (group[0]["trade_date"] != day or not group[0].get("updated_at"))
    ):
        raise ValueError(f"{day} ClickHouse 行数或日期错误")
    return group[0] if group else None


def row_matches(asset, target, expected, local=None):
    if not target or {k: v for k, v in target.items() if k != "updated_at"} != expected:
        return False
    return (
        asset == LOCAL
        or bool(local)
        and datetime.fromisoformat(target["updated_at"])
        >= datetime.fromisoformat(local["updated_at"])
    )


def classify(asset, target, expected, proof, local=None):
    if asset == PROD and not local:
        return "wait_local"
    if not row_matches(asset, target, expected, local):
        return "sync"
    return "verified" if proof else "evidence_pending"


def serving_evidence(instance, scope):
    from orchestrator.defs.daily_data_audit.evidence import (
        _load_scoped_partition_evidence,
    )

    # Daily local audit deliberately excludes Prod. Only these two jobs are in this scope.
    now = datetime.now(events.SHANGHAI)
    keys = {
        (dg.AssetKey(a).to_string(), d): events.AuditTarget(
            events.get_lake_asset_catalog_entry(a),
            d,
            events.date.fromisoformat(d),
            True,
            names,
            False,
            "日更",
        )
        for d, assets in scope.items()
        for a, names in assets.items()
    }
    return _load_scoped_partition_evidence(
        instance, keys, now.date(), now, require_unambiguous_checks=True
    )


def preview(instance, batch, items, clients, asset, *, batch_serving=False):
    confirmed, _, pairs = delivery.inspect(instance, batch, items)
    for day, pair in confirmed.items():
        for name, item in pair.items():
            path = batch.directory / day / name / "events.json"
            if (
                item["missing"]
                or not path.exists()
                or work.read_json(path)
                != dict(item, verified=True, checks=list(gold.CHECKS[name]))
            ):
                raise ValueError("两份 Gold 尚未登记验收")
    scope = (LOCAL,) if asset == LOCAL else (LOCAL, PROD)
    live = serving_evidence(instance, {d: {a: CHECKS[a] for a in scope} for d in items})
    rows = {
        a: serving.fetch_clickhouse_market_breadth_rows_for_partitions(
            clients[a], tuple(items)
        )
        for a in scope
    }
    result = {}
    for day, pair in pairs.items():
        expected = _expected(day, pair)
        source = {
            "gold": confirmed[day],
            "input": work.digest(items[day]),
            "expected": expected,
        }
        local = None
        if asset == PROD:
            base = _row(day, rows[LOCAL])
            proof = _proof(LOCAL, day, live[LOCAL, day])
            if classify(LOCAL, base, expected, proof) == "verified":
                local = base
                source.update(local=local, proof=proof)
        target = _row(day, rows[asset])
        proof = _proof(asset, day, live[asset, day])
        action = classify(asset, target, expected, proof, local)
        extra = {}
        if batch_serving:
            extra["previous"] = events.materialization_id(live[asset, day])
            source["versions"] = {r["target"]: r["after"] for r in pair.values()}
        job = JOBS[asset]
        if batch.monthly:
            bundle = live[asset, day]
            if proof:
                extra["check_runs"] = sorted(
                    {rec.run_id for rec in bundle.checks.values()}
                )
            elif (
                action == "evidence_pending"
                and bundle.materialization
                and all(rec.evaluation.passed for rec in bundle.checks.values())
            ):
                action, job = "check", REFRESH[asset]
                extra["refresh_target"] = bundle.materialization.storage_id
        result[day] = {
            "operation": batch.operation,
            "asset": asset,
            "day": day,
            "job": job,
            **extra,
            "table": serving.CLICKHOUSE_MARKET_BREADTH_TABLE,
            "source": source,
            "before": target,
            "proof": proof,
            "action": action,
        }
    return result


def _find(instance, job, tags):
    runs = instance.get_runs(filters=dg.RunsFilter(job_name=job, tags=tags), limit=2)
    if len(runs) > 1:
        raise ValueError("一个提交意图对应多个运行")
    return runs[0] if runs else None


def partition_submitter(instance, asset):
    """Resolve the original jobs once for a serial month, including check-only runs."""
    from orchestrator.defs import resources
    from orchestrator.defs.checks import (
        clickhouse_serving_checks as local_checks,
    )
    from orchestrator.defs.checks import (
        prod_clickhouse_serving_checks as prod_checks,
    )
    from orchestrator.defs.jobs import (
        clickhouse_share_fact_market_breadth_update as local_jobs,
    )
    from orchestrator.defs.jobs import (
        prod_clickhouse_share_fact_market_breadth_sync as prod_jobs,
    )

    jobs, checks = (
        (local_jobs, local_checks) if asset == LOCAL else (prod_jobs, prod_checks)
    )
    defs = dg.Definitions.merge(
        resources.defs,
        dg.Definitions(
            assets=[getattr(serving, asset)],
            asset_checks=[getattr(checks, name) for name in CHECKS[asset]],
            jobs=[getattr(jobs, name) for name in (JOBS[asset], REFRESH[asset])],
        ),
    )
    resolved = {}

    def submit(job, tags):
        if job not in resolved:
            resolved[job] = defs.resolve_job_def(job)
        result = resolved[job].execute_in_process(
            instance=instance,
            partition_key=tags["dagster/partition"],
            tags=tags,
            raise_on_error=False,
        )
        # advance() reconciles the persisted run, checks and table even on failure.
        return result.run_id

    return submit


def advance(instance, submit, batch, item, confirmation, cancel):
    """Re-read preview for exactly one day immediately before this call under the writer lock."""
    work.require_confirmation(item, confirmation)
    day, asset = item["day"], item["asset"]
    path = batch.directory / day / asset / "sync.json"
    state = work.read_json(path) if path.exists() else {}
    if state and state["source"] != item["source"]:
        raise ValueError("上游版本已改变")
    if state.get("status") == "verified":
        if (
            item["action"] != "verified"
            or item["before"] != state["after"]
            or item["proof"] != state["proof"]
        ):
            raise ValueError("已验收结果变化")
        return state
    if state and state["status"] != "retry":
        run = _find(instance, state["job"], state["tags"])
        if not run or state.get("run_id") not in (None, run.run_id):
            raise ValueError("提交结果不确定，禁止重复提交")
        state["run_id"] = run.run_id
        if not run.is_finished:
            state["status"] = "running"
        elif (
            item["action"] == "verified"
            and (
                item["proof"]["run"] == run.run_id
                if state["job"] == JOBS[asset]
                else item["proof"]["id"] == state["refresh_target"]
                and item.get("check_runs") == [run.run_id]
                and item["before"] == state["before"]
            )
            and run.status == dg.DagsterRunStatus.SUCCESS
        ):
            state.update(status="verified", after=item["before"], proof=item["proof"])
        elif (
            item["action"] == "sync"
            and run.status
            in (dg.DagsterRunStatus.FAILURE, dg.DagsterRunStatus.CANCELED)
            and item["before"] in (None, state["before"])
        ):
            state.update(status="retry", retry_from=item["before"])
        elif item["action"] in ("verified", "evidence_pending", "check"):
            state["status"] = "evidence_pending"
        else:
            raise ValueError("运行结果与读回不符，禁止覆盖")
        work.checkpoint(path, state)
        return state
    if item["action"] not in ("sync", "check"):
        result = dict(item, status=item["action"])
        if item["action"] == "verified":
            result.update(after=item["before"], equivalent=True)
            work.checkpoint(path, result)
        return result
    if state and state["retry_from"] != item["before"]:
        raise ValueError("失败后的目标改变")
    attempt = state.get("attempt", 0) + 1
    tags = {
        "dagster/partition": day,
        "repair/operation": batch.operation,
        "repair/input": work.digest(item["source"]),
        "repair/attempt": str(attempt),
    }
    cancel()
    if item["action"] == "check":
        tags["repair/target"] = str(item["refresh_target"])
    if _find(instance, item["job"], tags):
        raise ValueError("对应运行已存在，需核实回执")
    state = dict(item, status="submitting", tags=tags, attempt=attempt)
    work.checkpoint(path, state)
    run_id = submit(item["job"], tags)
    state.update(status="running", run_id=run_id)
    work.checkpoint(path, state)
    cancel()
    return state


def month_view(instance, batch, items, clients, asset, *, batch_serving=False):
    pending, done = {}, {}
    for day, entry in items.items():
        path = batch.directory / day / asset / "sync.json"
        saved = work.read_json(path) if path.exists() else {}
        if saved.get("status") == "verified" and saved["source"][
            "input"
        ] == work.digest(entry):
            done[day] = {"action": "complete", "receipt": work.digest(saved)}
        else:
            pending[day] = entry
    options = {"batch_serving": True} if batch_serving else {}
    fresh = (
        preview(instance, batch, pending, clients, asset, **options) if pending else {}
    )
    return {d: done[d] if d in done else fresh[d] for d in items}


def advance_month(
    instance, submit, batch, items, clients, asset, view, confirm, cancel, report
):
    work.require_confirmation(view, confirm)

    def one(day):
        approved = view[day]
        if approved["action"] == "complete":
            return {"skipped": True}

        def read_day():
            return preview(instance, batch, {day: items[day]}, clients, asset)[day]

        current = read_day()
        result = advance(
            instance, submit, batch, current, work.digest(approved), cancel
        )
        if result["status"] == "running":
            run_id = result["run_id"]
            report({"stage": asset, "date": day, "run_id": run_id, "status": "running"})
            while True:
                cancel()
                run = instance.get_run_by_id(run_id)
                if run is None:
                    raise ValueError("已提交的运行状态不明")
                if run.is_finished:
                    break
                sleep(1)
            current = read_day()
            result = advance(
                instance, submit, batch, current, work.digest(current), cancel
            )
        report(
            {
                "stage": asset,
                "date": day,
                "status": result["status"],
                "run_id": result.get("run_id"),
            }
        )
        return {
            "rows": int(result["status"] == "verified"),
            "pending": int(result["status"] != "verified"),
        }

    return work.run_units(asset, view, one, cancel, report)
