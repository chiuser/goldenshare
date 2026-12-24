INDEX_RT_MIN_LATEST = "rt_idx_min"
INDEX_RT_MIN_DAILY = "rt_idx_min_daily"
INDEX_RT_MIN_FREQ = "1MIN"
INDEX_RT_MIN_FEED_KEY = f"tushare_rt_idx_min:{INDEX_RT_MIN_FREQ}"
INDEX_RT_MIN_CONTRACTS = {api: f"{api}/v1" for api in (INDEX_RT_MIN_LATEST, INDEX_RT_MIN_DAILY)}
INDEX_RT_MIN_FIELDS = ("ts_code", "freq", "time", "open", "close", "high", "low", "vol", "amount")

INDEX_RT_DAILY_COUNT = 10
INDEX_RT_DAILY_FEED_KEY = "tushare_rt_idx_k"
INDEX_RT_DAILY_SOURCE_API_NAME = "rt_idx_k"
INDEX_RT_DAILY_RESPONSE_CONTRACT = "rt_idx_k/v1"
INDEX_RT_DAILY_FIELDS = ("ts_code", "name", "trade_time", "close", "pre_close", "high", "open", "low", "vol", "amount")

STOCK_RT_DAILY_FEED_KEY = "tushare_stock_rt_k"
STOCK_RT_DAILY_DISPLAY_NAME = "股票实时日线"
STOCK_RT_DAILY_SOURCE = "tushare"
STOCK_RT_DAILY_SOURCE_API_NAME = "rt_k"

STOCK_RT_MIN_DISPLAY_NAME = "股票实时分钟"
STOCK_RT_MIN_SOURCE = "tushare"
STOCK_RT_MIN_SOURCE_API_NAME = "rt_min"

ETF_RT_DAILY_FEED_KEY = "tushare_etf_rt_k"
ETF_RT_DAILY_DISPLAY_NAME = "ETF 实时日线"
ETF_RT_DAILY_SOURCE = "tushare"
ETF_RT_DAILY_SOURCE_API_NAME = "rt_etf_k"

ETF_RT_MIN_SOURCE_API_NAME = "rt_etf_min"
ETF_RT_MIN_FEED_KEY_PREFIX = "tushare_etf_rt_min"
ETF_RT_MIN_PERIODS = ("1min", "5min", "15min", "30min", "60min")
ETF_RT_MIN_COLLECTION_PERIODS = ("1min",)
ETF_RT_MIN_RETENTION_DAYS = 3
ETF_RT_MIN_RESPONSE_CONTRACT = "rt_etf_min/v1"
ETF_RT_MIN_FIELDS = ("ts_code", "freq", "time", "open", "close", "high", "low", "vol", "amount")
