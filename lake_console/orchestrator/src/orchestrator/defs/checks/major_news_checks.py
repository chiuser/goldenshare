"""Check only whether the major news publication-day file exists."""

import dagster as dg

from orchestrator.defs.assets.major_news import major_news_days, silver_major_news
from orchestrator.defs.paths import silver_major_news_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.major_news import MAJOR_NEWS_CHECK
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


@dg.asset_check(
    asset=silver_major_news,
    name=MAJOR_NEWS_CHECK,
    partitions_def=major_news_days,
    blocking=True,
    description="只检查该发布日的新闻通讯文件是否存在。",
)
def silver_major_news_file_exists_check(
    context: dg.AssetCheckExecutionContext, lake_root: LakeRootResource
):
    target = silver_major_news_path(lake_root.root(), context.partition_key)
    return dg.AssetCheckResult(
        passed=target.is_file(),
        metadata=build_check_metadata(
            check_scope=CheckScope.FILE_EXISTS, file_path=target
        ),
    )
