"""Offline corrections for already published minute files. Keep original receipts intact."""

from functools import lru_cache
from pathlib import Path

import dagster as dg

from orchestrator.defs import paths, resources
from orchestrator.defs.assets import stk_mins
from orchestrator.defs.assets.wealth_market_turnover import gold_wealth_market_turnover
from orchestrator.defs.assets.wealth_market_turnover_prod_core import (
    prod_core_wealth_market_turnover,
)
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minute_release as release
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_downstream_turnover as turnover
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.checks import stk_mins_checks as rules
from orchestrator.defs.checks.wealth_market_turnover_checks import (
    gold_wealth_market_turnover_integrity_check,
)
from orchestrator.defs.jobs.gold_wealth_market_turnover_update import (
    gold_wealth_market_turnover_update_job,
)
from orchestrator.defs.jobs.stock_mins_raw_update import (
    stock_mins_raw_update_from_prod_job,
)
from orchestrator.defs.jobs.stock_mins_silver_update import stock_mins_silver_update_job

FIRST = "2025-12-29"
DAYS = (
    "2025-12-29",
    "2025-12-30",
    "2025-12-31",
    *(
        f"2026-01-{n:02d}"
        for n in (5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 19, 20, 21, 22, 23, 26, 27, 28, 29)
    ),
)
TARGETS = {
    **dict.fromkeys(DAYS, ("300029.SZ", 1)),
    "2017-11-27": ("300727.SZ", 60),
    "2021-08-23": ("001212.SZ", 1),
}
GOLD = turnover.ASSET


def checks(asset):
    return (
        turnover.CHECKS[GOLD]
        if asset == GOLD
        else release.NAMES[asset.split("_", 1)[0]]
    )


def before(instance, batch, day, entry):
    """Verify original receipts and materializations once, before the first change."""
    _code, freq = TARGETS[day]
    root = batch.directory / day
    prior = {}
    for f in turnover.FREQS if day in DAYS else [freq]:
        parent = root / "minutes" / str(f)
        pointer = work.read_json(parent / "latest.json")
        folder = parent / pointer["input"]
        result = work.read_json(folder / "result.json")
        work.require_confirmation(result, pointer["digest"])
        if (
            result["day"] != day
            or result["freq"] != f
            or result["input"] != pointer["input"]
        ):
            raise ValueError("旧候选归属不符")
        if f != freq and (
            result["normalization"]["recomputed_row_count"]
            or result["normalization"]["missing_source_fallback_row_count"]
        ):
            raise ValueError("其他周期依赖一分钟修正，需单独核实")
        for layer in ("raw", "silver") if f == freq else ("silver",):
            asset = release._asset(layer, f)
            prior[asset] = folder / layer
    if day in DAYS:
        prior[GOLD] = root / GOLD
    live = delivery.scoped_evidence(
        instance, {day: {a: checks(a) for a in prior} | {events.ASSET: events.CHECKS}}
    )
    if events.materialization_id(live[events.ASSET, day]) != entry["daily_id"]:
        raise ValueError("股票日线物化已变化")
    verified = {}
    for asset, path in prior.items():
        state = work.read_json(path / "file.json")
        event = work.read_json(path / "events.json")
        if (
            not event.get("verified")
            or event["missing"]
            or event["receipt"] != work.digest(state)
            or not event["current"]
            or delivery.current_proof(
                live[asset, day], day, state["after"], checks(asset), state["sha256"]
            )
            != event["current"]
            or {n: live[asset, day].checks[n].id for n in checks(asset)}
            != event["check_ids"]
        ):
            raise ValueError(f"{day} {asset} 旧物化、文件或检查已变化")
        verified[asset] = {
            "id": event["current"],
            "target": state["target"],
            "version": state["after"],
            "receipt": event["receipt"],
        }
    work.unchanged({v["target"]: v["version"] for v in verified.values()})
    return verified, live


def approve(day, r):
    code, freq = TARGETS[day]
    cov = r["coverage"]
    frozen = set(r["frozen"])
    if (
        r["day"] != day
        or r["freq"] != freq
        or r["status"] != "candidate"
        or r["pending"]
        or r["conflicts"]
        or r["missing"]
        or r["excluded_post_close"]
        or r["required"] != r["added"]
        or set(r["added"]) != {code}
        or set(r.get("raw_added", {})) - {code}
        or r["rows"] != len(r["added"][code])
        or not r["rows"]
        or not frozen <= work.FROZEN
        or code in work.FROZEN
        or r["normalization"]["missing_source_fallback_row_count"]
        or r["normalization"]["recomputed_row_count"]
        or cov["extra_count"]
        or cov["missing_count"] != len(frozen)
        or {v["ts_code"] for v in cov["samples"] if v["change"] == "missing"} != frozen
        or cov["actual_count"] != r["old"] + r["rows"]
        or cov["actual_count"]
        != cov["actual_code_count"] * len(minutes.source.expected_clocks(freq))
    ):
        raise ValueError(f"{day} 更正范围或盘中覆盖不符")
    if "raw" in r["candidates"] and r["raw_checks"]["rows"] != r["raw_old"] + len(
        r["raw_added"][code]
    ):
        raise ValueError("Raw 增量不符")
    return {"raw": len(r.get("raw_added", {}).get(code, [])), "silver": r["rows"]}


def prepare(db, instance, batch, day, entry, cache, cancel):
    code, freq = TARGETS[day]
    pages = cache.units[day, freq]
    if any(p["source"] != code or p["freq"] != freq for p in pages):
        raise ValueError("未批准的来源")
    parent = batch.directory / day / "correction"
    request = {
        "day": day,
        "code": code,
        "freq": freq,
        "pages": pages,
        "entry": work.digest(entry),
    }
    manifest = parent / "review.json"
    if manifest.exists():
        review = work.read_json(manifest)
        if review["request"] != request:
            raise ValueError("更正清单已变化")
        return review
    prior, live = before(instance, batch, day, entry)
    scope = work.digest([request, prior])
    root = parent / scope
    unit = minutes.MinuteDay(db, batch, day, entry, cache=cache, correction_code=code)
    unit.directory = root
    r = unit.build(freq, cancel, pages=pages)
    if r["status"] != "candidate":
        raise ValueError(f"{day} 来源不完整 {r['status']} {r['pending']}")
    r.pop("skipped", None)
    delta = approve(day, r)
    sources = {**r["versions"], **r["snapshots"]}
    sources_by_layer = {}
    for layer, candidate in r["candidates"].items():
        asset = release._asset(layer, freq)
        if sources.pop(prior[asset]["target"]) != prior[asset]["version"]:
            raise ValueError("分钟目标版本变化")
        sources.pop(candidate)
    for layer, candidate in r["candidates"].items():
        a = release._asset(layer, freq)
        data = {
            "input": scope,
            "layer": layer,
            "freq": freq,
            "daily_id": entry["daily_id"],
            "checks": dict.fromkeys(checks(a), 0),
        }
        if layer == "raw":
            data["rows"] = r["raw_checks"]["rows"]
            cov = release._raw_coverage(
                live[a, day], prior[a]["version"], r["raw_comparison"]
            )
            if cov:
                data["coverage"] = cov
        else:
            data.update(rows=r["old"] + r["rows"], coverage=r["coverage"])
        state = work.seal_candidate(
            Path(candidate).parent,
            prior[a]["target"],
            sources,
            prior[a]["version"],
            data,
        )
        if state["sha256"] != r[layer + "_sha256"]:
            raise ValueError("候选文件摘要变化")
        sources_by_layer[a] = {
            "folder": str(Path(candidate).parent),
            "sha": state["sha256"],
            "rows": data["rows"],
            "bytes": state["candidate_identity"][2],
        }
    source = turnover._inputs(batch, day, entry) if day in DAYS else None
    review = {
        "request": request,
        "scope": scope,
        "prior": prior,
        "delta": delta,
        "assets": sources_by_layer,
        "source": source,
    }
    work.checkpoint(manifest, review)
    return review


@lru_cache
def check_job(asset):
    if asset == GOLD:
        assets = [gold_wealth_market_turnover, prod_core_wealth_market_turnover]
        definitions = [gold_wealth_market_turnover_integrity_check]
        job = gold_wealth_market_turnover_update_job
    elif asset.startswith("raw_"):
        assets = stk_mins.RAW_STK_MINS_ASSETS
        definitions = rules.RAW_STK_MINS_CHECK_DEFINITIONS
        job = stock_mins_raw_update_from_prod_job
    else:
        assets = stk_mins.SILVER_STK_MINS_ASSETS
        definitions = rules.SILVER_STK_MINS_CHECK_DEFINITIONS
        job = stock_mins_silver_update_job
    defs = dg.Definitions.merge(
        resources.defs,
        dg.Definitions(assets=assets, asset_checks=definitions, jobs=[job]),
    )
    keys = {dg.AssetCheckKey(dg.AssetKey(asset), name) for name in checks(asset)}
    subset = defs.resolve_job_def(job.name).get_subset(
        asset_selection=set(), asset_check_selection=keys
    )
    if subset.asset_layer.executable_asset_keys or len(subset.nodes) != len(keys):
        raise ValueError("检查子集含额外步骤")
    return subset


def latest(instance, day, asset):
    return instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey(asset), asset_partitions=[day]),
        limit=1,
    ).records[0]


def register(instance, batch, day, asset, folder, state, prior, cancel):
    receipt = work.digest(state)
    path = folder / "events.json"
    saved = work.read_json(path) if path.exists() else {}
    if saved and saved["receipt"] != receipt:
        raise ValueError("登记对应另一文件")
    mat = latest(instance, day, asset)
    if mat.storage_id == prior:
        if saved:
            raise ValueError("物化发送状态未确认")
        cancel()
        work.checkpoint(
            path, {"receipt": receipt, "previous": prior, "intent": "materialize"}
        )
        make = turnover._event if asset == GOLD else release._event
        instance.report_runless_asset_event(
            make(day, asset, state, delivery.MATERIALIZE, None)
        )
        mat = latest(instance, day, asset)
    if (
        mat.storage_id == prior
        or events.metadata(mat.asset_materialization).get("history_receipt") != receipt
    ):
        raise ValueError("物化已被其他版本占用")
    tags = {
        "repair/operation": batch.operation,
        "repair/receipt": receipt,
        "repair/target": str(mat.storage_id),
    }
    job = check_job(asset)
    runs = instance.get_runs(filters=dg.RunsFilter(tags=tags))
    if not runs:
        if saved.get("intent") == "check" or saved.get("verified"):
            raise ValueError("检查运行状态未确认")
        cancel()
        work.checkpoint(
            path, {"receipt": receipt, "current": mat.storage_id, "intent": "check"}
        )
        run = job.execute_in_process(instance=instance, partition_key=day, tags=tags)
        if not run.success or run.get_asset_materialization_events():
            raise ValueError("原生检查运行异常")
        run_id = run.run_id
    else:
        if (
            len(runs) != 1
            or runs[0].status != dg.DagsterRunStatus.SUCCESS
            or runs[0].job_name != job.name
            or runs[0].tags.get("dagster/partition") != day
        ):
            raise ValueError("检查运行冲突或未成功")
        run_id = runs[0].run_id
    bundle = delivery.scoped_evidence(instance, {day: {asset: checks(asset)}})[
        asset, day
    ]
    if delivery.current_proof(
        bundle, day, state["after"], checks(asset)
    ) != mat.storage_id or any(
        bundle.checks[n].run_id != run_id for n in checks(asset)
    ):
        raise ValueError("原生检查没有绑定指定运行及当日新物化")
    verified = {
        "receipt": receipt,
        "current": mat.storage_id,
        "previous": prior,
        "run": run_id,
        "verified": True,
        "check_ids": {n: bundle.checks[n].id for n in checks(asset)},
    }
    work.checkpoint(path, verified)
    return verified


def publish(instance, batch, day, asset, folder, expected, prior, cancel):
    path = folder / "file.json"
    state = work.read_json(path)
    if (
        state["target"] != prior["target"]
        or state["before"] != prior["version"]
        or state["sha256"] != expected
    ):
        raise ValueError("文件不属于已确认清单")
    with work.io._writer_lock(
        batch.staging / "stock_daily_downstream" / "locks" / asset / day
    ):
        if (
            state["status"] in ("validated", "promoting")
            and latest(instance, day, asset).storage_id != prior["id"]
        ):
            raise ValueError("发布前物化冲突")
        work.unchanged(state["sources"])
        state = work.promote(
            folder, Path(state["target"]), state["result"]["input"], cancel
        )
        if state["status"] == "equivalent":
            return state, {"current": prior["id"]}
        proof = folder / "events.json"
        if proof.exists():
            saved = work.read_json(proof)
            if (
                saved.get("verified")
                and saved["receipt"] == work.digest(state)
                and saved["current"] == latest(instance, day, asset).storage_id
            ):
                return state, saved
        return state, register(
            instance, batch, day, asset, folder, state, prior["id"], cancel
        )


def bind_silver(batch, day, freq, folder, raw):
    path = folder / "file.json"
    state = work.read_json(path)
    if "audit_input_versions" in state["result"]:
        return
    deps = {
        events.ASSET: paths.silver_stock_daily_path(batch.lake, day),
        "silver_stock_identity_map": paths.silver_stock_identity_map_path(batch.lake),
        "silver_stock_suspend_daily": paths.silver_stock_suspend_daily_path(
            batch.lake, day
        ),
        **{
            release._asset("raw", f): paths.raw_stk_mins_path(batch.lake, f, day)
            for f in {1, freq}
        },
    }
    sources = state["sources"]
    sources[raw["target"]] = raw["version"]
    if freq != 1:
        one = deps["raw_stk_mins_1m"]
        sources[str(one)] = work.files.required_version(one)
    work.unchanged(sources)
    state["result"]["audit_input_versions"] = {
        k: minutes.version_string(sources[str(v)]) for k, v in deps.items()
    }
    work.checkpoint(path, state)


def deliver(db, instance, batch, review, confirmation, cancel, report):
    work.require_confirmation(review, confirmation)
    day = review["request"]["day"]
    code, freq = TARGETS[day]
    if (code, freq) != (review["request"]["code"], review["request"]["freq"]):
        raise ValueError("未批准的交易日、代码或频率")
    root = batch.directory / day / "correction" / review["scope"]
    prior = review["prior"]
    records = {}
    raw = prior[release._asset("raw", freq)]
    for layer in ("raw", "silver"):
        cancel()
        a = release._asset(layer, freq)
        if a not in review["assets"]:
            continue
        plan = review["assets"][a]
        folder = Path(plan["folder"])
        if layer == "silver":
            bind_silver(batch, day, freq, folder, raw)
        state, proof = publish(
            instance, batch, day, a, folder, plan["sha"], prior[a], cancel
        )
        records[a] = proof
        report(day, a, proof["current"])
        if layer == "raw":
            raw = {"target": state["target"], "version": state["after"]}
        else:
            silver = state
    if day in DAYS:
        cancel()
        folder = root / GOLD
        path = folder / "file.json"
        a = release._asset("silver", freq)
        source = work.read_json(batch.directory / day / "correction" / "review.json")[
            "source"
        ]
        source["versions"][silver["target"]] = silver["after"]
        source["ids"][a] = records[a]["current"]
        data = silver["result"]
        source["counts"][str(freq)] = [
            data["rows"],
            data["coverage"]["actual_code_count"],
        ]
        work.unchanged(source["versions"])
        current = delivery.scoped_evidence(
            instance, {day: {k: () for k in source["ids"]}}
        )
        if any(
            events.materialization_id(current[k, day]) != mid
            for k, mid in source["ids"].items()
        ):
            raise ValueError("成交额计算输入已有新物化")
        if not path.exists():
            turnover.build(
                db, batch, day, source, prior[GOLD]["version"], cancel, directory=folder
            )
        state = work.read_json(path)
        data = state["result"]
        if data["input"] != work.digest(source) or data["changed"] not in ([], [1]):
            raise ValueError("成交额变化超出一分钟范围")
        report(day, "turnover", data["changed"], data["summary"]["1"], state["sha256"])
        state, proof = publish(
            instance, batch, day, GOLD, folder, state["sha256"], prior[GOLD], cancel
        )
        records[GOLD] = proof
        prod_path = folder / "prod.json"
        if not prod_path.exists() or work.read_json(prod_path)["status"] != "verified":
            resource = turnover.ProdPostgresWriteResource()
            with resource.connect_readonly() as cx:
                action = turnover._current_state(turnover._read(cx, day), data)
            decision = {
                "action": action,
                "materialization": proof["current"],
                "receipt": work.digest(state),
                "before": data["before_hash"],
                "target": data["after_hash"],
            }
            report(day, "production", action, decision["before"], decision["target"])
            turnover._sync(resource, db, day, state, prod_path, decision, cancel)
        prod = work.read_json(prod_path)
        if (
            prod["status"] != "verified"
            or prod["rows"] != 5
            or prod["receipt"] != work.digest(state)
        ):
            raise ValueError("生产成交额读回未完成")
    return records


EXTERNAL = {
    "2017-11-27": ("300727.SZ", 60),
    "2021-08-23": ("001212.SZ", 1),
    "2023-03-14": ("832802.BJ", 1),
}


def single_page(cache, day, provider, cancel):
    """One approved request per day. An unresolved intent cannot trigger a second send."""
    code, freq = EXTERNAL[day]
    params = {
        "ts_code": code,
        "freq": f"{freq}min",
        "start_date": day + " 09:00:00",
        "end_date": day + " 19:00:00",
        "limit": minutes.recovery.BUDGET["page_limit"],
        "offset": 0,
    }
    fields = minutes.recovery.COLUMNS
    failed = None
    if day == "2023-03-14":
        old = work.digest({"night": params, "fields": fields})[:24]
        failed = cache.state("night-errors", old)
        if (
            cache.state("night-started", old)["request"] != params
            or failed["task"] != [1, "920802.BJ", code, [day]]
            or failed["error"] != "TushareResponseError"
        ):
            raise ValueError("原失败请求不匹配")
    key = work.digest([params, fields, failed, "correction-25"])[:24]
    path = cache.root / "responses" / key / "response.json"
    page = cache.state("pages", key)
    if path.exists():
        saved = work.read_json(path)
        if (
            saved["request"] != params
            or saved["plan_hash"] != cache.hash
            or tuple(saved["observed_columns"]) != fields
        ):
            raise ValueError("响应与获准请求不符")
        rows = saved["rows"]
    else:
        if cache.state("correction-started", key):
            raise ValueError("取源已发出且无有效响应，禁止重发")
        cancel()
        cache.checkpoint("correction-started", key, request=params, previous=failed)
        response = provider.call("stk_mins", params, fields)
        if tuple(response.columns) != fields:
            raise ValueError("响应字段错误")
        rows = response.rows
    if not page:
        minutes.source.write_page(cache, key, params, rows, observed_columns=fields)
        page = cache.state("pages", key)
    clocks = sorted(row["trade_time"][11:] for row in rows)
    expected = sorted(minutes.source.expected_clocks(freq))
    tail = minutes._pilot_tail_clocks(freq) if code.endswith(".BJ") else []
    if (
        [k for k in clocks if k <= "15:00:00"] != expected
        or not set(clocks) <= set(expected + list(tail))
        or any(
            t["ts_code"] != code
            or t["trade_time"][:10] != day
            or str(t["freq"]) not in (str(freq), params["freq"])
            for t in rows
        )
    ):
        raise ValueError("原生来源时点不全或范围不符")
    return {
        "source": code,
        "freq": freq,
        "path": page["path"],
        "sha256": page["sha256"],
        "rows": len(rows),
    }, rows
