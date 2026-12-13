"""Offline DC member corrections. Scope and real response fingerprints: onboarding LLD §15."""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

import dagster as dg

from orchestrator.defs import paths
from orchestrator.defs.asset_guards import dc_board_lake_readiness as raw_guard
from orchestrator.defs.asset_guards import (
    dc_board_silver_lake_readiness as silver_guard,
)
from orchestrator.defs.assets import dc_board_silver as silver
from orchestrator.defs.assets.dc_board import _dc_member_rows_fingerprint
from orchestrator.defs.bootstrap import stock_daily_downstream as work
from orchestrator.defs.bootstrap import stock_daily_downstream_events as delivery
from orchestrator.defs.bootstrap.stock_daily_history_plan import digest, read_json
from orchestrator.defs.daily_data_audit import board_jobs, evidence, summary
from orchestrator.defs.daily_data_audit.registry import AuditTarget
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io.dc_board_candidate import (
    assert_dc_board_candidate_can_promote,
)
from orchestrator.defs.partitions import cn_a_dc_member_trade_days
from orchestrator.defs.run_contracts.dc_board import (
    DC_MEMBER_FIELDS,
    RAW_DC_MEMBER_CHECKS,
    SILVER_DC_MEMBER_CHECKS,
)
from orchestrator.defs.run_contracts.metadata import (
    CheckScope,
    build_check_metadata,
    build_materialization_metadata,
)

RAW = "raw_tushare_dc_member"
SILVER = "silver_dc_member"
CHECKS = {RAW: RAW_DC_MEMBER_CHECKS, SILVER: SILVER_DC_MEMBER_CHECKS}
CONTRACT = board_jobs.DC_MEMBER_REVIEW_CONTRACT
CLASSIFICATION = "eastmoney_dc_concept_classification.cn_a.v2"


@dataclass(frozen=True)
class Board:
    old: int
    added: int
    up: int
    down: int
    unpriced: int
    fingerprint: str


@dataclass(frozen=True)
class Day:
    previous: str
    following: str
    total: int
    raw_id: int
    silver_id: int
    raw_fingerprint: str
    boards: dict[str, Board]

    @property
    def expected(self):
        return self.total + sum(b.added for b in self.boards.values())


DAYS = {
    "2026-10-20": Day(
        "2026-10-19",
        "2026-10-21",
        98858,
        7684976,
        7686517,
        "395a282143bcf7ca1cf0fee48720c61869a8051880650637e0110d3d4c4f295e",
        {
            "BK1124.DC": Board(
                6,
                50,
                42,
                14,
                0,
                "88ef1419832c1e1210d9dd8084ac4bec586235b5de2d27fdd13a000a0d8a288a",
            ),  # 毫米波概念
        },
    ),
    "2026-11-13": Day(
        "2026-11-12",
        "2026-11-16",
        104011,
        8090555,
        8090611,
        "8416f24e1834ae558d3ef671cf3d42a6f8237360c924e3e5ef31c4cda5904b20",
        {
            "BK1783.DC": Board(
                200,
                132,
                33,
                298,
                0,
                "cf1990f5cb29c73a88fae38c142b7725fcde227a67ece73a75ccc6f63d66d87c",
            ),  # 汽车电子
        },
    ),
    "2026-11-26": Day(
        "2026-11-25",
        "2026-11-27",
        104453,
        8425223,
        8425351,
        "2d7626fbb1adb31f27e08b541060e70bb6038bc09b2307915ed5c3b5fb7a7005",
        {
            "BK0683.DC": Board(
                1370,
                81,
                587,
                784,
                1,
                "b2c23092fa1d809bb07d0eb939cad723fb52320453a22a8b944c4efc111a16ef",
            ),  # 央国企改革
            "BK0854.DC": Board(
                665,
                7,
                236,
                421,
                1,
                "7232d8abaf7c5e7d3a8bc42d5e13e139468179cd4c21d17db70937492d2d69ac",
            ),  # 华为概念
            "BK0800.DC": Board(
                758,
                2,
                217,
                528,
                0,
                "d8795358a75ed06457e4a412f45f871f1dc65c55d5b2f299df2e0c4efceb2e66",
            ),  # 人工智能
            "BK0917.DC": Board(
                549,
                8,
                200,
                350,
                1,
                "fd1206a3c2305958f8d417fab39f2dae4e1e0f67b7e221d3a670bc5acd958776",
            ),  # 半导体概念
            "BK0164.DC": Board(
                317,
                2,
                114,
                195,
                0,
                "849deb79af5616e8265dac47134564f5a79ac6cf9ce1fb06d97419f0ea508ec4",
            ),  # 山东板块
            "BK0590.DC": Board(
                598,
                12,
                220,
                369,
                0,
                "817105382219fc7b8fafd6571b74399f3ba22541b1c0bbff553a2a0067536bd9",
            ),  # 西部大开发
            "BK0707.DC": Board(
                1606,
                46,
                583,
                1008,
                0,
                "e0a6ba55b53e918dd5ef9ef3ae676578adaaaf3ad17a7186da0015e07f819089",
            ),  # 沪股通
            "BK0588.DC": Board(
                485,
                11,
                176,
                299,
                0,
                "59f986b17f494c165c06e511cdc9ac9202a4b5a917cf99376fe68271de8d3d5e",
            ),  # 光伏概念
            "BK0804.DC": Board(
                1743,
                154,
                692,
                1152,
                0,
                "f405ea882239a90331010be79214dddb3fa5a733df29649e9b533568e01dadb2",
            ),  # 深股通
            "BK0457.DC": Board(
                141,
                2,
                56,
                85,
                0,
                "1263cd7aba7591359d2ec4e68bc6b54d96281e99436a72600c5725743de97247",
            ),  # 电网设备
        },
    ),
}


def parquet(path):
    return read_parquet(path, hive_partitioning=False)


def _same(db, left, right, label):
    differences = db.execute(f"""
        WITH a AS ({left}), b AS ({right})
        SELECT count(*) FROM (
          (SELECT * FROM a EXCEPT ALL SELECT * FROM b) UNION ALL
          (SELECT * FROM b EXCEPT ALL SELECT * FROM a)
        )
    """).fetchone()[0]
    if differences:
        raise ValueError(f"{label} 不一致，双向差集 {differences}")


def _fingerprint(db, query):
    # Same compact JSON as _dc_member_rows_fingerprint, ordered by the unique key.
    return db.execute(f"""
        SELECT sha256('[' || string_agg(
          to_json([trim(trade_date),trim(ts_code),trim(con_code),trim(name)])::VARCHAR,
          ',' ORDER BY trade_date, ts_code, con_code) || ']') FROM ({query})
    """).fetchone()[0]


def _check_files(db, root, day, pair, total):
    for asset, guard, spec, relation, index in (
        (
            RAW,
            raw_guard,
            raw_guard._SPECS["dc_member"],
            raw_guard.audit_raw_board_relation,
            paths.raw_dc_index_path,
        ),
        (
            SILVER,
            silver_guard,
            silver_guard.SILVER_DC_QUALITY_SPECS["dc_member"],
            silver_guard.audit_silver_board_relation,
            paths.silver_dc_index_path,
        ),
    ):
        p = pair[asset]
        status = guard._scan_existing(connection=db, spec=spec, existing={day: p})[day]
        if not status.ready or status.summary["checked_row_count"] != total:
            raise ValueError(f"{day} {asset} 文件检查或行数不符 {status.summary}")
        failed, samples = relation(
            db, source_path=p, index_path=index(root, day), mode="member_subset_index"
        )
        if failed:
            raise ValueError(f"{day} {asset} 目录外板块 {samples}")
    _same(
        db,
        silver._dc_member_normalized_sql(pair[RAW]),
        f"SELECT * FROM {parquet(pair[SILVER])}",
        "两层成分",
    )


def _fetch(factory, directory, day, rule, report, cancel):
    """A completed board is reusable. Only persist both matching observations together."""
    ledger = directory / "budget.json"
    if ledger.exists():
        saved = read_json(ledger)
        budget = board_jobs._RecheckBudget(datetime.fromisoformat(saved["deadline"]))
        budget.request_count = saved["requests"]
        budget.retry_count = saved["retries"]
    else:
        budget = board_jobs._RecheckBudget(
            datetime.now(evidence.SHANGHAI) + board_jobs._REVIEW_WINDOW
        )

    def record(requests=0, retries=0):
        work.checkpoint(
            ledger,
            {
                "deadline": budget.deadline.isoformat(),
                "requests": budget.request_count + requests,
                "retries": budget.retry_count + retries,
            },
        )

    def reserve(sent, retries, retry):
        # On abrupt exit the last in-flight attempt still counts against this operation.
        cancel()
        record(sent + 1, retries + int(retry))

    report(
        {
            "day": day,
            "deadline": budget.deadline.isoformat(),
            "used": budget.request_count,
            "remaining": board_jobs.DC_BOARD_MAX_REQUESTS_PER_PARTITION
            - budget.request_count,
        }
    )
    downloader = None
    result = {}
    for code, board in rule.boards.items():
        cancel()
        path = directory / (code + ".json")
        if not path.exists():
            if reason := budget.next_request_error():
                raise ValueError(reason)
            if downloader is None:
                downloader = factory()
            times = []
            start = budget.request_count
            retries = budget.retry_count
            for _ in range(2):
                cancel()
                try:
                    rows = board_jobs.download_checked_rows(
                        downloader,
                        CONTRACT,
                        date.fromisoformat(day),
                        code,
                        budget,
                        reserve=reserve,
                    )
                finally:
                    record()
                if _dc_member_rows_fingerprint(rows) != board.fingerprint:
                    raise ValueError(f"{day} {code} 整板源响应已变化")
                times.append(datetime.now(evidence.SHANGHAI).isoformat())
            work.checkpoint(
                path,
                {
                    "rows": rows,
                    "times": times,
                    "requests": budget.request_count - start,
                    "retries": budget.retry_count - retries,
                },
            )
        saved = read_json(path)
        if (
            len(saved["times"]) != 2
            or _dc_member_rows_fingerprint(saved["rows"]) != board.fingerprint
        ):
            raise ValueError(f"{code} 已保存的响应与审计版本不符")
        result[code] = {k: v for k, v in saved.items() if k != "rows"}
        report(
            {
                "day": day,
                "board": code,
                "done": len(result),
                "total": len(rule.boards),
                "requests": budget.request_count,
                "retries": budget.retry_count,
            }
        )
    return result


def _load_source(db, directory, rule):
    db.execute(
        "CREATE OR REPLACE TEMP TABLE response(trade_date VARCHAR, ts_code VARCHAR, con_code VARCHAR, name VARCHAR)"
    )
    for code, board in rule.boards.items():
        rows = read_json(directory / (code + ".json"))["rows"]
        if _dc_member_rows_fingerprint(rows) != board.fingerprint:
            raise ValueError(f"{code} 响应摘要不符")
        db.execute(
            "INSERT INTO response SELECT r.trade_date,r.ts_code,r.con_code,r.name FROM (SELECT unnest(?) r)",
            [rows],
        )


def _validate_source(db, root, day, rule, raw):
    db.execute(f"""
        CREATE OR REPLACE TEMP TABLE additions AS
        SELECT * FROM response ANTI JOIN {parquet(raw)}
        USING (trade_date,ts_code,con_code)
    """)
    _same(
        db,
        "SELECT * FROM response ANTI JOIN additions USING (ts_code,con_code)",
        f"SELECT * FROM {parquet(raw)} WHERE ts_code IN (SELECT ts_code FROM response)",
        "原有股票或名称",
    )
    for adjacent in (rule.previous, rule.following):
        other = parquet(paths.silver_dc_member_path(root, adjacent))
        missing = db.execute(
            f"""
            SELECT count(*) FROM additions ANTI JOIN
            (SELECT ts_code,con_code FROM {other} WHERE trade_date=?::DATE)
            USING (ts_code, con_code)
        """,
            [adjacent],
        ).fetchone()[0]
        if missing:
            raise ValueError(f"{adjacent} 缺少相邻日关系 {missing}")
    stats = db.execute(
        f"""
        SELECT r.ts_code, count(*), count(a.con_code), countif(p.pct_chg > 0),
               countif(p.pct_chg < 0), countif(p.ts_code IS NULL),
               i.up_num, i.down_num, countif(i.leading_code=r.con_code)
        FROM response r LEFT JOIN additions a USING(ts_code,con_code)
        JOIN {parquet(paths.silver_dc_index_path(root, day))} i
          ON i.ts_code=r.ts_code AND i.trade_date=?::DATE
        LEFT JOIN {parquet(paths.silver_stock_daily_path(root, day))} p
          ON p.ts_code=r.con_code AND p.trade_date=i.trade_date
        GROUP BY r.ts_code,i.up_num,i.down_num
    """,
        [day],
    ).fetchall()
    expected = [
        (k, b.old + b.added, b.added, b.up, b.down, b.unpriced, b.up, b.down, 1)
        for k, b in rule.boards.items()
    ]
    if sorted(stats) != sorted(expected):
        raise ValueError(f"目录、涨跌家数、领涨股或成分数量不符 {stats}")
    return db.execute("SELECT ts_code,con_code FROM additions ORDER BY 1,2").fetchall()


def _write_pair(db, root, day, rule, targets, pair):
    for a, candidate in pair.items():
        candidate.parent.mkdir(parents=True, exist_ok=True)
        assert_dc_board_candidate_can_promote(candidate, targets[a])
    outside = "WHERE ts_code NOT IN (SELECT ts_code FROM response)"
    sql = f"""SELECT * FROM {parquet(targets[RAW])} {outside}
              UNION ALL SELECT * FROM response ORDER BY trade_date,ts_code,con_code"""
    db.execute(copy_query_to_parquet(sql, pair[RAW]))
    normalized = silver._dc_member_normalized_sql(pair[RAW])
    rejected = db.execute(silver._dc_member_rejection_sql(normalized, day)).fetchall()
    if rejected or silver._conflict_counts(
        db, normalized, DC_MEMBER_FIELDS[:3], ("name",)
    ) != (0, 0):
        raise ValueError(f"成分标准化拒绝或冲突 {rejected}")
    db.execute(
        copy_query_to_parquet(
            f"SELECT DISTINCT * FROM ({normalized}) ORDER BY trade_date,ts_code,con_code",
            pair[SILVER],
        )
    )
    _check_files(db, root, day, pair, rule.expected)
    for layer, path in pair.items():
        _same(
            db,
            f"SELECT * FROM {parquet(path)} {outside}",
            f"SELECT * FROM {parquet(targets[layer])} {outside}",
            "未选板块",
        )
    _same(
        db,
        f"SELECT * FROM {parquet(pair[RAW])} WHERE ts_code IN (SELECT ts_code FROM response)",
        "SELECT * FROM response",
        "入选板块",
    )


def _impact(db, root, day, rule, new):
    # Reconstruct the earlier list from confirmed additions so verify needs no backup.
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE board_stats AS
        WITH trading AS (
          SELECT ts_code,seal_status='封板' sealed
          FROM {parquet(paths.gold_stock_limit_streak_path(root, day))}
          WHERE trade_date=?::DATE AND NOT is_suspended
        ), market AS (SELECT count(*) n,countif(sealed) f FROM trading),
        members AS (
          SELECT m.ts_code, m.con_code, t.sealed, a.con_code IS NULL original
          FROM {parquet(new)} m JOIN trading t ON m.con_code=t.ts_code
          LEFT JOIN additions a ON a.ts_code=m.ts_code AND a.con_code=m.con_code
        ), stats AS (
          SELECT ts_code, countif(original) old_n,countif(original AND sealed) old_f,
                 count(*) new_n,countif(sealed) new_f FROM members GROUP BY 1
        )
        SELECT i.ts_code,i.name,i.idx_type,i.level,q.pct_change,
               old_n,old_f,new_n,new_f,market.n,market.f
        FROM stats JOIN {parquet(paths.silver_dc_index_path(root, day))} i USING(ts_code)
        LEFT JOIN {parquet(paths.silver_dc_daily_path(root, day))} q
          ON q.ts_code=i.ts_code AND q.trade_date=i.trade_date AND q.category=i.idx_type
        CROSS JOIN market WHERE i.trade_date=?::DATE
    """,
        [day, day],
    )
    metrics = db.execute(
        "SELECT * FROM board_stats WHERE ts_code IN (SELECT unnest(?)) ORDER BY 1",
        [list(rule.boards)],
    ).fetchall()
    if len(metrics) != len(rule.boards):
        raise ValueError("缺少入选板块的统计")
    classes = {}
    lists = {}
    for version in ("old", "new"):
        for by_excess in (False, True):
            for category in ("行业板块", "概念板块"):
                prefix = "excess" if by_excess else "count"
                order = "score DESC," if by_excess else ""
                # Only ranked aggregates cross this boundary, never full constituent lists.
                ranked = db.execute(
                    f"""
                    SELECT ts_code,{version}_n,{version}_f,
                           {version}_f*n-{version}_n*f score,pct_change
                    FROM board_stats WHERE {version}_f>0 AND idx_type=?
                    AND (idx_type='概念板块' OR level='东财二级行业')
                    ORDER BY {order} {version}_f DESC,pct_change DESC NULLS LAST,ts_code
                """,
                    [category],
                ).fetchall()
                chosen = []
                for offset in range(0, len(ranked), 20):
                    batch = ranked[offset : offset + 20]
                    unknown = [r[0] for r in batch if r[0] not in classes]
                    if category == "概念板块" and unknown:
                        rows = db.execute(
                            f"""
                            SELECT ts_code,board_type,baseline_version FROM
                            {parquet(paths.silver_dc_concept_classification_path(root))}
                            WHERE ts_code IN (SELECT unnest(?))
                        """,
                            [unknown],
                        ).fetchall()
                        if any(v != CLASSIFICATION for _, _, v in rows):
                            raise ValueError("概念分类版本变化")
                        classes.update(dict.fromkeys(unknown))
                        classes.update({k: t for k, t, _ in rows})
                    chosen.extend(
                        x
                        for x in batch
                        if category == "行业板块" or classes[x[0]] == category
                    )
                    if len(chosen) >= 20:
                        break
                lists[f"{category}.{prefix}.{version}"] = chosen[:20]
    changes = {}
    for category in ("行业板块", "概念板块"):
        for mode in ("count", "excess"):
            key = f"{category}.{mode}"
            changes[key] = {"before": lists[key + ".old"], "after": lists[key + ".new"]}
    return {
        "selected": metrics,
        "top20": changes,
        "classification": CLASSIFICATION,
        "classification_sha256": digest(classes),
    }


def _baseline(db, raw):
    return _fingerprint(
        db,
        f"""
        SELECT * FROM {parquet(raw)} ANTI JOIN additions USING(ts_code,con_code)
    """,
    )


def _extra(receipt):
    data = receipt["result"]
    return {
        "history_receipt": digest(receipt),
        "repair_plan": data["input"],
        "trade_date": data["day"],
        "file_sha256": receipt["sha256"],
        "audit_file_version": receipt["after"],
        "previous_materialization": data["previous"],
        "source_method": "dc_member_selected_board_revision",
        "revision_reason": "东方财富板块成分历史缺项修订",
        "added_by_board": data["counts"],
        "observations": data["observations"],
        **({"raw_sha256": data["raw_sha256"]} if "raw_sha256" in data else {}),
    }


def _event(day, asset, receipt, name, mat):
    key = dg.AssetKey(asset)
    total = receipt["result"]["total"]
    path = Path(receipt["target"])
    if name == delivery.MATERIALIZE:
        return dg.AssetMaterialization(
            asset_key=key,
            partition=day,
            metadata=build_materialization_metadata(
                uri=path,
                row_count=total,
                observed_columns=DC_MEMBER_FIELDS,
                extra_metadata=_extra(receipt),
            ),
        )
    return delivery.events.AssetCheckEvaluation(
        asset_key=key,
        partition=day,
        check_name=name,
        passed=True,
        blocking=True,
        target_materialization_data=delivery.events.AssetCheckEvaluationTargetMaterializationData(
            storage_id=mat.storage_id, run_id=mat.run_id, timestamp=mat.timestamp
        ),
        metadata=build_check_metadata(
            check_scope=CheckScope.RECONCILIATION
            if asset == RAW
            else CheckScope.VALUE_SANITY,
            file_path=path,
            checked_row_count=total,
            failed_row_count=0,
            extra_metadata=_extra(receipt),
        ),
    )


def _verify_event(receipt, record, name):
    fields = evidence.metadata(record)
    if any(fields.get(k) != v for k, v in _extra(receipt).items()):
        raise ValueError("修订事件版本不一致")
    total = receipt["result"]["total"]
    if name:
        expected = {
            "checked_row_count": total,
            "failed_row_count": 0,
            "file_path": receipt["target"],
        }
    else:
        expected = {"dagster/row_count": total, "dagster/uri": receipt["target"]}
    if any(fields.get(k) != v for k, v in expected.items()):
        raise ValueError("修订事件行数或文件路径不一致")


@dataclass
class Repair:
    root: Path
    directory: Path
    day: str
    db: object
    instance: dg.DagsterInstance

    @property
    def rule(self):
        return DAYS[self.day]

    @property
    def targets(self):
        return {
            RAW: paths.raw_dc_member_path(self.root, self.day),
            SILVER: paths.silver_dc_member_path(self.root, self.day),
        }

    def _inputs(self):
        cal = parquet(paths.silver_trade_calendar_path(self.root))
        r = self.rule
        dates = self.db.execute(
            f"""SELECT trade_date::VARCHAR FROM {cal}
             WHERE exchange='SSE' AND is_open AND trade_date BETWEEN ?::DATE AND ?::DATE
             ORDER BY trade_date""",
            [r.previous, r.following],
        ).fetchall()
        if dates != [(r.previous,), (self.day,), (r.following,)]:
            raise ValueError("开市日窗口已变化")
        refs = [
            fn(self.root, self.day)
            for fn in (
                paths.raw_dc_index_path,
                paths.silver_dc_index_path,
                paths.silver_dc_daily_path,
                paths.silver_stock_daily_path,
                paths.gold_stock_limit_streak_path,
            )
        ]
        refs.extend(
            paths.silver_dc_member_path(self.root, d) for d in [r.previous, r.following]
        )
        return {str(p): work.files.required_version(p) for p in refs}

    def _writers(self):
        if not self.instance.has_dynamic_partition(
            cn_a_dc_member_trade_days.name, self.day
        ):
            raise ValueError(f"{self.day} 尚未登记板块成分分区")
        active = dg.RunsFilter(
            statuses=[
                dg.DagsterRunStatus.QUEUED,
                dg.DagsterRunStatus.STARTING,
                dg.DagsterRunStatus.STARTED,
                dg.DagsterRunStatus.CANCELING,
            ]
        )
        for run in self.instance.get_runs(filters=active):
            if run.tags.get("dagster/partition", self.day) != self.day:
                continue
            if run.job_name in (RAW + "_update_job", SILVER + "_update_job") or any(
                k.to_user_string() in CHECKS for k in run.asset_selection or ()
            ):
                raise ValueError(f"{self.day} 运行冲突 {run.run_id}")

    def _prior(self):
        self._writers()
        live = delivery.scoped_evidence(self.instance, {self.day: CHECKS})
        occupied = evidence.occupied_runless_checks(
            self.instance,
            {(a, self.day, n) for a, names in CHECKS.items() for n in names},
        )
        if occupied:
            raise ValueError(f"无运行编号检查已占用 {occupied}")
        refs = {}
        for a, mid in ((RAW, self.rule.raw_id), (SILVER, self.rule.silver_id)):
            b = live[a, self.day]
            c = b.checks.get(CHECKS[a][0])
            if not (
                b.materialization
                and b.materialization.storage_id == mid
                and c
                and c.evaluation.passed
                and c.evaluation.blocking
            ):
                raise ValueError(f"{a} 旧物化或检查已变化")
            meta = summary.materialization_fields(b)
            if meta.get("dagster/row_count") != self.rule.total or (
                a == RAW
                and meta.get("tushare_source_fingerprint") != self.rule.raw_fingerprint
            ):
                raise ValueError(f"{a} 原始观测摘要或行数已变化")
            refs[a] = {
                "previous": mid,
                "check_execution": c.id,
                "published_at": b.materialization.timestamp,
            }
        return refs

    def inspect(self):
        prior = self._prior()
        sources = self._inputs()
        files = {
            a: {
                "target": str(p),
                "before": work.files.required_version(p),
                "sha256": work.io._digest(p),
                **prior[a],
            }
            for a, p in self.targets.items()
        }
        _check_files(self.db, self.root, self.day, self.targets, self.rule.total)
        if (
            _fingerprint(self.db, f"SELECT * FROM {parquet(self.targets[RAW])}")
            != self.rule.raw_fingerprint
        ):
            raise ValueError("旧原始层文件与物化来源摘要不符")
        return {
            "day": self.day,
            "rules": asdict(self.rule),
            "contract": CONTRACT.version,
            "revision": "dc_member_history_v1",
            "source_caveat": "该日源站部分成分与 11 月 24 日和 26 日两份名单的并集相同，须逐板块核实"
            if self.day == "2026-11-26"
            else None,
            "targets": files,
            "sources": sources,
            "requests_if_short": 2 * len(self.rule.boards),
        }

    def _folder(self, day, asset):
        return self.directory / asset

    def _files(self):
        return {a: read_json(self.directory / a / "file.json") for a in CHECKS}

    def _result(self, plan, token, asset, sealed):
        result = {
            "input": token,
            "day": self.day,
            "previous": plan["base"]["targets"][asset]["previous"],
            "total": self.rule.expected,
            "observations": plan["observations"],
            "counts": {k: b.added for k, b in self.rule.boards.items()},
        }
        if asset == SILVER:
            result["raw_sha256"] = sealed[RAW]
        return result

    def prepare(self, factory, report, cancel):
        current = self.inspect()
        frozen = self.directory / "inputs.json"
        if frozen.exists():
            work.require_confirmation(current, digest(read_json(frozen)))
        else:
            work.checkpoint(frozen, current)
        preview = self.directory / "preview.json"
        if preview.exists():
            self._pair(published=False)
            return self._preview()
        observed = _fetch(factory, self.directory, self.day, self.rule, report, cancel)
        _load_source(self.db, self.directory, self.rule)
        added = _validate_source(
            self.db, self.root, self.day, self.rule, self.targets[RAW]
        )
        pair = {a: self.directory / a / "candidate.parquet" for a in CHECKS}
        cancel()
        _write_pair(self.db, self.root, self.day, self.rule, self.targets, pair)
        impact = _impact(self.db, self.root, self.day, self.rule, pair[SILVER])
        if _baseline(self.db, pair[RAW]) != self.rule.raw_fingerprint:
            raise ValueError("无法由候选还原原始层")
        plan = {
            "base": current,
            "observations": observed,
            "added": added,
            "impact": impact,
        }
        token = digest(plan)
        sealed = {}
        for a, p in self.targets.items():
            old = current["targets"][a]
            result = self._result(plan, token, a, sealed)
            receipt = work.seal_candidate(
                self.directory / a, p, current["sources"], old["before"], result
            )
            sealed[a] = receipt["sha256"]
            work.checkpoint(
                self.directory / a / "prior.json",
                {"previous": old["previous"], "input": token, "sha256": sealed[a]},
            )
        plan["hashes"] = sealed
        work.checkpoint(preview, plan)
        return self._preview()

    def _preview(self):
        plan = read_json(self.directory / "preview.json")
        return {
            "day": self.day,
            "confirmation": digest(plan),
            "layers": plan["hashes"],
            "added": len(plan["added"]),
            "total": self.rule.expected,
            "source_caveat": plan["base"]["source_caveat"],
            "candidate_bytes": {
                a: r["candidate_identity"][2] for a, r in self._files().items()
            },
            "impact": plan["impact"],
            "observations": plan["observations"],
        }

    def _pair(self, *, published):
        """Check both sides before moving either one, including after interrupted replace."""
        plan = read_json(self.directory / "preview.json")
        sealed = plan.pop("hashes")
        token = digest(plan)
        base = plan["base"]
        if (
            base["day"] != self.day
            or base["rules"] != asdict(self.rule)
            or base["contract"] != CONTRACT.version
        ):
            raise ValueError("修订范围已变化")
        receipts = self._files()
        pair = {}
        for a, r in receipts.items():
            old = base["targets"][a]
            target = self.targets[a]
            prior = read_json(self.directory / a / "prior.json")
            if (
                r["target"] != str(target)
                or r["before"] != old["before"]
                or r["sha256"] != sealed[a]
                or r["result"] != self._result(plan, token, a, sealed)
                or r["sources"] != base["sources"]
                or r["status"] not in ("validated", "promoting", "promoted")
                or prior
                != {"previous": old["previous"], "input": token, "sha256": sealed[a]}
            ):
                raise ValueError(f"{a} 文件回执与计划不符")
            current = work.files.required_version(target)
            if r["status"] == "promoted":
                work.files.verify_target(r)
                path = target
            elif published:
                raise ValueError(f"{a} 尚未完成发布")
            elif (
                r["status"] == "promoting"
                and current[:4] == r["candidate_identity"][:4]
            ):
                path = target
            else:
                path = self.directory / a / "candidate.parquet"
                assert_dc_board_candidate_can_promote(path, target)
                work.unchanged(
                    {str(target): r["before"], str(path): r["candidate_identity"]}
                )
            if work.io._digest(path) != sealed[a]:
                raise ValueError(f"{a} 文件摘要不符")
            pair[a] = path
        _check_files(self.db, self.root, self.day, pair, self.rule.expected)
        keys = plan["added"]
        self.db.execute(
            """CREATE OR REPLACE TEMP TABLE additions AS
            SELECT unnest(?::VARCHAR[]) ts_code, unnest(?::VARCHAR[]) con_code""",
            [list(col) for col in zip(*keys)],
        )
        if _baseline(self.db, pair[RAW]) != self.rule.raw_fingerprint:
            raise ValueError("修订前成分核对失败")
        if not published:
            impact = _impact(self.db, self.root, self.day, self.rule, pair[SILVER])
            if digest(impact) != digest(plan["impact"]):
                raise ValueError("排名或分类与预览不一致")
        return receipts, plan

    def publish(self, confirmation, cancel):
        work.require_confirmation(
            read_json(self.directory / "preview.json"), confirmation
        )
        receipts, plan = self._pair(published=False)
        if not all(r["status"] == "promoted" for r in receipts.values()):
            prior = self._prior()
            if self._inputs() != plan["base"]["sources"]:
                raise ValueError("业务输入发生变化")
            for a in CHECKS:
                if any(plan["base"]["targets"][a][k] != v for k, v in prior[a].items()):
                    raise ValueError(f"{a} 发布前登记变化")
            for a, p in self.targets.items():
                cancel()
                if a == SILVER:
                    work.files.verify_target(receipts[RAW])
                receipts[a] = work.promote(self.directory / a, p, digest(plan), cancel)
        self._pair(published=True)
        return {
            "day": self.day,
            "total": self.rule.expected,
            "files": {k: r["sha256"] for k, r in receipts.items()},
        }

    def _view(self, receipts):
        result = delivery.inspect_records(
            self.instance,
            {self.day: receipts},
            CHECKS,
            self._folder,
            monthly=True,
            verify=_verify_event,
        )
        if any(item.get("blocked") for item in result[0][self.day].values()):
            raise ValueError("无运行编号检查已占用")
        return result

    def events(self, stage, confirmation, cancel, report):
        self._writers()
        receipts, plan = self._pair(published=True)
        if stage == "register":
            return delivery.register_records(
                self.instance,
                CHECKS,
                lambda: self._view(receipts),
                self._folder,
                _event,
                confirmation,
                cancel,
                report,
            )
        view, live, _ = self._view(receipts)
        if stage == "preview-events":
            return {"preview": view, "confirmation": digest(view)}
        if stage != "verify" or any(x["missing"] for x in view[self.day].values()):
            raise ValueError("尚未完成当日修订登记")
        observed = datetime.now(evidence.SHANGHAI)
        rows = {}
        for a, names in CHECKS.items():
            target = AuditTarget(
                delivery.events.get_lake_asset_catalog_entry(a),
                self.day,
                date.fromisoformat(self.day),
                True,
                names,
                False,
                "日更",
            )
            row = summary._row(
                target,
                target.expected_date,
                observed,
                live[a, self.day],
                rows,
                None,
                False,
            )
            if (
                row["completeness"]["status"] != "complete"
                or row["version"]["target_version"] != receipts[a]["sha256"]
                or row["scope"]["as_of_date"] != self.day
                or row["completeness"]["evidence"][0]["record_id"]
                != view[self.day][a]["current"]
            ):
                raise ValueError(f"{a} 每日审计未确认本次修订")
            rows[a] = row
        impact = _impact(self.db, self.root, self.day, self.rule, self.targets[SILVER])
        if digest(impact) != digest(plan["impact"]):
            raise ValueError("排名或分类与预览不一致")
        return {
            "events": view,
            "verified_rows": self.rule.expected,
            "audit": {k: r["completeness"]["status"] for k, r in rows.items()},
            "impact": impact,
        }
