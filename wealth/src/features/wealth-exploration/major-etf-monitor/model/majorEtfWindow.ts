import type { FundDay, GroupDay, MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { RECENT_TRADE_DAY_COUNT as FIVE, RECENT_TWENTY_TRADE_DAY_COUNT as TWENTY } from "./formatNetSubscription";
import { compareEtfValues } from "./majorEtfSort";
import type { SubscriptionPoint } from "./majorEtfTimeline";

type Daily = FundDay | GroupDay;

function totals() {
  return { amount: 0, amounts: 0, change: 0, changes: 0, positive: 0, negative: 0 };
}

function accumulate(total: ReturnType<typeof totals>, day: Daily) {
  const value = day.netSubscriptionAmountYuan;
  if (value !== null) {
    total.amount += value;
    total.amounts++;
    if (value > 0) total.positive++;
    if (value < 0) total.negative++;
  }
  if (day.shareChange !== null) {
    total.change += day.shareChange;
    total.changes++;
  }
}

function completeAmount(total: ReturnType<typeof totals>, size: number) {
  return size > 0 && total.amounts === size ? total.amount : null;
}

export function summarize(series: Daily[], dates: Set<string>) {
  const total = totals();
  for (const day of series) {
    if (dates.has(day.tradeDate)) accumulate(total, day);
  }
  const amount = completeAmount(total, dates.size);
  return {
    amount,
    positive: amount !== null ? total.positive : null,
    negative: amount !== null ? total.negative : null,
    change: dates.size > 0 && total.changes === dates.size ? total.change : null,
  };
}

// Share series share one continuous calendar. Its prefix is available even at the first visible date.
function periods<T extends Daily>(series: T[], end: number) {
  const five = totals();
  const twenty = totals();
  for (let i = Math.max(0, end - TWENTY + 1); i <= end; i++) {
    accumulate(twenty, series[i]);
    if (i > end - FIVE) accumulate(five, series[i]);
  }
  const day: T | undefined = series[end];
  return {
    day,
    netSubscriptionAmountYuan: day?.netSubscriptionAmountYuan ?? null,
    fiveTradeDayNetSubscriptionAmountYuan: completeAmount(five, FIVE),
    twentyTradeDayNetSubscriptionAmountYuan: completeAmount(twenty, TWENTY),
    fiveTradeDayCoverageCount: five.amounts,
    twentyTradeDayCoverageCount: twenty.amounts,
  };
}

export function reviewDay(data: MajorEtfMonitorResponse, date: string) {
  const net = data.netSubscription;
  // Look up by date, never by position on the price chart.
  const end = net.trend.findIndex(point => point.tradeDate === date);
  const portfolio = periods(net.trend, end);
  return {
    date, portfolio,
    concentration: date === net.shareTradeDate ? net.concentration : portfolio.day?.concentration,
    funds: new Map(data.quotes.map(q => [q.tsCode, periods(q.shareDetail?.trend ?? [], end)])),
    indices: new Map(net.indexGroups.map(g => [g.indexName, periods(g.trend, end)])),
  };
}

export type DayReview = ReturnType<typeof reviewDay>;

export function windowRanking(data: MajorEtfMonitorResponse, days: SubscriptionPoint[], funds: boolean) {
  const dates = new Set(days.map(point => point.tradeDate));
  const { trend, indexGroups } = data.netSubscription;
  const rows = funds
    ? data.quotes.map(row => ({
        key: row.tsCode, detail: row.name ?? "—", ...summarize(row.shareDetail!.trend, dates),
      }))
    : indexGroups.map(group => ({
        key: group.indexName, detail: group.fundCount, ...summarize(group.trend, dates),
      }));
  rows.sort((a, b) => compareEtfValues(a.amount, b.amount, "descending"));
  const max = Math.max(...rows.map(row => Math.abs(row.amount ?? 0)));
  return { rows, max, total: summarize(trend, dates) };
}
