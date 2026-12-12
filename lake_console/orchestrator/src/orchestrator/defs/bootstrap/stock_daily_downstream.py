"""Offline, receipt-driven downstream repair. Never imported by Definitions."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from orchestrator.defs import paths
from orchestrator.defs.bootstrap import stock_daily_history as daily
from orchestrator.defs.bootstrap import stock_daily_history_files as files
from orchestrator.defs.bootstrap import stock_daily_history_plan as plan
from orchestrator.defs.bootstrap.stock_daily_history_plan import digest, read_json, save
from orchestrator.defs.io import stock_silver_publication as io
from orchestrator.defs.run_contracts.stk_mins_silver_policy import (
    SILVER_STK_MINS_FROZEN_CODES,
)

PARENT = "stock-daily-20261212-01"
PARENT_SHA = "5a95d3fd6d681e94c90a7baaf78984eb9d4c912b7f09e00ccd21fbe4dfefdf6b"
RULES = "stock-daily-downstream-1"
FROZEN = frozenset(SILVER_STK_MINS_FROZEN_CODES)


def checkpoint(path, value):
    io._check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, value)


def unchanged(versions):
    for name, identity in versions.items():
        if io._identity(Path(name)) != identity:
            raise ValueError(f"输入版本已变化 {name}")


def require_confirmation(view, confirmation):
    if not confirmation or confirmation != digest(view):
        raise ValueError("必须确认相同范围、输入版本和预览摘要")


def eligible_assets(producers, active_jobs):
    """Multiple producers may be valid. A partition-registration sensor has no job here."""
    return sorted(
        asset
        for asset, jobs in producers.items()
        if set(jobs).intersection(active_jobs)
    )


@dataclass(frozen=True)
class Batch:
    lake: Path
    staging: Path
    operation: str
    storage_id: str
    dates: tuple[str, ...]
    monthly: bool = False
    plan_dates: tuple[str, ...] = ()

    @property
    def directory(self):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", self.operation):
            raise ValueError("执行号无效")
        root = self.staging / "stock_daily_downstream" / f"run_id={self.operation}"
        io._check_path(root)
        return root

    def scope(self):
        if not self.monthly:
            return {}
        months = {day[:7] for day in self.dates}
        if len(months) != 1 or set(self.dates).intersection(plan.PILOT):
            raise ValueError("月批次仅选同月非试点交易日")
        return {"monthly": True, "month": months.pop(), "monthly_rules": 1}

    def index(self):
        scope = self.scope()
        parent = plan.work_directory(self.staging, PARENT)
        frozen = read_json(parent / "plan.json")
        plan.verify_plan(frozen, parent, self.storage_id)
        if digest(frozen) != PARENT_SHA:
            raise ValueError("父计划不一致")
        if not self.dates or tuple(sorted(set(self.dates))) != self.dates:
            raise ValueError("需要同月不重复的升序日期")
        _, _, items = plan.read_batch(parent, frozen, list(self.dates))
        verified = daily.verified_dates(parent, PARENT_SHA)
        days = {}
        for day, item in items.items():
            target = paths.silver_stock_daily_path(self.lake, day)
            receipt = files.read_receipt(self.staging, target, PARENT, PARENT_SHA, day)
            event = read_json(parent / f"events-{day}.json")
            if (
                not receipt
                or receipt["status"] != "promoted"
                or (
                    not event["verified"]
                    or event["missing"]
                    or not verified.get(day)
                    or event["current"] != verified[day]
                    or event["receipt"] != digest(receipt)
                    or set(event["checks"]) != set(daily.events.CHECKS)
                    or receipt["history"]["facts"] != frozen["facts"]
                )
            ):
                raise ValueError(f"{day} 日线未验收或回执归属错误")
            row = receipt["result"]
            impact = row["downstream"]
            codes = item["codes"]
            n = len(codes)
            if (
                row["codes"] != codes
                or impact["codes"] != codes
                or len(set(codes)) != n
                or row["total"] != item["total"]
                or item["total"] - item["old"] != n
                or impact["buckets"]["total_count"] != n
                or sum(v for k, v in impact["buckets"].items() if k != "total_count")
                != n
                or sum(impact[k] for k in ("up", "down", "flat")) != n
                or set(row["failures"]) != set(daily.events.CHECKS)
                or any(row["failures"].values())
            ):
                raise ValueError(f"{day} 日线清单或检查不一致")
            days[day] = {
                "daily_id": verified[day],
                "receipt": event["receipt"],
                "version": files.verify_target(receipt),
                "old": item["old"],
                "total": item["total"],
                "impact": impact,
                "frozen": sorted(FROZEN.intersection(codes)),
            }
        return {
            "operation": self.operation,
            "parent": PARENT_SHA,
            "storage": self.storage_id,
            "rules": RULES,
            "frozen": sorted(FROZEN),
            "days": days,
            **scope,
        }

    def prepare(self, confirmation):
        index = self.index()
        require_confirmation(index, confirmation)
        with io._writer_lock(self.directory):
            if self.monthly and any(
                p.stem != confirmation
                for p in (self.directory / "plans").glob("*.json")
            ):
                raise ValueError("执行号已有冻结计划，续跑请使用原计划和日期子集")
            for day, entry in index["days"].items():
                path = self.directory / day / "input.json"
                data = {**index, "days": {day: entry}}
                if path.exists():
                    if read_json(path) != data:
                        raise ValueError(f"{day} 已冻结其他输入")
                else:
                    checkpoint(path, data)
            path = self.directory / "plans" / f"{confirmation}.json"
            record = index
            if not path.exists():
                checkpoint(path, record)
            elif read_json(path) != record:
                raise ValueError("已冻结计划被改变")
        return confirmation

    def inputs(self, sha):
        return self.open_inputs(sha)[1]

    def open_inputs(self, sha):
        if not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("计划摘要无效")
        manifest = read_json(self.directory / "plans" / f"{sha}.json")
        require_confirmation(manifest, sha)
        if (
            not self.dates
            or tuple(sorted(set(self.dates))) != self.dates
            or not set(self.dates) <= set(manifest["days"])
        ):
            raise ValueError("执行日期与冻结范围不符")
        monthly = manifest.get("monthly", False)
        plan_dates = tuple(manifest["days"])
        batch = replace(self, monthly=monthly, plan_dates=plan_dates if monthly else ())
        scope = replace(batch, dates=plan_dates).scope()
        items = {}
        for day in self.dates:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                raise ValueError(day)
            source = read_json(self.directory / day / "input.json")
            item = source["days"][day]
            if item != manifest["days"][day]:
                raise ValueError("清单片段已改变")
            items[day] = item
        require_confirmation(
            {
                "operation": self.operation,
                "parent": PARENT_SHA,
                "storage": self.storage_id,
                "rules": RULES,
                "frozen": sorted(FROZEN),
                "days": manifest["days"],
                **scope,
            },
            sha,
        )
        unchanged(
            {
                str(paths.silver_stock_daily_path(self.lake, k)): v["version"]
                for k, v in items.items()
            }
        )
        return batch, items


def seal_candidate(directory, target, sources, before, evidence, *, equivalent=False):
    """Caller has decoded and checked the candidate, or proved target equality."""
    target = Path(target)
    unchanged({**sources, str(target): before})
    candidate = directory / "candidate.parquet"
    selected = target if equivalent else candidate
    identity = files.required_version(selected)
    state = {
        "status": "equivalent" if equivalent else "validated",
        "target": str(target),
        "before": before,
        "sources": sources,
        "sha256": io._digest(selected),
        "candidate_identity": identity,
        "result": evidence,
        "updated": datetime.now(daily.events.SHANGHAI).isoformat(),
    }
    unchanged({str(selected): identity})
    if equivalent:
        state["after"] = before
    checkpoint(directory / "file.json", state)
    return state


def promote(directory, target, expected, cancel):
    path = directory / "file.json"
    state = read_json(path)
    if state["target"] != str(target) or state["result"]["input"] != expected:
        raise ValueError("候选不属于当前计划")
    if state["status"] in ("promoted", "equivalent"):
        files.verify_target(state)
        return state
    candidate = directory / "candidate.parquet"
    unchanged(state["sources"])
    current = files.required_version(target)
    if (
        state["status"] == "promoting"
        and current[:4] == state["candidate_identity"][:4]
    ):
        if io._digest(target) != state["sha256"]:
            raise ValueError("替换后的文件摘要冲突")
    else:
        if (
            state["status"] not in ("validated", "promoting")
            or current != state["before"]
        ):
            raise ValueError("目标已被其他写者修改")
        unchanged({str(candidate): state["candidate_identity"]})
        if (
            current[0] != state["candidate_identity"][0]
            or io._digest(candidate) != state["sha256"]
        ):
            raise ValueError("候选摘要或文件系统不匹配")
        checkpoint(path, dict(state, status="promoting"))
        cancel()
        unchanged(
            {
                **state["sources"],
                str(target): current,
                str(candidate): state["candidate_identity"],
            }
        )
        os.replace(candidate, target)
        io._sync_directory(target.parent)
        io._sync_directory(directory)
        current = files.required_version(target)
        if (
            current[:4] != state["candidate_identity"][:4]
            or io._digest(target) != state["sha256"]
        ):
            raise ValueError("正式文件与候选不符")
    unchanged({str(target): current})
    state.update(status="promoted", after=current)
    checkpoint(path, state)
    return state


def run_units(stage, units, execute, cancel, report):
    """Progress is observational only. Recovery always uses the unit's own receipt."""
    from time import monotonic

    started = monotonic()
    progress = {
        "stage": stage,
        "total": len(units),
        "completed": 0,
        "failed": 0,
        "skipped": 0,
        "remaining": len(units),
        "rows": 0,
        "file_bytes": 0,
        "pending": 0,
    }

    def emit(key):
        report(
            dict(
                progress,
                current=key,
                seconds=monotonic() - started,
                updated=datetime.now(daily.events.SHANGHAI).isoformat(),
            )
        )

    emit(None)
    for key in units:
        cancel()
        try:
            result = execute(key)
        except BaseException:
            progress["failed"] += 1
            emit(key)
            raise
        for metric in ("rows", "file_bytes", "pending"):
            if not result.get("skipped") or metric == "pending":
                progress[metric] += result.get(metric, 0)
        progress["skipped" if result.get("skipped") else "completed"] += 1
        progress["remaining"] -= 1
        emit(key)
        cancel()
    return progress
