import { it, expect } from "vitest";
import { adaptIndexTimeShare, TimeShareContractError } from "./indexTimeShareAdapter";
import { openingQuote as quote, partialQuote } from "../testing/indexTimeShareFixture";

const read = (payload: unknown) => adaptIndexTimeShare(payload, "000001.SH");

it("maps today's full response and preserves precision, zero and null", () => {
  expect(read(quote)).toMatchObject({
    tsCode: "000001.SH", preClose: "3578.6268", tradeDate: "2026-12-24", volumeBaseReady: true,
    basePending: false, points: [{ slot: 0, point: "3578.349", change: "-0.2778", changePct: "-0.0078",
      vol: "326283600", volumeRatio: null, volumeDirection: "DOWN", amount: "3170146288.1" }],
  });
  expect(read(partialQuote).points[1]).toMatchObject({ slot: 2, vol: "0", volumeDirection: null });
  expect(read({ ...quote, session: "non_trading_day", trade_date: null, last_minute: null,
    expected_through: null, points: [], coverage: "empty" }).tradeDate).toBeNull();
});

it.each(["point", "change", "volume_direction", "vol", "amount", "volume_ratio", "change_pct"])(
  "requires the key %s even if the value can be null", key => {
    const point = Object.fromEntries(Object.entries(quote.points[0]).filter(([k]) => k !== key));
    expect(() => read({ ...quote, points: [point] })).toThrow(TimeShareContractError);
  },
);

it.each([
  { ts_code: "399001.SZ" }, { trade_date: "2026-12-23" }, { as_of: "2026-12-24T09:30:05Z" },
  { base_pending: undefined }, { volume_base_ready: 1 }, { coverage: "waiting" }, { settlement: "verified" },
  { missing_times: ["09:30:00"] }, { last_minute: null }, { session: "unknown" },
  { as_of: "2026-12-24T11:30:00+08:00" }, { as_of: "2026-12-24T15:00:00+08:00" },
  { coverage: "waiting", base_pending: true, points: [], last_minute: null, missing_times: ["09:30:00"] },
  { points: [...quote.points, ...quote.points] }, { points: [...partialQuote.points].reverse() },
  { points: [{ ...quote.points[0], point: "" }] }, { points: [{ ...quote.points[0], amount: "NaN" }] },
  { points: [{ ...quote.points[0], time: "12:00:00" }] }, { points: [{ ...quote.points[0], time: "15:00:00" }] },
  { live_point: { time: "09:30:06", point: "1" } },
])("rejects inconsistent or invented minute data %#", changes => {
  expect(() => read({ ...quote, ...changes })).toThrow(TimeShareContractError);
});
