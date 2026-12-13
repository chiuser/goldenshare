"""Gold file and runless event previews. Inspect exact partitions before every write."""

from pathlib import Path

import dagster as dg

from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.daily_data_audit.evidence import occupied_runless_checks
from orchestrator.defs.run_contracts.metadata import CheckScope

MATERIALIZE = "materialization"
SCOPES = (
    CheckScope.SCHEMA,
    CheckScope.VALUE_SANITY,
    CheckScope.REFERENTIAL_INTEGRITY,
    CheckScope.PARTITION_ALIGNMENT,
)


def _folder(batch, day, asset):
    return batch.directory / day / asset


def scoped_evidence(instance, scope):
    """Keep sparse day/asset sets sparse, including the materialization readback."""
    targets = tuple(
        events.AuditTarget(
            events.get_lake_asset_catalog_entry(asset),
            day,
            events.date.fromisoformat(day),
            True,
            names,
            False,
            "日更",
        )
        for day, assets in scope.items()
        for asset, names in assets.items()
    )
    if not targets:
        return {}
    now = events.datetime.now(events.SHANGHAI)
    return events.load_partition_evidence(
        instance, targets, now.date(), now, require_unambiguous_checks=True
    )


def mark_conflicts(instance, view, checks, group=None):
    """Only unclaimed checks need a free slot. A partial run may already own the others."""
    keys = {
        (a, d, n)
        for d, pair in view.items()
        for a, item in pair.items()
        for n in item.get("missing", checks[a])
        if n != MATERIALIZE and not item.get("blocked")
    }
    for a, d, n in sorted(occupied_runless_checks(instance, keys)):
        for other, item in view[d].items():
            if group is None or group(other) == group(a):
                item.setdefault("blocked", []).append([a, n])
    return view


def current_proof(bundle, day, version, names, sha=None):
    """Return a bound physical publication, without claiming an equivalent file as new."""
    mid = events.materialization_id(bundle)
    if not mid:
        return None
    meta = events.metadata(bundle.materialization.asset_materialization)
    if meta.get("audit_file_version") != version and not (
        sha and meta.get("file_sha256") == sha
    ):
        return None
    for n in names:
        rec = bundle.checks.get(n)
        check = rec.evaluation if rec else None
        if not (
            check
            and check.blocking
            and check.passed
            and check.partition == day
            and check.target_materialization_data
            and check.target_materialization_data.storage_id == mid
        ):
            return None
    return mid


def publication_view(instance, batch, items):
    pairs = {
        day: gold.pair(batch, day, entry, published=False)
        for day, entry in items.items()
    }
    pending = [
        d
        for d, p in pairs.items()
        if any(r["status"] in ("validated", "promoting") for r in p.values())
        or any(not (_folder(batch, d, a) / "prior.json").exists() for a in p)
    ]
    checks = tuple(
        dg.AssetCheckKey(dg.AssetKey(a), n)
        for a, names in gold.CHECKS.items()
        for n in names
    )
    prior = (
        events.evidence(
            instance,
            pending,
            gold.CHECKS,
            new_runless_checks=() if batch.monthly else checks,
        )
        if pending
        else {}
    )
    result = {}
    for day in pending:
        result[day] = {}
        for a, r in pairs[day].items():
            path = _folder(batch, day, a) / "prior.json"
            view = {
                "previous": events.materialization_id(prior[a, day]),
                "target": r["target"],
                "before": r["before"],
                "sha256": r["sha256"],
                "input": r["result"]["input"],
            }
            if batch.monthly and r["status"] == "equivalent":
                view["missing"] = []
                if not current_proof(
                    prior[a, day], day, r["after"], gold.CHECKS[a], r["sha256"]
                ):
                    view["blocked"] = [[a, "evidence_pending"]]
            if path.exists() and work.read_json(path) != view:
                raise ValueError(f"{day} {a} 发布前已有其他物化")
            result[day][a] = view
    return mark_conflicts(instance, result, gold.CHECKS) if batch.monthly else result


def publish(instance, batch, items, confirmation, cancel, report):
    view = publication_view(instance, batch, items)
    work.require_confirmation(view, confirmation)

    def promote(day):
        if any(s.get("blocked") for s in view[day].values()):
            return {"pending": 1, "skipped": True}
        for asset, state in view[day].items():
            path = _folder(batch, day, asset) / "prior.json"
            if not path.exists():
                work.checkpoint(path, state)
        pair = gold.promote_pair(batch, day, items[day], cancel)
        return {"rows": sum(r["status"] == "promoted" for r in pair.values())}

    return work.run_units("publish", view, promote, cancel, report)


def _event(day, a, r, name, mat):
    extra = {
        "trade_date": day,
        "audit_file_version": r["after"],
        "file_sha256": r["sha256"],
        "history_receipt": work.digest(r),
        "daily_id": r["result"]["daily_id"],
        "daily_input": r["result"]["input"],
    }
    key = dg.AssetKey(a)
    if name == MATERIALIZE:
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=events.build_materialization_metadata(
                uri=Path(r["target"]),
                row_count=1,
                observed_columns=[c.name for c in gold.SCHEMA[a]],
                extra_metadata=extra,
            ),
        )
    return events.AssetCheckEvaluation(
        asset_key=key,
        partition=day,
        check_name=name,
        passed=True,
        blocking=True,
        metadata=events.build_check_metadata(
            check_scope=SCOPES[gold.CHECKS[a].index(name)],
            checked_row_count=1,
            failed_row_count=r["result"]["checks"][name],
            file_path=r["target"],
            extra_metadata=extra,
        ),
        target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
    )


def inspect(instance, batch, items):
    pairs = {d: gold.pair(batch, d, v) for d, v in items.items()}
    return inspect_records(
        instance,
        pairs,
        gold.CHECKS,
        lambda d, a: _folder(batch, d, a),
        monthly=batch.monthly,
    )


def inspect_records(
    instance,
    pairs,
    checks,
    folder_for,
    *,
    verify=None,
    new_runless_checks=(),
    monthly=False,
    group=None,
    load_evidence=scoped_evidence,
):
    live = (
        load_evidence(
            instance, {day: {a: checks[a] for a in pair} for day, pair in pairs.items()}
        )
        if monthly
        else events.evidence(
            instance, pairs, checks, new_runless_checks=new_runless_checks
        )
    )
    view = {}
    for d, pair in pairs.items():
        view[d] = {}
        for a, r in pair.items():
            folder = folder_for(d, a)
            prior = work.read_json(folder / "prior.json")
            if prior["sha256"] != r["sha256"] or prior["input"] != r["result"]["input"]:
                raise ValueError("发布前凭证与文件不同")
            path = folder / "events.json"
            state = work.read_json(path) if path.exists() else {}
            sha = work.digest(r)
            bundle = live[a, d]
            current = events.materialization_id(bundle)
            if state and (
                state["receipt"] != sha
                or state.get("verified")
                and current != state["current"]
            ):
                raise ValueError(f"{d} {a} 登记归属不明")
            missing = []
            if monthly and r["status"] == "equivalent":
                if current != prior["previous"] or not current_proof(
                    bundle, d, r["after"], checks[a], r["sha256"]
                ):
                    raise ValueError(f"{d} {a} 等价文件缺少可绑定的证据")
            elif current == prior["previous"]:
                missing = [MATERIALIZE, *checks[a]]
            else:
                if (
                    not current
                    or events.metadata(
                        bundle.materialization.asset_materialization
                    ).get("history_receipt")
                    != sha
                ):
                    raise ValueError("最新物化和目标文件不匹配")
                if verify:
                    verify(r, bundle.materialization.asset_materialization, None)
                for name in checks[a]:
                    record = bundle.checks.get(name)
                    if not record:
                        missing.append(name)
                        continue
                    check = record.evaluation
                    if (
                        not check.passed
                        or not check.blocking
                        or check.partition != d
                        or not check.target_materialization_data
                        or check.target_materialization_data.storage_id != current
                        or events.metadata(check).get("history_receipt") != sha
                    ):
                        raise ValueError(f"{d} {name} 检查失败或绑定错误")
                    if verify:
                        verify(r, check, name)
            if (
                state.get("intent") in missing
                or set(state.get("sent", [])).intersection(missing)
                or state.get("verified")
                and missing
            ):
                raise ValueError("登记结果不确定或已失效")
            item = view[d][a] = {"current": current, "receipt": sha, "missing": missing}
            if monthly:
                item["check_ids"] = {
                    n: rec.id
                    for n, rec in bundle.checks.items()
                    if n in checks[a] and n not in missing
                }
    if monthly:
        mark_conflicts(instance, view, checks, group)
    return view, live, pairs


def register(instance, batch, items, confirmation, cancel, report):
    return register_records(
        instance,
        gold.CHECKS,
        lambda: inspect(instance, batch, items),
        lambda d, a: _folder(batch, d, a),
        _event,
        confirmation,
        cancel,
        report,
    )


def _verify_file(record):
    work.unchanged({**record["sources"], record["target"]: record["after"]})


def register_records(
    instance,
    checks,
    read_view,
    folder_for,
    make_event,
    confirmation,
    cancel,
    report,
    *,
    load_evidence=scoped_evidence,
    verify_target=_verify_file,
):
    view, live, pairs = read_view()
    work.require_confirmation(view, confirmation)

    def send(d, a, name, mat=None):
        cancel()
        r = pairs[d][a]
        verify_target(r)
        path = folder_for(d, a) / "events.json"
        item = view[d][a]
        state = {
            "receipt": item["receipt"],
            "intent": name,
            "sent": [k for k in (MATERIALIZE, *checks[a]) if k not in item["missing"]],
        }
        work.checkpoint(path, state)
        instance.report_runless_asset_event(make_event(d, a, r, name, mat))
        state["sent"].append(name)
        item["missing"].remove(name)
        work.checkpoint(path, dict(state, intent=None))
        report(
            {
                "stage": "register",
                "asset": a,
                "date": d,
                "sent": state["sent"],
                "remaining": len(item["missing"]),
            }
        )

    new = {}
    for d, pair in view.items():
        for a, item in pair.items():
            if not item.get("blocked") and MATERIALIZE in item["missing"]:
                send(d, a, MATERIALIZE)
                new.setdefault(d, {})[a] = ()
    if new:
        live.update(load_evidence(instance, new))
    wrote = bool(new)
    for d, pair in view.items():
        for a, item in pair.items():
            if item.get("blocked") or not item["missing"]:
                continue
            mat = live[a, d].materialization
            if (
                not mat
                or events.metadata(mat.asset_materialization).get("history_receipt")
                != item["receipt"]
            ):
                raise ValueError("新物化读回不匹配")
            for name in list(item["missing"]):
                send(d, a, name, mat)
                wrote = True
    confirmed = read_view()[0] if wrote else view
    for d, pair in confirmed.items():
        for a, item in pair.items():
            if item.get("blocked"):
                report(
                    {
                        "stage": "register",
                        "asset": a,
                        "date": d,
                        "blocked": item["blocked"],
                    }
                )
                continue
            if item["missing"]:
                raise ValueError("登记未完成")
            path = folder_for(d, a) / "events.json"
            done = dict(item, verified=True, checks=list(checks[a]))
            if not path.exists() or work.read_json(path) != done:
                work.checkpoint(path, done)
    return confirmed
