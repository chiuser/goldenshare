from __future__ import annotations

from contextlib import asynccontextmanager

from src.app.web.logging import configure_web_logging, get_web_logger
from src.app.web.settings import get_web_settings
from src.foundation.config.settings import get_settings
from src.app.runtime.trading_assistant_lifespan import trading_assistant_lifespan
from src.app.runtime.announcement_archive_lifespan import announcement_archive_lifespan
from src.app.dependencies.stock_daily_technical_indicators import stock_daily_technical_indicators_lifespan
from src.app.runtime.reference_data import build_reference_data
from src.app.dependencies.realtime import close_index_minute_reader


@asynccontextmanager
async def web_lifespan(_app):  # type: ignore[no-untyped-def]
    configure_web_logging()
    settings = get_web_settings()
    logger = get_web_logger()
    logger.info(
        "starting goldenshare web env=%s host=%s port=%s debug=%s",
        settings.app_env,
        settings.web_host,
        settings.web_port,
        settings.web_debug,
    )
    reference_data = build_reference_data(get_settings())
    _app.state.reference_data = reference_data
    async with (
        trading_assistant_lifespan(_app, database_url=get_settings().database_url, logger=logger),
        announcement_archive_lifespan(_app),
        stock_daily_technical_indicators_lifespan(_app),
    ):
        try:
            yield
        finally:
            await close_index_minute_reader(_app)
    logger.info("stopping goldenshare web")
