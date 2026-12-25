import type { Tick, TimeShareModel, Tone } from "../../../shared/charts/detail-workspace/detailTimeShareLayout";
import type { IndexTimeShareSnapshot } from "../api/indexTimeShareAdapter";
import { minuteSlots, minuteTimes } from "./indexTimeShareGrid";
import { formatAxisPercent, formatMinute, minuteStatus, sessionLabels } from "./indexTimeShareFormatters";

function tone(n: number): Tone { return n > 0 ? "up" : n < 0 ? "down" : "flat"; }
function stepUnit(n: number) { return 10 ** Math.floor(Math.log10(n)); }
function roundedStep(n: number) {
  const unit = stepUnit(n);
  return n > 0 ? Math.max(0.01, Math.ceil(n / unit) * unit) : 0.01;
}

export function priceTicks(prices: number[], close: number, h: number): Tick[] {
  if (!prices.length) return [];
  const center = close || (Math.max(...prices) + Math.min(...prices)) / 2;
  const span = Math.max(...prices.map(v => Math.abs(v - center)));
  const step = roundedStep(span / (4 * (1 - 16 / h)));
  const offsets = Array.from({ length: 9 }, (_, i) => i - 4);
  let digits = 2;
  const percent = (i: number) => formatAxisPercent(i * step, close, digits);
  if (close) {
    while (new Set(offsets.map(percent)).size < 9 && digits < 100) digits++;
  }
  return offsets.map(i => {
    const value = center + i * step;
    return { value, label: formatMinute(String(value)), right: close ? percent(i) : "",
      tone: close ? tone(i) : "flat" };
  });
}

function volumeTicks(values: number[], h: number): Tick[] {
  if (!values.length) return [];
  const step = roundedStep(Math.max(...values) / (4 * (1 - 5.5 / h)));
  return Array.from({ length: 5 }, (_, i) => ({
    value: i * step, label: String(Number((i * step).toFixed(2))), tone: "muted",
  }));
}

export function ratioTicks(values: number[], h: number): Tick[] {
  if (!values.length) return [];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const needed = (high - low) / (4 * (1 - 24 / h));
  const unit = Math.max(0.01, stepUnit(needed) / (needed >= 1 ? 5 : 1));
  let step = 0.01;
  let start = Math.max(0, Math.floor(low * 100) / 100 - 0.02);
  if (high !== low) {
    let multiple = Math.ceil(needed / unit);
    do {
      step = multiple++ * unit;
      start = Math.max(0, Math.floor((low - 4 * step * 12 / h) / unit) * unit);
    } while (start + 4 * step - high < 4 * step * 12 / h);
  }
  return Array.from({ length: 5 }, (_, i) => {
    const value = Number((start + i * step).toFixed(2));
    return { value, label: value.toFixed(2), tone: tone(value - 1) };
  });
}

export function buildIndexTimeShareModel(s: IndexTimeShareSnapshot, name: string): TimeShareModel {
  const rows: TimeShareModel["rows"] = Array(minuteTimes.length);
  const prices: number[] = [], volumes: number[] = [], ratios: number[] = [];
  for (const p of s.points) {
    const price = Number(p.point);
    prices.push(price);
    const volume = p.vol === null ? null : {
      value: Number(p.vol) / 1_000_000, label: formatMinute(p.vol, false, 6) + " 万手",
      tone: ({ UP: "up", DOWN: "down", FLAT: "flat" } as const)[p.volumeDirection ?? "FLAT"],
    };
    const ratio = p.volumeRatio === null ? null : {
      value: Number(p.volumeRatio), label: formatMinute(p.volumeRatio), tone: "blue" as const,
    };
    if (volume) volumes.push(volume.value);
    if (ratio) ratios.push(ratio.value);
    rows[p.slot] = { price: { value: price, label: formatMinute(p.point), tone: "blue" },
      change: formatMinute(p.change, true), direction: tone(Number(p.change)),
      percent: p.changePct === null ? "—" : formatMinute(p.changePct, true) + "%", volume, ratio };
  }
  const close = Number(s.preClose);
  const last = s.points.at(-1)?.slot ?? -1;
  const expected = s.expectedThrough ? minuteSlots.get(s.expectedThrough)! : -1;
  const live = s.livePoint ? {
    slot: expected + Number(s.livePoint.time.slice(-2)) / 60,
    price: Number(s.livePoint.point), label: `${formatMinute(s.livePoint.point)}  ${s.livePoint.time}`,
  } : null;
  if (live) prices.push(live.price);
  return { name, date: s.asOf.slice(0, 10), session: sessionLabels[s.session], status: minuteStatus(s),
    times: minuteTimes, rows, close: close ? formatMinute(s.preClose) : "—", last, expected, live,
    axes: heights => [priceTicks(prices, close, heights[0]), volumeTicks(volumes, heights[1]), ratioTicks(ratios, heights[2])],
  };
}
