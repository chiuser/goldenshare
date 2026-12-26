import { formatEtfPrice, formatEtfPriceChange } from "../../etf-activity/model/etfActivityFormatters";
import type { EtfBurst, MajorEtfCostResponse } from "../api/majorEtfCostApi";
import type { FundDay, MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { MAJOR_ETF_RANGES } from "./majorEtfRanges";
import { type DaySpan, type Selection, visibleDays } from "./majorEtfTimeline";

export const COST_FILTERS = [
  { value: "all", label: "全部爆量分钟" },
  { value: "increase", label: "份额净增加日" },
];

export function costPrice(price: number | null) {
  return price === null ? "—" : formatEtfPrice(price);
}

export function costChange(value: number | null) {
  return value === null ? { text: "—", className: "flat" } : formatEtfPriceChange(value);
}

export function costWindow(data: MajorEtfMonitorResponse, dates: string[], selection: Selection) {
  const end = dates.length - 1;
  function first(start: string | null) {
    const index = dates.findIndex(day => !start || day >= start);
    return index < 0 ? end : index;
  }
  const span = "value" in selection ? { start: first(data[selection.start]), end } : selection;
  const range = "value" in selection ? selection : span.end === end
    ? MAJOR_ETF_RANGES.find(item => first(data[item.start]) === span.start) : undefined;
  return { span, range };
}

// Keep the actual amounts and share counts. Rounding daily means would change both tails.
function distribution(samples: EtfBurst[]) {
  if (samples.length < 2) return { lower: null, upper: null };
  samples.sort((a, b) => a.amountYuan / a.volume - b.amountYuan / b.volume);
  const total = samples.reduce((sum, point) => sum + point.volume, 0);
  let cumulative = 0;
  let lower: number | null = null;
  let upper: number | null = null;
  for (const { amountYuan, volume } of samples) {
    cumulative += volume;
    if (lower === null && cumulative * 10 >= total) lower = amountYuan / volume;
    if (cumulative * 10 >= total * 9) {
      upper = amountYuan / volume;
      break;
    }
  }
  return { lower, upper };
}

export interface CostGap {
  tradeDate: string;
  reason: "pending" | "shares" | "unit" | "unavailable" | "minutes";
  minutes: number | null;
  missingShareDate?: string;
}

function shareGap(day: FundDay | undefined, tradeDate: string, previous: string | undefined,
  minutes: number, through: string | null): CostGap {
  if (through && tradeDate > through) return { tradeDate, minutes, reason: "pending" };
  if (!day || !through) return { tradeDate, minutes, reason: "unavailable" };
  if (day.netSubscriptionMissingReason === "shareUnitChange") return { tradeDate, minutes, reason: "unit" };
  // A valid current share count with no delta lacks the previous trading day's comparison.
  return { tradeDate, minutes, reason: "shares", missingShareDate: day.totalShares === null ? tradeDate : previous };
}

export function prepareCostFunds(data: MajorEtfCostResponse, monitor: MajorEtfMonitorResponse, increaseOnly: boolean) {
  const { quotes, netSubscription: { oneYearStartDate, shareTradeDate, status } } = monitor;
  const byCode = new Map(quotes.map(quote => [quote.tsCode, quote]));
  return data.funds.map(({ tsCode, days }) => {
    const quote = byCode.get(tsCode)!;
    const changes = increaseOnly ? visibleDays(quote.shareDetail?.trend ?? [], oneYearStartDate) : null;
    const points = days.map(({ closePrice, bursts }, i) => {
      const tradeDate = data.dates[i];
      let gap: CostGap | null = null;
      if (changes) {
        const day = changes.get(tradeDate);
        const change = day?.shareChange;
        // A known non-increase excludes the whole day even when minutes are missing.
        // Conversely an empty minute list contributes zero regardless of the share delta.
        if (change != null && change <= 0) bursts = [];
        else if (change == null && bursts?.length) {
          gap = shareGap(day, tradeDate, data.dates[i - 1], bursts.length, status === "ready" ? shareTradeDate : null);
          bursts = null;
        }
      }
      if (bursts === null && !gap) gap = { tradeDate, minutes: null, reason: "minutes" };
      let amount = 0;
      let volume = 0;
      for (const sample of bursts ?? []) {
        amount += sample.amountYuan;
        volume += sample.volume;
      }
      return { tradeDate, closePrice, bursts, gap, amount: bursts === null ? null : amount, volume, price: volume ? amount / volume : null };
    });
    return { quote, points, overview: days.map(day => day.closePrice) };
  });
}

export function summarizeCost(funds: ReturnType<typeof prepareCostFunds>, span: DaySpan) {
  return funds.map(({ quote, points, overview }) => {
    const days = points.slice(span.start, span.end + 1);
    const samples: EtfBurst[] = [];
    let amount = 0;
    let volume = 0;
    let tradingDays = 0;
    const gaps: CostGap[] = [];
    for (const day of days) {
      if (day.gap) gaps.push(day.gap);
      else if (day.bursts?.length) {
        tradingDays += 1;
        samples.push(...day.bursts);
        amount += day.amount!;
        volume += day.volume;
      }
    }
    const average = volume ? amount / volume : null;
    const deviation = average !== null && quote.closePrice !== null ? (quote.closePrice / average - 1) * 100 : null;
    const unknown = gaps.length > 0 && !samples.length;
    return {
      quote, days, overview, average, deviation, gaps, tradingDays, ...distribution(samples),
      minutes: unknown ? null : samples.length, amount: unknown ? null : amount,
    };
  });
}

export type CostRow = ReturnType<typeof summarizeCost>[number];
