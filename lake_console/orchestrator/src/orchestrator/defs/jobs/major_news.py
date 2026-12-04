"""Independent long-form news incremental job."""

import dagster as dg

from orchestrator.defs.assets.major_news import silver_major_news
from orchestrator.defs.run_contracts.major_news import MAJOR_NEWS_JOB

silver_major_news_update_job = dg.define_asset_job(
    MAJOR_NEWS_JOB,
    selection=dg.AssetSelection.assets(silver_major_news).without_checks(),
    description="更新新闻通讯窗口，由资产报告日期文件及对应检查。",
)
