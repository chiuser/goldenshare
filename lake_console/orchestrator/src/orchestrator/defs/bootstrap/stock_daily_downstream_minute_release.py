"""Publish approved stock minute candidates. Never fetch or rebuild bars."""

from datetime import datetime
from pathlib import Path

import dagster as dg

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.checks import stk_mins_checks as rules
from orchestrator.defs.checks.daily_audit_coverage import (
    stock_minute_coverage,
    version_string,
)
from orchestrator.defs.partitions import (
    cn_a_stock_mins_silver_trade_days,
    cn_a_stock_mins_trade_days,
)
from orchestrator.defs.run_contracts.asset_column_schemas import (
    RAW_STK_MINS_SCHEMA,
    SILVER_STK_MINS_SCHEMA,
)
from orchestrator.defs.run_contracts.metadata import CheckScope
from orchestrator.defs.sensors import readiness

STAGES = ("publish-minutes", "register-minutes")
MANIFEST = "bbc828e90c7bb8b349ad9bb7f93942ee6d7e75005a8499cc02657a231ce2ff9c"
TARGETS = {"raw": paths.raw_stk_mins_path, "silver": paths.silver_stk_mins_path}
NAMES = {
    "raw": rules.RAW_STK_MINS_CHECK_NAMES,
    "silver": rules.SILVER_STK_MINS_CHECK_NAMES,
}
SCOPES = (
    CheckScope.SCHEMA,
    CheckScope.KEY_UNIQUENESS,
    CheckScope.VALUE_SANITY,
    CheckScope.REFERENTIAL_INTEGRITY,
)


def _asset(layer, freq):
    return f"{layer}_stk_mins_{freq}m"


def _unit(batch, day, f, entry, original):
    p = batch.directory / day / "minutes" / str(f)
    pointer = work.read_json(p / "latest.json")
    token = minutes.candidate_token(day, entry, f, False, original["pages"], True)
    if pointer["input"] != token:
        raise ValueError("分钟候选不属于本次来源或计划")
    folder = p / token
    r = work.read_json(folder / "result.json")
    work.require_confirmation(r, pointer["digest"])
    codes = set(entry["impact"]["codes"]) - work.FROZEN
    clocks = minutes.source.expected_clocks(f)
    tail = set(minutes._pilot_tail_clocks(f))
    if (
        r["input"] != token
        or r["day"] != day
        or r["freq"] != f
        or r["status"] != "candidate"
        or r["pending"]
        or r["missing"]
        or r["conflicts"]
        or r["aggregate"]
        or r["pages"] != original["pages"]
        or r["frozen"] != entry["frozen"]
        or r["checks"] != dict.fromkeys(NAMES["silver"], 0)
        or r["excluded_post_close"] != 264 * len(tail)
        or set(r["added"]) != codes
        or set(r["raw_added"]) != codes
        or any(
            set(r["added"][k]) != clocks
            or set(r["raw_added"][k]) != clocks | (tail if k == "920680.BJ" else set())
            for k in codes
        )
        or r["rows"] != len(codes) * len(clocks)
        or r["raw_checks"]["rows"]
        != r["raw_old"] + sum(map(len, r["raw_added"].values()))
    ):
        raise ValueError("分钟候选的范围、检查、冻结或增减记录不符")
    sources = dict(r["versions"])
    for layer, target in TARGETS.items():
        path = str(target(batch.lake, f, day))
        candidate = str(folder / layer / "candidate.parquet")
        if (
            r["candidates"][layer] != candidate
            or original[layer] != {"path": path, "version": sources.pop(path)}
            or sources.pop(candidate)[0] != r["versions"][path][0]
        ):
            raise ValueError("候选与原分钟文件版本或路径不匹配")
    work.unchanged(sources)
    return folder, r, sources


def _monthly_unit(batch, day, freq, entry):
    base = batch.directory / day / "minutes" / str(freq)
    if not (base / "latest.json").exists():
        return None
    pointer = work.read_json(base / "latest.json")
    folder = base / pointer["input"]
    r = work.read_json(folder / "result.json")
    work.require_confirmation(r, pointer["digest"])
    if r["status"] != "candidate" or r["pending"]:
        return None
    token = minutes.candidate_token(
        day,
        entry,
        freq,
        r["aggregate"],
        r["pages"],
        False,
        monthly=True,
        correct_open=r.get("correct_open", False),
        correct_zero=r.get("correct_zero", False),
        supplement=r.get("supplement"),
    )
    if (
        not r.get("monthly")
        or token != pointer["input"]
        or token != r["input"]
        or r["day"] != day
        or r["freq"] != freq
        or r["frozen"] != entry["frozen"]
        or r["added"] != r["required"]
        or r["missing"]
        or r["conflicts"]
        or not r["candidates"]
        or r["rows"] != sum(map(len, r["added"].values()))
        or r["excluded_post_close"] != sum(map(len, r["excluded_keys"].values()))
    ):
        raise ValueError("分钟候选与本次日线、缺口或排除清单不符")
    if "silver" in r["candidates"] and (
        r["checks"] != dict.fromkeys(NAMES["silver"], 0)
        or r["coverage"]["actual_count"] != r["old"] + r["rows"]
    ):
        raise ValueError("分钟覆盖与实际候选不符")
    if "raw" in r["candidates"] and (
        r["raw_checks"]["rows"] != r["raw_old"] + sum(map(len, r["raw_added"].values()))
        or work.FROZEN.intersection(r["raw_added"])
    ):
        raise ValueError("分钟原始行数或冻结范围不符")
    sources = dict(r["versions"])
    for layer, candidate in r["candidates"].items():
        target = str(TARGETS[layer](batch.lake, freq, day))
        if (
            candidate != str(folder / layer / "candidate.parquet")
            or sources.pop(candidate)[0] != sources.pop(target)[0]
        ):
            raise ValueError("候选路径或文件系统不符")
    if r.get("minute_parent"):
        sources.pop(str(paths.raw_stk_mins_path(batch.lake, 1, day)))
    work.unchanged(sources)
    return folder, r, sources


def _raw_coverage(bundle, before, comparison):
    if not bundle.materialization or not comparison["old_list"]:
        return None
    metadata = events.metadata(bundle.materialization.asset_materialization)
    prior = metadata.get("audit_comparison") or {}
    if (
        metadata.get("audit_file_version") == before
        and prior.get("file_version") == before
        and prior.get("inputs", {}).get(minutes.RAW_LIST) == comparison["old_list"]
    ):
        return comparison["coverage"]
    return None


def _frequency(asset):
    return asset.rsplit("_", 1)[1]


def _state(directory, r, layer, target):
    candidate = r["candidates"][layer]
    for p in (directory, Path(target)):
        work.io._check_path(p)
    fixed = {
        "target": target,
        "before": r["versions"][target],
        "sha256": r[layer + "_sha256"],
        "candidate_identity": r["versions"][candidate],
    }
    path = directory / "file.json"
    if not path.exists():
        work.unchanged(
            {target: fixed["before"], candidate: fixed["candidate_identity"]}
        )
        return dict(fixed, status="candidate")
    state = work.read_json(path)
    if any(state[k] != v for k, v in fixed.items()) or state["result"][
        "input"
    ] != work.digest(r):
        raise ValueError("分钟发布回执与候选不符")
    if state["status"] == "promoted":
        work.files.verify_target(state)
    elif state["status"] in ("validated", "promoting"):
        current = work.files.required_version(Path(target))
        if current == fixed["before"]:
            work.unchanged({candidate: fixed["candidate_identity"]})
        elif (
            state["status"] != "promoting"
            or current[:4] != fixed["candidate_identity"][:4]
        ):
            raise ValueError("分钟目标版本冲突")
    else:
        raise ValueError("未知分钟发布状态")
    return state


def summary(folder, r, layers=None, coverage=None):
    states = []
    for layer in TARGETS:
        p = folder / layer
        if not (p / "file.json").exists():
            continue
        state = work.read_json(p / "file.json")
        if (
            state["result"]["input"] != work.digest(r)
            or state["sha256"] != r[layer + "_sha256"]
        ):
            raise ValueError("分钟发布回执已变化")
        status = state["status"]
        if status == "promoted":
            work.files.verify_target(state)
            if (p / "events.json").exists():
                e = work.read_json(p / "events.json")
                if (
                    e.get("verified")
                    and e["receipt"] == work.digest(state)
                    and not e["missing"]
                    and e["checks"] == list(NAMES[layer])
                ):
                    status = "verified"
        if layers is not None:
            layers[layer] = status
        if coverage is not None and status == "verified":
            coverage[layer] = (
                state["result"].get("coverage", {}).get("status", "pending")
            )
        states.append(status)
    if not states:
        work.unchanged(r["versions"])
        return r["status"]
    return (
        states[0]
        if len(states) == len(r["candidates"]) and len(set(states)) == 1
        else "partial"
    )


def _coverage(db, folder, r, entry, daily):
    path = folder / "coverage.json"
    key = work.digest(r)
    if path.exists():
        saved = work.read_json(path)
        if saved["input"] != key:
            raise ValueError("覆盖统计与候选不符")
        return saved["coverage"]
    p = r["candidates"]["silver"]
    work.unchanged({p: r["versions"][p]})
    actual = dict(
        db.execute(
            "SELECT ts_code,count(*) FROM read_parquet(?, hive_partitioning=false) GROUP BY ts_code",
            [p],
        ).fetchall()
    )
    result = stock_minute_coverage(daily, actual, r["freq"])
    if (
        len(daily) != entry["total"]
        or daily - actual.keys() != set(entry["frozen"])
        or result["extra_count"]
        or result["actual_count"] != r["old"] + r["rows"]
        or any(
            n != len(minutes.source.expected_clocks(r["freq"]))
            for n in set(actual.values())
        )
    ):
        raise ValueError(f"三日分钟覆盖差异超出已核实范围 {result}")
    result["inputs"] = {"silver_stock_daily": version_string(entry["version"])}
    work.unchanged({p: r["versions"][p]})
    work.checkpoint(path, {"input": key, "coverage": result})
    return result


class Release:
    def __init__(self, instance, batch, items, db, cancel):
        if not batch.monthly and (
            batch.operation != "stock-daily-downstream-20261212-01"
            or not set(items) <= set(minutes.PILOT_DATES)
        ):
            raise ValueError("不在三日分钟发布范围")
        for partitions in (
            cn_a_stock_mins_trade_days,
            cn_a_stock_mins_silver_trade_days,
        ):
            if not set(items) <= set(instance.get_dynamic_partitions(partitions.name)):
                raise ValueError("未登记的分钟分区")
        if not batch.monthly:
            manifest = work.read_json(
                batch.directory / "reviews" / "minutes" / f"pilot-{MANIFEST}.json"
            )
            work.require_confirmation(manifest, MANIFEST)
        self.instance, self.batch, self.items, self.db, self.cancel = (
            instance,
            batch,
            items,
            db,
            cancel,
        )
        self.units, self.folders, self.pairs, self.checks = {}, {}, {}, {}
        for day, entry in items.items():
            pair = self.pairs[day] = {}
            refs = minutes.MinuteDay(db, batch, day, entry)
            for f in minutes.recovery.FREQS:
                cancel()
                if batch.monthly:
                    unit = _monthly_unit(batch, day, f, entry)
                    if unit is None:
                        continue
                    folder, r, sources = unit
                else:
                    folder, r, sources = _unit(
                        batch, day, f, entry, manifest[day][str(f)]
                    )
                snapshots = r["snapshots"]
                if any(work.io._identity(Path(p)) != v for p, v in snapshots.items()):
                    refs._references(
                        minutes.bse_supplement(day, f, r["pages"], r.get("supplement"))
                    )
                    if r["reference"] != refs.reference:
                        raise ValueError("当日股票身份、上市区间或停牌已变化")
                    snapshots = refs.snapshots
                self.units[day, f] = (folder, r, {**sources, **snapshots})
                for layer, fn in TARGETS.items():
                    if layer not in r["candidates"]:
                        continue
                    a = _asset(layer, f)
                    self.checks[a] = NAMES[layer]
                    self.folders[day, a] = folder / layer
                    pair[a] = _state(
                        folder / layer, r, layer, str(fn(batch.lake, f, day))
                    )

    def folder(self, d, a):
        return self.folders[d, a]

    def publication(self):
        pending = [
            d
            for d, pair in self.pairs.items()
            if any(s["status"] != "promoted" for s in pair.values())
        ]
        if not pending:
            return {}
        keys = tuple(
            dg.AssetCheckKey(dg.AssetKey(a), n)
            for a, names in self.checks.items()
            for n in names
        )
        if self.batch.monthly:
            live = delivery.scoped_evidence(
                self.instance,
                {
                    d: {
                        events.ASSET: events.CHECKS,
                        **{
                            a: self.checks[a]
                            for a, s in self.pairs[d].items()
                            if s["status"] != "promoted"
                        },
                    }
                    for d in pending
                },
            )
        else:
            live = events.evidence(
                self.instance,
                pending,
                {**self.checks, events.ASSET: events.CHECKS},
                new_runless_checks=keys,
            )
        view = {}
        for day in pending:
            if (
                events.materialization_id(live[events.ASSET, day])
                != self.items[day]["daily_id"]
            ):
                raise ValueError("日线物化已变化")
            view[day] = {}
            for f in minutes.recovery.FREQS:
                if (day, f) not in self.units:
                    continue
                _, r, _ = self.units[day, f]
                for layer in r["candidates"]:
                    a = _asset(layer, f)
                    s = self.pairs[day][a]
                    if self.batch.monthly and s["status"] == "promoted":
                        continue
                    item = {
                        "previous": events.materialization_id(live[a, day]),
                        "before": s["before"],
                        "target": s["target"],
                        "input": work.digest(r),
                        "sha256": s["sha256"],
                        "rows": r["raw_checks"]["rows"]
                        if layer == "raw"
                        else r["old"] + r["rows"],
                    }
                    if self.batch.monthly:
                        item.update(
                            added=r["rows"]
                            if layer == "silver"
                            else r["raw_checks"]["rows"] - r["raw_old"],
                            excluded=r["excluded_post_close"]
                            if layer == "silver"
                            else 0,
                            excluded_digest=work.digest(r["excluded_keys"]),
                            checks=list(self.checks[a]),
                        )
                        if layer == "raw":
                            item["raw_coverage"] = _raw_coverage(
                                live[a, day], s["before"], r["raw_comparison"]
                            )
                    prior = self.folder(day, a) / "prior.json"
                    if prior.exists() and work.read_json(prior) != item:
                        raise ValueError("发布前已有其他物化")
                    view[day][a] = item
        if self.batch.monthly:
            delivery.mark_conflicts(self.instance, view, self.checks, _frequency)
            for day, pair in view.items():
                parent = self.pairs[day].get(_asset("raw", 1))
                for a, item in pair.items():
                    freq = int(_frequency(a)[:-1])
                    r = self.units[day, freq][1]
                    if r.get("minute_parent") and (
                        not parent
                        or parent["sha256"] != r["minute_parent"]
                        or pair.get(_asset("raw", 1), {}).get("blocked")
                    ):
                        item["blocked"] = ["一分钟来源未验收"]
        return view

    def publish(self, view, report):
        coverage = {}
        for d in view:
            daily = None
            for f in minutes.recovery.FREQS:
                self.cancel()
                if (d, f) not in self.units:
                    continue
                folder, r, sources = self.units[d, f]
                if self.batch.monthly:
                    if "silver" in r["candidates"]:
                        coverage[d, f] = r["coverage"]
                    continue
                if not (folder / "coverage.json").exists() and daily is None:
                    daily_path = paths.silver_stock_daily_path(self.batch.lake, d)
                    daily = {
                        row[0]
                        for row in self.db.execute(
                            "SELECT ts_code FROM read_parquet(?,hive_partitioning=false) WHERE trade_date=?::DATE",
                            [str(daily_path), d],
                        ).fetchall()
                    }
                coverage[d, f] = _coverage(self.db, folder, r, self.items[d], daily)
                work.unchanged(sources)

        def replace(key):
            d, f, layer = key
            a = _asset(layer, f)
            s = self.pairs[d][a]
            if view[d][a].get("blocked"):
                return {"skipped": True, "pending": 1}
            if s["status"] == "promoted":
                return {"skipped": True}
            path = self.folder(d, a)
            item = view[d][a]
            _, r, sources = self.units[d, f]
            sources = dict(sources)
            if r.get("minute_parent"):
                one = self.pairs[d][_asset("raw", 1)]
                sources[one["target"]] = one["after"]
            if layer == "silver":
                raw = self.pairs[d].get(_asset("raw", f))
                if raw:
                    sources[raw["target"]] = raw["after"]
                if self.batch.monthly and f != 1:
                    one_path = paths.raw_stk_mins_path(self.batch.lake, 1, d)
                    sources.setdefault(
                        str(one_path), work.files.required_version(one_path)
                    )
            work.unchanged(sources)
            if not (path / "prior.json").exists():
                work.checkpoint(path / "prior.json", item)
            if s["status"] == "candidate":
                result = {
                    "input": item["input"],
                    "rows": item["rows"],
                    "freq": f,
                    "layer": layer,
                    "daily_id": self.items[d]["daily_id"],
                    "checks": dict.fromkeys(self.checks[a], 0),
                }
                if item.get("raw_coverage"):
                    result["coverage"] = item["raw_coverage"]
                if layer == "silver":
                    result.update(checks=r["checks"], coverage=coverage[d, f])
                    if self.batch.monthly:
                        deps = {
                            "silver_stock_daily": paths.silver_stock_daily_path(
                                self.batch.lake, d
                            ),
                            "silver_stock_identity_map": paths.silver_stock_identity_map_path(
                                self.batch.lake
                            ),
                            "silver_stock_suspend_daily": paths.silver_stock_suspend_daily_path(
                                self.batch.lake, d
                            ),
                            _asset("raw", f): paths.raw_stk_mins_path(
                                self.batch.lake, f, d
                            ),
                            _asset("raw", 1): paths.raw_stk_mins_path(
                                self.batch.lake, 1, d
                            ),
                        }
                        result["audit_input_versions"] = {
                            k: version_string(sources[str(v)]) for k, v in deps.items()
                        }
                work.checkpoint(
                    path / "file.json",
                    dict(
                        s,
                        status="validated",
                        result=result,
                        sources=sources,
                        updated=datetime.now(events.SHANGHAI).isoformat(),
                    ),
                )
            with work.io._writer_lock(
                self.batch.staging / "stock_daily_downstream" / "locks" / a / d
            ):
                self.pairs[d][a] = work.promote(
                    path, Path(s["target"]), item["input"], self.cancel
                )
            return {"rows": item["rows"], "file_bytes": s["candidate_identity"][2]}

        units = [
            (d, f, layer)
            for d in view
            for f in minutes.recovery.FREQS
            for layer in TARGETS
            if _asset(layer, f) in view[d]
        ]
        return work.run_units("publish-minutes", units, replace, self.cancel, report)

    def inspect(self):
        ready = {}
        for d, pair in self.pairs.items():
            if self.batch.monthly:
                unfinished = {
                    _frequency(a) for a, s in pair.items() if s["status"] != "promoted"
                }
                pair = {
                    a: s for a, s in pair.items() if _frequency(a) not in unfinished
                }
            if pair:
                ready[d] = pair
            for a, s in pair.items():
                if s["status"] != "promoted":
                    raise ValueError("必须先发布所有分钟候选")
                data = s["result"]
                work.unchanged({**s["sources"], s["target"]: s["after"]})
                if (
                    a != _asset(data["layer"], data["freq"])
                    or data["checks"] != dict.fromkeys(self.checks[a], 0)
                    or data["daily_id"] != self.items[d]["daily_id"]
                    or data["rows"]
                    != work.read_json(self.folder(d, a) / "prior.json")["rows"]
                ):
                    raise ValueError("分钟检查、行数或分区归属冲突")
                if data["layer"] == "silver":
                    raw = pair.get(_asset("raw", data["freq"]))
                    if (raw and s["sources"][raw["target"]] != raw["after"]) or data[
                        "coverage"
                    ]["actual_count"] != data["rows"]:
                        raise ValueError("Silver 来源与已发布文件不一致")
        return delivery.inspect_records(
            self.instance,
            ready,
            self.checks,
            self.folder,
            verify=_verify,
            monthly=self.batch.monthly,
            group=_frequency,
            new_runless_checks=()
            if self.batch.monthly
            else tuple(
                dg.AssetCheckKey(dg.AssetKey(a), n)
                for a, names in self.checks.items()
                for n in names
                if all(
                    not (self.folder(d, a) / "events.json").exists() for d in self.items
                )
            ),
        )

    def register(self, confirm, report):
        return delivery.register_records(
            self.instance,
            self.checks,
            self.inspect,
            self.folder,
            _event,
            confirm,
            self.cancel,
            report,
        )


def _event(day, a, r, name, mat):
    data = r["result"]
    extra = {
        "trade_date": day,
        "partition_key": day,
        "freq": data["freq"],
        "audit_file_version": r["after"],
        "file_sha256": r["sha256"],
        "history_receipt": work.digest(r),
        "daily_id": data["daily_id"],
    }
    key = dg.AssetKey(a)
    if name == delivery.MATERIALIZE:
        if data["layer"] == "raw" and "coverage" in data:
            extra["audit_comparison"] = dict(data["coverage"], file_version=r["after"])
        if "audit_input_versions" in data:
            extra["audit_input_versions"] = data["audit_input_versions"]
        schema = (
            RAW_STK_MINS_SCHEMA if data["layer"] == "raw" else SILVER_STK_MINS_SCHEMA
        )
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=events.build_materialization_metadata(
                uri=r["target"],
                row_count=data["rows"],
                observed_columns=[c.name for c in schema],
                extra_metadata=extra,
            ),
        )
    if name == rules.SILVER_STK_MINS_REFERENCE_COVERAGE_CHECK:
        extra["audit_coverage"] = dict(data["coverage"], file_version=r["after"])
    if name == rules.RAW_STK_MINS_KEY_INTEGRITY_CHECK:
        extra.update(partition_set=cn_a_stock_mins_trade_days.name, is_registered=True)
        if "coverage" in data:
            extra["audit_coverage"] = dict(data["coverage"], file_version=r["after"])
    return events.AssetCheckEvaluation(
        asset_key=key,
        partition=day,
        check_name=name,
        passed=True,
        blocking=True,
        metadata=events.build_check_metadata(
            check_scope=SCOPES[NAMES[data["layer"]].index(name)],
            checked_row_count=data["rows"],
            failed_row_count=data["checks"][name],
            file_path=r["target"],
            extra_metadata=extra,
        ),
        target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
    )


def _verify(r, event, name):
    m = events.metadata(event)
    data = r["result"]
    if data["layer"] == "raw" and name in (
        None,
        rules.RAW_STK_MINS_KEY_INTEGRITY_CHECK,
    ):
        expected = (
            dict(data["coverage"], file_version=r["after"])
            if "coverage" in data
            else None
        )
        if m.get("audit_coverage" if name else "audit_comparison") != expected:
            raise ValueError("Raw 覆盖证据与已核实取数名单不符")
    if (
        m.get("audit_file_version") != r["after"]
        or m.get("file_sha256") != r["sha256"]
        or m.get("freq") != data["freq"]
        or event.partition != m.get("trade_date")
        or (
            not name
            and (
                m.get("dagster/row_count") != data["rows"]
                or m.get("dagster/uri") != r["target"]
                or m.get("audit_input_versions") != data.get("audit_input_versions")
            )
        )
        or (
            name
            and (
                m.get("failed_row_count") != 0
                or m.get("checked_row_count") != data["rows"]
            )
        )
        or (
            name == rules.SILVER_STK_MINS_REFERENCE_COVERAGE_CHECK
            and m.get("audit_coverage")
            != dict(data["coverage"], file_version=r["after"])
        )
    ):
        raise ValueError("分钟物化或检查与实际文件不一致")


def sample(instance, day):
    return {
        layer: check(instance, day).reason
        for layer, check in (
            ("raw", readiness.raw_stk_mins_ready_for_trade_date),
            ("silver", readiness.silver_stk_mins_ready_for_trade_date),
        )
    }
