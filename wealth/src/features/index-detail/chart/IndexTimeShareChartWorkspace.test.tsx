import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { IndexDetailRequestScheduler } from "../api/indexDetailRequestScheduler";
import { openingQuote } from "../testing/indexTimeShareFixture";
import { IndexTimeShareChartWorkspace } from "./IndexTimeShareChartWorkspace";

// Prod §6. Flat after 09:30, with a known five-day total of zero. Use the two sessions
// directly, independently of the production grid. There is no official 13:00 bar.
const times = [...Array.from({ length: 121 }, (_, i) => 570 + i), ...Array.from({ length: 120 }, (_, i) => 781 + i)]
  .map(n => new Date(n * 60000).toISOString().slice(11, 19));
const points = times.map((time, i) => ({ ...openingQuote.points[0], time, volume_direction: i ? "FLAT" : "DOWN" }));
const closed = { ...openingQuote, session: "closed", settlement: "verified",
  expected_through: "15:00:00", last_minute: "15:00:00", volume_base_ready: false, points };
const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("replaces an empty cache, tail and internal gap, and waits for the missing close but not a zero total", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-24T15:00:10+08:00"));
  const states = [
    { ...closed, settlement: "pending" },
    { ...closed, last_minute: null, pre_close: null, points: [], coverage: "waiting",
      missing_times: times, settlement: "pending" },
    { ...closed, last_minute: "14:59:00", coverage: "partial", settlement: "pending",
      points: points.slice(0, -1).filter(p => p.time !== "10:05:00"), missing_times: ["10:05:00", "15:00:00"] },
    { ...closed, pre_close: null, base_pending: true, points: points.map((p, i) =>
      ({ ...p, change: null, change_pct: null, volume_direction: i ? "FLAT" : null })) },
    closed,
  ];
  const send = vi.fn<typeof fetch>().mockImplementation(async () => Response.json({
    ...states.shift(), as_of: "2026-12-24T15:00:" + new Date().getUTCSeconds() + "+08:00",
  }));
  vi.stubGlobal("fetch", send);
  render(<IndexTimeShareChartWorkspace tsCode="000001.SH" name="上证指数" requests={new IndexDetailRequestScheduler()} />);
  expect(screen.getByRole("status")).toHaveTextContent("正在加载");
  await advance(0);
  expect(screen.getByRole("status")).toHaveTextContent("核对中");
  await advance(5000);
  expect(screen.getByRole("status")).toHaveTextContent("等待当日分钟数据");
  expect(screen.queryByRole("img")).toBeNull();
  await advance(5000);
  expect(screen.getByRole("status")).toHaveTextContent("已到数据中缺 1 个分钟 · 等待 15:00");
  expect(screen.getByText("截至 14:59:00")).toBeInTheDocument();
  await advance(5000);
  expect(screen.getByRole("status")).toHaveTextContent("等待基准数据");
  expect(screen.getByText("截至 15:00:00")).toBeInTheDocument();
  await advance(15000);
  expect(send).toHaveBeenCalledTimes(5);
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByText(/昨收.*3578.63/)).toBeInTheDocument();
  expect(screen.getByText("量比")).toHaveTextContent("—");
});
