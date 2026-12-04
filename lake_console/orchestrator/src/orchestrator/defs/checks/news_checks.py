"""Check only whether the news flash publication-day file exists."""

import dagster as dg

from orchestrator.defs.assets.news import news_days, silver_news
from orchestrator.defs.paths import silver_news_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata
from orchestrator.defs.run_contracts.news import NEWS_CHECK


@dg.asset_check(
    asset=silver_news,
    name=NEWS_CHECK,
    partitions_def=news_days,
    blocking=True,
    description="只检查该发布日的新闻快讯文件是否存在。",
)
def silver_news_file_exists_check(
    context: dg.AssetCheckExecutionContext, lake_root: LakeRootResource
):
    target = silver_news_path(lake_root.root(), context.partition_key)
    return dg.AssetCheckResult(
        passed=target.is_file(),
        metadata=build_check_metadata(
            check_scope=CheckScope.FILE_EXISTS, file_path=target
        ),
    )
