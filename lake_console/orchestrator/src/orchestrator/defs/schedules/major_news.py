"""Independent, stopped-by-default half-hour long-form news schedule."""

import dagster as dg
from dagster._core.storage.tags import (
    ASSET_PARTITION_RANGE_END_TAG,
    ASSET_PARTITION_RANGE_START_TAG,
)

from orchestrator.defs.io.major_news import MajorNewsStore
from orchestrator.defs.io.major_news_update import checkpoint
from orchestrator.defs.jobs.major_news import silver_major_news_update_job
from orchestrator.defs.run_contracts.major_news import (
    MAJOR_NEWS_ASSET,
    MAJOR_NEWS_CRON,
    MAJOR_NEWS_SCHEDULE,
    MAJOR_NEWS_TIMEZONE,
    date_keys,
    update_boundary,
    window_start,
)
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key


@dg.schedule(
    name=MAJOR_NEWS_SCHEDULE,
    job=silver_major_news_update_job,
    cron_schedule=MAJOR_NEWS_CRON,
    execution_timezone=MAJOR_NEWS_TIMEZONE,
    default_status=dg.DefaultScheduleStatus.STOPPED,
    required_resource_keys={"lake_root"},
)
def silver_major_news_update_schedule(context: dg.ScheduleEvaluationContext):
    scheduled = context.scheduled_execution_time
    if scheduled is None:
        return dg.SkipReason("新闻通讯调度缺少计划触发时间")
    store = MajorNewsStore.for_lake(context.resources.lake_root.root())
    state = checkpoint(store)
    if state is None:
        return dg.SkipReason("新闻通讯尚未完成历史交接")
    start = update_boundary(state["through"])
    end = update_boundary(scheduled.isoformat())
    if end <= start:
        return dg.SkipReason("新闻通讯已推进至本次计划时间")
    days = date_keys(window_start(start), end)
    return dg.RunRequest(
        run_key=build_asset_update_run_key(
            subject=MAJOR_NEWS_ASSET, unit_id=end.isoformat()
        ),
        tags={
            ASSET_PARTITION_RANGE_START_TAG: days[0],
            ASSET_PARTITION_RANGE_END_TAG: days[-1],
        },
        run_config={
            "ops": {
                MAJOR_NEWS_ASSET: {
                    "config": {
                        "expected_boundary": start.isoformat(),
                        "scheduled_boundary": end.isoformat(),
                    }
                }
            }
        },
    )
