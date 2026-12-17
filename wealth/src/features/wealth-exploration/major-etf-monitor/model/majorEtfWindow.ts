import type { FundDay, GroupDay, MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { compareEtfValues } from "./majorEtfSort";
import type { SubscriptionPoint } from "./majorEtfTimeline";

// The start day's delta already includes the previous trading day, even at the left edge of the year.
function summarize(series: (FundDay | GroupDay)[], dates: Set<string>) {
  let amount = 0;
  let change = 0;
  let positive = 0;
  let negative = 0;
  let amounts = 0;
  let changes = 0;
  for (const day of series) {
    if (!dates.has(day.tradeDate)) continue;
    const value = day.netSubscriptionAmountYuan;
    if (value !== null) {
      amount += value;
      amounts++;
      if (value > 0) positive++;
      if (value < 0) negative++;
    }
    if (day.shareChange !== null) {
      change += day.shareChange;
      changes++;
    }
  }
  const complete = dates.size > 0 && amounts === dates.size;
  return {
    amount: complete ? amount : null,
    positive: complete ? positive : null,
    negative: complete ? negative : null,
    change: dates.size > 0 && changes === dates.size ? change : null,
  };
}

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
