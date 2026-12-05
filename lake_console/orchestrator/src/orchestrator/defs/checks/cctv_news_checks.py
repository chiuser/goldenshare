"""One physical file-existence check for CCTV transcript dates."""

import dagster as dg

from orchestrator.defs.assets.cctv_news import cctv_news_days, silver_cctv_news
from orchestrator.defs.paths import silver_cctv_news_path
from orchestrator.defs.resources import LakeRootResource
from orchestrator.defs.run_contracts.cctv_news import CCTV_NEWS_CHECK
from orchestrator.defs.run_contracts.metadata import CheckScope, build_check_metadata


@dg.asset_check(
    asset=silver_cctv_news,
    name=CCTV_NEWS_CHECK,
    partitions_def=cctv_news_days,
    blocking=True,
    description="只检查该播出日新闻联播文字稿正式文件是否存在。",
)
def silver_cctv_news_file_exists_check(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
) -> dg.AssetCheckResult:
    target = silver_cctv_news_path(lake_root.root(), context.partition_key)
    return dg.AssetCheckResult(
        passed=target.is_file(),
        metadata=build_check_metadata(
            check_scope=CheckScope.FILE_EXISTS, file_path=target
        ),
    )
