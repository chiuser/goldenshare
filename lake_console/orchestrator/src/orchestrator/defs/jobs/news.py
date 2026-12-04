"""Independent news flash incremental job."""

import dagster as dg

from orchestrator.defs.assets.news import silver_news
from orchestrator.defs.run_contracts.news import NEWS_JOB

silver_news_update_job = dg.define_asset_job(
    NEWS_JOB,
    selection=dg.AssetSelection.assets(silver_news).without_checks(),
    description="更新新闻快讯窗口，由资产报告日期文件及对应检查。",
)
