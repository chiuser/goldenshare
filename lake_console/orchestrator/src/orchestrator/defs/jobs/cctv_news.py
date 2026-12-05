"""CCTV update selects only the transcript asset."""

import dagster as dg

from orchestrator.defs.assets.cctv_news import silver_cctv_news
from orchestrator.defs.run_contracts.cctv_news import CCTV_NEWS_JOB

silver_cctv_news_update_job = dg.define_asset_job(
    CCTV_NEWS_JOB,
    selection=dg.AssetSelection.assets(silver_cctv_news).without_checks(),
    description="更新指定播出日新闻联播文字稿，由资产在同一运行报告文件检查。",
)
