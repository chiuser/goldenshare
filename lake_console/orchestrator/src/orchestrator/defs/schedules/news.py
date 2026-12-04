"""Independent, stopped-by-default half-hour news flash schedule."""

import dagster as dg
from dagster._core.storage.tags import (
    ASSET_PARTITION_RANGE_END_TAG,
    ASSET_PARTITION_RANGE_START_TAG,
)

from orchestrator.defs.io.news import NewsStore
from orchestrator.defs.io.news_update import checkpoint
from orchestrator.defs.jobs.news import silver_news_update_job
from orchestrator.defs.run_contracts.news import (
    NEWS_ASSET,
    NEWS_CRON,
    NEWS_SCHEDULE,
    NEWS_TIMEZONE,
    date_keys,
    update_boundary,
    window_start,
)
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key


@dg.schedule(
    name=NEWS_SCHEDULE,
    job=silver_news_update_job,
    cron_schedule=NEWS_CRON,
    execution_timezone=NEWS_TIMEZONE,
    default_status=dg.DefaultScheduleStatus.STOPPED,
    required_resource_keys={"lake_root"},
)
def silver_news_update_schedule(context: dg.ScheduleEvaluationContext):
    scheduled = context.scheduled_execution_time
    if scheduled is None:
        return dg.SkipReason("新闻快讯调度缺少计划触发时间")
    store = NewsStore.for_lake(context.resources.lake_root.root())
    state = checkpoint(store)
    if state is None:
        return dg.SkipReason("新闻快讯尚未完成历史交接")
    start = update_boundary(state["through"])
    end = update_boundary(scheduled.isoformat())
    if end <= start:
        return dg.SkipReason("新闻快讯已推进至本次计划时间")
    days = date_keys(window_start(start), end)
    return dg.RunRequest(
        run_key=build_asset_update_run_key(subject=NEWS_ASSET, unit_id=end.isoformat()),
        tags={
            ASSET_PARTITION_RANGE_START_TAG: days[0],
            ASSET_PARTITION_RANGE_END_TAG: days[-1],
        },
        run_config={
            "ops": {
                NEWS_ASSET: {
                    "config": {
                        "expected_boundary": start.isoformat(),
                        "scheduled_boundary": end.isoformat(),
                    }
                }
            }
        },
    )
