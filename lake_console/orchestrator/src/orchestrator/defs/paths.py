import re
from datetime import date
from pathlib import Path
from tempfile import gettempdir
from uuid import UUID

from orchestrator.defs.run_contracts.etf_daily import (
    RAW_TUSHARE_FUND_ADJ_ASSET_KEY,
    RAW_TUSHARE_FUND_DAILY_ASSET_KEY,
    SILVER_ETF_ADJ_FACTOR_ASSET_KEY,
    SILVER_ETF_DAILY_ASSET_KEY,
    normalize_etf_daily_trade_date,
)
from orchestrator.defs.run_contracts.etf_mins import (
    normalize_etf_mins_path_freq,
    normalize_etf_mins_trade_date,
)
from orchestrator.defs.run_contracts.idx_factor_pro import (
    normalize_idx_factor_pro_trade_date,
)
from orchestrator.defs.run_contracts.index_mins import (
    normalize_index_mins_silver_freq,
    normalize_index_mins_source_freq,
)
from orchestrator.defs.run_contracts.major_index_mins import (
    normalize_major_index_mins_silver_freq,
    normalize_major_index_mins_source_freq,
    normalize_major_index_mins_trade_date,
)
from orchestrator.defs.run_contracts.major_index_mins_technical import (
    normalize_major_index_mins_technical_freq,
)
from orchestrator.defs.run_contracts.major_index_nineturn import (
    normalize_major_index_nineturn_minute_freq,
)
from orchestrator.defs.run_contracts.major_index_quantitative_structure import (
    STRUCTURE_DATASET,
)
from orchestrator.defs.run_contracts.moneyflow import (
    MONEYFLOW_HISTORY_DATASETS,
    market_moneyflow_day,
)
from orchestrator.defs.run_contracts.qfq_nineturn import (
    normalize_qfq_nineturn_minute_freq,
)
from orchestrator.defs.run_contracts.stk_factor_pro import (
    RecordRef,
    normalize_stk_factor_pro_trade_date,
    validate_stk_factor_pro_identifier,
)
from orchestrator.defs.run_contracts.stk_mins import (
    normalize_stk_mins_freq,
    normalize_stk_mins_qfq_freq,
)
from orchestrator.defs.run_contracts.stock_weekly import normalize_week_key

DEFAULT_LAKE_ROOT = "/Volumes/datasource/data_lake"
DEFAULT_LAKE_STAGING_ROOT = "/Volumes/datasource/data_lake_staging"
PATH_TEMPLATE_LAKE_ROOT = Path("data_lake")
PATH_TEMPLATE_PARTITION_KEY = "{partition_key}"
PATH_TEMPLATE_SNAPSHOT_ID = "{snapshot_id}"
PATH_TEMPLATE_TS_CODE = "{ts_code}"
PATH_TEMPLATE_YEAR = "{year}"

RAW = "raw"
SILVER = "silver"
GOLD = "gold"
LAYERS = {RAW, SILVER, GOLD}


def raw_index_weekly_path(root: Path) -> Path:
    return lake_path(root, RAW, "index_weekly", "full", "part-000.parquet")


def raw_index_monthly_path(root: Path) -> Path:
    return lake_path(root, RAW, "index_monthly", "full", "part-000.parquet")


def silver_index_weekly_path(root: Path) -> Path:
    return lake_path(root, SILVER, "index_weekly", "full", "part-000.parquet")


def silver_index_monthly_path(root: Path) -> Path:
    return lake_path(root, SILVER, "index_monthly", "full", "part-000.parquet")


def index_period_candidate_path(
    staging_root: Path, run_id: str, layer: str, dataset_id: str,
) -> Path:
    if (layer not in (RAW, SILVER)
            or dataset_id not in ("index_weekly", "index_monthly")
            or not re.fullmatch(r"[A-Za-z0-9_-]+", run_id)):
        raise ValueError("指数周月线候选路径身份不符")
    return staging_root / run_id / "index_period" / layer / dataset_id / "part-000.parquet"

FORBIDDEN_NEW_LAKE_PARTS = {
    "raw_tushare",
    "manifest",
    "derived",
    "research",
    "lake_jobs",
    "duckdb_compute",
}


def stk_mins_raw_recovery_run_root(
    staging_root: Path, trade_date: str, recovery_run_id: str,
) -> Path:
    """Return the dedicated, single-day raw recovery evidence directory."""
    if date.fromisoformat(trade_date).isoformat() != trade_date:
        raise ValueError("Recovery trade_date must use YYYY-MM-DD")
    if str(UUID(recovery_run_id)) != recovery_run_id:
        raise ValueError("Recovery run id must be a canonical UUID")
    return (
        staging_root / "recovery" / "stk_mins_raw_replace_from_prod"
        / f"trade_date={trade_date}" / f"recovery_run_id={recovery_run_id}"
    )


def lake_path(root: Path, layer: str, *parts: str) -> Path:
    if layer not in LAYERS:
        raise ValueError(f"Unsupported lake layer: {layer}")

    forbidden = FORBIDDEN_NEW_LAKE_PARTS.intersection(parts)
    if forbidden:
        names = ", ".join(sorted(forbidden))
        raise ValueError(f"New Dagster lake paths must not contain legacy path parts: {names}")

    return root / layer / Path(*parts)


def lake_path_template(path: Path) -> str:
    return path.as_posix()


def raw_szse_security_category_statistics_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root, RAW, "szse", "security_category_statistics",
        f"trade_date={trade_date}", "part-000.parquet",
    )


def raw_etf_share_size_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.etf_share_size_contract import etf_share_size_iso_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        etf_share_size_iso_day(partition_key)
    return lake_path(
        root, RAW, "tushare", "etf_share_size",
        f"trade_date={partition_key}", "part-000.parquet",
    )


def etf_share_size_staging_root(root: Path) -> Path:
    if root == Path(DEFAULT_LAKE_ROOT):
        return Path(DEFAULT_LAKE_STAGING_ROOT) / "etf_share_size"
    return root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "etf_share_size"


def raw_index_daily_basic_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.index_daily_basic_contract import index_daily_basic_iso_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        index_daily_basic_iso_day(partition_key)
    return lake_path(
        root, RAW, "tushare", "index_daily_basic",
        f"trade_date={partition_key}", "part-000.parquet",
    )


def index_daily_basic_history_staging_path(staging_root: Path, batch_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", batch_id):
        raise ValueError("指数每日指标历史批次号无效")
    return staging_root / "index_daily_basic" / f"history_batch_id={batch_id}"


def raw_index_daily_basic_staging_path(
    staging_root: Path, partition_key: str, *, run_id: str | None = None,
    history_batch_id: str | None = None,
) -> Path:
    from orchestrator.defs.index_daily_basic_contract import index_daily_basic_iso_day

    index_daily_basic_iso_day(partition_key)
    if history_batch_id is not None and run_id is None:
        batch_root = index_daily_basic_history_staging_path(staging_root, history_batch_id)
    elif history_batch_id is None and run_id and re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        batch_root = staging_root / "index_daily_basic" / f"run_id={run_id}"
    else:
        raise ValueError("指数每日指标候选需要一个有效运行号或历史批次号")
    return batch_root / f"trade_date={partition_key}" / "part-000.parquet"


def raw_index_weight_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.index_weight_contract import split_index_weight_partition

    if partition_key == PATH_TEMPLATE_PARTITION_KEY:
        code, month = "{index_code}", "{month}"
    else:
        code, month = split_index_weight_partition(partition_key)
    return lake_path(
        root, RAW, "tushare", "index_weight", f"month={month}",
        f"index_code={code}", "part-000.parquet",
    )


def index_weight_history_staging_path(staging_root: Path, batch_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", batch_id):
        raise ValueError("指数成分权重历史批次号无效")
    return staging_root / "index_weight" / f"history_batch_id={batch_id}"


def raw_index_weight_staging_path(
    staging_root: Path, partition_key: str, *, run_id: str
) -> Path:
    from orchestrator.defs.index_weight_contract import split_index_weight_partition

    code, month = split_index_weight_partition(partition_key)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("指数成分权重运行号无效")
    return (
        staging_root / "index_weight" / f"run_id={run_id}" / f"month={month}"
        / f"index_code={code}" / "part-000.parquet"
    )


def raw_moneyflow_path(root: Path, dataset: str, partition_key: str) -> Path:
    if dataset not in MONEYFLOW_HISTORY_DATASETS:
        raise ValueError("moneyflow_dataset")
    day = partition_key if partition_key == PATH_TEMPLATE_PARTITION_KEY else market_moneyflow_day(partition_key)
    return lake_path(root, RAW, "tushare", dataset, f"trade_date={day}", "part-000.parquet")


def silver_moneyflow_path(root: Path, dataset: str, partition_key: str) -> Path:
    if dataset not in MONEYFLOW_HISTORY_DATASETS:
        raise ValueError("moneyflow_dataset")
    day = partition_key if partition_key == PATH_TEMPLATE_PARTITION_KEY else market_moneyflow_day(partition_key)
    return lake_path(root, SILVER, "moneyflow", dataset, f"trade_date={day}", "part-000.parquet")


def raw_trade_calendar_path(root: Path) -> Path:
    return lake_path(root, RAW, "tushare", "trade_calendar", "full", "part-000.parquet")


def raw_stock_monthly_path(root: Path, source, month: str) -> Path:
    from orchestrator.defs.run_contracts.stock_monthly import (
        monthly_dataset_id,
        normalize_month_key,
    )
    if month != PATH_TEMPLATE_PARTITION_KEY:
        normalize_month_key(month)
    return lake_path(root, RAW, "tushare", monthly_dataset_id(source), f"month={month}", "data.parquet")


def _raw_stock_weekly_path(root: Path, dataset_id: str, week_key: str) -> Path:
    if week_key != PATH_TEMPLATE_PARTITION_KEY:
        normalize_week_key(week_key)
    return lake_path(root, RAW, "tushare", dataset_id, f"week_end={week_key}", "part-000.parquet")


def raw_stk_period_bar_adj_week_path(root: Path, week_key: str) -> Path:
    return _raw_stock_weekly_path(root, "stk_period_bar_adj_week", week_key)


def silver_trade_calendar_path(root: Path) -> Path:
    return lake_path(root, SILVER, "calendar", "trade_calendar", "full", "part-000.parquet")


def trade_calendar_staging_path(root: Path, run_id: str, layer: str) -> Path:
    if layer not in (RAW, SILVER):
        raise ValueError(f"Unsupported trade calendar layer: {layer}")
    staging_root = Path(DEFAULT_LAKE_STAGING_ROOT)
    if root != Path(DEFAULT_LAKE_ROOT):
        staging_root = root.parent / staging_root.name
    run_directory = _safe_run_id_part(run_id, asset_family="trade_calendar")
    return staging_root / "trade_calendar" / run_directory / layer / "part-000.parquet"


def raw_stock_basic_path(root: Path) -> Path:
    return lake_path(root, RAW, "tushare", "stock_basic", "full", "part-000.parquet")


def silver_stock_basic_path(root: Path) -> Path:
    return lake_path(root, SILVER, "basic", "stock_basic", "full", "part-000.parquet")


def raw_etf_basic_snapshot_path(root: Path, snapshot_id: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "etf_basic",
        f"snapshot_id={_normalize_etf_basic_snapshot_id(snapshot_id)}",
        "part-000.parquet",
    )


def silver_etf_basic_snapshot_path(root: Path, snapshot_id: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "basic",
        "etf_basic",
        f"snapshot_id={_normalize_etf_basic_snapshot_id(snapshot_id)}",
        "part-000.parquet",
    )


def etf_basic_staging_path(staging_root: Path, run_id: str, layer: str) -> Path:
    return (
        staging_root
        / "etf_basic"
        / f"run_id={_normalize_etf_staging_id(run_id, name='run_id')}"
        / _normalize_etf_staging_layer(layer)
        / "part-000.parquet"
    )


def silver_stock_lifecycle_path(root: Path) -> Path:
    return lake_path(
        root,
        SILVER,
        "basic",
        "stock_lifecycle",
        "full",
        "part-000.parquet",
    )


def raw_namechange_path(root: Path) -> Path:
    return lake_path(root, RAW, "tushare", "namechange", "full", "part-000.parquet")


def silver_namechange_path(root: Path) -> Path:
    return lake_path(root, SILVER, "basic", "namechange", "full", "part-000.parquet")


def silver_stock_identity_map_path(root: Path) -> Path:
    return lake_path(root, SILVER, "basic", "stock_identity_map", "part-000.parquet")


def raw_stk_limit_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "tushare", "stk_limit", f"trade_date={partition_key}", "part-000.parquet")


def raw_ths_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "board", "ths_daily", f"trade_date={partition_key}", "part-000.parquet")


def silver_ths_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "board", "ths_daily", f"trade_date={partition_key}", "part-000.parquet")


def raw_ths_index_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "board", "ths_index", f"snapshot_date={partition_key}", "part-000.parquet")


def silver_ths_index_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "board", "ths_index", f"snapshot_date={partition_key}", "part-000.parquet")


def raw_ths_member_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "board", "ths_member", f"snapshot_date={partition_key}", "part-000.parquet")


def silver_ths_member_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "board", "ths_member", f"snapshot_date={partition_key}", "part-000.parquet")


def raw_limit_list_d_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "tushare", "limit_list_d", f"trade_date={partition_key}", "part-000.parquet")


def silver_limit_list_d_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "stock", "limit_list_d", f"trade_date={partition_key}", "part-000.parquet")


def raw_limit_list_ths_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, RAW, "tushare", "limit_list_ths", f"trade_date={partition_key}", "part-000.parquet")


def silver_limit_list_ths_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "stock", "limit_list_ths", f"trade_date={partition_key}", "part-000.parquet")


def silver_stk_limit_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "stock", "stk_limit", f"trade_date={partition_key}", "part-000.parquet")


def raw_stock_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "stock_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_cctv_news_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.run_contracts.cctv_news import broadcast_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        broadcast_day(partition_key)
    return lake_path(
        root, SILVER, "news", "cctv_news", f"news_date={partition_key}", "part-000.parquet"
    )


def silver_major_news_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.run_contracts.major_news import publication_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        publication_day(partition_key)
    return lake_path(
        root, SILVER, "news", "major_news", f"news_date={partition_key}", "part-000.parquet"
    )


def silver_news_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.run_contracts.news import publication_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        publication_day(partition_key)
    return lake_path(
        root, SILVER, "news", "news", f"news_date={partition_key}", "part-000.parquet"
    )


def raw_anns_d_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.anns_d_contract import announcement_date

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        announcement_date(partition_key)
    return lake_path(root, RAW, "tushare", "anns_d", f"ann_date={partition_key}", "part-000.parquet")


def raw_top10_floatholders_path(root: Path, report_date: str) -> Path:
    day = report_date if report_date == PATH_TEMPLATE_PARTITION_KEY else date.fromisoformat(report_date).isoformat()
    return lake_path(root, RAW, "tushare", "top10_floatholders", f"report_period={day}", "part-000.parquet")


def raw_top10_floatholders_workdir(root: Path, run_id: str) -> Path:
    run = _safe_run_id_part(run_id, asset_family="top10_floatholders")
    staging = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    return staging / "top10_floatholders" / run.removeprefix("run_id=")


def silver_stock_top10_floatholders_path(root: Path, report_date: str) -> Path:
    day = (
        report_date if report_date == PATH_TEMPLATE_PARTITION_KEY
        else date.fromisoformat(report_date).isoformat()
    )
    return lake_path(
        root, SILVER, "stock_top10_floatholders", f"report_period={day}", "part-000.parquet"
    )


def silver_stock_top10_floatholders_workdir(root: Path, run_id: str) -> Path:
    run = _safe_run_id_part(run_id, asset_family="top10_floatholders_silver")
    staging = root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name
    return staging / "top10_floatholders_silver" / run.removeprefix("run_id=")


def raw_daily_basic_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.daily_basic_contract import daily_basic_trade_date

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        daily_basic_trade_date(partition_key)
    return lake_path(root, RAW, "tushare", "daily_basic", f"trade_date={partition_key}", "part-000.parquet")


def raw_daily_basic_staging_path(staging_root: Path, run_id: str, partition_key: str) -> Path:
    from orchestrator.defs.daily_basic_contract import daily_basic_trade_date

    daily_basic_trade_date(partition_key)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid daily_basic run_id")
    return staging_root / "daily_basic" / f"run_id={run_id}" / f"trade_date={partition_key}" / "part-000.parquet"


def raw_margin_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.margin_contract import margin_source_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        margin_source_day(partition_key)
    return lake_path(root, RAW, "tushare", "margin", f"trade_date={partition_key}", "part-000.parquet")


def raw_margin_staging_path(staging_root: Path, run_id: str, partition_key: str) -> Path:
    from orchestrator.defs.margin_contract import margin_source_day

    margin_source_day(partition_key)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid margin run_id")
    return staging_root / "margin" / f"run_id={run_id}" / f"trade_date={partition_key}" / "part-000.parquet"


def raw_daily_info_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.daily_info_contract import daily_info_source_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        daily_info_source_day(partition_key)
    return lake_path(root, RAW, "tushare", "daily_info", f"trade_date={partition_key}", "part-000.parquet")


def raw_daily_info_staging_path(staging_root: Path, run_id: str, day: str) -> Path:
    from orchestrator.defs.daily_info_contract import daily_info_source_day

    daily_info_source_day(day)
    if not run_id or run_id in {".", ".."} or Path(run_id).name != run_id:
        raise ValueError("Invalid daily_info run_id")
    return staging_root / "daily_info" / f"run_id={run_id}" / f"trade_date={day}" / "part-000.parquet"


def raw_sz_daily_info_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.sz_daily_info_contract import sz_daily_info_source_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        sz_daily_info_source_day(partition_key)
    return lake_path(
        root, RAW, "tushare", "sz_daily_info", f"trade_date={partition_key}", "part-000.parquet"
    )


def raw_sz_daily_info_staging_path(staging_root: Path, run_id: str, day: str) -> Path:
    from orchestrator.defs.sz_daily_info_contract import sz_daily_info_source_day

    sz_daily_info_source_day(day)
    if not run_id or run_id in {".", ".."} or Path(run_id).name != run_id:
        raise ValueError("Invalid sz_daily_info run_id")
    return (
        staging_root / "sz_daily_info" / f"run_id={run_id}" / f"trade_date={day}" / "part-000.parquet"
    )


def raw_margin_detail_path(root: Path, partition_key: str) -> Path:
    from orchestrator.defs.margin_detail_contract import margin_detail_source_day

    if partition_key != PATH_TEMPLATE_PARTITION_KEY:
        margin_detail_source_day(partition_key)
    return lake_path(root, RAW, "tushare", "margin_detail", f"trade_date={partition_key}", "part-000.parquet")


def raw_margin_detail_staging_path(staging_root: Path, run_id: str, partition_key: str) -> Path:
    from orchestrator.defs.margin_detail_contract import margin_detail_source_day

    margin_detail_source_day(partition_key)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid margin_detail run_id")
    return staging_root / "margin_detail" / f"run_id={run_id}" / f"trade_date={partition_key}" / "part-000.parquet"


def raw_stk_nineturn_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "stk_nineturn",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_stock_nineturn_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "stock_nineturn_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_stk_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "stk_mins",
        f"freq={normalize_stk_mins_freq(freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_stk_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "stk_mins",
        f"freq={normalize_stk_mins_freq(freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_etf_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "etf_mins",
        f"freq={normalize_etf_mins_path_freq(freq)}",
        f"trade_date={_normalize_etf_mins_partition_key(partition_key)}",
        "part-000.parquet",
    )


def silver_etf_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "etf_mins",
        f"freq={normalize_etf_mins_path_freq(freq)}",
        f"trade_date={_normalize_etf_mins_partition_key(partition_key)}",
        "part-000.parquet",
    )


def etf_mins_staging_path(
    staging_root: Path,
    operation_id: str,
    layer: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return (
        staging_root
        / "etf_mins"
        / f"operation_id={_normalize_etf_staging_id(operation_id, name='operation_id')}"
        / _normalize_etf_staging_layer(layer)
        / f"freq={normalize_etf_mins_path_freq(freq)}"
        / f"trade_date={_normalize_etf_mins_partition_key(partition_key)}"
        / "part-000.parquet"
    )


def raw_fund_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "fund_daily",
        f"trade_date={_etf_daily_partition_component(partition_key)}",
        "part-000.parquet",
    )


def raw_fund_daily_staging_path(
    staging_root: Path,
    operation_id: str,
    partition_key: str,
) -> Path:
    return _etf_daily_staging_path(
        staging_root,
        operation_id=operation_id,
        asset_key=RAW_TUSHARE_FUND_DAILY_ASSET_KEY,
        partition_key=partition_key,
    )


def silver_etf_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "etf_daily",
        f"trade_date={_etf_daily_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_etf_daily_staging_path(
    staging_root: Path,
    operation_id: str,
    partition_key: str,
) -> Path:
    return _etf_daily_staging_path(
        staging_root,
        operation_id=operation_id,
        asset_key=SILVER_ETF_DAILY_ASSET_KEY,
        partition_key=partition_key,
    )


def raw_fund_adj_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "fund_adj",
        f"trade_date={_etf_daily_partition_component(partition_key)}",
        "part-000.parquet",
    )


def raw_fund_adj_staging_path(
    staging_root: Path,
    operation_id: str,
    partition_key: str,
) -> Path:
    return _etf_daily_staging_path(
        staging_root,
        operation_id=operation_id,
        asset_key=RAW_TUSHARE_FUND_ADJ_ASSET_KEY,
        partition_key=partition_key,
    )


def silver_etf_adj_factor_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "etf_adj_factor",
        f"trade_date={_etf_daily_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_etf_adj_factor_staging_path(
    staging_root: Path,
    operation_id: str,
    partition_key: str,
) -> Path:
    return _etf_daily_staging_path(
        staging_root,
        operation_id=operation_id,
        asset_key=SILVER_ETF_ADJ_FACTOR_ASSET_KEY,
        partition_key=partition_key,
    )


def _etf_daily_staging_path(
    staging_root: Path,
    *,
    operation_id: str,
    asset_key: str,
    partition_key: str,
) -> Path:
    return (
        staging_root
        / "etf_daily"
        / f"operation_id={_normalize_etf_staging_id(operation_id, name='operation_id')}"
        / asset_key
        / f"trade_date={_etf_daily_partition_component(partition_key)}"
        / "part-000.parquet"
    )


def _normalize_etf_basic_snapshot_id(value: str) -> str:
    if value == PATH_TEMPLATE_SNAPSHOT_ID:
        return value
    normalized = str(value).strip()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError("ETF Basic snapshot_id must be 64 lowercase SHA-256 hex digits.")
    return normalized


def _normalize_etf_mins_partition_key(value: str) -> str:
    if value == PATH_TEMPLATE_PARTITION_KEY:
        return value
    return normalize_etf_mins_trade_date(value)


def _etf_daily_partition_component(partition_key: str) -> str:
    if partition_key == PATH_TEMPLATE_PARTITION_KEY:
        return partition_key
    return normalize_etf_daily_trade_date(partition_key)


def _normalize_etf_staging_id(value: str, *, name: str) -> str:
    normalized = str(value).strip()
    if (
        not normalized
        or normalized in {".", ".."}
        or "/" in normalized
        or "\\" in normalized
    ):
        raise ValueError(f"ETF staging {name} must be a safe non-empty path component.")
    return normalized


def _normalize_etf_staging_layer(value: str) -> str:
    normalized = str(value).strip().lower()
    if normalized not in {RAW, SILVER}:
        raise ValueError("ETF staging layer must be raw or silver.")
    return normalized


def _gold_stk_mins_qfq_ts_code_part(ts_code: str) -> str:
    if not ts_code or "/" in ts_code:
        raise ValueError("gold stk_mins qfq ts_code must be non-empty and must not contain '/'")

    return f"ts_code={ts_code}"


def _gold_stk_mins_qfq_year_part(year: int | str) -> str:
    year_value = str(year)
    if year_value == PATH_TEMPLATE_YEAR:
        return f"year={year_value}"
    if len(year_value) != 4 or not year_value.isdigit():
        raise ValueError("gold stk_mins qfq year must be a four-digit year")

    return f"year={year_value}"


def gold_stk_mins_qfq_path(root: Path, freq: int | str, ts_code: str, year: int | str) -> Path:
    return lake_path(
        root,
        GOLD,
        "quote",
        "stk_mins_qfq",
        f"freq={normalize_stk_mins_qfq_freq(freq)}",
        _gold_stk_mins_qfq_ts_code_part(ts_code),
        _gold_stk_mins_qfq_year_part(year),
        "part-000.parquet",
    )


def gold_stk_mins_qfq_nineturn_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stk_mins_qfq_nineturn",
        f"freq={normalize_qfq_nineturn_minute_freq(freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_stk_mins_qfq_macd_kdj_path(
    root: Path,
    freq: int | str,
    ts_code: str,
    year: int | str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stk_mins_qfq_macd_kdj",
        f"freq={normalize_stk_mins_qfq_freq(freq)}",
        _gold_stk_mins_qfq_ts_code_part(ts_code),
        _gold_stk_mins_qfq_year_part(year),
        "part-000.parquet",
    )


def gold_stk_mins_qfq_macd_kdj_state_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stk_mins_qfq_macd_kdj_state",
        f"freq={normalize_stk_mins_qfq_freq(freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_adj_factor_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "adj_factor",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_suspend_d_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "suspend_d",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_stock_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "stock_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_wealth_market_turnover_staging_path(
    staging_root: Path,
    *,
    operation_id: str,
    partition_key: str,
) -> Path:
    return (
        Path(staging_root)
        / "wealth_market_turnover"
        / _safe_operation_id_part(operation_id)
        / f"trade_date={partition_key}"
        / "part-000.parquet"
    )


def silver_adj_factor_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "adj_factor",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_adj_factor_publication_root(
    staging_root: Path, publication_id: str, trade_date: str,
) -> Path:
    if str(UUID(publication_id)) != publication_id:
        raise ValueError("Factor publication id must be a canonical UUID")
    if date.fromisoformat(trade_date).isoformat() != trade_date:
        raise ValueError("Factor partition must use YYYY-MM-DD")
    return (staging_root / "adj_factor" / "silver"
            / f"run_id={publication_id}" / f"trade_date={trade_date}")


def gold_stock_daily_qfq_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "quote",
        "stock_daily_qfq",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_stock_daily_trend_channel_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stock_daily_trend_channel",
        f"trade_date={_stock_daily_trend_channel_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_stock_daily_trend_channel_state_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stock_daily_trend_channel_state",
        f"trade_date={_stock_daily_trend_channel_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_stock_daily_trend_channel_staging_path(
    staging_root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    _validate_stock_daily_trend_channel_staging_root(staging_root)
    return lake_path(
        staging_root,
        GOLD,
        "indicator",
        "stock_daily_trend_channel",
        _safe_run_id_part(run_id, asset_family="stock_daily_trend_channel"),
        f"trade_date={_stock_daily_trend_channel_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_stock_daily_trend_channel_state_staging_path(
    staging_root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    _validate_stock_daily_trend_channel_staging_root(staging_root)
    return lake_path(
        staging_root,
        GOLD,
        "indicator",
        "stock_daily_trend_channel_state",
        _safe_run_id_part(run_id, asset_family="stock_daily_trend_channel_state"),
        f"trade_date={_stock_daily_trend_channel_partition_component(partition_key)}",
        "part-000.parquet",
    )


def _stock_daily_trend_channel_partition_component(partition_key: str) -> str:
    if partition_key == PATH_TEMPLATE_PARTITION_KEY:
        return partition_key
    normalized = str(partition_key).strip()
    try:
        parsed = date.fromisoformat(normalized)
    except ValueError as error:
        raise ValueError(
            "Stock daily trend-channel partition key must be an ISO date."
        ) from error
    if parsed.isoformat() != normalized:
        raise ValueError("Stock daily trend-channel partition key must be an ISO date.")
    return normalized


def _validate_stock_daily_trend_channel_staging_root(staging_root: Path) -> None:
    normalized_root = staging_root.resolve(strict=False)
    forbidden_roots = {
        Path(DEFAULT_LAKE_ROOT).resolve(strict=False),
        Path("/Volumes/datasource/goldenshare-tushare-lake").resolve(strict=False),
    }
    if normalized_root in forbidden_roots:
        raise ValueError(
            "Stock daily trend-channel staging root must not use a formal or legacy "
            "Lake root."
        )


def gold_stock_daily_qfq_nineturn_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stock_daily_qfq_nineturn",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_stock_daily_qfq_nineturn_staging_path(
    root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "stock_daily_qfq_nineturn",
        "_staging",
        _qfq_nineturn_run_id_part(run_id),
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def _qfq_nineturn_run_id_part(run_id: str) -> str:
    normalized = str(run_id).strip()
    if not normalized or "/" in normalized:
        raise ValueError(
            "QFQ nine-turn run_id must be non-empty and must not contain '/'."
        )
    return f"run_id={normalized}"


def gold_dc_board_strength_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root, GOLD, "board", "dc_board_strength",
        f"trade_date={partition_key}", "part-000.parquet",
    )


def dc_board_strength_run_dir(staging: Path, operation: str, day: str) -> Path:
    run = _safe_run_id_part(operation, asset_family="dc_board_strength")
    return staging / "dc_board_strength" / run / day


def gold_dc_daily_technical_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "board",
        "dc_daily_technical",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_stock_suspend_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "stock_suspend_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def silver_stock_suspend_confirmed_path(root: Path) -> Path:
    return lake_path(root, SILVER, "quote", "stock_suspend_confirmed", "full", "part-000.parquet")


def _validate_suspend_operation_id(operation_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", operation_id):
        raise ValueError("停牌操作标识须为1–80位字母、数字、下划线或连字符")
    return operation_id


def stock_suspend_confirmed_staging_dir(staging_root: Path, operation_id: str) -> Path:
    return staging_root / "stock_suspend_confirmed" / f"run_id={_validate_suspend_operation_id(operation_id)}"


def silver_stock_suspend_daily_staging_path(
    staging_root: Path, run_id: str, trade_date: str,
) -> Path:
    if date.fromisoformat(trade_date).isoformat() != trade_date:
        raise ValueError("停牌交易日必须为 YYYY-MM-DD")
    return (
        staging_root / "stock_suspend_daily" / f"run_id={_validate_suspend_operation_id(run_id)}"
        / f"trade_date={trade_date}" / "part-000.parquet"
    )


def gold_market_breadth_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "breadth",
        "market_breadth_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_stock_limit_streak_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root, GOLD, "breadth", "stock_limit_streak",
        f"trade_date={partition_key}", "part-000.parquet",
    )


def gold_stock_return_distribution_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "breadth",
        "stock_return_distribution",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_wealth_market_turnover_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "wealth",
        "market_turnover",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_index_basic_path(root: Path) -> Path:
    return lake_path(root, RAW, "tushare", "index_basic", "full", "part-000.parquet")


def silver_index_basic_path(root: Path) -> Path:
    return lake_path(root, SILVER, "index_basic", "full", "part-000.parquet")


def raw_index_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "index_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_index_daily_staging_path(
    root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    day = date.fromisoformat(partition_key).isoformat()
    if day != partition_key:
        raise ValueError("Index daily partition must use YYYY-MM-DD")
    staging_root = (
        Path(DEFAULT_LAKE_STAGING_ROOT)
        if Path(root) == Path(DEFAULT_LAKE_ROOT)
        else Path(root) / "_staging"
    )
    return (
        staging_root / "index_daily" / "raw_index_daily"
        / _safe_run_id_part(run_id, asset_family="raw_index_daily")
        / f"trade_date={day}" / "part-000.parquet"
    )


def _safe_run_id_part(run_id: str, *, asset_family: str) -> str:
    normalized = str(run_id).strip()
    if (
        not normalized
        or normalized in {".", ".."}
        or "/" in normalized
        or "\\" in normalized
    ):
        raise ValueError(f"{asset_family} run_id must be a safe non-empty path component")
    return f"run_id={normalized}"


def _safe_operation_id_part(operation_id: str) -> str:
    normalized = str(operation_id).strip()
    if (
        not normalized
        or normalized in {".", ".."}
        or "/" in normalized
        or "\\" in normalized
    ):
        raise ValueError(
            "wealth_market_turnover operation_id must be a safe non-empty path component"
        )
    return f"operation_id={normalized}"


def _idx_factor_pro_partition_component(partition_key: str) -> str:
    if partition_key == PATH_TEMPLATE_PARTITION_KEY:
        return partition_key
    return normalize_idx_factor_pro_trade_date(partition_key)


def raw_idx_factor_pro_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "idx_factor_pro",
        f"trade_date={_idx_factor_pro_partition_component(partition_key)}",
        "part-000.parquet",
    )


def raw_idx_factor_pro_staging_path(
    staging_root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        RAW,
        "tushare",
        "idx_factor_pro",
        "_staging",
        _safe_run_id_part(run_id, asset_family="idx_factor_pro"),
        f"trade_date={_idx_factor_pro_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_index_factor_pro_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "index",
        "index_factor_pro",
        f"trade_date={_idx_factor_pro_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_index_factor_pro_staging_path(
    staging_root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        SILVER,
        "index",
        "index_factor_pro",
        "_staging",
        _safe_run_id_part(run_id, asset_family="index_factor_pro"),
        f"trade_date={_idx_factor_pro_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_technical_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_mins_technical",
        f"freq={normalize_major_index_mins_technical_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_technical_staging_path(
    root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_mins_technical",
        "_staging",
        _safe_run_id_part(run_id, asset_family="major_index_mins_technical"),
        f"freq={normalize_major_index_mins_technical_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_technical_state_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_mins_technical_state",
        f"freq={normalize_major_index_mins_technical_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_technical_state_staging_path(
    root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_mins_technical_state",
        "_staging",
        _safe_run_id_part(run_id, asset_family="major_index_mins_technical_state"),
        f"freq={normalize_major_index_mins_technical_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def raw_index_mins_path(root: Path, source_freq: str, partition_key: str) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "index_mins",
        f"freq={normalize_index_mins_source_freq(source_freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_major_index_mins_path(
    root: Path,
    source_freq: str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        RAW,
        "tushare",
        "major_index_mins",
        f"freq={normalize_major_index_mins_source_freq(source_freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def raw_major_index_mins_staging_path(
    root: Path,
    run_id: str,
    source_freq: str,
    partition_key: str,
) -> Path:
    safe_run_id = str(run_id).strip()
    if (
        not safe_run_id
        or safe_run_id in {".", ".."}
        or "/" in safe_run_id
        or "\\" in safe_run_id
    ):
        raise ValueError("major_index_mins run_id must be a safe non-empty path component")
    staging_root = (
        Path(DEFAULT_LAKE_STAGING_ROOT)
        if Path(root) == Path(DEFAULT_LAKE_ROOT)
        else Path(root) / "_staging"
    )
    return lake_path(
        staging_root,
        RAW,
        "tushare",
        "major_index_mins",
        "_staging",
        f"run_id={safe_run_id}",
        f"freq={normalize_major_index_mins_source_freq(source_freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_major_index_mins_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "major_index_mins",
        f"freq={normalize_major_index_mins_silver_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_major_index_mins_staging_path(
    root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    safe_run_id = str(run_id).strip()
    if (
        not safe_run_id
        or safe_run_id in {".", ".."}
        or "/" in safe_run_id
        or "\\" in safe_run_id
    ):
        raise ValueError("major_index_mins run_id must be a safe non-empty path component")
    staging_root = (
        Path(DEFAULT_LAKE_STAGING_ROOT)
        if Path(root) == Path(DEFAULT_LAKE_ROOT)
        else Path(root) / "_staging"
    )
    return lake_path(
        staging_root,
        SILVER,
        "quote",
        "major_index_mins",
        "_staging",
        f"run_id={safe_run_id}",
        f"freq={normalize_major_index_mins_silver_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "quote",
        "major_index_mins",
        f"freq={int(str(freq).lower().removesuffix('min').removesuffix('m'))}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_staging_path(
    staging_root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        GOLD,
        "quote",
        "major_index_mins",
        "_staging",
        f"run_id={_safe_run_id_part(run_id, asset_family='gold_major_index_mins')}",
        f"freq={int(str(freq).lower().removesuffix('min').removesuffix('m'))}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def _major_index_mins_partition_component(partition_key: str) -> str:
    if partition_key == PATH_TEMPLATE_PARTITION_KEY:
        return partition_key
    return normalize_major_index_mins_trade_date(partition_key)


def silver_index_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "quote",
        "index_mins",
        f"freq={normalize_index_mins_silver_freq(freq)}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_index_mins_path(root: Path, freq: int | str, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "quote",
        "index_mins",
        f"freq={int(str(freq).lower().removesuffix('min').removesuffix('m'))}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_index_mins_staging_path(
    staging_root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        GOLD,
        "quote",
        "index_mins",
        "_staging",
        f"run_id={_safe_run_id_part(run_id, asset_family='gold_index_mins')}",
        f"freq={int(str(freq).lower().removesuffix('min').removesuffix('m'))}",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def _validate_staging_component(value: str, *, name: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) > 240
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value) is None
    ):
        raise ValueError(f"index_global {name} must be a safe non-empty path component")
    return value


def _index_global_staging_root(root: Path) -> Path:
    """Map the formal root, or a caller-owned isolated temporary root."""
    root = Path(root)
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError("index_global staging requires an absolute approved root")
    if root == Path(DEFAULT_LAKE_ROOT):
        # Path construction must not probe the formal volume. The writer checks
        # root availability, symlinks and same-device publication before I/O.
        return Path(DEFAULT_LAKE_STAGING_ROOT)
    temporary_root = Path(gettempdir())
    canonical_temporary_root = temporary_root
    if temporary_root.is_relative_to(Path("/var")):
        canonical_temporary_root = Path("/private/var") / temporary_root.relative_to("/var")
    temporary_roots = (
        Path("/private/tmp"), Path("/tmp"), temporary_root, canonical_temporary_root,
    )
    if not any(root.is_relative_to(temporary) for temporary in temporary_roots):
        raise ValueError("index_global staging requires the formal or an isolated temporary root")
    for component in (root, *root.parents):
        if (
            component in (Path("/tmp"), Path("/var"))
            and component.resolve() == Path("/private") / component.name
        ):
            continue
        if component.is_symlink():
            raise ValueError("index_global staging root cannot contain symbolic links")
    return root / "_staging"


def _index_global_staging_day(trade_date: str) -> str:
    if not isinstance(trade_date, str):
        raise TypeError("index_global staging date must use YYYY-MM-DD")
    try:
        day = date.fromisoformat(trade_date).isoformat()
    except ValueError as error:
        raise ValueError("index_global staging date must use YYYY-MM-DD") from error
    if day != trade_date:
        raise ValueError("index_global staging date must use YYYY-MM-DD")
    return day


def raw_index_global_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        RAW,
        "index_global",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def raw_index_global_staging_path(
    root: Path,
    run_id: str,
    trade_date: str,
    probe_phase: str,
) -> Path:
    safe_run_id = _validate_staging_component(run_id, name="run_id")
    safe_phase = _validate_staging_component(probe_phase, name="probe_phase")
    if safe_phase not in {"asia_1", "asia_2", "asia_3", "europe", "americas", "late_empty"}:
        raise ValueError("index_global staging probe_phase is unsupported")
    day = _index_global_staging_day(trade_date)
    return (
        _index_global_staging_root(root)
        / "index_global" / "raw_index_global" / f"trade_date={day}"
        / f"operation={safe_run_id}" / f"phase={safe_phase}" / "part-000.parquet"
    )


def silver_index_global_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "index_global",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def silver_index_global_staging_path(
    root: Path,
    run_id: str,
    trade_date: str,
) -> Path:
    safe_run_id = _validate_staging_component(run_id, name="run_id")
    day = _index_global_staging_day(trade_date)
    return (
        _index_global_staging_root(root)
        / "index_global" / "silver_index_global" / f"trade_date={day}"
        / f"operation={safe_run_id}" / "phase=silver" / "part-000.parquet"
    )


def silver_index_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "index_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def raw_dc_index_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        RAW,
        "board",
        "dc_index",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def raw_dc_member_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        RAW,
        "board",
        "dc_member",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def raw_dc_daily_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        RAW,
        "board",
        "dc_daily",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def silver_dc_index_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "board",
        "dc_index",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def silver_dc_industry_hierarchy_path(root: Path) -> Path:
    return lake_path(
        root,
        SILVER,
        "board",
        "dc_industry_hierarchy",
        "full",
        "part-000.parquet",
    )


def dc_industry_hierarchy_run_dir(root: Path, run_id: str) -> Path:
    return (
        root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "dc_industry_hierarchy"
        / _safe_run_id_part(run_id, asset_family="dc_industry_hierarchy")
    )


def silver_dc_concept_classification_path(root: Path) -> Path:
    return lake_path(root, SILVER, "board", "dc_concept_classification", "full", "part-000.parquet")


def dc_concept_classification_run_dir(root: Path, run_id: str) -> Path:
    return (
        root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name / "dc_concept_classification"
        / _safe_run_id_part(run_id, asset_family="dc_concept_classification")
    )


def silver_dc_member_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "board",
        "dc_member",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def silver_dc_daily_path(root: Path, trade_date: str) -> Path:
    return lake_path(
        root,
        SILVER,
        "board",
        "dc_daily",
        f"trade_date={trade_date}",
        "part-000.parquet",
    )


def gold_market_major_indices_daily_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "market",
        "major_indices_daily",
        f"trade_date={partition_key}",
        "part-000.parquet",
    )


def gold_major_index_quantitative_structure_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root, GOLD, "indicator", STRUCTURE_DATASET,
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_quantitative_structure_staging_dir(
    staging_root: Path, operation_id: str,
) -> Path:
    operation = _safe_run_id_part(operation_id, asset_family=STRUCTURE_DATASET)
    return staging_root / STRUCTURE_DATASET / operation.removeprefix("run_id=")


def quantitative_structure_staging_root(lake_root: Path) -> Path:
    return lake_root.parent / Path(DEFAULT_LAKE_STAGING_ROOT).name


def gold_major_index_daily_nineturn_path(root: Path, partition_key: str) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_daily_nineturn",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_daily_nineturn_staging_path(
    staging_root: Path,
    run_id: str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        GOLD,
        "indicator",
        "major_index_daily_nineturn",
        "_staging",
        _safe_run_id_part(run_id, asset_family="major_index_daily_nineturn"),
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def gold_major_index_mins_nineturn_path(
    root: Path,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        root,
        GOLD,
        "indicator",
        "major_index_mins_nineturn",
        f"freq={normalize_major_index_nineturn_minute_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def silver_stock_weekly_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "quote", "stock_weekly", f"week_end={partition_key}", "part-000.parquet")


def silver_stock_monthly_path(root: Path, partition_key: str) -> Path:
    return lake_path(root, SILVER, "quote", "stock_monthly", f"month={partition_key}", "part-000.parquet")


def gold_major_index_mins_nineturn_staging_path(
    staging_root: Path,
    run_id: str,
    freq: int | str,
    partition_key: str,
) -> Path:
    return lake_path(
        staging_root,
        GOLD,
        "indicator",
        "major_index_mins_nineturn",
        "_staging",
        _safe_run_id_part(run_id, asset_family="major_index_mins_nineturn"),
        f"freq={normalize_major_index_nineturn_minute_freq(freq)}",
        f"trade_date={_major_index_mins_partition_component(partition_key)}",
        "part-000.parquet",
    )


def _stk_factor_pro_confined_path(root: Path, *parts: str, staging: bool = False) -> Path:
    """Compute a controlled path without creating directories or files."""
    root = Path(root)
    base = root.resolve(strict=False)
    retired = Path("/Volumes/datasource/goldenshare-tushare-lake")
    forbidden = (retired, Path(DEFAULT_LAKE_ROOT)) if staging else (retired,)
    if any(base == target or target in base.parents for target in forbidden):
        raise ValueError("stk_factor_pro路径不能使用退役Lake或在正式Lake内放staging")
    result = root.joinpath(*parts)
    if not result.resolve(strict=False).is_relative_to(base):
        raise ValueError("stk_factor_pro路径越界或符号链接指向范围外")
    return result


def raw_stk_factor_pro_path(root: Path, partition_key: str) -> Path:
    day = (
        partition_key if partition_key == PATH_TEMPLATE_PARTITION_KEY
        else normalize_stk_factor_pro_trade_date(partition_key)
    )
    return _stk_factor_pro_confined_path(
        root, RAW, "tushare", "stk_factor_pro", f"trade_date={day}", "data.parquet",
    )


def silver_stock_factor_pro_path(root: Path, partition_key: str) -> Path:
    day = (
        partition_key if partition_key == PATH_TEMPLATE_PARTITION_KEY
        else normalize_stk_factor_pro_trade_date(partition_key)
    )
    return _stk_factor_pro_confined_path(
        root, SILVER, "stock_factor_pro", f"trade_date={day}", "data.parquet",
    )


def stk_factor_pro_run_staging_root(
    staging_root: Path, run_id: str, partition_key: str,
) -> Path:
    return _stk_factor_pro_confined_path(
        staging_root, "stk_factor_pro",
        f"trade_date={normalize_stk_factor_pro_trade_date(partition_key)}",
        f"run_id={validate_stk_factor_pro_identifier(run_id)}", staging=True,
    )


def stk_factor_pro_record_path(
    run_root: Path, reference: RecordRef, *, expected_run_id: str,
) -> Path:
    """Locate an intent/diagnostic record; no record bytes or digests are read."""
    expected_run_id = validate_stk_factor_pro_identifier(expected_run_id)
    if (
        not isinstance(reference, RecordRef)
        or reference.creator_run_id != expected_run_id
        or Path(run_root).name != f"run_id={expected_run_id}"
    ):
        raise ValueError("记录所属run与已核run目录不符")
    relative = reference.relative_path
    if relative == "source/day" or relative.startswith("source/day/"):
        raise ValueError("日下载没有source/day缓存记录")
    return _stk_factor_pro_confined_path(run_root, relative, staging=True)


def stk_factor_pro_bootstrap_operation_root(staging_root: Path, operation_id: str) -> Path:
    """Locate one approved bootstrap; path construction never creates files."""
    operation_id = validate_stk_factor_pro_identifier(operation_id)
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", operation_id) is None:
        raise ValueError("bootstrap operation标识必须是受控路径单元")
    root = Path(staging_root)
    if not root.is_absolute() or ".." in root.parts:
        raise ValueError("bootstrap staging必须是绝对安全路径")
    path = _stk_factor_pro_confined_path(
        root, "stk_factor_pro", "bootstrap", f"operation_id={operation_id}", staging=True
    )
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("bootstrap路径不得经过符号链接")
    return path


def stk_factor_pro_bootstrap_record_path(
    staging_root: Path, operation_id: str, relative: str,
) -> Path:
    from pathlib import PurePosixPath

    root = stk_factor_pro_bootstrap_operation_root(staging_root, operation_id)
    if (
        type(relative) is not str or not relative or "\\" in relative
        or PurePosixPath(relative).is_absolute()
        or any(part in ("", ".", "..") for part in relative.split("/"))
        or PurePosixPath(relative).as_posix() != relative
    ):
        raise ValueError("bootstrap引用必须是本operation内的规范相对路径")
    path = root / relative
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError("bootstrap引用不得经过符号链接")
    return path
