import type { MajorEtfQuote } from "../api/majorEtfMonitorApi";

export const PERIODS = [
  { label: "当日", field: "netSubscriptionAmountYuan" },
  { label: "近 5 日", field: "fiveTradeDayNetSubscriptionAmountYuan" },
  { label: "近 20 日", field: "twentyTradeDayNetSubscriptionAmountYuan" },
] as const;

export type PeriodField = (typeof PERIODS)[number]["field"];
export type SortField = PeriodField | "priceChangePct" | "amountYuan" | "totalShares" | "shareChange";
export type QuoteSort = { field: SortField; direction: "ascending" | "descending" };

export function compareEtfValues(left: number | null, right: number | null, direction: QuoteSort["direction"]) {
  if (left === right) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  return direction === "ascending" ? left - right : right - left;
}

export function sortQuotes(rows: MajorEtfQuote[], sort: QuoteSort | null) {
  if (!sort) return rows;
  const { field, direction } = sort;
  const value = (row: MajorEtfQuote) => field === "amountYuan" || field === "priceChangePct" || field === "netSubscriptionAmountYuan"
    ? row[field] : row.shareDetail![field];
  return [...rows].sort((a, b) => compareEtfValues(value(a), value(b), direction));
}
