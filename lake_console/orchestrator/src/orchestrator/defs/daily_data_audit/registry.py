import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from orchestrator.defs.anns_d_partitions import anns_d_natural_days
from orchestrator.defs.catalog.lake_assets import (
    LakeAssetCatalogEntry,
    PartitionModelFamily,
    get_partition_model_definition,
    list_lake_asset_catalog_entries,
)
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.index_weight_contract import (
    INDEX_WEIGHT_ASSET,
    index_weight_indices,
    index_weight_month_bounds,
)
from orchestrator.defs.margin_contract import MARGIN_DAILY_START, MARGIN_PROBE_END
from orchestrator.defs.margin_detail_contract import MARGIN_DETAIL_DAILY_START
from orchestrator.defs.paths import silver_trade_calendar_path
from orchestrator.defs.run_contracts import (
    dc_board_strength,
    limit_list_ths,
    stock_limit_streak,
    ths_daily,
    ths_index,
    ths_member,
)
from orchestrator.defs.run_contracts.index_period import (
    INDEX_MONTHLY,
    INDEX_WEEKLY,
    index_period_bounds,
)
from orchestrator.defs.run_contracts.stock_period import period_for as stock_period_for
from orchestrator.defs.sensors.index_weight_sensor import INDEX_WEIGHT_UPDATE_DAYS
from orchestrator.defs.sz_daily_info_contract import SZ_DAILY_INFO_ASSET
from orchestrator.defs.szse_security_category_statistics_contract import (
    SZSE_STATISTICS_ASSET,
)

AUDIT_PAUSE_PERIODS: dict[str, tuple[date, date | None]] = dict.fromkeys(
    {
        "gold_stock_daily_qfq",
        "gold_stock_daily_qfq_nineturn",
        "gold_stock_daily_trend_channel",
        "gold_stock_daily_trend_channel_state",
        "raw_tushare_stk_factor_pro",
        "silver_stock_factor_pro",
        "raw_tushare_top10_floatholders",
        "silver_stock_top10_floatholders",
        *(
            f"{prefix}_{frequency}m"
            for prefix in (
                "gold_stk_mins_qfq",
                "gold_stk_mins_qfq_macd_kdj",
                "gold_stk_mins_qfq_macd_kdj_state",
            )
            for frequency in (1, 5, 15, 30, 60, 90, 120)
        ),
        *(f"gold_stk_mins_qfq_nineturn_{frequency}m" for frequency in (30, 60, 90, 120)),
    },
    (date(2026, 12, 2), None),
) | dict.fromkeys(
    ("raw_tushare_stk_nineturn", "silver_stock_nineturn_daily"),
    (date(2026, 12, 5), None),
)
SHANGHAI = ZoneInfo("Asia/Shanghai")
INDEX_WEIGHT_AUDIT_START_MONTH = "2026-12"
ETF_SHARE_SIZE = "raw_tushare_etf_share_size"
MARGIN_DAILY_ASSETS = frozenset({"raw_tushare_margin", "raw_tushare_margin_detail"})
THS_TRADE_DAY_CONTRACTS = {
    asset: contract
    for contract in (limit_list_ths, ths_daily, ths_index, ths_member)
    for asset in (contract.RAW_ASSET, contract.SILVER_ASSET)
}
NEW_DAILY_STARTS: dict[str, date | None] = {
    "raw_tushare_daily_info": date(2026, 12, 2),
    ETF_SHARE_SIZE: date(2026, 12, 1),
    "raw_tushare_margin": date.fromisoformat(MARGIN_DAILY_START),
    "raw_tushare_margin_detail": date.fromisoformat(MARGIN_DETAIL_DAILY_START),
    "raw_tushare_index_daily_basic": date(2026, 12, 2),
    SZ_DAILY_INFO_ASSET: date(2026, 12, 2),
}

OUTSIDE_LOCAL = {
    "prod_core_wealth_market_turnover",
    "prod_core_stock_daily_qfq_nineturn",
    "prod_core_index_daily_nineturn",
    "prod_core_wealth_sector_hierarchy",
    "prod_ch_share_fact_market_breadth_daily",
    "prod_ch_dc_daily_technical",
    "lake_root_health",
}
INTERNATIONAL_INDEX = {"raw_index_global", "silver_index_global"}
SILVER_INDEX_PERIOD = {INDEX_WEEKLY.silver_asset, INDEX_MONTHLY.silver_asset}
UPDATE_ONLY = {
    "raw_tushare_namechange",
    "raw_tushare_suspend_d",
    "silver_stock_suspend_daily",
}
DC_CONCEPT_CLASSIFICATION = "silver_dc_concept_classification"
FIXED_SNAPSHOTS = {
    DC_CONCEPT_CLASSIFICATION,
    "raw_tushare_trade_calendar",
    "silver_trade_calendar",
    "silver_dc_industry_hierarchy",
    "silver_stock_suspend_confirmed",
}
DAILY_SNAPSHOTS = {
    "raw_tushare_stock_basic",
    "silver_stock_basic",
    "silver_stock_lifecycle",
    "raw_tushare_namechange",
    "silver_namechange",
    "silver_stock_identity_map",
    "raw_tushare_index_basic",
    "silver_index_basic",
    "raw_tushare_etf_basic",
    "silver_etf_basic",
}
ETF_COVERAGE_CHECK = {
    "silver_etf_daily": "silver_etf_daily_basic_coverage_check",
    "silver_etf_adj_factor": "silver_etf_adj_factor_basic_coverage_check",
}
LATE_STOCK_DAILY_COVERAGE_CHECKS = {
    "raw_tushare_moneyflow_dc": "raw_tushare_moneyflow_dc_file_contract_check",
    "raw_tushare_stk_nineturn": "raw_tushare_stk_nineturn_content_integrity_check",
}
DELIVERY_DATE_FIELDS = (
    "trade_date",
    "as_of_trade_date",
    "ready_for_trade_date",
    "target_trade_date",
    "source_trade_date",
    "last_trade_date",
    "partition_trade_date",
    "period_end",
    "business_date",
    "silver_asof",
    "announcement_end_date",
)


@dataclass(frozen=True)
class AuditTarget:
    entry: LakeAssetCatalogEntry
    partition: str | None
    expected_date: date | None
    requires_update: bool | None
    check_names: tuple[str, ...]
    exact_as_of: bool
    frequency: str | None
    excluded_reason: str | None = None
    deadline_at: datetime | None = None

    @property
    def asset_key(self) -> str:
        return self.entry.asset_key


def read_calendar(
    root, day: date, *, read_settings: DuckDBConnectionSettings | None = None
) -> dict[date, bool]:
    month_start, month_end = index_period_bounds(INDEX_MONTHLY, day.strftime("%Y-%m"))
    previous_start = (month_start - timedelta(days=1)).replace(day=1)
    _, week_end = index_period_bounds(INDEX_WEEKLY, day.isoformat())
    connection_context = (
        connect_configured_duckdb(read_settings, temp_policy="existing_no_spill")
        if read_settings is not None
        else connect_configured_duckdb()
    )
    with connection_context as connection:
        return dict(
            connection.execute(
                "WITH sse AS (SELECT trade_date, is_open FROM read_parquet(?) "
                "WHERE exchange = 'SSE') "
                "SELECT trade_date, is_open FROM sse WHERE trade_date BETWEEN ?::DATE "
                "AND greatest(?::DATE, (SELECT min(trade_date) FROM sse "
                "WHERE trade_date > ?::DATE AND is_open))",
                [
                    str(silver_trade_calendar_path(root)),
                    previous_start,
                    max(month_end, week_end),
                    day,
                ],
            ).fetchall()
        )


def audit_refresh_dates(today: date, calendar: dict[date, bool]):
    previous = max((day for day, is_open in calendar.items() if is_open and day < today), default=None)
    etf_day = today - timedelta(days=2)
    month_end = today.replace(day=1) - timedelta(days=1)
    return previous, etf_day if calendar.get(etf_day) else None, month_end if calendar.get(month_end) else None


def _open_days(calendar: dict[date, bool], start: date, end: date) -> list[date] | None:
    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    return (
        [day for day in days if calendar[day]]
        if all(day in calendar for day in days)
        else None
    )


def _new_daily_deadline(key, day, calendar):
    if key in MARGIN_DAILY_ASSETS:
        release = day + timedelta(days=1)
        while calendar.get(release) is False:
            release += timedelta(days=1)
        if calendar.get(release) is not True:
            return None
        return datetime.combine(release, MARGIN_PROBE_END, SHANGHAI)
    return datetime.combine(day + timedelta(days=2 if key == ETF_SHARE_SIZE else 1), time.min, SHANGHAI)


def index_weight_audit_partitions(day: date) -> tuple[str, ...]:
    month = day.strftime("%Y-%m")
    if day != index_weight_month_bounds(month)[1]:
        return ()
    return tuple(f"{code}__{month}" for code, start in index_weight_indices().items() if start <= month)


def index_weight_audit_deadline(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=INDEX_WEIGHT_UPDATE_DAYS), time.min, SHANGHAI)


def _period(entry, model, day, calendar):
    weekly = model.family == PartitionModelFamily.NATURAL_WEEK_PARTITION
    period = INDEX_WEEKLY if weekly else INDEX_MONTHLY
    start, end = index_period_bounds(
        period, day.isoformat() if weekly else day.strftime("%Y-%m")
    )
    open_days = _open_days(calendar, start, end)
    partition = (
        (open_days[-1].isoformat() if open_days else None)
        if weekly
        else day.strftime("%Y-%m")
    )
    if "stock" in entry.asset_key or "stk_period" in entry.asset_key:
        partition = stock_period_for(day, "week" if weekly else "month")
    expected = day
    due = calendar.get(day) if open_days is not None else None
    if entry.asset_key == "raw_index_weekly" and open_days:
        due = day == open_days[-1]
    if entry.asset_key == "raw_index_monthly" and open_days:
        due = day == open_days[0]
        previous_end = start - timedelta(days=1)
        previous = _open_days(calendar, previous_end.replace(day=1), previous_end)
        partition = previous_end.strftime("%Y-%m")
        expected = previous[-1] if previous else None
        if due and expected is None:
            due = None
    return partition, expected, due


def targets_for_day(day: date, calendar: dict[date, bool]) -> tuple[AuditTarget, ...]:
    paused = {
        key for key, (start, resume) in AUDIT_PAUSE_PERIODS.items()
        if start <= day and (resume is None or day < resume)
    }
    targets = []
    for entry in list_lake_asset_catalog_entries():
        key = entry.asset_key
        if key in paused:
            continue
        model = get_partition_model_definition(entry.partition_model)
        family = model.family
        minute = re.search(r"_(\d+)m$", key)
        frequency = f"{minute[1]}分钟" if minute else None
        expected, due, partition, exact = day, calendar.get(day), day.isoformat(), False
        excluded = None
        deadline = None
        if key in OUTSIDE_LOCAL:
            excluded, due, expected, partition = (
                "超出本地业务数据审计范围",
                False,
                None,
                None,
            )
        elif key == SZSE_STATISTICS_ASSET:
            excluded, due, frequency = "仅按需补录", False, "按需补录"
        elif key in INTERNATIONAL_INDEX:
            excluded, due = "国际指数日线审计纳入二期", None
        elif key == INDEX_WEIGHT_ASSET:
            month_end = bool(index_weight_audit_partitions(day))
            partition, frequency = None, "月更"
            due = month_end and day.strftime("%Y-%m") >= INDEX_WEIGHT_AUDIT_START_MONTH
            if not month_end:
                excluded = "指数成分权重在自然月末核验"
            if due:
                deadline = index_weight_audit_deadline(day)
        elif key in (stock_limit_streak.ASSET, dc_board_strength.ASSET):
            first = stock_limit_streak.FIRST_DAY if key == stock_limit_streak.ASSET else dc_board_strength.FIRST_DAY
            if first is None or day < first:
                due = False
            elif due:
                deadline = _new_daily_deadline(key, day, calendar)
        elif key in THS_TRADE_DAY_CONTRACTS:
            exact = True
            start = THS_TRADE_DAY_CONTRACTS[key].FIRST_DAY
            if start is None or day < start:
                due = False
            elif due:
                deadline = _new_daily_deadline(key, day, calendar)
        elif key in NEW_DAILY_STARTS:
            start = NEW_DAILY_STARTS[key]
            if start is None or day < start:
                due = False
            if due:
                deadline = _new_daily_deadline(key, day, calendar)
                if deadline is None:
                    due = None
        elif family == PartitionModelFamily.NATURAL_DATE_PARTITION:
            due, frequency = day >= anns_d_natural_days.start.date(), "日更"
        elif family in {
            PartitionModelFamily.NATURAL_WEEK_PARTITION,
            PartitionModelFamily.NATURAL_MONTH_PARTITION,
        }:
            partition, expected, due = _period(entry, model, day, calendar)
            frequency = (
                "周线"
                if family == PartitionModelFamily.NATURAL_WEEK_PARTITION
                else "月线"
            )
            exact = True
        elif family == PartitionModelFamily.FULL_FILE:
            partition, exact = None, key in DAILY_SNAPSHOTS
            if key in FIXED_SNAPSHOTS:
                expected, due, frequency = None, False, "快照"
            elif not exact:
                due = None
        elif family == PartitionModelFamily.NON_PARTITIONED:
            partition, exact = None, True
        if key in UPDATE_ONLY:
            excluded = "仅考核更新"
        if due is False and key not in FIXED_SNAPSHOTS and (
            key != INDEX_WEIGHT_ASSET and (key not in NEW_DAILY_STARTS or calendar.get(day) is False)
        ):
            excluded = excluded or "所选日无需交付"
        names = entry.blocking_check_names
        extra_check = ETF_COVERAGE_CHECK.get(key)
        if extra_check and extra_check not in names:
            names = (*names, extra_check)
        targets.append(
            AuditTarget(
                entry,
                partition,
                expected,
                due,
                names,
                exact,
                frequency or "日更",
                excluded,
                deadline,
            )
        )
    return tuple(targets)
