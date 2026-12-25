import { expect, it } from "vitest";
import { adaptIndexTimeShare } from "../api/indexTimeShareAdapter";
import { openingQuote, partialQuote } from "../testing/indexTimeShareFixture";
import { formatMinute, minuteStatus } from "./indexTimeShareFormatters";
import { minuteTimes } from "./indexTimeShareGrid";
import { buildIndexTimeShareModel, priceTicks, ratioTicks } from "./indexTimeShareModel";

const snapshot = adaptIndexTimeShare(partialQuote, "000001.SH");

it("keeps exchange positions across lunch without synthetic minutes", () => {
  expect(minuteTimes).toHaveLength(241);
  expect([0, 46, 120, 121, 240].map(i => minuteTimes[i])).toEqual(["09:30:00", "10:16:00", "11:30:00", "13:01:00", "15:00:00"]);
  const model = buildIndexTimeShareModel(snapshot, "上证指数");
  expect(model.rows[1]).toBeUndefined();
  expect(model.rows[2]?.volume?.label).toBe("0.00 万手");
  expect(model.rows[0]?.volume).toMatchObject({ tone: "down", label: "326.28 万手" });
  expect(model.live?.slot).toBeCloseTo(2 + 16 / 60);
  expect(model.last).toBe(2);
  expect(model.axes([442,197,182])[1][0].value).toBe(0);
});

it("changes percentage tick precision only, even when the first minute is the entire series", () => {
  const model = buildIndexTimeShareModel(adaptIndexTimeShare(openingQuote, "000001.SH"), "上证指数");
  const ticks = model.axes([442,197,182])[0];
  expect(new Set(ticks.map(t => t.right)).size).toBe(9);
  expect(ticks[4].right).toBe("0.000%");
  expect(model.rows[0]?.percent).toBe("-0.01%");
  expect(formatMinute("-1.005", true)).toBe("-1.01");
  expect(formatMinute("-0.004", true)).toBe("0.00");
  expect(formatMinute(null)).toBe("—");
  expect(formatMinute("1235000", false, 6)).toBe("1.24");
  expect(priceTicks([401], 400, 442)[5].right).toBe("+0.08%");
  expect(priceTicks([10], 0, 442).map(t => t.right)).toEqual(Array(9).fill(""));
});

it("computes both reviewed Figma axes from extrema, not hard-coded labels", () => {
  for (const high of [3579.06, 3585.88]) {
    const ticks = priceTicks([3569.32, high], 3578.63, 442);
    expect([ticks[0].label, ticks[4].label, ticks.at(-1)?.label]).toEqual(["3566.63","3578.63","3590.63"]);
    expect(ticks[8].right).toBe("+0.34%");
  }
  expect(ratioTicks([1.86, 4.79], 182).map(t => t.value)).toEqual([1.6, 2.5, 3.4, 4.3, 5.2]);
  expect(ratioTicks([1.03, 4.79], 182).map(t => t.value)).toEqual([0.6, 1.8, 3, 4.2, 5.4]);
  expect(ratioTicks([], 182)).toEqual([]);
  expect(ratioTicks([0], 182).map(t => t.value)).toEqual([0, .01, .02, .03, .04]);
  const model = buildIndexTimeShareModel({ ...snapshot, points: [{...snapshot.points[0], vol:"740000000"}] }, "上证指数");
  expect(model.axes([442,197,182])[1].map(t => t.value)).toEqual([0, 200, 400, 600, 800]);
});

it("reports only internal gaps in the count, separately from a pending tail", () => {
  const closing = { ...snapshot, lastMinute: "14:59:00", missingTimes: ["15:00:00"] };
  expect(minuteStatus(closing)).toBe("等待 15:00");
  expect(minuteStatus(snapshot)).toBe("已到数据中缺 1 个分钟");
  expect(minuteStatus({ ...closing, missingTimes: ["10:05:00","15:00:00"] })).toBe("已到数据中缺 1 个分钟 · 等待 15:00");
});
