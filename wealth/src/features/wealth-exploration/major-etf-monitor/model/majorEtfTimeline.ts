import type { FundDay, GroupDay, IndexGroup, MajorEtfMonitorResponse, ShareDetail } from "../api/majorEtfMonitorApi";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "./majorEtfRanges";

export type DaySpan = { start: number; end: number };
export type DragTarget = "start" | "end" | "move";
export type SubscriptionPoint = { tradeDate: string; day?: GroupDay | FundDay; cumulativeYuan: number | null };
export type Selection = MajorEtfRange | DaySpan;

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

export function placeSpan(start: number, length: number, count: number): DaySpan {
  const first = clamp(Math.round(start), 0, count - length);
  return { start: first, end: first + length - 1 };
}

export function moveSpan({ start, end }: DaySpan, target: DragTarget, delta: number, count: number) {
  if (target === "start") return { start: clamp(start + delta, 0, end), end };
  if (target === "end") return { start, end: clamp(end + delta, start, count - 1) };
  return placeSpan(start + delta, end - start + 1, count);
}

export function zoomSpan({ start, end }: DaySpan, cursor: number, direction: number, count: number) {
  const length = end - start + 1;
  const size = clamp(length + Math.sign(direction) * Math.ceil(length / 8), 1, count);
  const anchor = clamp((cursor - start) / length, 0, 1);
  return placeSpan(start + (length - size) * anchor, size, count);
}

export function visibleDays<T extends { tradeDate: string }>(trend: T[], start: string | null) {
  const visible = new Map<string, T>();
  for (const day of trend) {
    if (start && day.tradeDate >= start) visible.set(day.tradeDate, day);
  }
  return visible;
}

export function buildTimeline(data: MajorEtfMonitorResponse, detail?: ShareDetail | null, group?: IndexGroup) {
  const market = group?.turnoverTrend ?? data.trend;
  const yearStart = (data.tradeDate ?? "") > (data.netSubscription.shareTradeDate ?? "")
    ? data.oneYearStartDate : data.netSubscription.oneYearStartDate;
  const quotes = visibleDays(market, yearStart);
  const shares = visibleDays<GroupDay>(group?.trend ?? data.netSubscription.trend, yearStart);
  // The portfolio trend also holds missing market dates not present in an index's turnover.
  const calendar = new Set(shares.keys());
  for (const day of data.trend) {
    if (yearStart && day.tradeDate >= yearStart) calendar.add(day.tradeDate);
  }
  const dates = [...calendar].sort();
  const turnover = dates.map(tradeDate => ({ tradeDate, amountYuan: quotes.get(tradeDate)?.amountYuan ?? null }));
  const fund = detail && visibleDays(detail.trend, yearStart);
  const overview = fund ? dates.map(date => fund.get(date)?.totalShares ?? null) : turnover.map(day => day.amountYuan);
  const end = fund ? dates.indexOf(data.netSubscription.shareTradeDate!) : dates.length - 1;
  const presets = MAJOR_ETF_RANGES.map(range => {
    const quoteStart = fund ? null : data[range.start];
    const shareStart = data.netSubscription[range.start];
    const firsts = [
      quoteStart && market.find(day => day.tradeDate >= quoteStart && quotes.has(day.tradeDate))?.tradeDate,
      shareStart && data.netSubscription.trend.find(day => day.tradeDate >= shareStart && shares.has(day.tradeDate))?.tradeDate,
    ].filter((date): date is string => !!date);
    const start = dates.findIndex(date => firsts.includes(date));
    // A preset may have different endpoints on the two charts. A manual window never does.
    const aligned = fund
      ? dates.slice(start, end + 1).every(date => fund.has(date))
      : !quotes.size || !shares.size || (firsts.length === 2 && firsts[0] === firsts[1]
        && data.tradeDate === data.netSubscription.shareTradeDate);
    return { range, start, aligned };
  });
  return { dates, turnover, shares, presets, fund, overview, end, market, group, yearStart };
}

export type Timeline = ReturnType<typeof buildTimeline>;

export function visibleWindow(data: MajorEtfMonitorResponse, timeline: Timeline, selection: Selection, reviewing = false) {
  const { dates, turnover, shares, presets, fund, end, yearStart } = timeline;
  const preset = "value" in selection
    ? presets.find(item => item.range === selection)
    : presets.find(item => item.aligned && selection.end === end && selection.start === item.start);
  const range = preset?.range;
  const span = "value" in selection
    ? { start: preset?.start ?? -1, end: reviewing ? dates.length - 1 : end } : selection;
  if (fund) {
    const start = range && data.netSubscription[range.start];
    const days = start && !reviewing ? [...fund.keys()].filter(day => day >= start) : dates.slice(span.start, span.end + 1);
    const fundPoints = days.map(tradeDate => ({ tradeDate, totalShares: fund.get(tradeDate)?.totalShares ?? null }));
    return { range, span, points: [], fundPoints, subscription: rebase(days, fund), showYear: range?.showYear ?? days.length > 110 };
  }
  // Matching presets can retain the API cumulative amounts. Fill price gaps on the common axis.
  if (range && (!reviewing || (preset?.aligned && data.tradeDate === data.netSubscription.shareTradeDate))) {
    const quoteStart = data[range.start];
    const shareStart = data.netSubscription[range.start];
    const points = reviewing ? turnover.slice(span.start, span.end + 1)
      : timeline.market.filter(day => quoteStart && yearStart && day.tradeDate >= quoteStart && day.tradeDate >= yearStart);
    const days = data.netSubscription.trend.filter(day => shareStart && day.tradeDate >= shareStart && shares.has(day.tradeDate));
    const clipped = shareStart && yearStart && shareStart < yearStart;
    const subscription = timeline.group || clipped ? rebase(days.map(day => day.tradeDate), shares)
      : days.map(day => ({ tradeDate: day.tradeDate, day, cumulativeYuan: day[range.cumulative] }));
    return { range, span, points, subscription, showYear: range.showYear };
  }

  // Rebase only this chart on the selected first day, keeping the unrounded daily totals in yuan.
  const points = turnover.slice(span.start, span.end + 1);
  return {
    range, span, points, subscription: rebase(points.map(day => day.tradeDate), shares),
    showYear: range?.showYear ?? points.length > 110,
  };
}

function rebase(dates: string[], shares: Map<string, GroupDay | FundDay>): SubscriptionPoint[] {
  let sum: number | null = 0;
  return dates.map(tradeDate => {
    const day = shares.get(tradeDate);
    const amount = day?.netSubscriptionAmountYuan;
    sum = sum === null || amount == null ? null : sum + amount;
    return { tradeDate, day, cumulativeYuan: sum };
  });
}
