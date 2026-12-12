"""Classify DC stock moneyflow coverage. No collection, file publishing or event writes."""

from pathlib import Path

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_breadth as gold
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.checks.daily_audit_coverage import (
    TARGET_VERSION_TAG,
    version_string,
)
from orchestrator.defs.run_contracts.moneyflow_automation import (
    STOCK_DC_MONEYFLOW_AUTOMATION as CONTRACT,
)

RAW, SILVER = CONTRACT.raw_asset, CONTRACT.silver_asset
CHECKS = {RAW: (CONTRACT.raw_check,), SILVER: (CONTRACT.silver_check,)}
FILES = {RAW: paths.raw_moneyflow_path, SILVER: paths.silver_moneyflow_path}


def receipt(batch, day):
    return batch.directory / day / RAW / "coverage.json"


def _target(bundle, asset, day, path):
    version = work.io._identity(path)
    mat = bundle.materialization
    key = CHECKS[asset][0]
    rec = bundle.checks.get(key)
    info = {
        "file": str(path),
        "version": version,
        "materialization": events.materialization_id(bundle),
        "check_id": rec.id if rec else None,
        "check": key,
    }
    if not mat or not version:
        return dict(info, status="file_missing" if not version else "event_missing")
    meta = events.metadata(mat.asset_materialization)
    info.update(
        sha=meta.get("file_sha256"),
        raw_sha=meta.get("raw_sha256"),
        published_version=meta.get("audit_file_version"),
    )
    if not info["sha"] or (
        info["published_version"] and info["published_version"] != version
    ):
        return dict(info, status="version_pending")
    if not rec:
        return dict(info, status="check_missing")
    check = rec.evaluation
    ref = check.target_materialization_data
    if not (
        ref
        and ref.storage_id == mat.storage_id
        and ref.run_id == mat.run_id
        and ref.timestamp == mat.timestamp
        and check.partition == day
        and check.passed
        and check.blocking
    ):
        return dict(info, status="check_failed_or_stale")
    if asset == SILVER:
        return dict(info, status="verified")
    return dict(
        info, status="compare", coverage=events.metadata(check).get("audit_coverage")
    )


def _coverage_action(raw, daily):
    proof = raw.get("coverage") or {}
    if (
        proof.get("file_version") == raw["version"]
        and proof.get("inputs", {}).get(events.ASSET) == version_string(daily)
        and proof.get("rule_version") == "moneyflow_expected_codes_v1"
    ):
        if proof.get("status") == "gap":
            return "known_gap"
        if proof.get("status") == "complete" and proof.get("missing_count") == 0:
            return "verified"
    return "compare"


def preview(instance, batch, items):
    registered = set(instance.get_dynamic_partitions(CONTRACT.partition_set))
    dates = [d for d in items if d >= CONTRACT.history_start and d in registered]
    live = (
        events.evidence(instance, dates, {**CHECKS, events.ASSET: events.CHECKS})
        if dates
        else {}
    )
    view = {}
    for d, entry in items.items():
        if d not in dates:
            view[d] = {
                "status": "not_applicable"
                if d < CONTRACT.history_start
                else "partition_missing"
            }
            continue
        daily = live[events.ASSET, d]
        if (
            events.materialization_id(daily) != entry["daily_id"]
            or not daily.materialization
            or events.metadata(daily.materialization.asset_materialization).get(
                "audit_file_version"
            )
            != entry["version"]
            or any(
                n not in daily.checks or not daily.checks[n].evaluation.passed
                for n in events.CHECKS
            )
        ):
            view[d] = {"status": "daily_pending"}
            continue
        layers = {
            a: _target(live[a, d], a, d, fn(batch.lake, CONTRACT.dataset, d))
            for a, fn in FILES.items()
        }
        raw, silver = layers[RAW], layers[SILVER]
        if silver["status"] == "verified" and (
            not raw.get("sha") or silver["raw_sha"] != raw["sha"]
        ):
            silver["status"] = "upstream_revision"
        if raw["status"] == "compare":
            raw["status"] = _coverage_action(raw, entry["version"])
        item = {
            "daily_id": entry["daily_id"],
            "version": entry["version"],
            "layers": layers,
        }
        if raw["status"] == "compare":
            if not (batch.directory / d / gold.BREADTH / "file.json").exists():
                raw["status"] = "projection_pending"
            else:
                gold_state = gold.receipt(batch, d, entry, gold.BREADTH)
                projection = str(batch.directory / d / "projection.parquet")
                item["projection"] = {projection: gold_state["sources"][projection]}
        item["check_only"] = [
            {
                "asset_selection": [],
                "asset_check_keys": [[a, layer["check"]]],
                "partition": d,
                "tags": {TARGET_VERSION_TAG: version_string(layer["version"])},
            }
            for a, layer in layers.items()
            if layer["status"] in ("compare", "check_missing", "check_failed_or_stale")
        ]
        view[d] = item
    return view


def _compare(db, day, raw, projection):
    # Keep the source's original code. Existing coverage uses vol > 0 and ignores extras.
    count, actual, missing, extra = db.execute(
        """
        WITH expected AS (SELECT ts_code FROM read_parquet(?,hive_partitioning=false) WHERE has_volume),
        actual AS (SELECT DISTINCT ts_code FROM read_parquet(?,hive_partitioning=false)
                   WHERE trade_date=?)
        SELECT count(e.ts_code),count(a.ts_code),
            list(e.ts_code ORDER BY e.ts_code) FILTER (WHERE a.ts_code IS NULL),
            list(a.ts_code ORDER BY a.ts_code) FILTER (WHERE e.ts_code IS NULL)
        FROM expected e FULL JOIN actual a USING(ts_code)
    """,
        [projection, raw, day.replace("-", "")],
    ).fetchone()
    return {
        "expected": count,
        "actual": actual,
        "missing": missing or [],
        "extra": extra or [],
    }


def execute(db, batch, view, confirm, cancel, report):
    work.require_confirmation(view, confirm)

    def one(day):
        item = view[day]
        key = work.digest(item)
        target = receipt(batch, day)
        previous = work.read_json(target) if target.exists() else {}
        if previous.get("input") == key:
            return {"skipped": True, "pending": previous["pending"]}
        if "layers" not in item:
            data = {"status": item["status"]}
        else:
            layers = item["layers"]
            data = {a: entry["status"] for a, entry in layers.items()}
            versions = {v["file"]: v["version"] for v in layers.values()}
            versions.update(item.get("projection", {}))
            work.unchanged(versions)
            for a, v in layers.items():
                cancel()
                if (
                    data[a] in {"compare", "verified", "known_gap"}
                    and not v["published_version"]
                    and work.io._digest(Path(v["file"])) != v["sha"]
                ):
                    data[a] = "version_pending"
            if data[RAW] == "version_pending" and data[SILVER] == "verified":
                data[SILVER] = "upstream_revision"
            if data[RAW] == "compare":
                diff = _compare(
                    db, day, layers[RAW]["file"], next(iter(item["projection"]))
                )
                data[RAW] = "source_gap" if diff["missing"] else "check_pending"
                data["difference"] = diff
            work.unchanged(versions)
        pending = int(
            data.get("status") != "not_applicable"
            and any(data.get(a) != "verified" for a in CHECKS)
        )
        work.checkpoint(
            target, {"input": key, "scope": item, "result": data, "pending": pending}
        )
        return {"pending": pending, "rows": data.get("difference", {}).get("actual", 0)}

    return work.run_units("moneyflow", view, one, cancel, report)
