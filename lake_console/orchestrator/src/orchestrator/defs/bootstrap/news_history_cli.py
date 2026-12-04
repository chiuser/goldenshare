"""Plan, capture and deliver explicit news flash history ranges."""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from orchestrator.defs.bootstrap.news_history import (
    NewsHistory,
    plan_history,
)
from orchestrator.defs.io.news import NewsStore
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.defs.prod_db.news import NewsHistorySource
from orchestrator.defs.resources import ProdPostgresResource


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        nargs="?",
        default="plan",
        choices=(
            "plan",
            "apply-range",
            "capture",
            "build",
            "audit",
            "promote",
            "status",
            "events",
            "handoff",
        ),
    )
    parser.add_argument("--lake-root", type=Path, default=Path(DEFAULT_LAKE_ROOT))
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end-exclusive", type=date.fromisoformat)
    parser.add_argument("--plan-file", type=Path)
    parser.add_argument(
        "--batch", help="Shanghai publication date from the frozen plan"
    )
    parser.add_argument("--slice-minutes", type=int, default=24 * 60)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.stage == "plan" and (args.start is None or args.end_exclusive is None):
        parser.error("plan requires explicit --start and --end-exclusive")
    if args.stage != "plan" and args.plan_file is None:
        parser.error("this stage requires --plan-file")
    if (
        args.stage in ("capture", "build", "audit", "promote", "events")
        and args.batch is None
    ):
        parser.error("this stage requires --batch")
    if (
        args.stage in ("apply-range", "capture", "build", "audit", "promote", "handoff")
        and not args.apply
    ):
        parser.error("this stage requires --apply")
    if args.stage in ("plan", "status") and args.apply:
        parser.error("this stage is read-only")
    store = NewsStore.for_lake(args.lake_root.absolute())
    if args.stage == "plan":
        result = plan_history(
            store,
            NewsHistorySource(ProdPostgresResource()),
            args.start,
            args.end_exclusive,
        )
    else:
        history = NewsHistory(store, json.loads(args.plan_file.read_text()))
        if args.stage == "apply-range":
            if args.batch is not None:
                parser.error("apply-range uses all dates in the frozen plan")
            result = history.apply_range(
                NewsHistorySource(ProdPostgresResource()),
                slice_minutes=args.slice_minutes,
                progress=lambda report: print(
                    json.dumps(report, ensure_ascii=False), flush=True
                ),
            )
        elif args.stage == "capture":
            result = history.capture(
                args.batch,
                NewsHistorySource(ProdPostgresResource()),
                slice_minutes=args.slice_minutes,
            )
        elif args.stage == "handoff":
            result = history.handoff()
        elif args.stage == "events":
            import dagster as dg

            from orchestrator.defs.bootstrap.news_history_events import (
                reconcile_history_events,
            )

            home = os.environ.get("DAGSTER_HOME")
            if not home or not (Path(home) / "dagster.yaml").is_file():
                parser.error("events requires an explicitly configured DAGSTER_HOME")
            with dg.DagsterInstance.get() as instance:
                result = reconcile_history_events(
                    history, args.batch, instance, apply=args.apply
                )
        else:
            result = getattr(history, args.stage)(args.batch)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
