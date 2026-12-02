import type { MarketMarginPeriod, MarketMarginPoint, MarketMarginResponse } from "../api/marketMarginApi";

type ValueField = Exclude<keyof MarketMarginPoint, "tradeDate">;

export const MARGIN_METRICS = [
  { key: "financing", field: "financeBalanceYuan", label: "融资余额", unit: "亿元" },
  { key: "lending", field: "securitiesLendingBalanceYuan", label: "融券余额", unit: "亿元" },
  { key: "financingShare", field: "financeBalanceToFloatMarketCapPct", label: "融资余额占比", unit: "%" },
  { key: "marginShare", field: "marginBalanceToFloatMarketCapPct", label: "两融余额占比", unit: "%" },
  { key: "buyShare", field: "financeBuyToStockTurnoverPct", label: "融资买入占比", unit: "%" },
] as const satisfies readonly { key: string; field: ValueField; label: string; unit: "亿元" | "%" }[];

export type MarketMarginMetric = typeof MARGIN_METRICS[number];
export type MarketMarginMetricKey = MarketMarginMetric["key"];

export const OVERVIEW_RANGES = [{ value: "1m", label: "近 1 月" }, { value: "3m", label: "近 3 月" }];
export const HISTORY_RANGES = [
  { value: "3m", label: "近 3 月" }, { value: "1y", label: "近 1 年" }, { value: "3y", label: "近 3 年" },
];

const valueFormat = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function isMarketMarginEnabled(): boolean {
  const { MODE, DEV } = import.meta.env;
  return MODE === "local-dg" || (MODE === "development" && DEV);
}

export function readMarketMarginMetric(search: string): MarketMarginMetricKey {
  const key = new URLSearchParams(search).get("metric");
  return MARGIN_METRICS.find((metric) => metric.key === key)?.key ?? "financing";
}

export function marginPointsInRange(data: MarketMarginResponse, range: MarketMarginPeriod) {
  const start = data.rangeStarts[range];
  return start ? data.points.filter((point) => point.tradeDate > start) : [];
}

export function marginDisplayValue(value: number, unit: MarketMarginMetric["unit"]) {
  return unit === "亿元" ? value / 100_000_000 : value;
}

export function formatMarginValue(value: number | null, unit: MarketMarginMetric["unit"]) {
  return value === null ? "—" : `${valueFormat.format(marginDisplayValue(value, unit))}${unit === "%" ? "%" : " 亿元"}`;
}
