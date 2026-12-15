"""Receipt-driven market turnover repair. Each stage has its own read-only preview."""

from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

import dagster as dg

from orchestrator.defs import duckdb_sql as sql
from orchestrator.defs import paths
from orchestrator.defs import wealth_market_turnover_contract as wmt
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap import stock_daily_downstream_minutes as minutes
from orchestrator.defs.bootstrap import stock_daily_history_events as events
from orchestrator.defs.partitions import cn_a_stock_mins_silver_trade_days
from orchestrator.defs.prod_db import wealth_market_turnover as prod
from orchestrator.defs.resources import ProdPostgresWriteResource
from orchestrator.defs.run_contracts.metadata import CheckScope

STAGES = ("turnover", "publish-turnover", "register-turnover", "prod-turnover")
ASSET = "gold_wealth_market_turnover"
SERVING = "prod_core_wealth_market_turnover"
CHECK = wmt.WEALTH_MARKET_TURNOVER_CHECK_NAME
CHECKS = {ASSET: (CHECK,)}
KEYS = (dg.AssetCheckKey(dg.AssetKey(ASSET), CHECK),)
FREQS = tuple(wmt.STK_MINS_FREQS)
FIRST_INSERT_DAY = "2024-11-28"


def month_impact(batch, day, entry, receipts=None):
    """Read only minute receipts. A changed file outside the session has no turnover impact."""
    if day < "2021-11-15":
        return "historical_exception", {}
    bse = any(c.endswith(".BJ") for c in entry["impact"]["codes"])
    if not set(entry["impact"]["codes"]) - work.FROZEN and not bse:
        return "frozen_only", {}
    unchanged = {}
    changed = False
    for f in FREQS:
        if receipts is None:
            base = batch.directory / day / "minutes" / str(f)
            if not (base / "latest.json").exists():
                return "minutes_pending", {}
            pointer = work.read_json(base / "latest.json")
            folder = base / pointer["input"]
            r = work.read_json(folder / "result.json")
            work.require_confirmation(r, pointer["digest"])
        elif f in receipts:
            r, layers = receipts[f]
        else:
            return "minutes_pending", {}
        if (
            r["day"] != day
            or r["freq"] != f
            or r["pending"]
            or (
                day
                in (
                    "2021-11-15",
                    "2021-11-16",
                    "2023-04-12",
                    "2023-05-11",
                    "2023-07-11",
                    FIRST_INSERT_DAY,
                    "2025-12-11",
                )
                and "silver" not in r["candidates"]
            )
            or r["status"] not in ("covered", "candidate")
        ):
            return "minutes_pending", {}
        if "silver" in r["candidates"]:
            if receipts is None:
                path = folder / "silver" / "events.json"
                if not path.exists() or not work.read_json(path).get("verified"):
                    return "minutes_pending", {}
            elif layers.get("silver") != "verified":
                return "minutes_pending", {}
            changed |= bool(r["rows"])
        else:
            path = str(paths.silver_stk_mins_path(batch.lake, f, day))
            unchanged[f] = (r["versions"][path], r["unchanged_counts"])
    return ("rebuild" if bse or changed else "unaffected"), unchanged


def _inputs(batch, day, entry, unchanged=None, live=None, *, pointers=None):
    """The Silver release already validated every bar. Only bind its receipts here."""
    base = batch.directory / day
    daily = str(paths.silver_stock_daily_path(batch.lake, day))
    projection = str(base / "projection.parquet")
    versions = {
        daily: entry["version"],
        projection: work.files.required_version(Path(projection)),
    }
    ids = {events.ASSET: entry["daily_id"]}
    counts = {}
    for freq in FREQS:
        if unchanged and freq in unchanged:
            version, observed = unchanged[freq]
            path = str(paths.silver_stk_mins_path(batch.lake, freq, day))
            asset = f"silver_stk_mins_{freq}m"
            mid = delivery.current_proof(
                live[asset, day], day, version, minutes.SILVER_STK_MINS_CHECK_NAMES
            )
            if not mid:
                return None
            metadata = events.metadata(
                live[asset, day].materialization.asset_materialization
            )
            inputs = metadata.get("audit_input_versions") or {}
            # Same daily and Raw versions required by the native Silver coverage audit.
            if inputs.get(events.ASSET) != minutes.version_string(entry["version"]):
                return None
            for raw_freq in sorted({freq, 1}):
                raw_path = paths.raw_stk_mins_path(batch.lake, raw_freq, day)
                raw_version = work.io._identity(raw_path)
                if not raw_version or inputs.get(
                    f"raw_stk_mins_{raw_freq}m"
                ) != minutes.version_string(raw_version):
                    return None
            versions[path] = version
            ids[asset] = mid
            counts[str(freq)] = observed
            continue
        p = base / "minutes" / str(freq)
        pointer = (
            pointers[freq]
            if pointers is not None
            else work.read_json(p / "latest.json")
        )
        folder = p / pointer["input"] / "silver"
        state = work.read_json(folder / "file.json")
        event = work.read_json(folder / "events.json")
        result = state["result"]
        path = str(paths.silver_stk_mins_path(batch.lake, freq, day))
        if (
            state["target"] != path
            or state["status"] != "promoted"
            or not event.get("verified")
            or event["missing"]
            or not event["current"]
            or event["receipt"] != work.digest(state)
            or event["checks"] != list(minutes.SILVER_STK_MINS_CHECK_NAMES)
            or result["checks"] != dict.fromkeys(minutes.SILVER_STK_MINS_CHECK_NAMES, 0)
            or result["input"] != pointer["digest"]
            or result["daily_id"] != entry["daily_id"]
            or result["freq"] != freq
            or result["layer"] != "silver"
            or state["sources"][daily] != entry["version"]
            or state["sources"][projection] != versions[projection]
        ):
            raise ValueError(f"{day} {freq} 分钟发布证据不匹配")
        versions[path] = state["after"]
        ids[f"silver_stk_mins_{freq}m"] = event["current"]
        counts[str(freq)] = [result["rows"], result["coverage"]["actual_code_count"]]
    work.unchanged(versions)
    return {
        "versions": versions,
        "ids": ids,
        "counts": counts,
        "day": day,
        "rule": wmt.WEALTH_MARKET_TURNOVER_BUILD_VERSION,
    }


def _canonical(rows):
    columns = [c for c in wmt.GOLD_WEALTH_MARKET_TURNOVER_COLUMNS if c != "built_at"]
    return {
        row["freq"]: wmt._normalise_compare_row([row[c] for c in columns])
        for row in rows
    }


def _rows(db, relation):
    columns = wmt.GOLD_WEALTH_MARKET_TURNOVER_COLUMNS
    rows = db.execute(
        f"SELECT {', '.join(columns)} FROM {relation} ORDER BY freq"
    ).fetchall()
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _calculate(db, root, projection, day, candidate, counts, cancel, previous=None):
    source = wmt.wealth_market_turnover_source_paths(root, day)
    union = " UNION ALL ".join(
        wmt._silver_stk_mins_source_select(x) for x in source.minute_paths
    )
    db.execute(f"CREATE TEMP TABLE turnover_minutes AS {union}")
    db.execute(f"""CREATE TEMP TABLE turnover_bse AS SELECT ts_code,bj_vol AS vol,bj_amount AS amount
        FROM {sql.read_parquet(projection, hive_partitioning=False)} WHERE ends_with(ts_code,'.BJ')""")
    cancel()
    # The three pilot days contain BSE stocks. Every frequency must have exactly
    # one closing row per daily BSE code, and no additional BSE codes.
    bad = db.execute(
        """WITH expected AS (
          SELECT unnest_freq.freq,b.ts_code FROM turnover_bse b CROSS JOIN unnest(?::INTEGER[]) unnest_freq(freq)
        ), observed AS (
          SELECT freq,ts_code,countif(trade_time::TIME=TIME '15:00:00') AS n
          FROM turnover_minutes WHERE ends_with(ts_code,'.BJ') GROUP BY freq,ts_code)
        SELECT count(*) FROM expected e FULL JOIN observed o USING(freq,ts_code)
        WHERE e.ts_code IS NULL OR o.n IS DISTINCT FROM 1""",
        [list(FREQS)],
    ).fetchone()[0]
    if bad:
        raise ValueError(f"{day} 北交所代码或唯一收盘点不符 {bad}")
    relations = {
        "minute_source_sql": "SELECT * FROM turnover_minutes",
        "daily_relation": "turnover_bse",
    }
    stats = wmt.summarize_bse_relations(
        connection=db, expected_freqs=FREQS, **relations
    )
    query = wmt.turnover_relation_sql(
        source_unions=relations["minute_source_sql"],
        daily_relation="turnover_bse",
        selected_freqs=FREQS,
        partition_key=day,
        built_at_sql="current_timestamp",
    )
    db.execute(f"CREATE TEMP TABLE turnover_result AS {query}")
    calculated = _canonical(_rows(db, "turnover_result"))
    if previous:
        same = [f for f in FREQS if previous[f] == calculated[f]]
        if same:
            db.execute(
                """UPDATE turnover_result AS t SET built_at = old.built_at
                FROM turnover_previous AS old WHERE t.freq=old.freq
                AND t.freq IN (SELECT unnest(?::INTEGER[]))""",
                [same],
            )
    cancel()
    db.execute(
        sql.copy_query_to_parquet(
            "SELECT * FROM turnover_result ORDER BY freq", candidate
        )
    )
    audit = wmt.audit_gold_wealth_market_turnover_file_contract(
        connection=db, target_path=candidate, partition_key=day
    )
    if not audit.passed:
        raise ValueError(f"{day} 成交额文件检查失败 {audit.reason_code}")
    rows = wmt.wealth_market_turnover_canonical_rows(connection=db, path=candidate)
    if rows != calculated:
        raise ValueError(f"{day} 文件与五频计算结果不一致")
    for f, r in rows.items():
        points = r["points_json"]
        if (
            [r["source_row_count"], r["security_count"]] != counts[str(f)]
            or [p["tradeTimeTs"] for p in points]
            != [
                day + " " + clock for clock in sorted(minutes.source.expected_clocks(f))
            ]
            or sum(Decimal(p["amount"]) for p in points) != Decimal(r["total_amount"])
            or sum(p["vol"] for p in points) != r["total_vol"]
            or sum(p["securityCount"] for p in points) != r["source_row_count"]
        ):
            raise ValueError(f"{day} {f} 分钟来源、时点或汇总不符")
    return rows, asdict(stats)


def build(db, batch, day, source, before, cancel, *, directory=None):
    if directory is None:
        directory = batch.directory / day / ASSET
    target = paths.gold_wealth_market_turnover_path(batch.lake, day)
    versions = source["versions"]
    work.unchanged({**versions, str(target): before})
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / "candidate.parquet"
    work.io._check_path(candidate)
    try:
        db.execute(
            "CREATE TEMP TABLE turnover_previous AS SELECT * FROM "
            + sql.read_parquet(target, hive_partitioning=False)
        )
        previous = _rows(db, "turnover_previous")
        old = _canonical(previous)
        if (
            len(previous) != len(FREQS)
            or set(old) != set(FREQS)
            or any(
                r["trade_date"] != day
                or r["market"] != wmt.WEALTH_MARKET_TURNOVER_MARKET
                or r["type"] != wmt.WEALTH_MARKET_TURNOVER_TYPE
                for r in old.values()
            )
        ):
            raise ValueError("原成交额日期或频率不符")
        rows, stats = _calculate(
            db,
            batch.lake,
            batch.directory / day / "projection.parquet",
            day,
            candidate,
            source["counts"],
            cancel,
            old if batch.monthly else None,
        )
    finally:
        for table in (
            "turnover_result",
            "turnover_bse",
            "turnover_minutes",
            "turnover_previous",
        ):
            db.execute(f"DROP TABLE IF EXISTS temp.{table}")
    changes = [f for f in FREQS if old[f] != rows[f]]
    result = {
        "input": work.digest(source),
        "day": day,
        "ids": source["ids"],
        "changed": changes,
        "before_hash": work.digest(old),
        "after_hash": work.digest(rows),
        "bse": stats,
        "summary": {
            str(f): [
                old[f]["security_count"],
                r["security_count"],
                r["source_row_count"],
                old[f]["total_amount"],
                r["total_amount"],
                len(r["points_json"]),
            ]
            for f, r in rows.items()
        },
        "checks": {CHECK: 0},
    }
    work.seal_candidate(
        directory, target, versions, before, result, equivalent=not changes
    )
    return {
        "rows": len(rows),
        "file_bytes": sum(
            v[2]
            for k, v in versions.items()
            if k != str(paths.silver_stock_daily_path(batch.lake, day))
        ),
    }


def _event(day, asset, r, name, mat):
    data = r["result"]
    extra = {
        "trade_date": day,
        "partition_key": day,
        "audit_file_version": r["after"],
        "file_sha256": r["sha256"],
        "history_receipt": work.digest(r),
        "source_materializations": data["ids"],
        "curve_sha256": data["after_hash"],
        "freqs": list(FREQS),
    }
    if "build_version" in data:
        extra["build_version"] = data["build_version"]
    key = dg.AssetKey(asset)
    if name == delivery.MATERIALIZE:
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=events.build_materialization_metadata(
                uri=r["target"],
                row_count=len(FREQS),
                observed_columns=wmt.GOLD_WEALTH_MARKET_TURNOVER_COLUMNS,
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
            check_scope=CheckScope.RECONCILIATION,
            checked_row_count=len(FREQS),
            failed_row_count=data["checks"][name],
            file_path=r["target"],
            extra_metadata=extra,
        ),
        target_materialization_data=events.AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
    )


def _verify(r, event, name):
    md = events.metadata(event)
    if (
        event.partition != r["result"]["day"]
        or md.get("audit_file_version") != r["after"]
        or md.get("curve_sha256") != r["result"]["after_hash"]
        or md.get("file_sha256") != r["sha256"]
        or md.get("source_materializations") != r["result"]["ids"]
        or (
            "build_version" in r["result"]
            and md.get("build_version") != r["result"]["build_version"]
        )
        or (
            name
            and (
                md.get("failed_row_count") != 0
                or md.get("checked_row_count") != len(FREQS)
            )
        )
        or (
            not name
            and (
                md.get("dagster/row_count") != len(FREQS)
                or md.get("dagster/uri") != r["target"]
            )
        )
    ):
        raise ValueError("成交额登记与结果不符")


def _read(connection, day, *, preview=False):
    with connection.cursor() as cursor:
        cursor.execute(
            prod.PROD_CORE_WEALTH_MARKET_TURNOVER_SELECT_SQL,
            (wmt.WEALTH_MARKET_TURNOVER_TYPE, wmt.WEALTH_MARKET_TURNOVER_MARKET, day),
        )
        rows = cursor.fetchall()
        if day == FIRST_INSERT_DAY and not rows:
            return ()
        if preview and len(rows) != len(FREQS):
            return None
        return prod._normalize_read_back_rows(rows, partition_key=day)


def _current_state(rows, data):
    if data["day"] == FIRST_INSERT_DAY and not rows:
        return "insert"
    sha = work.digest(_canonical(rows))
    if sha == data["after_hash"]:
        return "matched"
    if data["day"] == FIRST_INSERT_DAY:
        raise ValueError("生产首次写入要求当日为空或与目标一致")
    if sha != data["before_hash"]:
        raise ValueError("生产成交额与原始或目标曲线均不一致")
    return "replace"


def _sync(resource, db, day, state, path, decision, cancel):
    data = state["result"]
    versions = {**state["sources"], state["target"]: state["after"]}
    work.unchanged(versions)
    gold = prod._normalize_gold_rows(
        rows=_rows(
            db, sql.read_parquet(Path(state["target"]), hive_partitioning=False)
        ),
        partition_key=day,
    )
    if work.digest(_canonical(gold)) != data["after_hash"]:
        raise ValueError("成交额正式文件已改变")
    work.checkpoint(path, dict(decision, status="intent"))
    cancel()
    connect = (
        resource.connect
        if decision["action"] in ("replace", "insert")
        else resource.connect_readonly
    )
    with connect() as cx:
        previous = _read(cx, day)
        action = _current_state(previous, data)
        if action != decision["action"]:
            raise ValueError("生产状态已变化，重新预览")
        if action == "insert":
            work.unchanged(versions)
            cancel()
            with cx.cursor() as cursor:
                cursor.executemany(
                    prod.PROD_CORE_WEALTH_MARKET_TURNOVER_INSERT_SQL,
                    [prod._insert_params(row) for row in gold],
                )
            if prod._rows_by_freq(_read(cx, day)) != prod._rows_by_freq(gold):
                raise ValueError("生产首次写入五行与 Gold 不符")
        elif action == "replace":
            work.unchanged(versions)
            cancel()
            prod.replace_prod_core_wealth_market_turnover_partition(
                connection=cx, rows=gold, partition_key=day
            )
    if action in ("replace", "insert"):
        with resource.connect_readonly() as cx:
            current = _read(cx, day)
        if prod._rows_by_freq(current) != prod._rows_by_freq(gold):
            raise ValueError("生产提交后五行与 Gold 不符")
    else:
        current = previous
    work.unchanged(versions)
    work.checkpoint(
        path,
        dict(
            decision,
            status="verified",
            rows=len(current),
            points_hash=prod._points_json_hash(current),
            amount={str(r["freq"]): str(r["total_amount"]) for r in current},
        ),
    )
    return {"rows": len(current), "skipped": action == "matched"}


def publish_partition(batch, day, directory, target, item, cancel):
    prior = directory / "prior.json"
    with work.io._writer_lock(
        batch.staging / "stock_daily_downstream" / "locks" / ASSET / day
    ):
        if not prior.exists():
            work.checkpoint(prior, item)
        r = work.promote(directory, target, item["input"], cancel)
    return {"rows": len(FREQS), "file_bytes": r["after"][2]}


class Pilot:
    def __init__(self, instance, batch, items, db, cancel, report):
        if not batch.monthly and (
            batch.operation != "stock-daily-downstream-20261212-01"
            or not set(items) <= set(minutes.PILOT_DATES)
        ):
            raise ValueError("仅允许三日成交额试点")
        if not set(items) <= set(
            instance.get_dynamic_partitions(cn_a_stock_mins_silver_trade_days.name)
        ):
            raise ValueError("成交额分区尚未登记")
        self.instance, self.batch, self.db = instance, batch, db
        self.cancel, self.report = cancel, report
        self.sources = {}
        self.records = {}
        self.excluded = {}
        scopes = {}
        if batch.monthly:
            for day, entry in items.items():
                cancel()
                status, same = month_impact(batch, day, entry)
                if status == "rebuild":
                    scopes[day] = same
                else:
                    self.excluded[day] = status
        live = delivery.scoped_evidence(
            instance,
            {
                d: {
                    f"silver_stk_mins_{f}m": minutes.SILVER_STK_MINS_CHECK_NAMES
                    for f in same
                }
                for d, same in scopes.items()
                if same
            },
        )
        for day, entry in items.items():
            cancel()
            if day in self.excluded:
                continue
            source = _inputs(batch, day, entry, scopes.get(day), live)
            if source is None:
                self.excluded[day] = "minute_evidence_pending"
                continue
            self.sources[day] = source
            file = self.folder(day) / "file.json"
            if not file.exists():
                continue
            r = work.read_json(file)
            result = r["result"]
            if (
                r["target"] != str(self.target(day))
                or result["day"] != day
                or r["sources"] != source["versions"]
                or result["input"] != work.digest(source)
                or result["checks"] != {CHECK: 0}
                or result["ids"] != source["ids"]
            ):
                raise ValueError("成交额文件回执与当前输入不符")
            if r["status"] in ("promoted", "equivalent"):
                work.files.verify_target(r)
            elif r["status"] == "validated":
                work.unchanged(
                    {
                        r["target"]: r["before"],
                        str(file.parent / "candidate.parquet"): r["candidate_identity"],
                    }
                )
            elif r["status"] != "promoting":
                raise ValueError("未知成交额文件状态")
            self.records[day] = r

    def folder(self, day, asset=ASSET):
        return self.batch.directory / day / asset

    def target(self, day):
        return paths.gold_wealth_market_turnover_path(self.batch.lake, day)

    def _upstream(self, days, publish):
        if not days:
            return {}
        scope = dict.fromkeys(self.sources[days[0]]["ids"], ())
        if publish:
            scope.update(CHECKS)
        live = events.evidence(
            self.instance,
            days,
            scope,
            new_runless_checks=KEYS if publish and not self.batch.monthly else (),
        )
        for day in days:
            if any(
                events.materialization_id(live[a, day]) != i
                for a, i in self.sources[day]["ids"].items()
            ):
                raise ValueError(f"{day} 成交额上游物化与已验收证据不符")
        return live

    def candidates(self):
        days = [d for d in self.sources if d not in self.records]
        self._upstream(days, False)
        return {
            d: {
                "target": str(self.target(d)),
                "before": work.files.required_version(self.target(d)),
                "input": work.digest(self.sources[d]),
                "counts": self.sources[d]["counts"],
            }
            for d in days
        }

    def publication(self):
        if self.records.keys() != self.sources.keys():
            raise ValueError("缺少成交额候选")
        days = [
            d
            for d, r in self.records.items()
            if r["status"] in ("validated", "promoting")
        ]
        live = self._upstream(days, True)
        view = {}
        for d in days:
            r = self.records[d]
            data = r["result"]
            prior = self.folder(d) / "prior.json"
            item = {
                "previous": events.materialization_id(live[ASSET, d]),
                "target": r["target"],
                "before": r["before"],
                "sha256": r["sha256"],
                "input": data["input"],
                "summary": data["summary"],
                "before_hash": data["before_hash"],
                "after_hash": data["after_hash"],
                "changed": data["changed"],
                "bse": data["bse"],
            }
            if prior.exists() and work.read_json(prior) != item:
                raise ValueError("成交额发布前物化已变化")
            view[d] = item
        if self.batch.monthly:
            delivery.mark_conflicts(
                self.instance, {d: {ASSET: item} for d, item in view.items()}, CHECKS
            )
        return view

    def publish(self, day, item):
        return publish_partition(
            self.batch, day, self.folder(day), self.target(day), item, self.cancel
        )

    def _published(self):
        if not self.batch.monthly and (
            self.records.keys() != self.sources.keys()
            or any(
                r["status"] not in ("promoted", "equivalent")
                for r in self.records.values()
            )
        ):
            raise ValueError("成交额文件未完成发布")
        return {d: r for d, r in self.records.items() if r["status"] == "promoted"}

    def inspect(self):
        records = self._published()
        for r in records.values():
            work.unchanged({**r["sources"], r["target"]: r["after"]})
        if not records:
            return {}, {}, {}
        fresh = all(not (self.folder(d) / "events.json").exists() for d in records)
        return delivery.inspect_records(
            self.instance,
            {d: {ASSET: r} for d, r in records.items()},
            CHECKS,
            self.folder,
            verify=_verify,
            monthly=self.batch.monthly,
            new_runless_checks=KEYS if fresh and not self.batch.monthly else (),
        )

    def serving(self, resource, reviewed=None):
        view = {}
        for d, r in self._published().items():
            self.cancel()
            path = self.folder(d) / "events.json"
            event = work.read_json(path) if path.exists() else {}
            if (
                not event.get("verified")
                or event["missing"]
                or event["checks"] != [CHECK]
                or event["receipt"] != work.digest(r)
                or not event["current"]
            ):
                raise ValueError("成交额检查未验收")
            item = {
                "materialization": event["current"],
                "receipt": event["receipt"],
                "before": r["result"]["before_hash"],
                "target": r["result"]["after_hash"],
            }
            sync = self.folder(d) / "prod.json"
            if sync.exists():
                saved = work.read_json(sync)
                if any(saved[k] != v for k, v in item.items()):
                    raise ValueError("生产提交回执归属冲突")
                if saved["status"] == "verified":
                    continue
            view[d] = item
        if view:
            live = events.evidence(self.instance, view, {ASSET: ()})
            for d, item in view.items():
                if events.materialization_id(live[ASSET, d]) != item["materialization"]:
                    raise ValueError("生产同步前 Gold 物化已变化")
            if reviewed is not None:
                # Rebind the preview to current receipts. Re-read actual values
                # only in the per-day transaction, immediately before replacement.
                for d, item in view.items():
                    item["action"] = reviewed[d]["action"]
                    if reviewed[d].get("blocked"):
                        item["blocked"] = reviewed[d]["blocked"]
            else:
                with resource.connect_readonly() as cx:
                    for d, item in view.items():
                        self.cancel()
                        rows = _read(cx, d, preview=self.batch.monthly)
                        if rows is None:
                            item.update(action="hold", blocked="生产未有完整五行")
                            continue
                        data = self.records[d]["result"]
                        try:
                            item["action"] = _current_state(rows, data)
                        except ValueError as exc:
                            if not self.batch.monthly:
                                raise
                            item.update(action="hold", blocked=str(exc))
        return view

    def execute(self, stage, apply, confirm, resource=None, *, reviewed=None):
        if stage == "register-turnover":
            if apply:
                return delivery.register_records(
                    self.instance,
                    CHECKS,
                    self.inspect,
                    self.folder,
                    _event,
                    confirm,
                    self.cancel,
                    self.report,
                )
            view = self.inspect()[0]
        elif stage == "turnover":
            view = self.candidates()
        elif stage == "publish-turnover":
            view = self.publication()
        elif stage == "prod-turnover":
            resource = resource or ProdPostgresWriteResource()
            view = self.serving(resource, reviewed if apply else None)
        else:
            raise ValueError(stage)
        if not apply:
            return {
                "preview": view,
                "confirmation": work.digest(view),
                **({"excluded": self.excluded} if self.batch.monthly else {}),
            }
        work.require_confirmation(view, confirm)

        def run(day):
            if view[day].get("blocked"):
                return {"skipped": True, "pending": 1}
            if stage == "turnover":
                return build(
                    self.db,
                    self.batch,
                    day,
                    self.sources[day],
                    view[day]["before"],
                    self.cancel,
                )
            if stage == "publish-turnover":
                return self.publish(day, view[day])
            return _sync(
                resource,
                self.db,
                day,
                self.records[day],
                self.folder(day) / "prod.json",
                view[day],
                self.cancel,
            )

        return work.run_units(stage, view, run, self.cancel, self.report)
