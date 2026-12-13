"""Offline monthly ClickHouse writes with partition-bound readback and evidence."""

from datetime import date, datetime

import dagster as dg

from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_clickhouse as ch
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.run_contracts.metadata import CheckScope

SCOPES = {
    ch.LOCAL: (CheckScope.ROW_COUNT, CheckScope.RECONCILIATION),
    ch.PROD: (
        CheckScope.ROW_COUNT,
        CheckScope.PARTITION_ALIGNMENT,
        CheckScope.RECONCILIATION,
        CheckScope.FRESHNESS,
    ),
}


def _intent(item):
    source = item["source"]
    if item["asset"] == ch.PROD:
        row = source["local"]
    else:
        stamp = datetime.now(ch.serving.CN_A_TIMEZONE).replace(
            tzinfo=None, microsecond=0
        )
        row = dict(source["expected"], updated_at=stamp.isoformat(sep=" "))
    return {
        "previous": item["previous"],
        "before": item["before"],
        "input": work.digest(source),
        "row": row,
        "sha256": work.digest(row),
    }


def _values(row):
    typed = dict(
        row,
        trade_date=date.fromisoformat(row["trade_date"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )
    return tuple(typed[k] for k in ch.serving.CLICKHOUSE_MARKET_BREADTH_COLUMNS)


def preview(instance, batch, items, clients, asset):
    view = ch.month_view(instance, batch, items, clients, asset, batch_serving=True)
    writes = {}
    for day, item in view.items():
        if item["action"] == "complete":
            continue
        folder = batch.directory / day / asset
        prior = folder / "prior.json"
        item["batch_serving"] = True
        if (folder / "sync.json").exists():
            raise ValueError("原逐日任务未验收，须先按原方式恢复")
        if prior.exists():
            intent = work.read_json(prior)
            if intent["input"] != work.digest(item["source"]) or intent[
                "sha256"
            ] != work.digest(intent["row"]):
                raise ValueError("批量同步的来源或目标已变化")
            item["intent"] = work.digest(intent)
            if item["before"] == intent["row"]:
                item["action"] = "register"
                continue
            if (
                item["previous"] != intent["previous"]
                or item["before"] not in (None, intent["before"])
                or (folder / "events.json").exists()
            ):
                raise ValueError("已有同步意图与目标状态冲突")
            item["action"] = "sync"
        if item["action"] == "sync":
            writes[day] = {asset: item}
    delivery.mark_conflicts(instance, writes, ch.CHECKS)
    return view


def _event(day, asset, record, name, mat):
    local = asset == ch.LOCAL
    table = ch.serving.CLICKHOUSE_MARKET_BREADTH_TABLE
    uri = f"clickhouse://{'' if local else 'prod/'}{table}?trade_date={day}"
    extra = {
        "partition_key": day,
        "history_receipt": work.digest(record),
        "clickhouse_table": table,
        "row_sha256": record["sha256"],
        "input_digest": record["result"]["input"],
    }
    key = dg.AssetKey(asset)
    if name == delivery.MATERIALIZE:
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=events.build_materialization_metadata(
                uri=uri,
                row_count=1,
                observed_columns=ch.serving.CLICKHOUSE_MARKET_BREADTH_COLUMNS,
                extra_metadata=dict(
                    extra,
                    replace_mode="sync_delete_then_insert",
                    lightweight_deletes_sync=1,
                    **ch.serving._serving_materialization_metadata(
                        partition_key=day,
                        target_system="local_clickhouse"
                        if local
                        else "prod_clickhouse",
                        source_summary={
                            "source_assets": list(ch.gold.CHECKS)
                            if local
                            else [ch.LOCAL]
                        },
                    ),
                ),
            ),
        )
    return events.AssetCheckEvaluation(
        asset_key=key,
        partition=day,
        check_name=name,
        blocking=True,
        passed=True,
        target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id,
            run_id=mat.run_id,
            timestamp=mat.timestamp,
        ),
        metadata=events.build_check_metadata(
            check_scope=SCOPES[asset][ch.CHECKS[asset].index(name)],
            checked_row_count=1,
            failed_row_count=0,
            extra_metadata=extra,
        ),
    )


def _verify_sources(record):
    work.unchanged(record["sources"])


def advance(instance, batch, clients, asset, view, confirmation, cancel, report):
    """Use the confirmed preview freshly read under the existing monthly writer lock."""
    work.require_confirmation(view, confirmation)
    if any(
        v.get("blocked")
        or v["action"] not in ("sync", "register", "complete", "verified")
        for v in view.values()
    ):
        raise ValueError("批量同步存在冲突、缺少本机证据或需要原作业补检")

    def folder(day, key):
        return batch.directory / day / key

    pending = {}
    rows = {}
    for day, item in view.items():
        if item["action"] in ("complete", "verified"):
            continue
        cancel()
        work.unchanged(item["source"]["versions"])
        path = folder(day, asset) / "prior.json"
        if "intent" in item:
            intent = work.read_json(path)
            work.require_confirmation(intent, item["intent"])
        else:
            intent = _intent(item)
            work.checkpoint(path, intent)
        pending[day] = intent
        if item["action"] == "sync":
            rows[day] = [_values(intent["row"])]

    if rows:
        cancel()
        ch.serving._replace_clickhouse_partitions(clients[asset], rows, tuple(rows))

    records = {}
    if pending:
        actual = ch.serving.fetch_clickhouse_market_breadth_rows_for_partitions(
            clients[asset], tuple(pending)
        )
        for day, intent in pending.items():
            source = view[day]["source"]
            row = ch._row(day, actual)
            if row != intent["row"] or not ch.row_matches(
                asset, row, source["expected"], source.get("local")
            ):
                raise ValueError(f"{day} 批量写入后实表与来源不符")
            records[day] = {
                asset: {
                    "result": {"input": intent["input"]},
                    "after": row,
                    "sources": source["versions"],
                    "sha256": work.digest(row),
                    "status": "written",
                }
            }

        def inspect():
            return delivery.inspect_records(
                instance,
                records,
                ch.CHECKS,
                folder,
                monthly=True,
                load_evidence=ch.serving_evidence,
            )

        first = inspect()
        if any(p[asset].get("blocked") for p in first[0].values()):
            raise ValueError("批量写入后发现检查登记冲突")
        initial = [first]
        confirmed = delivery.register_records(
            instance,
            ch.CHECKS,
            lambda: initial.pop() if initial else inspect(),
            folder,
            _event,
            work.digest(first[0]),
            cancel,
            report,
            load_evidence=ch.serving_evidence,
            verify_target=_verify_sources,
        )

    def finish(day):
        item = view[day]
        if item["action"] == "complete":
            return {"skipped": True}
        if item["action"] == "verified":
            ch.advance(instance, None, batch, item, work.digest(item), cancel)
            return {"skipped": True}
        evidence = confirmed[day][asset]
        if (
            evidence.get("blocked")
            or evidence["missing"]
            or not evidence["current"]
            or set(evidence["check_ids"]) != set(ch.CHECKS[asset])
        ):
            raise ValueError("检查未完成登记")
        receipt = {
            "status": "verified",
            "source": item["source"],
            "action": "batch_sync",
            "day": day,
            "asset": asset,
            "operation": batch.operation,
            "table": item["table"],
            "before": pending[day]["before"],
            "after": records[day][asset]["after"],
            "proof": {"id": evidence["current"], "check_ids": evidence["check_ids"]},
            "receipt": evidence["receipt"],
        }
        work.checkpoint(folder(day, asset) / "sync.json", receipt)
        return {"rows": 1}

    return work.run_units(asset, view, finish, cancel, report)
