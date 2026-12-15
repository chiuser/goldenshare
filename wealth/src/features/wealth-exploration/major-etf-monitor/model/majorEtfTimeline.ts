import type { MajorEtfMonitorResponse, NetSubscriptionDay } from "../api/majorEtfMonitorApi";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "./majorEtfRanges";

export type DaySpan = { start: number; end: number };
export type DragTarget = "start" | "end" | "move";
export type SubscriptionPoint = { tradeDate: string; day?: NetSubscriptionDay; cumulativeYuan: number | null };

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

export function buildTimeline(data: MajorEtfMonitorResponse) {
  const quotes = new Map(data.trend.map(day => [day.tradeDate, day]));
  const shares = new Map(data.netSubscription.trend.map(day => [day.tradeDate, day]));
  const dates = [...new Set([...quotes.keys(), ...shares.keys()])].sort();
  const turnover = dates.map(tradeDate => ({ tradeDate, amountYuan: quotes.get(tradeDate)?.amountYuan ?? null }));
  const presets = MAJOR_ETF_RANGES.map(range => {
    const quoteStart = data[range.start];
    const shareStart = data.netSubscription[range.start];
    const firsts = [
      quoteStart && data.trend.find(day => day.tradeDate >= quoteStart)?.tradeDate,
      shareStart && data.netSubscription.trend.find(day => day.tradeDate >= shareStart)?.tradeDate,
    ].filter((date): date is string => !!date);
    const start = dates.findIndex(date => firsts.includes(date));
    // A preset may have different endpoints on the two charts. A manual window never does.
    const aligned = (!quotes.size || !shares.size) || (firsts.length === 2 && firsts[0] === firsts[1]
      && data.tradeDate === data.netSubscription.shareTradeDate);
    return { range, start, aligned };
  });
  return { dates, turnover, shares, presets };
}

export type Timeline = ReturnType<typeof buildTimeline>;

export function visibleWindow(data: MajorEtfMonitorResponse, timeline: Timeline, selection: MajorEtfRange | DaySpan) {
  const { dates, turnover, shares, presets } = timeline;
  const last = dates.length - 1;
  const preset = "value" in selection
    ? presets.find(item => item.range === selection)
    : presets.find(item => item.aligned && selection.end === last && selection.start === item.start);
  const range = preset?.range;
  const span = "value" in selection ? { start: preset?.start ?? -1, end: last } : selection;
  if (range) {
    const quoteStart = data[range.start];
    const shareStart = data.netSubscription[range.start];
    const points = data.trend.filter(day => quoteStart && day.tradeDate >= quoteStart);
    const subscription = data.netSubscription.trend.filter(day => shareStart && day.tradeDate >= shareStart)
      .map(day => ({ tradeDate: day.tradeDate, day, cumulativeYuan: day[range.cumulative] }));
    return { range, span, points, subscription, showYear: range.showYear };
  }

  // Rebase only this chart on the selected first day, keeping the unrounded daily totals in yuan.
  const points = turnover.slice(span.start, span.end + 1);
  let sum: number | null = 0;
  const subscription: SubscriptionPoint[] = points.map(({ tradeDate }) => {
    const day = shares.get(tradeDate);
    const amount = day?.netSubscriptionAmountYuan;
    sum = sum === null || amount == null ? null : sum + amount;
    return { tradeDate, day, cumulativeYuan: sum };
  });
  return { range, span, points, subscription, showYear: points.length > 110 };
}
