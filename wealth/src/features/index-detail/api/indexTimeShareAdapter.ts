import { minuteSlots, minuteTimes } from "../model/indexTimeShareGrid";

type Session = "pre_open" | "trading" | "lunch" | "closed" | "non_trading_day";
type Direction = "UP" | "DOWN" | "FLAT" | null;
interface IndexRtMinWireResponse {
  ts_code: string;
  trade_date: string | null;
  freq: "1MIN";
  as_of: string;
  session: Session;
  coverage: "empty" | "waiting" | "partial" | "complete";
  settlement: "not_due" | "pending" | "verified" | "unverified";
  expected_through: string | null;
  last_minute: string | null;
  missing_times: string[];
  pre_close: string | null;
  volume_base_ready: boolean;
  base_pending: boolean;
  live_point: { time: string; point: string } | null;
  points: {
    time: string; point: string; change: string | null; change_pct: string | null;
    vol: string | null; amount: string | null; volume_ratio: string | null; volume_direction: Direction;
  }[];
}

export class TimeShareContractError extends Error {}

function check(ok: unknown, field: string): asserts ok {
  if (!ok) throw new TimeShareContractError(field);
}
function decimal(value: unknown): value is string {
  return typeof value === "string" && /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value) && Number.isFinite(Number(value));
}
function nullable(value: unknown) { return value === null || decimal(value); }

export function adaptIndexTimeShare(input: unknown, code: string) {
  const data = input as IndexRtMinWireResponse;
  check(data?.ts_code === code && data.freq === "1MIN", "ts_code/freq");
  check(typeof data.as_of === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?\+08:00$/.test(data.as_of)
    && Number.isFinite(Date.parse(data.as_of)), "as_of");
  const day = data.as_of.slice(0, 10);
  const clock = data.as_of.slice(11, 19);
  check(data.trade_date === (data.session === "non_trading_day" ? null : day), "trade_date");
  const idle = data.session === "non_trading_day" || data.session === "pre_open";
  const session = clock < "09:30" ? "pre_open" : clock < "11:30" ? "trading" :
    clock < "13:00" ? "lunch" : clock < "15:00" ? "trading" : "closed";
  check(data.session === "non_trading_day" || data.session === session, "session");
  const settling = data.session === "closed" || data.session === "lunch";
  check(settling ? ["pending", "verified", "unverified"].includes(data.settlement) : data.settlement === "not_due", "settlement");
  check(nullable(data.pre_close) && typeof data.volume_base_ready === "boolean" && typeof data.base_pending === "boolean", "base");
  check(Array.isArray(data.points) && Array.isArray(data.missing_times), "points");
  const end = data.expected_through === null ? -1 : minuteSlots.get(data.expected_through);
  check(end !== undefined && (idle ? end === -1 : end >= 0), "expected_through");
  if (!idle) {
    const expected = data.session === "closed" ? 240 : data.session === "lunch" || clock.startsWith("13:00")
      ? 120 : minuteSlots.get(clock.slice(0, 5) + ":00");
    check(expected === end, "expected_through");
  }
  let previous = -1;
  const points = data.points.map(p => {
    const slot = minuteSlots.get(p?.time);
    check(slot !== undefined && slot > previous && slot <= end, "time");
    previous = slot;
    check(decimal(p.point) && nullable(p.change) && nullable(p.change_pct), "point/change");
    check(nullable(p.vol) && nullable(p.amount) && nullable(p.volume_ratio), "vol/amount/volume_ratio");
    check(p.volume_direction === null || ["UP", "DOWN", "FLAT"].includes(p.volume_direction), "volume_direction");
    return { slot, time: p.time, point: p.point, change: p.change, changePct: p.change_pct,
      vol: p.vol, amount: p.amount, volumeRatio: p.volume_ratio, volumeDirection: p.volume_direction };
  });
  const occupied = new Set(points.map(p => p.time));
  const missing = minuteTimes.slice(0, end + 1).filter(t => !occupied.has(t));
  check(data.last_minute === (points.at(-1)?.time ?? null), "last_minute");
  check(missing.length === data.missing_times.length && missing.every((t, i) => data.missing_times[i] === t), "missing_times");
  check(data.coverage === (idle ? "empty" : !points.length ? "waiting" : missing.length ? "partial" : "complete"), "coverage");
  check(data.settlement !== "verified" || data.coverage === "complete", "settlement");
  check(!data.base_pending || points.length > 0, "base_pending");
  const live = data.live_point;
  if (live !== null) {
    check(data.session === "trading" && data.last_minute && decimal(live?.point) && typeof live.time === "string"
      && /^\d\d:\d\d:[0-5]\d$/.test(live.time) && live.time > data.last_minute
      && live.time.slice(0, 5) === clock.slice(0, 5) && live.time <= clock, "live_point");
  }
  return {
    tsCode: code, tradeDate: data.trade_date, asOf: data.as_of, session: data.session, freq: data.freq,
    coverage: data.coverage, settlement: data.settlement, expectedThrough: data.expected_through,
    lastMinute: data.last_minute, missingTimes: data.missing_times, preClose: data.pre_close,
    volumeBaseReady: data.volume_base_ready, basePending: data.base_pending, livePoint: live && { time: live.time, point: live.point }, points,
  };
}

export type IndexTimeShareSnapshot = ReturnType<typeof adaptIndexTimeShare>;
export type IndexTimeSharePoint = IndexTimeShareSnapshot["points"][number];
