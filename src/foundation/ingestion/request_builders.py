from __future__ import annotations

from datetime import date
from typing import Any

from src.foundation.config.settings import get_settings
from src.foundation.ingestion.constants import (
    ALL_LIMIT_LIST_EXCHANGES,
    ALL_LIMIT_LIST_TYPES,
    ALL_MARGIN_EXCHANGE_IDS,
    ALL_MONEYFLOW_IND_DC_CONTENT_TYPES,
)


def _format_yyyymmdd(value: Any) -> str:
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    return str(value).strip().replace("-", "")


def _has_value(value: Any) -> bool:
    return value not in (None, "")


def _public_fund_snapshot_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    if request.run_profile != "snapshot_refresh":
        raise ValueError("公募基金参考快照只支持不填写日期的全量维护")
    return {}


def _index_classify_sw2021_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    if request.run_profile != "snapshot_refresh":
        raise ValueError("申万 SW2021 行业分类只支持无时间的完整快照维护")
    return {}


def _index_member_all_sw2021_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    if request.run_profile != "snapshot_refresh":
        raise ValueError("申万 SW2021 行业成员只支持无时间的完整快照维护")
    return {}


def _fund_share_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("基金规模维护缺少自然日日期锚点")
    return {"trade_date": anchor_date.strftime("%Y%m%d")}


def _fund_div_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("基金分红维护缺少公告日期锚点")
    return {"ann_date": anchor_date.strftime("%Y%m%d")}


def _express_vip_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("业绩快报维护缺少公告日期锚点")
    return {"ann_date": anchor_date.strftime("%Y%m%d")}


def _fina_indicator_vip_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("财务指标维护缺少公告日期锚点")
    return {"ann_date": anchor_date.strftime("%Y%m%d")}


def _financial_statement_vip_params(
    *,
    anchor_date: date | None,
    enum_values: dict[str, Any],
    label: str,
) -> dict[str, Any]:
    if anchor_date is None:
        raise ValueError(f"{label}维护缺少公告日期锚点")
    report_type = str(enum_values.get("report_type") or "").strip()
    if report_type not in {str(value) for value in range(1, 13)}:
        raise ValueError(f"{label}报表类型必须是 1 至 12")
    return {
        "ann_date": anchor_date.strftime("%Y%m%d"),
        "period": _format_yyyymmdd(enum_values["period"]),
        "report_type": report_type,
    }


def _income_vip_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    return _financial_statement_vip_params(anchor_date=anchor_date, enum_values=enum_values, label="利润表")


def _balancesheet_vip_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    return _financial_statement_vip_params(anchor_date=anchor_date, enum_values=enum_values, label="资产负债表")


def _cashflow_vip_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    return _financial_statement_vip_params(anchor_date=anchor_date, enum_values=enum_values, label="现金流量表")


def _fund_portfolio_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del enum_values
    if anchor_date is None:
        raise ValueError("基金持仓维护缺少报告期")
    params: dict[str, Any] = {"period": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _trade_cal_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    exchange = str(request.params.get("exchange") or get_settings().default_exchange)
    if request.run_profile == "point_incremental" and anchor_date is not None:
        text = anchor_date.strftime("%Y%m%d")
        return {"exchange": exchange, "start_date": text, "end_date": text}
    if request.run_profile == "range_rebuild":
        assert request.start_date is not None and request.end_date is not None
        return {
            "exchange": exchange,
            "start_date": request.start_date.strftime("%Y%m%d"),
            "end_date": request.end_date.strftime("%Y%m%d"),
        }
    return {"exchange": exchange}


def _stk_limit_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stk_auction_o_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return _stk_auction_params(request, anchor_date, enum_values, label="股票开盘集合竞价")


def _stk_auction_c_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    return _stk_auction_params(request, anchor_date, enum_values, label="股票收盘集合竞价")


def _stk_auction_params(
    request,
    anchor_date: date | None,
    enum_values: dict[str, Any],
    *,
    label: str,
) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del enum_values
    if anchor_date is None:
        raise ValueError(f"{label}缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stk_mins_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del anchor_date
    return {
        "ts_code": str(enum_values["ts_code"]).strip().upper(),
        "freq": str(enum_values["freq"]).strip(),
        "start_date": str(enum_values["window_start"]).strip(),
        "end_date": str(enum_values["window_end"]).strip(),
    }


def _etf_mins_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del anchor_date
    return {
        "ts_code": str(enum_values["ts_code"]).strip().upper(),
        "freq": str(enum_values["freq"]).strip(),
        "start_date": str(enum_values["window_start"]).strip(),
        "end_date": str(enum_values["window_end"]).strip(),
    }


def _idx_mins_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del anchor_date
    return {
        "ts_code": str(enum_values["ts_code"]).strip().upper(),
        "freq": str(enum_values["freq"]).strip(),
        "start_date": str(enum_values["window_start"]).strip(),
        "end_date": str(enum_values["window_end"]).strip(),
    }


def _daily_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _bak_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _cctv_news_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("新闻联播文字稿缺少日期")
    return {"date": anchor_date.strftime("%Y%m%d")}


def _major_news_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    if anchor_date is None:
        raise ValueError("新闻通讯缺少日期")
    src = str(enum_values.get("src") or "").strip()
    if not src:
        raise ValueError("新闻通讯缺少新闻来源")
    date_text = anchor_date.isoformat()
    return {
        "src": src,
        "start_date": f"{date_text} 00:00:00",
        "end_date": f"{date_text} 23:59:59",
    }


def _news_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    if anchor_date is None:
        raise ValueError("新闻快讯缺少日期")
    src = str(enum_values.get("src") or "").strip()
    if not src:
        raise ValueError("新闻快讯缺少新闻来源")
    date_text = anchor_date.isoformat()
    return {
        "src": src,
        "start_date": f"{date_text} 00:00:00",
        "end_date": f"{date_text} 23:59:59",
    }


def _anns_d_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del enum_values
    if anchor_date is not None or request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("上市公司公告单日维护缺少日期")
        date_text = target_date.strftime("%Y%m%d")
        params: dict[str, Any] = {"start_date": date_text, "end_date": date_text}
    elif request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("上市公司公告区间维护必须同时填写开始日期和结束日期")
        params = {
            "start_date": request.start_date.strftime("%Y%m%d"),
            "end_date": request.end_date.strftime("%Y%m%d"),
        }
    else:
        raise ValueError(f"上市公司公告不支持该运行模式：{request.run_profile}")
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _trade_date_or_start_end_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del enum_values
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("单日维护缺少日期")
        params: dict[str, Any] = {"trade_date": target_date.strftime("%Y%m%d")}
    elif request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("区间维护必须同时填写开始日期和结束日期")
        params = {
            "start_date": request.start_date.strftime("%Y%m%d"),
            "end_date": request.end_date.strftime("%Y%m%d"),
        }
    else:
        raise ValueError(f"不支持该运行模式：{request.run_profile}")
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _adj_factor_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _fund_daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _fund_adj_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    if request.run_profile == "point_incremental":
        if anchor_date is None:
            raise ValueError("单日维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
    elif request.run_profile == "range_rebuild":
        if anchor_date is None:
            raise ValueError("区间维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
    else:
        history_start = str(get_settings().history_start_date or "2000-01-01").replace("-", "")
        params["start_date"] = history_start
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _etf_sh_cons_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    ts_code = str(enum_values.get("ts_code") or "").strip().upper()
    if not ts_code:
        raise ValueError("ETF 申赎清单缺少 ETF 代码")
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("ETF 申赎清单单日维护缺少交易日期")
        return {"ts_code": ts_code, "trade_date": target_date.strftime("%Y%m%d")}
    if request.run_profile == "range_rebuild":
        start_date = enum_values.get("start_date", request.start_date)
        end_date = enum_values.get("end_date", request.end_date)
        if start_date is None or end_date is None:
            raise ValueError("ETF 申赎清单区间维护必须同时填写开始日期和结束日期")
        return {
            "ts_code": ts_code,
            "start_date": _format_yyyymmdd(start_date),
            "end_date": _format_yyyymmdd(end_date),
        }
    raise ValueError(f"ETF 申赎清单不支持该运行模式：{request.run_profile}")


def _etf_sz_cons_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    ts_code = str(enum_values.get("ts_code") or "").strip().upper()
    if not ts_code:
        raise ValueError("深市 ETF 持仓组合缺少 ETF 代码")
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("深市 ETF 持仓组合单日维护缺少交易日期")
        return {"ts_code": ts_code, "trade_date": target_date.strftime("%Y%m%d")}
    if request.run_profile == "range_rebuild":
        start_date = enum_values.get("start_date", request.start_date)
        end_date = enum_values.get("end_date", request.end_date)
        if start_date is None or end_date is None:
            raise ValueError("深市 ETF 持仓组合区间维护必须同时填写开始日期和结束日期")
        return {
            "ts_code": ts_code,
            "start_date": _format_yyyymmdd(start_date),
            "end_date": _format_yyyymmdd(end_date),
        }
    raise ValueError(f"深市 ETF 持仓组合不支持该运行模式：{request.run_profile}")


def _etf_share_size_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("ETF 份额规模维护缺少交易日期")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _index_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    symbol = request.params.get("symbol")
    if isinstance(symbol, (list, tuple, set)):
        values = [str(item).strip() for item in symbol if str(item).strip()]
        if values:
            params["symbol"] = ",".join(values)
    elif symbol not in (None, ""):
        params["symbol"] = str(symbol).strip()
    for key in ("name", "publisher", "category"):
        value = request.params.get(key)
        if value not in (None, ""):
            params[key] = str(value).strip()
    market = request.params.get("market")
    if _has_value(market):
        params["market"] = str(market).strip()
    return params


def _etf_basic_snapshot_params(
    request,
    anchor_date: date | None,
    enum_values: dict[str, Any],
) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    forbidden = {
        "ts_code",
        "index_code",
        "exchange",
        "mgr",
        "list_status",
        "list_date",
    }
    residual = sorted(forbidden & (set(request.params) | set(enum_values)))
    if residual:
        raise ValueError(f"ETF Basic 完整快照不允许源端筛选参数：{', '.join(residual)}")
    if request.run_profile != "snapshot_refresh":
        raise ValueError("ETF Basic 只支持不填写日期的完整快照维护")
    return {}


def _etf_index_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    for key in ("pub_date", "base_date"):
        value = request.params.get(key)
        if value not in (None, ""):
            params[key] = str(value).replace("-", "")
    return params


def _hk_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    list_status = request.params.get("list_status")
    if isinstance(list_status, (list, tuple, set)):
        normalized = [str(item).strip() for item in list_status if str(item).strip()]
        if normalized:
            params["list_status"] = ",".join(normalized)
    elif list_status not in (None, ""):
        params["list_status"] = str(list_status).strip()
    return params


def _normalize_us_classify(value: Any) -> str:
    normalized = str(value).strip().upper()
    return "EQT" if normalized == "EQ" else normalized


def _us_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    classify = request.params.get("classify")
    if isinstance(classify, (list, tuple, set)):
        normalized = [_normalize_us_classify(item) for item in classify if str(item).strip()]
        if normalized:
            params["classify"] = ",".join(normalized)
    elif classify not in (None, ""):
        params["classify"] = _normalize_us_classify(classify)
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stock_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    source_key = str(enum_values.get("source_key") or request.source_key or request.params.get("source_key") or "tushare").strip().lower()
    if source_key == "biying":
        return {}

    params: dict[str, Any] = {}
    list_status = enum_values.get("list_status", request.params.get("list_status"))
    if not _has_value(list_status):
        params["list_status"] = "L,D,P,G"
    else:
        params["list_status"] = str(list_status).strip()

    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    for key in ("name", "market", "exchange", "is_hs"):
        value = enum_values.get(key, request.params.get(key))
        if _has_value(value):
            params[key] = str(value).strip()
    return params


def _bse_mapping_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    params: dict[str, Any] = {}
    for key in ("o_code", "n_code"):
        value = request.params.get(key)
        if value not in (None, ""):
            params[key] = str(value).strip().upper()
    return params


def _namechange_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    if request.run_profile != "snapshot_refresh":
        raise ValueError("股票曾用名只支持不填写日期的全集分页维护")
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stock_company_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    params: dict[str, Any] = {}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
        return params

    exchange = enum_values.get("exchange")
    if exchange in (None, ""):
        request_exchange = request.params.get("exchange")
        if isinstance(request_exchange, (list, tuple, set)) and len(request_exchange) == 1:
            exchange = next(iter(request_exchange))
        elif request_exchange not in (None, "") and not isinstance(request_exchange, (list, tuple, set)):
            exchange = request_exchange
    if exchange not in (None, ""):
        params["exchange"] = str(exchange).strip().upper()
    return params


def _st_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del anchor_date
    del enum_values
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _ths_index_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    exchange = request.params.get("exchange")
    if exchange not in (None, ""):
        params["exchange"] = str(exchange).strip()
    ths_type = request.params.get("type")
    if ths_type not in (None, ""):
        params["type"] = str(ths_type).strip()
    return params


def _kpl_list_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    tag = enum_values.get("tag")
    if _has_value(tag):
        params["tag"] = str(tag).strip()
    return params


def _kpl_concept_cons_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("开盘啦题材成分缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    con_code = request.params.get("con_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if con_code not in (None, ""):
        params["con_code"] = str(con_code).strip().upper()
    return params


def _broker_recommend_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    month = str(request.params.get("month") or "").strip().replace("-", "")
    if month:
        if len(month) != 6 or not month.isdigit():
            raise ValueError("月份必须是 YYYYMM 或 YYYY-MM")
        return {"month": month}

    anchor = anchor_date or request.trade_date
    if anchor is not None:
        return {"month": anchor.strftime("%Y%m")}
    return {}


def _research_report_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("券商研究报告单日维护缺少日期")
        params: dict[str, Any] = {"trade_date": target_date.strftime("%Y%m%d")}
    elif request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("券商研究报告区间维护必须同时填写开始日期和结束日期")
        params = {
            "start_date": request.start_date.strftime("%Y%m%d"),
            "end_date": request.end_date.strftime("%Y%m%d"),
        }
    else:
        raise ValueError(f"券商研究报告不支持该运行模式：{request.run_profile}")

    report_type = enum_values.get("report_type")
    if _has_value(report_type):
        params["report_type"] = str(report_type).strip()

    ts_code = request.params.get("ts_code")
    if _has_value(ts_code):
        params["ts_code"] = str(ts_code).strip().upper()
    for key in ("inst_csname", "ind_name"):
        value = request.params.get(key)
        if _has_value(value):
            params[key] = str(value).strip()
    return params


def _dividend_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    if anchor_date is not None:
        params["ann_date"] = anchor_date.strftime("%Y%m%d")

    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()

    for key in ("ann_date", "record_date", "ex_date", "imp_ann_date"):
        value = request.params.get(key)
        if value not in (None, ""):
            params[key] = _format_yyyymmdd(value)
    return params


def _stk_holdernumber_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    if anchor_date is not None:
        params["ann_date"] = anchor_date.strftime("%Y%m%d")

    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()

    ann_date = request.params.get("ann_date")
    if ann_date not in (None, ""):
        params["ann_date"] = _format_yyyymmdd(ann_date)

    enddate = request.params.get("enddate")
    if enddate not in (None, ""):
        params["enddate"] = _format_yyyymmdd(enddate)
    return params


def _dc_index_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    idx_type = enum_values.get("idx_type", request.params.get("idx_type"))
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if idx_type not in (None, ""):
        params["idx_type"] = str(idx_type).strip()
    return params


def _index_daily_basic_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _idx_factor_pro_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    del request
    del enum_values
    if anchor_date is None:
        raise ValueError("指数技术因子(专业版)缺少交易日锚点")
    return {"trade_date": anchor_date.strftime("%Y%m%d")}


def _index_daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code in (None, ""):
        raise ValueError("指数日线缺少指数代码")
    params: dict[str, Any] = {"ts_code": str(ts_code).strip().upper()}
    if request.run_profile == "point_incremental":
        if request.trade_date is None:
            raise ValueError("指数日线单日维护缺少交易日期")
        params["trade_date"] = request.trade_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("指数日线区间维护必须同时填写开始日期和结束日期")
        params["start_date"] = request.start_date.strftime("%Y%m%d")
        params["end_date"] = request.end_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"指数日线不支持该运行模式：{request.run_profile}")


def _index_weight_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    index_code = enum_values.get("index_code") or request.params.get("index_code")
    if index_code in (None, ""):
        raise ValueError("指数权重缺少指数代码")

    params: dict[str, Any] = {"index_code": str(index_code).strip().upper()}
    if request.start_date is None or request.end_date is None:
        raise ValueError("指数权重区间维护必须同时填写开始日期和结束日期")
    params["start_date"] = request.start_date.strftime("%Y%m%d")
    params["end_date"] = request.end_date.strftime("%Y%m%d")
    return params


def _index_weekly_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    target_date = anchor_date or request.trade_date
    if target_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": target_date.strftime("%Y%m%d")}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _index_monthly_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    target_date = anchor_date or request.trade_date
    if target_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": target_date.strftime("%Y%m%d")}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _limit_list_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    limit_type = enum_values.get("limit_type", request.params.get("limit_type"))
    exchange = enum_values.get("exchange", request.params.get("exchange"))
    if _has_value(limit_type):
        params["limit_type"] = str(limit_type).strip().upper()
    if _has_value(exchange):
        params["exchange"] = str(exchange).strip().upper()
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _limit_list_ths_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    limit_type = enum_values.get("limit_type", request.params.get("limit_type"))
    market = enum_values.get("market", request.params.get("market"))
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if limit_type not in (None, ""):
        # Tushare 355 uses 扳 for the 连板池 filter. 板 silently returns no rows.
        category = str(limit_type).strip()
        params["limit_type"] = "连扳池" if category == "连板池" else category
    if market not in (None, ""):
        params["market"] = str(market).strip()
    return params


def _suspend_d_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    suspend_type = enum_values.get("suspend_type", request.params.get("suspend_type"))
    if isinstance(suspend_type, (list, tuple, set)):
        raise ValueError("停复牌类型必须由 planner 按单值展开")
    if suspend_type not in (None, ""):
        params["suspend_type"] = str(suspend_type).strip().upper()
    return params


def _cyq_perf_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _cyq_chips_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    ts_code = str(enum_values.get("ts_code") or "").strip().upper()
    if not ts_code:
        raise ValueError("每日筹码分布缺少股票代码")
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("每日筹码分布单日维护缺少交易日期")
        return {"ts_code": ts_code, "trade_date": target_date.strftime("%Y%m%d")}
    if request.run_profile == "range_rebuild":
        start_date = enum_values.get("start_date", request.start_date)
        end_date = enum_values.get("end_date", request.end_date)
        if start_date is None or end_date is None:
            raise ValueError("每日筹码分布区间维护必须同时填写开始日期和结束日期")
        return {
            "ts_code": ts_code,
            "start_date": _format_yyyymmdd(start_date),
            "end_date": _format_yyyymmdd(end_date),
        }
    raise ValueError(f"每日筹码分布不支持该运行模式：{request.run_profile}")


def _stk_factor_pro_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    ts_code = enum_values.get("ts_code", request.params.get("ts_code"))
    start_date = enum_values.get("start_date")
    end_date = enum_values.get("end_date")
    if ts_code not in (None, "") and start_date not in (None, "") and end_date not in (None, ""):
        return {
            "ts_code": str(ts_code).strip().upper(),
            "start_date": _format_yyyymmdd(start_date),
            "end_date": _format_yyyymmdd(end_date),
        }

    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _margin_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    exchange_id = enum_values.get("exchange_id", request.params.get("exchange_id"))
    if _has_value(exchange_id):
        params["exchange_id"] = str(exchange_id).strip().upper()
    return params


def _margin_detail_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _limit_step_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    nums = request.params.get("nums")
    if nums not in (None, ""):
        params["nums"] = str(nums).strip()
    return params


def _limit_cpt_list_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _top_list_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _block_trade_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stock_st_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _stk_nineturn_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d"), "freq": "daily"}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _dc_member_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    con_code = enum_values.get("con_code") or request.params.get("con_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if con_code not in (None, ""):
        params["con_code"] = str(con_code).strip().upper()
    return params


def _ths_member_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    con_code = enum_values.get("con_code") or request.params.get("con_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if con_code not in (None, ""):
        params["con_code"] = str(con_code).strip().upper()
    return params


def _ths_daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("同花顺板块日线单日维护缺少交易日期")
        params["trade_date"] = target_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        if anchor_date is None:
            raise ValueError("同花顺板块日线区间维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"同花顺板块日线不支持该运行模式：{request.run_profile}")


def _dc_daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = enum_values.get("ts_code") or request.params.get("ts_code")
    idx_type = enum_values.get("idx_type", request.params.get("idx_type"))
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if idx_type not in (None, ""):
        params["idx_type"] = str(idx_type).strip()
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("东方财富板块日线单日维护缺少交易日期")
        params["trade_date"] = target_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        if anchor_date is None:
            raise ValueError("东方财富板块日线区间维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"东方财富板块日线不支持该运行模式：{request.run_profile}")


def _ths_hot_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    market = enum_values.get("market", request.params.get("market"))
    is_new = enum_values.get("is_new", request.params.get("is_new"))
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if _has_value(market):
        params["market"] = str(market).strip()
    if _has_value(is_new):
        params["is_new"] = str(is_new).strip()
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("同花顺热榜单日维护缺少交易日期")
        params["trade_date"] = target_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        if anchor_date is None:
            raise ValueError("同花顺热榜区间维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"同花顺热榜不支持该运行模式：{request.run_profile}")


def _dc_hot_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {}
    ts_code = request.params.get("ts_code")
    market = enum_values.get("market", request.params.get("market"))
    hot_type = enum_values.get("hot_type", request.params.get("hot_type"))
    is_new = enum_values.get("is_new", request.params.get("is_new"))
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if _has_value(market):
        params["market"] = str(market).strip()
    if _has_value(hot_type):
        params["hot_type"] = str(hot_type).strip()
    if _has_value(is_new):
        params["is_new"] = str(is_new).strip()
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("东方财富热榜单日维护缺少交易日期")
        params["trade_date"] = target_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        if anchor_date is None:
            raise ValueError("东方财富热榜区间维护缺少日期锚点")
        params["trade_date"] = anchor_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"东方财富热榜不支持该运行模式：{request.run_profile}")


def _stk_period_bar_week_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params: dict[str, Any] = {"freq": "week"}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    if request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("股票周线单日维护缺少交易日期")
        params["trade_date"] = target_date.strftime("%Y%m%d")
        return params
    if request.run_profile == "range_rebuild":
        target_date = anchor_date
        if target_date is not None:
            params["trade_date"] = target_date.strftime("%Y%m%d")
        else:
            if request.start_date is None or request.end_date is None:
                raise ValueError("股票周线区间维护必须同时填写开始日期和结束日期")
            params["start_date"] = request.start_date.strftime("%Y%m%d")
            params["end_date"] = request.end_date.strftime("%Y%m%d")
        return params
    raise ValueError(f"股票周线不支持该运行模式：{request.run_profile}")


def _stk_period_bar_month_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params = _stk_period_bar_week_params(request, anchor_date, enum_values)
    params["freq"] = "month"
    return params


def _stk_period_bar_adj_week_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if request.run_profile == 'snapshot_refresh':
        return {'freq': 'week', 'ts_code': request.params['ts_code']}
    return _stk_period_bar_week_params(request, anchor_date, enum_values)


def _stk_period_bar_adj_month_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    params = _stk_period_bar_adj_week_params(request, anchor_date, enum_values)
    params['freq'] = 'month'
    return params


def _moneyflow_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("个股资金流向缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_ind_dc_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("东方财富板块资金流缺少日期锚点")
    content_type = str(enum_values.get("content_type", request.params.get("content_type")) or "").strip()
    if not content_type:
        raise ValueError("东方财富板块资金流缺少类型展开参数")
    params: dict[str, Any] = {
        "trade_date": anchor_date.strftime("%Y%m%d"),
        "content_type": content_type,
    }
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_ths_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("同花顺个股资金流缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_dc_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("东方财富个股资金流缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_cnt_ths_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("同花顺概念资金流缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_ind_ths_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("同花顺行业资金流缺少日期锚点")
    params: dict[str, Any] = {"trade_date": anchor_date.strftime("%Y%m%d")}
    ts_code = request.params.get("ts_code")
    if ts_code not in (None, ""):
        params["ts_code"] = str(ts_code).strip().upper()
    return params


def _moneyflow_mkt_dc_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    if anchor_date is None:
        raise ValueError("东方财富市场资金流缺少日期锚点")
    return {"trade_date": anchor_date.strftime("%Y%m%d")}


def _biying_equity_daily_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    dm = str(enum_values.get("dm") or request.params.get("dm") or "").strip().upper()
    if not dm:
        raise ValueError("Biying 股票日线缺少股票代码")
    adj_type = str(enum_values.get("adj_type") or request.params.get("adj_type") or "f").strip().lower()
    if adj_type not in {"n", "f", "b"}:
        raise ValueError("Biying 股票日线复权类型必须是 n、f 或 b")
    window_start = enum_values.get("window_start")
    window_end = enum_values.get("window_end")
    if isinstance(window_start, date) and isinstance(window_end, date):
        st = window_start
        et = window_end
    elif request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("Biying 股票日线单日维护缺少交易日期")
        st = target_date
        et = target_date
    elif request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("Biying 股票日线区间维护必须同时填写开始日期和结束日期")
        st = request.start_date
        et = request.end_date
    else:
        raise ValueError(f"Biying 股票日线不支持该运行模式：{request.run_profile}")

    params: dict[str, Any] = {
        "dm": dm,
        "freq": "d",
        "adj_type": adj_type,
        "st": st.strftime("%Y%m%d"),
        "et": et.strftime("%Y%m%d"),
        "lt": "5000",
    }
    mc = enum_values.get("mc")
    if mc not in (None, ""):
        params["mc"] = str(mc).strip()
    return params


def _biying_moneyflow_params(request, anchor_date: date | None, enum_values: dict[str, Any]) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    dm = str(enum_values.get("dm") or request.params.get("dm") or "").strip().upper()
    if not dm:
        raise ValueError("Biying 资金流缺少股票代码")
    window_start = enum_values.get("window_start")
    window_end = enum_values.get("window_end")
    if isinstance(window_start, date) and isinstance(window_end, date):
        st = window_start
        et = window_end
    elif request.run_profile == "point_incremental":
        target_date = anchor_date or request.trade_date
        if target_date is None:
            raise ValueError("Biying 资金流单日维护缺少交易日期")
        st = target_date
        et = target_date
    elif request.run_profile == "range_rebuild":
        if request.start_date is None or request.end_date is None:
            raise ValueError("Biying 资金流区间维护必须同时填写开始日期和结束日期")
        st = request.start_date
        et = request.end_date
    else:
        raise ValueError(f"Biying 资金流不支持该运行模式：{request.run_profile}")
    params: dict[str, Any] = {
        "dm": dm,
        "st": st.strftime("%Y%m%d"),
        "et": et.strftime("%Y%m%d"),
    }
    mc = enum_values.get("mc")
    if mc not in (None, ""):
        params["mc"] = str(mc).strip()
    return params

__all__ = [
    "ALL_LIMIT_LIST_EXCHANGES",
    "ALL_LIMIT_LIST_TYPES",
    "ALL_MARGIN_EXCHANGE_IDS",
    "ALL_MONEYFLOW_IND_DC_CONTENT_TYPES",
    "_trade_cal_params",
    "_public_fund_snapshot_params",
    "_index_classify_sw2021_params",
    "_index_member_all_sw2021_params",
    "_fund_share_params",
    "_fund_div_params",
    "_express_vip_params",
    "_fina_indicator_vip_params",
    "_income_vip_params",
    "_balancesheet_vip_params",
    "_cashflow_vip_params",
    "_fund_portfolio_params",
    "_stk_limit_params",
    "_stk_auction_o_params",
    "_stk_auction_c_params",
    "_stk_mins_params",
    "_etf_mins_params",
    "_idx_mins_params",
    "_daily_basic_params",
    "_daily_params",
    "_cctv_news_params",
    "_major_news_params",
    "_news_params",
    "_anns_d_params",
    "_trade_date_or_start_end_params",
    "_adj_factor_params",
    "_fund_daily_params",
    "_fund_adj_params",
    "_index_basic_params",
    "_etf_basic_snapshot_params",
    "_etf_index_params",
    "_hk_basic_params",
    "_normalize_us_classify",
    "_us_basic_params",
    "_stock_basic_params",
    "_bse_mapping_params",
    "_namechange_params",
    "_stock_company_params",
    "_st_params",
    "_ths_index_params",
    "_kpl_list_params",
    "_kpl_concept_cons_params",
    "_broker_recommend_params",
    "_research_report_params",
    "_dividend_params",
    "_stk_holdernumber_params",
    "_dc_index_params",
    "_index_daily_basic_params",
    "_idx_factor_pro_params",
    "_index_daily_params",
    "_index_weight_params",
    "_index_weekly_params",
    "_index_monthly_params",
    "_limit_list_params",
    "_limit_list_ths_params",
    "_suspend_d_params",
    "_cyq_perf_params",
    "_cyq_chips_params",
    "_stk_factor_pro_params",
    "_margin_params",
    "_limit_step_params",
    "_limit_cpt_list_params",
    "_top_list_params",
    "_block_trade_params",
    "_stock_st_params",
    "_stk_nineturn_params",
    "_dc_member_params",
    "_ths_member_params",
    "_ths_daily_params",
    "_dc_daily_params",
    "_ths_hot_params",
    "_dc_hot_params",
    "_stk_period_bar_week_params",
    "_stk_period_bar_month_params",
    "_stk_period_bar_adj_week_params",
    "_stk_period_bar_adj_month_params",
    "_moneyflow_params",
    "_moneyflow_ind_dc_params",
    "_moneyflow_ths_params",
    "_moneyflow_dc_params",
    "_moneyflow_cnt_ths_params",
    "_moneyflow_ind_ths_params",
    "_moneyflow_mkt_dc_params",
    "_biying_equity_daily_params",
    "_biying_moneyflow_params",
]
