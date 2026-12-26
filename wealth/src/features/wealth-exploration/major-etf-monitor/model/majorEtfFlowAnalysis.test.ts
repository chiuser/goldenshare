import { expect, it } from "vitest";

import { flowStreak, flowStrength, heatScale, type FlowRow } from "./majorEtfFlowAnalysis";

// §19.2 FundDay. At NAV 1, changing shares by N gives N yuan of net subscriptions.
// A missing NAV leaves the share count unchanged and the amount unknown.
function sample(values: (number | null)[], opening = 22) {
  let shares = opening;
  const trend = values.map((amount, i) => {
    shares += amount ?? 0;
    return {
      tradeDate: "2026-12-" + ["14", "15", "16", "17", "18", "21", "22", "23"][i],
      totalShares: shares, shareChange: amount ?? 0, netSubscriptionAmountYuan: amount,
      netSubscriptionMissingReason: amount === null ? "navUnavailable" as const : null,
      fundSizeYuan: amount === null ? null : shares,
    };
  });
  const row: FlowRow = { key: "512500.SH", name: "华夏中证500ETF", trend };
  return { row, dates: trend.map(({ tradeDate }, index) => ({ tradeDate, index })) };
}

it("breaks a run on zero, missing values or a reversal, without discarding earlier known runs", () => {
  const { row, dates } = sample([1, 2, 0, 4, null, 6, -4, -2]);
  expect(flowStreak(row, dates)).toEqual({ run: -2, amount: -2, sum: -6, positive: 2, negative: 2, incomplete: true });
  expect(flowStreak(row, dates.slice(0, 6))).toMatchObject({ run: 1, sum: 6, positive: 2 });
  expect(flowStreak(row, dates.slice(0, 4))).toMatchObject({ run: 1, sum: 4, incomplete: false });
  expect(flowStreak(row, dates.slice(4, 5))).toMatchObject({ run: null, sum: null, positive: null, negative: null });
  expect(flowStreak(row, dates.slice(0, 3))).toMatchObject({ run: 0, sum: 0 });
});

it("uses exactly the preceding size and never substitutes a later or earlier day", () => {
  const { row } = sample([1, 2, 3, 0, null]);
  expect(flowStrength(row, 0).strength).toBeNull();
  // The second day ends at 22 + 1 + 2 = 25 yuan. Corrupt only that denominator below.
  expect(flowStrength(row, 2).strength).toBe(12);
  row.trend[1].fundSizeYuan = 0;
  expect(flowStrength(row, 2)).toEqual({ amount: 3, previous: 0, strength: null });
  row.trend[1].fundSizeYuan = -3;
  expect(flowStrength(row, 2).strength).toBeNull();
  expect(flowStrength(row, 3).strength).toBe(0);
  expect(flowStrength(row, 4).strength).toBeNull();
});

it("normalizes color by the visible rows and days, clipping a larger total and handling a flat window", () => {
  const { row, dates } = sample([900_000_000, -300_000_000, 100_000_000, 0], 1_000_000_000);
  const scale = heatScale([row], dates.slice(1));
  expect(scale(-300_000_000)).toBe(1);
  expect(scale(100_000_000)).toBeCloseTo(0.5);
  expect(scale(400_000_000)).toBe(1);
  expect(heatScale([row], dates.slice(3))(0)).toBe(0);
});
