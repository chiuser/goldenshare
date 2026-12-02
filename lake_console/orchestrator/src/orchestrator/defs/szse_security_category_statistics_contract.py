"""Identity and approved date scope for the Shenzhen exchange's daily report."""

SZSE_STATISTICS_DATASET = "szse_security_category_statistics"
SZSE_STATISTICS_ASSET = "raw_szse_security_category_statistics"
SZSE_STATISTICS_CONTRACT = "szse_security_category_statistics_by_date"
SZSE_STATISTICS_CHECK = "raw_szse_security_category_statistics_report_check"
SZSE_STATISTICS_SOURCE_DOC = "https://www.szse.cn/market/overview/index.html"
SZSE_STATISTICS_REPORT_URL = (
    "https://www.szse.cn/api/report/ShowReport"
    "?SHOWTYPE=xlsx&CATALOGID=1803_sczm&TABKEY=tab1&txtQueryDate="
)
SZSE_STATISTICS_REPAIR_DATES = (
    "2022-02-07", "2023-12-15", "2024-07-18", "2024-08-20", "2024-08-30",
    "2024-11-12", "2025-02-05", "2025-02-06", "2026-05-12",
)
SZSE_STATISTICS_REPAIR_ROWS_PER_DAY = 14
