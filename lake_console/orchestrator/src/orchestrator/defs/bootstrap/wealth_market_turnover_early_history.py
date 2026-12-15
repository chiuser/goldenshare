"""Receipt-based early turnover rebuild. Never launch a job or access serving data."""

import hashlib
from dataclasses import replace
from pathlib import Path
from shutil import disk_usage

from orchestrator.defs import paths
from orchestrator.defs import wealth_market_turnover_contract as wmt
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_turnover as turnover
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.duckdb_sql import copy_query_to_parquet
from orchestrator.defs.partitions import cn_a_stock_mins_silver_trade_days

ASSET = turnover.ASSET
CHECKS = turnover.CHECKS
SILVER = {
    f"silver_stk_mins_{f}m": turnover.minutes.SILVER_STK_MINS_CHECK_NAMES
    for f in turnover.FREQS
}
RULE = "early-turnover-v1"
SCOPE_SHA = "54b641aa599f4b84909b5fcf286a3edb78ff2606854a0ab86382cf934a80ab88"
AUGUST = (
    Path("cn_a_minute_gold_p12_prerequisite_silver30")
    / ("0b3561bb47167abbae49e960ec7aafda4a94013628c980c33c71b546747ed86a")
    / "affected-code-dates.parquet"
)


def open_month(root, staging, storage, dates, plan):
    if (
        not dates
        or len({d[:7] for d in dates}) != 1
        or any(
            not wmt.EARLY_TURNOVER_START <= d <= wmt.EARLY_TURNOVER_END for d in dates
        )
    ):
        raise ValueError("仅接受同一月的早期交易日")
    month = dates[0][:7].replace("-", "")
    parent = work.Batch(
        root,
        staging,
        "stock-daily-downstream-20261213-" + month,
        storage,
        tuple(dates),
        monthly=True,
    )
    parent, entries = parent.open_inputs(plan)
    if not parent.monthly:
        raise ValueError("缺原月计划")
    return parent, replace(parent, operation=f"early-turnover-{month}"), entries


# Only these two corrections were delivered after the original monthly receipts.
CORRECTED_SILVER = {
    ("2017-11-27", 60): ("300727.SZ", 5),
    ("2021-08-23", 1): ("001212.SZ", 241),
}


def _corrected_silver(parent, day, freq, entry, pointer, live):
    """Bind the approved correction to its original receipt and current check run."""
    code, added = CORRECTED_SILVER[day, freq]
    asset = f"silver_stk_mins_{freq}m"
    base = parent.directory / day
    root = base / "correction"
    review = work.read_json(root / "review.json")
    request, prior = review["request"], review["prior"]
    scope = work.digest([request, prior])
    if (
        (request["day"], request["code"], request["freq"]) != (day, code, freq)
        or request["entry"] != work.digest(entry)
        or review["scope"] != scope
        or review["delta"]["silver"] != added
        or asset not in prior
        or asset not in review["assets"]
    ):
        raise ValueError(f"{day} 分钟更正清单与批准范围不符")

    original = base / "minutes" / str(freq) / pointer["input"] / "silver"
    old = work.read_json(original / "file.json")
    previous = work.read_json(original / "events.json")
    path = str(paths.silver_stk_mins_path(parent.lake, freq, day))
    receipt = work.digest(old)
    if (
        old["target"] != path
        or old["status"] != "promoted"
        or old["result"]["input"] != pointer["digest"]
        or not previous.get("verified")
        or previous["missing"]
        or previous["receipt"] != receipt
        or prior[asset]
        != {
            "id": previous["current"],
            "target": path,
            "version": old["after"],
            "receipt": receipt,
        }
    ):
        raise ValueError(f"{day} 更正前的分钟发布依据不符")

    plan = review["assets"][asset]
    folder = Path(plan["folder"])
    if folder.name != "silver" or folder.parent.parent != root / scope / str(freq):
        raise ValueError(f"{day} 分钟更正回执目录不符")
    state = work.read_json(folder / "file.json")
    event = work.read_json(folder / "events.json")
    data = state["result"]
    names = SILVER[asset]
    if (
        state["status"] != "promoted"
        or state["target"] != path
        or state["before"] != old["after"]
        or state["sha256"] != plan["sha"]
        or data["input"] != scope
        or data["daily_id"] != entry["daily_id"]
        or data["layer"] != "silver"
        or data["freq"] != freq
        or data["checks"] != dict.fromkeys(names, 0)
        or data["rows"] != old["result"]["rows"] + added
        or data["rows"] != plan["rows"]
        or not event.get("verified")
        or event["previous"] != previous["current"]
        or event["current"] == event["previous"]
        or event["receipt"] != work.digest(state)
    ):
        raise ValueError(f"{day} 分钟更正文件与回执不符")

    bundle = live[asset, day]
    if (
        not bundle.materialization
        or events.materialization_id(bundle) != event["current"]
        or events.metadata(bundle.materialization.asset_materialization).get(
            "history_receipt"
        )
        != event["receipt"]
        or not event.get("run")
        or set(event.get("check_ids", {})) != set(names)
        or any(
            n not in bundle.checks
            or bundle.checks[n].id != event["check_ids"].get(n)
            or bundle.checks[n].run_id != event["run"]
            for n in names
        )
    ):
        raise ValueError(f"{day} 分钟更正物化或检查运行不符")
    return state["after"], [data["rows"], data["coverage"]["actual_code_count"]]


def _silver_source(parent, day, entry, live):
    pointers, same = {}, {}
    changed = False
    for f in turnover.FREQS:
        folder = parent.directory / day / "minutes" / str(f)
        pointer = pointers[f] = work.read_json(folder / "latest.json")
        result = work.read_json(folder / pointer["input"] / "result.json")
        work.require_confirmation(result, pointer["digest"])
        if (
            result["day"] != day
            or result["freq"] != f
            or result["pending"]
            or result["status"] not in ("candidate", "covered")
        ):
            raise ValueError(f"{day} {f} 分钟未完成")
        if (day, f) in CORRECTED_SILVER:
            # Reuse _inputs' existing-file checks for the corrected Silver and its Raw inputs.
            same[f] = _corrected_silver(parent, day, f, entry, pointer, live)
            changed = True
        elif "silver" not in result["candidates"]:
            path = str(paths.silver_stk_mins_path(parent.lake, f, day))
            same[f] = (result["versions"][path], result["unchanged_counts"])
        else:
            changed |= bool(result["rows"] or result.get("excluded_post_close"))
    proof = turnover._inputs(parent, day, entry, same, live, pointers=pointers)
    if proof is None:
        raise ValueError("原分钟版本与上游依据不符")
    # The daily repair receipt proves eligibility. v1 consumes only the five Silver files.
    proof["ids"].pop(events.ASSET)
    proof["rule"] = RULE
    return proof, changed


def _older_changes(db, parent, days):
    """Only consult the earlier additions when December did not establish impact."""
    impact = {}
    undecided = set(days)
    for day in days:
        complete = True
        for freq in turnover.FREQS:
            p = (
                parent.staging
                / "stk_mins_downstream"
                / "run_id=20260911-silver"
                / f"{day}-{freq}"
                / "checkpoint.json"
            )
            if not p.is_file():
                complete = False
                continue
            record = work.read_json(p)
            if (
                record.get("day") != day
                or record.get("freq") != freq
                or record.get("target")
                != str(paths.silver_stk_mins_path(parent.lake, freq, day))
            ):
                complete = False
            elif record["status"] == "promoted" and record["added_rows"] > 0:
                impact[day] = "september"
                break
            elif record["status"] != "unchanged":
                complete = False
        if day in impact:
            undecided.remove(day)
        elif complete:
            impact[day] = "unchanged"
    manifest = parent.staging / AUGUST
    if undecided and manifest.is_file():
        work.io._check_path(manifest)
        for (day,) in db.execute(
            """
            SELECT DISTINCT trade_date::VARCHAR FROM read_parquet(?,hive_partitioning=false)
            WHERE trade_date IN (SELECT unnest(?::DATE[]))
        """,
            [str(manifest), sorted(undecided)],
        ).fetchall():
            impact[day] = "august"
    elif undecided:
        for day in undecided:
            impact.pop(day, None)
    return impact


def _check_sources(live, day, proof, root):
    for f in turnover.FREQS:
        asset = f"silver_stk_mins_{f}m"
        names = SILVER[asset]
        path = str(paths.silver_stk_mins_path(root, f, day))
        mid = delivery.current_proof(
            live[asset, day], day, proof["versions"][path], names
        )
        if not mid or mid != proof["ids"][asset]:
            raise ValueError(f"{day} {asset} 文件版本、物化或检查未通过")


def _diff(old, new):
    a = {point["tradeTimeTs"]: point for point in old["points_json"]}
    b = {point["tradeTimeTs"]: point for point in new["points_json"]}
    return {
        "changed_points": sum(a.get(t) != b.get(t) for t in a.keys() | b.keys()),
        "points": len(b),
        **{
            k: [old[k], new[k]]
            for k in ("total_amount", "total_vol", "security_count", "source_row_count")
        },
    }


def build_candidate(db, batch, day, item, cancel):
    directory = batch.directory / day / ASSET
    proof = item["source"]
    target = paths.gold_wealth_market_turnover_path(batch.lake, day)
    sources = wmt.wealth_market_turnover_source_paths(batch.lake, day)
    versions = proof["versions"]
    work.unchanged({**versions, str(target): item["before"]})
    candidate = directory / "candidate.parquet"
    work.io._check_path(candidate)
    built = {}
    try:
        previous = wmt.early_turnover_file_rows(db, target, day, built_at=built)
    except ValueError as error:
        return {"skipped": True, "pending": 1, "reason": str(error)}
    cancel()
    with wmt.early_turnover_minutes(db, sources, day, proof["counts"]):
        db.execute("CREATE TEMP TABLE early_total AS " + wmt.EARLY_TURNOVER_SQL)
        try:
            rows = turnover._canonical(turnover._rows(db, "early_total"))
            changed = [f for f in turnover.FREQS if previous[f] != rows[f]]
            if changed:
                directory.mkdir(parents=True, exist_ok=True)
                for f in turnover.FREQS:
                    if f not in changed:
                        db.execute(
                            "UPDATE early_total SET built_at=? WHERE freq=?",
                            [built[f], f],
                        )
                cancel()
                db.execute(
                    copy_query_to_parquet(
                        "SELECT * FROM early_total ORDER BY freq", candidate
                    )
                )
                decoded = wmt.early_turnover_file_rows(db, candidate, day)
            else:
                decoded = previous
            audit = wmt.compare_early_turnover(db, decoded, day)
            if not audit.passed or decoded != rows:
                raise ValueError(f"{day} 五频成交额与来源不一致")
        finally:
            db.execute("DROP TABLE temp.early_total")
    result = {
        "day": day,
        "input": work.digest(proof),
        "ids": proof["ids"],
        "counts": proof["counts"],
        "changed": changed,
        "previous": item["previous"],
        "plan": proof["plan"],
        "rule": RULE,
        "build_version": "v1",
        "before_hash": work.digest(previous),
        "after_hash": work.digest(rows),
        "summary": {str(f): _diff(previous[f], rows[f]) for f in turnover.FREQS},
        "checks": {turnover.CHECK: audit.failed_row_count},
    }
    work.seal_candidate(
        directory, target, versions, item["before"], result, equivalent=not changed
    )
    return {"rows": len(rows), "file_bytes": item["silver_bytes"]}


def _record(batch, day, plan):
    folder = batch.directory / day / ASSET
    state = work.read_json(folder / "file.json")
    r = state["result"]
    if (
        state["target"] != str(paths.gold_wealth_market_turnover_path(batch.lake, day))
        or r["day"] != day
        or r["rule"] != RULE
        or r["plan"] != plan
        or r["build_version"] != "v1"
        or r["checks"] != {turnover.CHECK: 0}
    ):
        raise ValueError("成交额回执与本次月计划不符")
    work.require_confirmation(
        {
            "day": day,
            "plan": plan,
            "rule": RULE,
            "ids": r["ids"],
            "counts": r["counts"],
            "versions": state["sources"],
        },
        r["input"],
    )
    work.unchanged(state["sources"])
    if state["status"] in ("promoted", "equivalent"):
        work.files.verify_target(state)
    elif state["status"] == "validated":
        work.unchanged(
            {
                state["target"]: state["before"],
                str(folder / "candidate.parquet"): state["candidate_identity"],
            }
        )
    elif state["status"] != "promoting":
        raise ValueError("未知的成交额文件状态")
    return state


def _old_publication(bundle):
    rec = bundle.checks.get(turnover.CHECK)
    return {
        "previous": events.materialization_id(bundle),
        "check": None if not rec else {"id": rec.id, "passed": rec.evaluation.passed},
    }


def _scope(instance, days):
    return delivery.scoped_evidence(instance, {d: {**SILVER, **CHECKS} for d in days})


def _occupied(instance, days):
    view = {d: {ASSET: {}} for d in days}
    delivery.mark_conflicts(instance, view, CHECKS)
    return {d: v[ASSET]["blocked"] for d, v in view.items() if v[ASSET].get("blocked")}


class EarlyHistory:
    def __init__(self, db, instance, parent, batch, entries, plan, cancel, report):
        self.db, self.instance, self.parent, self.batch = db, instance, parent, batch
        self.entries, self.plan, self.cancel, self.report = (
            entries,
            plan,
            cancel,
            report,
        )
        self.pending = {}
        self.records = {}
        registered = set(
            instance.get_dynamic_partitions(cn_a_stock_mins_silver_trade_days.name)
        )
        self.remaining = []
        for day in batch.dates:
            cancel()
            if day not in registered:
                self.pending[day] = "未注册交易日"
            elif (self.folder(day) / "file.json").exists():
                self.records[day] = _record(batch, day, plan)
            elif (self.folder(day) / "unaffected.json").exists():
                _verify_unaffected(self.folder(day) / "unaffected.json", plan)
            else:
                self.remaining.append(day)

    def folder(self, day, asset=ASSET):
        return self.batch.directory / day / asset

    def candidates(self):
        live = _scope(self.instance, self.remaining)
        occupied = _occupied(self.instance, self.remaining)
        todo = {}
        earlier = []
        for day in self.remaining:
            self.cancel()
            try:
                proof, changed = _silver_source(
                    self.parent, day, self.entries[day], live
                )
                _check_sources(live, day, proof, self.batch.lake)
                proof["plan"] = self.plan
                target = paths.gold_wealth_market_turnover_path(self.batch.lake, day)
                before = work.files.required_version(target)
            except (FileNotFoundError, ValueError) as error:
                self.pending[day] = str(error)
                continue
            if not changed:
                earlier.append(day)
            todo[day] = {
                "source": proof,
                "before": before,
                "target": str(target),
                "impact": "december",
                "occupied": occupied.get(day, []),
                **_old_publication(live[ASSET, day]),
                "silver_bytes": sum(
                    proof["versions"][
                        str(paths.silver_stk_mins_path(self.batch.lake, f, day))
                    ][2]
                    for f in turnover.FREQS
                ),
                "rows": sum(n for n, _ in proof["counts"].values()),
            }
        historical = _older_changes(self.db, self.parent, earlier)
        for day in earlier:
            if day not in historical:
                self.pending[day] = "早期追加记录不明确"
                todo.pop(day)
            else:
                todo[day]["impact"] = historical[day]
        return todo

    def candidate(self, day, item):
        if item["impact"] == "unchanged":
            work.checkpoint(self.folder(day) / "unaffected.json", item)
            return {"skipped": True}
        if item["occupied"]:
            return {"skipped": True, "pending": 1}
        result = build_candidate(self.db, self.batch, day, item, self.cancel)
        if result.get("pending"):
            self.pending[day] = result["reason"]
            self.report(
                {"stage": "candidate", "pending_dates": {day: result["reason"]}}
            )
        return result

    def publication(self):
        selected = {
            day: r
            for day, r in self.records.items()
            if r["status"] in ("validated", "promoting")
        }
        live = _scope(self.instance, selected)
        occupied = _occupied(self.instance, selected)
        view = {}
        for day, r in selected.items():
            self.cancel()
            data = r["result"]
            _check_sources(
                live,
                day,
                {"versions": r["sources"], "ids": data["ids"]},
                self.batch.lake,
            )
            if events.materialization_id(live[ASSET, day]) != data["previous"]:
                self.pending[day] = "候选生成后原物化发生变化"
                continue
            if day in occupied:
                self.pending[day] = "检查位置已占用"
                continue
            prior = self.folder(day) / "prior.json"
            item = {
                **_old_publication(live[ASSET, day]),
                "sha256": r["sha256"],
                "input": data["input"],
                "before": r["before"],
                "summary": data["summary"],
                "changed": data["changed"],
                "target": r["target"],
                "before_hash": data["before_hash"],
                "after_hash": data["after_hash"],
            }
            if prior.exists() and work.read_json(prior) != item:
                raise ValueError(f"{day} 发布前物化或候选已变化")
            view[day] = item
        return view

    def publish(self, day, item):
        return turnover.publish_partition(
            self.batch, day, self.folder(day), Path(item["target"]), item, self.cancel
        )

    def inspect(self):
        pairs = {
            d: {ASSET: r} for d, r in self.records.items() if r["status"] == "promoted"
        }

        def evidence(instance, scope):
            live = _scope(instance, scope)
            for d in scope:
                r = pairs[d][ASSET]
                _check_sources(
                    live,
                    d,
                    {"versions": r["sources"], "ids": r["result"]["ids"]},
                    self.batch.lake,
                )
            return live

        return delivery.inspect_records(
            self.instance,
            pairs,
            CHECKS,
            self.folder,
            verify=turnover._verify,
            monthly=True,
            load_evidence=evidence,
        )

    def execute(self, stage, confirmation=None):
        if stage == "register":
            initial = self.inspect()
            view = initial[0]
        elif stage == "publish":
            view = self.publication()
        elif stage == "candidate":
            view = self.candidates()
        else:
            raise ValueError("未知的成交额修复阶段")
        if stage in ("register", "publish"):
            for day in self.remaining:
                self.pending[day] = "尚无已验收候选或等价证明"
        if stage == "register":
            for day, record in self.records.items():
                if record["status"] in ("validated", "promoting"):
                    self.pending[day] = "尚未完成发布"
        preview = {
            "operation": self.batch.operation,
            "plan": self.plan,
            "stage": stage,
            "dates": list(self.batch.dates),
            "storage": self.batch.storage_id,
            "rule": RULE,
            "pending": dict(self.pending),
            "items": view,
            "skipped": {
                d: (self.records[d]["status"] if d in self.records else "unaffected")
                for d in self.batch.dates
                if d not in self.pending and d not in view
            },
        }
        if confirmation is None:
            result = {"preview": preview, "confirmation": work.digest(preview)}
            if stage == "candidate":
                selected = [
                    i
                    for i in view.values()
                    if not i["occupied"] and i["impact"] != "unchanged"
                ]
                result["budget"] = {
                    "silver_files": 5 * len(selected),
                    "gold_files": len(selected),
                    "silver_bytes": sum(i["silver_bytes"] for i in selected),
                    "gold_bytes": sum(i["before"][2] for i in selected),
                    "silver_rows": sum(i["rows"] for i in selected),
                    "peak_day_rows": max((i["rows"] for i in selected), default=0),
                }
            if stage == "register":
                result["events"] = sum(
                    len(p[ASSET]["missing"])
                    for p in view.values()
                    if not p[ASSET].get("blocked")
                )
            return result
        work.require_confirmation(preview, confirmation)
        if stage == "candidate":
            estimate = sum(
                i["before"][2]
                for i in view.values()
                if not i["occupied"] and i["impact"] != "unchanged"
            )
            if disk_usage(self.batch.staging).free < estimate:
                raise OSError("可用暂存空间不足以容纳按原五频文件估算的候选")
        if self.pending:
            self.report({"stage": stage, "pending_dates": self.pending})
        if stage == "register":
            # The apply preview above is already fresh. Only re-query after delivery.
            def inspected():
                yield initial
                yield self.inspect()

            snapshots = inspected()
            return delivery.register_records(
                self.instance,
                CHECKS,
                lambda: next(snapshots),
                self.folder,
                turnover._event,
                work.digest(view),
                self.cancel,
                self.report,
            )
        action = self.publish if stage == "publish" else self.candidate
        return work.run_units(
            stage, view, lambda d: action(d, view[d]), self.cancel, self.report
        )


def _verify_unaffected(path, plan):
    item = work.read_json(path)
    if item["source"]["plan"] != plan or item["impact"] != "unchanged":
        raise ValueError("无影响凭据不匹配")
    work.unchanged({**item["source"]["versions"], item["target"]: item["before"]})


def summary(batch, plan):
    """Only the local publication proofs are read. A previous run is never resumed here."""
    results = {}
    for day in batch.dates:
        folder = batch.directory / day / ASSET
        review = folder / "unaffected.json"
        if not (folder / "file.json").exists():
            if review.exists():
                _verify_unaffected(review, plan)
                results[day] = {"state": "unaffected"}
            else:
                results[day] = {"state": "pending", "reason": "未交付"}
            continue
        record = _record(batch, day, plan)
        status = record["status"]
        event = folder / "events.json"
        if status == "promoted" and event.exists():
            proof = work.read_json(event)
            if (
                proof.get("verified")
                and not proof["missing"]
                and proof["receipt"] == work.digest(record)
                and proof["checks"] == list(CHECKS[ASSET])
                and proof["current"]
                and proof["check_ids"].get(turnover.CHECK)
            ):
                results[day] = {
                    "state": "verified",
                    "materialization": proof["current"],
                    "check": proof["check_ids"][turnover.CHECK],
                }
                continue
        results[day] = (
            {"state": "equivalent"}
            if status == "equivalent"
            else {"state": "pending", "reason": status}
        )
    return results


def reconcile_months(months):
    dates = [day for month in months for day in month]
    digest = hashlib.sha256(
        "".join(d + "\n" for d in sorted(dates)).encode()
    ).hexdigest()
    if digest != SCOPE_SHA:
        raise ValueError("早期成交额日期清单重复或缺失")
    entries = {d: r for month in months for d, r in month.items()}
    done = [r for r in entries.values() if r["state"] == "verified"]
    for key in ("materialization", "check"):
        if len({r[key] for r in done}) != len(done):
            raise ValueError("存在重复的成交额登记编号")
    return {
        state: [d for d in sorted(entries) if entries[d]["state"] == state]
        for state in ("verified", "equivalent", "unaffected", "pending")
    }
