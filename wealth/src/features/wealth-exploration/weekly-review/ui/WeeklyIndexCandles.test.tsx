import { render } from "@testing-library/react";
import { expect, it } from "vitest";

import type { WeeklyDailyBar } from "../api/weeklyReviewApi";
import { WeeklyIndexCandles } from "./WeeklyIndexCandles";

const DATES = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"];
// Independent golden values from weekly-review-acceptance-cases-v1.md §4.
const MONDAY: WeeklyDailyBar = { tradeDate: DATES[0], open: 100, high: 115, low: 95, close: 110, direction: "UP" };
const WEDNESDAY: WeeklyDailyBar = { tradeDate: DATES[2], open: 110.2, high: 120, low: 90, close: 110, direction: "DOWN" };
const THURSDAY: WeeklyDailyBar = { tradeDate: DATES[3], open: 100, high: 110, low: 95, close: 100, direction: "FLAT" };

function candle(root: HTMLElement, day: string) {
  return root.querySelector<HTMLElement>(`[data-candle-date="${day}"]`)!;
}

function verticalEdges(element: HTMLElement): [number, number] {
  const top = 62 + parseFloat(element.style.top) * 0.4;
  return [top, top + parseFloat(element.style.height) * 0.4];
}

function expectEdges(element: HTMLElement, top: number, bottom: number) {
  const actual = verticalEdges(element);
  expect(actual[0]).toBeCloseTo(top, 7);
  expect(actual[1]).toBeCloseTo(bottom, 7);
}

it("K1 uses a shared linear price axis, including the subpixel body and the missing Tuesday slot", () => {
  const view = render(<WeeklyIndexCandles tradingDates={DATES} bars={[MONDAY, WEDNESDAY, THURSDAY]} high={120} low={90} />);
  const chart = view.getByRole("img");
  expect(chart).toHaveAccessibleName("当周日线 3 根，最高 120.00，最低 90.00");
  expect(chart).toHaveTextContent(/^$/);
  expect(chart.querySelectorAll("[data-candle-date]")).toHaveLength(3);
  expect(candle(chart, DATES[1])).toBeNull();
  const monday = candle(chart, DATES[0]);
  const wednesday = candle(chart, DATES[2]);
  const thursday = candle(chart, DATES[3]);
  expect([monday.style.left, wednesday.style.left, thursday.style.left]).toEqual(["10%", "50%", "70%"]);
  expect(monday).toHaveClass("up");
  expect(wednesday).toHaveClass("down");
  expectEdges(monday.querySelector<HTMLElement>(".weekly-candle__wick")!, 68 + 2 / 3, 95 + 1 / 3);
  expectEdges(monday.querySelector<HTMLElement>(".weekly-candle__body")!, 75 + 1 / 3, 88 + 2 / 3);
  expectEdges(wednesday.querySelector<HTMLElement>(".weekly-candle__wick")!, 62, 102);
  expectEdges(wednesday.querySelector<HTMLElement>(".weekly-candle__body")!, 75 + 1 / 15, 75 + 1 / 3);
  expectEdges(thursday.querySelector<HTMLElement>(".weekly-candle__wick")!, 75 + 1 / 3, 95 + 1 / 3);
  const flatBody = thursday.querySelector<HTMLElement>(".weekly-candle__body")!;
  expect(flatBody).toHaveClass("weekly-candle__body--flat");
  expect(62 + parseFloat(flatBody.style.top) * 0.4).toBeCloseTo(88 + 2 / 3, 7);
});

it("K2 anchors a single candle to its extremes and centers an equal-price candle", () => {
  const view = render(<WeeklyIndexCandles tradingDates={DATES} bars={[MONDAY]} high={115} low={95} />);
  const first = candle(view.getByRole("img"), DATES[0]);
  expectEdges(first.querySelector<HTMLElement>(".weekly-candle__wick")!, 62, 102);
  expectEdges(first.querySelector<HTMLElement>(".weekly-candle__body")!, 72, 92);
  view.rerender(<WeeklyIndexCandles tradingDates={DATES}
    bars={[{ ...MONDAY, high: 100, low: 100, close: 100, direction: "FLAT" }]} high={100} low={100} />);
  const chart = view.getByRole("img");
  expect(chart).toHaveAccessibleName("当周日线 1 根，最高 100.00，最低 100.00");
  const flat = candle(chart, DATES[0]);
  expectEdges(flat.querySelector<HTMLElement>(".weekly-candle__wick")!, 82, 82);
  expect(flat.querySelector<HTMLElement>(".weekly-candle__body")!.style.top).toBe("50%");
});

it("K3 shares date positions across cards and uses only open days for a short week", () => {
  const view = render(<>
    <WeeklyIndexCandles tradingDates={DATES} bars={[MONDAY, WEDNESDAY]} high={120} low={90} />
    <WeeklyIndexCandles tradingDates={DATES} bars={[{ ...MONDAY, tradeDate: DATES[1] }, WEDNESDAY]} high={125} low={85} />
    <WeeklyIndexCandles tradingDates={[DATES[1], DATES[2], DATES[4]]}
      bars={[{ ...MONDAY, tradeDate: DATES[1] }, { ...WEDNESDAY, tradeDate: DATES[4] }]} high={120} low={90} />
  </>);
  const [a, b, short] = view.getAllByRole("img");
  expect(candle(a, DATES[2]).style.left).toBe(candle(b, DATES[2]).style.left);
  expect(candle(a, DATES[1])).toBeNull();
  expect(candle(b, DATES[1]).style.left).toBe("30%");
  expect(126.88 + parseFloat(candle(short, DATES[1]).style.left) * 0.34).toBeCloseTo(132.55, 2);
  expect(126.88 + parseFloat(candle(short, DATES[4]).style.left) * 0.34).toBeCloseTo(155.21, 2);
});

it("K4 uses unrounded prices even when both visible ticks round to 100.00", () => {
  const { getByRole } = render(<WeeklyIndexCandles tradingDates={DATES} high={100.004} low={100.001}
    bars={[{ ...MONDAY, open: 100.002, high: 100.004, low: 100.001, close: 100.003 }]} />);
  const chart = getByRole("img");
  expect(chart).toHaveAccessibleName("当周日线 1 根，最高 100.00，最低 100.00");
  const bar = candle(chart, DATES[0]);
  expectEdges(bar.querySelector<HTMLElement>(".weekly-candle__wick")!, 62, 102);
  expectEdges(bar.querySelector<HTMLElement>(".weekly-candle__body")!, 75 + 1 / 3, 88 + 2 / 3);
});
