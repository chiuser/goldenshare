"""Update the current Shanghai broadcast date after the source publishes."""

from zoneinfo import ZoneInfo

import dagster as dg

from orchestrator.defs.jobs.cctv_news import silver_cctv_news_update_job
from orchestrator.defs.run_contracts.cctv_news import (
    CCTV_NEWS_ASSET,
    CCTV_NEWS_CRON,
    CCTV_NEWS_SCHEDULE,
    CCTV_NEWS_START,
    CCTV_NEWS_TIMEZONE,
)
from orchestrator.defs.run_contracts.run_keys import build_asset_update_run_key


@dg.schedule(
    name=CCTV_NEWS_SCHEDULE,
    job=silver_cctv_news_update_job,
    cron_schedule=CCTV_NEWS_CRON,
    execution_timezone=CCTV_NEWS_TIMEZONE,
    default_status=dg.DefaultScheduleStatus.STOPPED,
)
def silver_cctv_news_update_schedule(context: dg.ScheduleEvaluationContext):
    scheduled = context.scheduled_execution_time
    if scheduled is None:
        return dg.SkipReason("新闻联播调度缺少计划触发时间")
    day = scheduled.astimezone(ZoneInfo(CCTV_NEWS_TIMEZONE)).date()
    if day < CCTV_NEWS_START:
        return dg.SkipReason("播出日期早于新闻联播资产起点")
    key = day.isoformat()
    return dg.RunRequest(
        partition_key=key,
        run_key=build_asset_update_run_key(subject=CCTV_NEWS_ASSET, unit_id=key),
    )
