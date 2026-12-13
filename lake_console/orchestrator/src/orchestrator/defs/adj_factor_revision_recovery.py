"""Reconcile a sealed stock adjustment factor revision after a lifecycle replacement (LLD §30.7.4)."""

import dagster as dg

from orchestrator.defs.adj_factor_revision_tracking import (
    read_preparation,
    read_publications,
)
from orchestrator.defs.bootstrap import adj_factor_history_refresh as history
from orchestrator.defs.io.adj_factor_silver_publication import (
    _check_path,
    _checkpoint,
    _sha256,
    _stable_identity,
    silver_adj_factor_write_lock,
)
from orchestrator.defs.paths import (
    silver_adj_factor_publication_root,
    silver_stock_lifecycle_path,
    silver_trade_calendar_path,
)


class UnconfirmedPublication(ValueError):
    """The old operation cannot be superseded on the available evidence."""


def _daily_silver(instance, staging, day, targets, lifecycle, prior):
    # The Silver asset uses the root run ID for its publication on re-execution.
    records = instance.fetch_materializations(
        dg.AssetRecordsFilter(asset_key=dg.AssetKey("silver_adj_factor"), asset_partitions=[day]),
        limit=1,
    ).records
    if not records:
        raise UnconfirmedPublication("missing_daily_publication")
    event = records[0]
    run = instance.get_run_by_id(event.run_id)
    if not run:
        raise UnconfirmedPublication("missing_daily_run")
    publication = run.root_run_id or run.run_id
    path = silver_adj_factor_publication_root(staging, publication, day) / "publication.json"
    _check_path(path)
    state = history._json(path)
    target = targets["silver"]
    raw = targets["raw"]
    binding = state["binding"]
    if (state["phase"] != "committed" or binding["trade_date"] != day or binding["target"] != str(target)
            or binding["sources"] != [str(raw), str(lifecycle)] or state["prior_target_identity"] != prior
            or state["source_identities"][str(raw)] != history._identity(raw)
            or _stable_identity(state["published_identity"]) != _stable_identity(history._identity(target))
            or state.get("candidate_sha256") != _sha256(target)):
        raise UnconfirmedPublication("unconfirmed_daily_publication")
    return {"run_id": run.run_id, "publication_id": publication, "sha256": _sha256(path)}


def _recover_layer(db, run, day, layer, record, targets, lifecycle):
    prepared = record["layers"][layer]
    sealed = prepared["candidate"]
    folder = history._attempt_path(run, record) if "attempt" in record else run / day
    candidate = folder / f"{layer}.parquet"
    target = targets[layer]
    control, state = history._publish_state(run, day, layer, target, record["inputs"][layer],
                                            candidate, sealed)
    if not state:
        return "not_started"
    if state["phase"] == "verified":
        if (state["checks"] != prepared["checks"] or state["changed"] != bool(sealed)
                or not history._passed(state["checks"])):
            raise UnconfirmedPublication("invalid_layer_receipt")
        if sealed:
            history._assert_artifact(target, sealed, moved=True)
        else:
            history._assert_identity(target, record["inputs"][layer])
        return "verified"
    if candidate.exists():
        return "prepared"
    # _publish_state proved that the sealed candidate was already moved. Read it
    # back under both existing locks. No candidate is ever promoted here.
    if not sealed:
        raise UnconfirmedPublication("missing_moved_candidate")
    identity = history._identity(target)
    checks = history._check_file(db, target, day, layer, lifecycle, targets["raw"])
    if not history._passed(checks) or checks != prepared["checks"]:
        raise UnconfirmedPublication("moved_candidate_readback_failed")
    history._assert_identity(target, identity)
    _checkpoint(control, {"phase": "verified", "candidate": sealed, "target": identity,
                          "checks": checks, "changed": True})
    return "verified"


def _reconcile(instance, lake, staging, run, binding, lifecycle, current, plan, record, details):
    day = binding["day"]
    targets = history._targets(lake, day)
    identities = {k: history._identity(p) for k, p in targets.items()}
    progress = {}
    daily = None
    with history._connect(run) as db:
        for layer in history.LAYERS:
            prior = record["inputs"][layer]
            if layer == "silver" and identities[layer] != prior:
                # A changed target with the old candidate still present was not
                # written by this revision. Require the separate daily receipt.
                candidate = record["layers"][layer]["candidate"]
                control = run / day / "silver-publication.json"
                state = history._json(control) if control.exists() else None
                pending = candidate and (history._attempt_path(run, record) / "silver.parquet").exists()
                if not state or (state["phase"] == "prepared" and pending):
                    if candidate:
                        history._assert_artifact(history._attempt_path(run, record) / "silver.parquet", candidate)
                    if state and state["candidate"] != candidate:
                        raise UnconfirmedPublication("conflicting_silver_candidate")
                    daily = _daily_silver(instance, staging, day, targets, lifecycle, prior)
                    checks = history._check_file(db, targets[layer], day, layer, lifecycle, targets["raw"])
                    if not history._passed(checks):
                        raise UnconfirmedPublication("daily_silver_readback_failed")
                    progress[layer] = "daily_verified"
                    continue
            progress[layer] = _recover_layer(db, run, day, layer, record, targets, lifecycle)
    history._assert_identity(lifecycle, current)
    for layer, target in targets.items():
        history._assert_identity(target, identities[layer])
    if all(phase == "verified" for phase in progress.values()):
        states = read_publications(lake, run, record)
        _checkpoint(run / "published.json", {
            "days": 1, "blocked": 0, "raw_changed": int(states["raw"]["changed"]),
            "silver_changed": int(states["silver"]["changed"]),
        })
        return None
    history._assert_identity(silver_trade_calendar_path(lake), plan["calendar"])
    return {**binding, "layer_progress": progress, "daily_silver": daily,
            "difference_sha256": details["difference_sha256"], "previous_lifecycle": plan["lifecycle"],
            "lifecycle": current, "inputs": identities, "calendar": plan["calendar"]}


def reconcile_lifecycle(instance, lake, staging, binding, cancel):
    """Return the evidence for one new plan, or leave the validated original in place."""
    operation, day = binding["operation_id"], binding["day"]
    run = staging / "adj_factor" / "history_refresh" / operation
    _check_path(run)
    if (run / "published.json").exists() or not (run / "sealed.json").exists():
        return None
    lifecycle = silver_stock_lifecycle_path(lake)
    current = history._identity(lifecycle)
    try:
        plan, seal = history.read_sealed_plan(run, lake)
        if plan["lifecycle"] == current or seal["days"][day]["status"] != "ready":
            return None
    except (KeyError, ValueError, OSError) as error:
        raise UnconfirmedPublication("unconfirmed_sealed_plan") from error
    cancel()
    with history._operation(lake, staging, operation), silver_adj_factor_write_lock(staging, day):
        try:
            record, details = read_preparation(run, lake, binding)
            if (run / "published.json").exists():
                return None
            history._assert_identity(lifecycle, current)
            return _reconcile(instance, lake, staging, run, binding, lifecycle, current, plan, record, details)
        except UnconfirmedPublication:
            raise
        except (KeyError, ValueError, OSError) as error:
            raise UnconfirmedPublication("unconfirmed_layer_evidence") from error
