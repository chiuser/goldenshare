import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import type { FundDay, GroupDay, MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import type { SubscriptionPoint } from "./majorEtfTimeline";

export interface FlowRow {
  key: string | null;
  name: string;
  count?: number;
  trend: (FundDay | GroupDay)[];
}

export function flowRows(data: MajorEtfMonitorResponse, funds: boolean) {
  const { trend, indexGroups } = data.netSubscription;
  const rows: FlowRow[] = funds
    ? data.quotes.map(q => ({ key: q.tsCode, name: q.name ?? "—", trend: q.shareDetail!.trend }))
    : indexGroups.map(g => ({ key: g.indexName, name: g.indexName, count: g.fundCount, trend: g.trend }));
  const total: FlowRow = { key: null, name: "组合合计", count: data.watchlistCount, trend };
  return { rows, total };
}

// All three levels share one calendar, including pre-window dates for the first visible day.
export function flowDates(trend: FlowRow["trend"], days: SubscriptionPoint[]) {
  const positions = new Map(trend.map((point, index) => [point.tradeDate, index]));
  return days.map(({ tradeDate }) => ({ tradeDate, index: positions.get(tradeDate) ?? -1 }));
}

export type FlowDates = ReturnType<typeof flowDates>;

export function flowStrength(row: FlowRow, index: number) {
  const amount = row.trend[index]?.netSubscriptionAmountYuan ?? null;
  const previous = row.trend[index - 1]?.fundSizeYuan ?? null;
  const strength = amount !== null && previous !== null && previous > 0 ? amount / previous * 100 : null;
  return { amount, previous, strength };
}

export function flowStreak(row: FlowRow, dates: FlowDates) {
  let run = 0;
  let sum = 0;
  let positive = 0;
  let negative = 0;
  let known = 0;
  let amount: number | null = null;
  for (const { index } of dates) {
    amount = row.trend[index]?.netSubscriptionAmountYuan ?? null;
    if (amount !== null) known++;
    const sign = Math.sign(amount ?? 0);
    if (!sign || sign !== Math.sign(run)) {
      run = 0;
      sum = 0;
    }
    run += sign;
    sum += amount ?? 0;
    positive = Math.max(positive, run);
    negative = Math.max(negative, -run);
  }
  return {
    amount,
    run: amount === null ? null : run,
    sum: amount === null ? null : sum,
    positive: known ? positive : null,
    negative: known ? negative : null,
    incomplete: known < dates.length,
  };
}

export function heatScale(rows: FlowRow[], dates: FlowDates) {
  let max = 0;
  for (const row of rows) {
    for (const { index } of dates) {
      max = Math.max(max, Math.abs(row.trend[index]?.netSubscriptionAmountYuan ?? 0));
    }
  }
  const scale = Math.log1p(yuanToYi(max));
  return (amount: number) => scale ? Math.min(1, Math.log1p(yuanToYi(Math.abs(amount))) / scale) : 0;
}
