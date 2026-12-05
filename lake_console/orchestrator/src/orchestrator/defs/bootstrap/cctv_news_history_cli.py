"""Bounded CCTV transcript history entry point. Plan is read-only by default."""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from orchestrator.defs.bootstrap.cctv_news_history import CctvNewsHistory, plan_history
from orchestrator.defs.io.cctv_news import CctvNewsStore
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.defs.prod_db.cctv_news import CctvNewsHistorySource
from orchestrator.defs.resources import ProdPostgresResource
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_HISTORY_END,
    CCTV_NEWS_START,
)
from orchestrator.tushare_download.download_api import TushareDownloader


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        nargs="?",
        default="plan",
        choices=("plan", "capture", "build", "audit", "promote", "status", "events"),
    )
    parser.add_argument("--lake-root", type=Path, default=Path(DEFAULT_LAKE_ROOT))
    parser.add_argument("--start", type=date.fromisoformat, default=CCTV_NEWS_START)
    parser.add_argument(
        "--end-exclusive", type=date.fromisoformat, default=CCTV_NEWS_HISTORY_END
    )
    parser.add_argument("--plan-file", type=Path)
    parser.add_argument("--batch", help="Batch start date from the plan")
    parser.add_argument(
        "--apply", action="store_true", help="Authorize the selected mutation"
    )
    args = parser.parse_args(argv)
    if args.stage != "plan" and (args.plan_file is None or args.batch is None):
        parser.error("this stage requires --plan-file and --batch")
    if args.stage in ("capture", "build", "audit", "promote") and not args.apply:
        parser.error("this stage requires --apply")
    if args.stage in ("plan", "status") and args.apply:
        parser.error("this stage is read-only")

    store = CctvNewsStore.for_lake(args.lake_root.resolve())
    if args.stage == "plan":
        result = plan_history(
            store,
            CctvNewsHistorySource(ProdPostgresResource()),
            args.start,
            args.end_exclusive,
        )
    else:
        history = CctvNewsHistory(store, json.loads(args.plan_file.read_text()))
        if args.stage == "capture":
            result = history.capture(
                args.batch, CctvNewsHistorySource(ProdPostgresResource())
            )
        elif args.stage == "build":
            result = history.build(args.batch, TushareDownloader.load)
        elif args.stage == "events":
            import dagster as dg

            from orchestrator.defs.bootstrap.cctv_news_history_events import (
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
    return int(args.stage in ("build", "promote") and bool(result.get("source_failed")))


if __name__ == "__main__":
    raise SystemExit(main())
