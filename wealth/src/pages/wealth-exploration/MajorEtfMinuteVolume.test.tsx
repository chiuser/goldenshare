import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import {
  fetchMajorEtfMinuteVolume,
  type EtfMinuteVolumePoint,
  type MajorEtfMinuteVolumeResponse,
} from "../../features/wealth-exploration/major-etf-monitor/api/majorEtfMinuteVolumeApi";
import { MajorEtfMinuteVolumePanel } from "../../features/wealth-exploration/major-etf-monitor/ui/MajorEtfMinuteVolumePanel";

const API = "/api/v1/wealth/market/major-etf-monitor/minute-volume";
const DATES = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"];

function minuteData(): MajorEtfMinuteVolumeResponse {
  // Synthetic display fixture using the old §12 tooltip values. The 16 codes follow §14.2.
  const sample: EtfMinuteVolumePoint = {
    slotIndex: 233, time: "14:53", amountYuan: 646_464_807.9, multiple: 1.543,
    detailKind: "single", details: [
      { tsCode: "510310.SH", amountYuan: 291_256_495, rollingOnly: false },
      { tsCode: "159915.SZ", amountYuan: 162_536_260.4, rollingOnly: true },
      { tsCode: "512100.SH", amountYuan: 24_262_200, rollingOnly: true },
    ],
  };
  return {
    status: "ready", targetTradeDate: DATES[4],
    instruments: [
      { tsCode: "510310.SH", name: "易方达沪深300ETF" },
      { tsCode: "159915.SZ", name: "易方达创业板ETF" },
      { tsCode: "512100.SH", name: "南方中证1000ETF" },
      ...["510300.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
        "159845.SZ", "560010.SH", "159629.SZ", "159977.SZ", "588000.SH", "588080.SH"]
        .map(tsCode => ({ tsCode, name: null })),
    ],
    days: DATES.map((tradeDate) => ({
      tradeDate, status: "ready", readySlots: 241,
      points: Array.from({ length: 241 }, (_, slotIndex) => {
        if (tradeDate === "2026-12-02" && slotIndex === 233) return sample;
        const at = new Date(Date.UTC(2000, 0, 1, 0, slotIndex + (slotIndex < 121 ? 570 : 660)));
        return {
          slotIndex, time: at.toISOString().slice(11, 16), amountYuan: 100_000_000,
          multiple: slotIndex === 50 ? 21.7 : 1, detailKind: [0, 238, 239, 240].includes(slotIndex) ? "notEvaluated" : "none",
          details: [],
        };
      }),
    })),
  };
}

function json(data = minuteData()) {
  return new Response(JSON.stringify(data));
}

function mountWith(data = minuteData()) {
  const fetcher = vi.fn(async (_url: string, _init: RequestInit) => json(data));
  vi.stubGlobal("fetch", fetcher);
  const view = render(<StrictMode><MajorEtfMinuteVolumePanel /></StrictMode>);
  return { ...view, fetcher };
}

function chart() {
  return screen.getByRole("group", { name: /使用左右方向键选择分钟/ });
}

function selectAt(slotIndex: number, clientY = 340) {
  const target = chart().querySelector(".etf-minute-hit-area")!;
  vi.spyOn(target, "getBoundingClientRect").mockReturnValue({
    x: 30, left: 30, right: 990, width: 960, y: 0, top: 0, bottom: 347, height: 347, toJSON: () => ({}),
  });
  fireEvent.pointerMove(target, { clientX: 30 + slotIndex * 4, clientY });
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("sends only the specified trading day on the existing minute route", async () => {
  const fetcher = vi.fn(async () => Response.json(minuteData()));
  vi.stubGlobal("fetch", fetcher);
  const signal = new AbortController().signal;
  await fetchMajorEtfMinuteVolume(signal, DATES[4]);
  expect(fetcher).toHaveBeenCalledWith(API + "?tradeDate=2026-12-04", expect.objectContaining({ signal }));
});

it("renders the five dates and exact half-hour axis, keeps lunch adjacent, and ends at 15:00", async () => {
  const { fetcher } = mountWith();
  const image = await screen.findByRole("img", { name: /每 30 分钟/ });
  expect(screen.getByText("盘后 · 最近 5 个交易日")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "查看监测名单" })).toHaveTextContent("16 只 ETF");
  const legend = within(screen.getByRole("group", { name: "选择交易日" }));
  expect(legend.getAllByRole("button").map((button) => button.textContent)).toEqual(DATES.map((d) => d.slice(5)));
  expect(image.querySelectorAll("path[data-trade-date]")).toHaveLength(5);
  expect(Array.from(image.querySelectorAll(".etf-minute-axis-label"), (label) => label.textContent).filter((label) => label?.includes(":")))
    .toEqual(["09:30", "10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00"]);
  const axis = Array.from(image.querySelectorAll(".etf-minute-axis-label"), (node) => Number(node.textContent)).filter(Number.isFinite);
  expect(Math.min(...axis)).toBe(0);
  expect(Math.max(...axis)).toBeGreaterThanOrEqual(21.7);
  expect(within(image).getByText("1 倍基准")).toBeInTheDocument();

  selectAt(120);
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-04 11:30");
  fireEvent.keyDown(chart(), { key: "ArrowRight" });
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-04 13:01");
  fireEvent.keyDown(chart(), { key: "End" });
  const close = screen.getByRole("status");
  expect(close).toHaveTextContent("2026-12-04 15:00");
  expect(close).toHaveTextContent("1.00 亿元");
  expect(within(close).queryByText(/未见明显放量/)).not.toBeInTheDocument();
  fireEvent.keyDown(chart(), { key: "Escape" });
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledExactlyOnceWith(API, expect.objectContaining({ signal: expect.any(AbortSignal) }));
});

it("uses the selected point's exact ETF code, name and amount and badges only rolling-only rows", async () => {
  const { fetcher } = mountWith();
  fireEvent.click(await screen.findByRole("button", { name: "2026-12-02" }));
  fireEvent.keyDown(chart(), { key: "End" });
  for (let i = 0; i < 7; i += 1) fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  const tooltip = screen.getByRole("status");
  expect(tooltip).toHaveTextContent("2026-12-02 14:53");
  expect(tooltip).toHaveTextContent("16 只合计成交额");
  expect(tooltip).toHaveTextContent("6.46 亿元");
  const rows = within(tooltip).getAllByRole("row").slice(1);
  expect(rows.map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent))).toEqual([
    ["510310.SH", "易方达沪深300ETF", "2.91"],
    ["159915.SZ", "易方达创业板ETF近 3 分钟放量", "1.63"],
    ["512100.SH", "南方中证1000ETF近 3 分钟放量", "0.24"],
  ]);
  expect(tooltip).not.toHaveTextContent("12.65");
  fireEvent.pointerLeave(chart());
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledOnce();
});

it("selects the closest curve and breaks an exact tie using the selected day or the most recent tied day", async () => {
  const data = minuteData();
  data.days[1].points[120].multiple = 20;
  mountWith(data);
  await screen.findByRole("button", { name: DATES[4] });
  selectAt(120, 69.4); // 20 on the 0–25 axis.
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-01 11:30");
  fireEvent.click(screen.getByRole("button", { name: DATES[0] }));
  selectAt(120);
  expect(screen.getByRole("status")).toHaveTextContent("2026-11-30 11:30");
  fireEvent.click(screen.getByRole("button", { name: DATES[1] }));
  selectAt(120);
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-04 11:30");
});

it("keeps missing dates, breaks gaps, and exposes amounts even when a baseline is absent", async () => {
  const data = minuteData();
  data.days[0].status = "partial";
  data.days[0].points[18] = { slotIndex: 18, time: "09:48", amountYuan: null, multiple: null, detailKind: "notEvaluated", details: [] };
  data.days[1].points.forEach((point) => { point.multiple = null; });
  data.days[4] = { tradeDate: DATES[4], status: "missing", readySlots: 0, points: [] };
  mountWith(data);
  expect(await screen.findByRole("button", { name: "2026-12-04 待齐" })).toBeInTheDocument();
  expect(chart().querySelector('path[data-trade-date="2026-11-30"]')?.getAttribute("d")?.match(/M/g)).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: DATES[1] }));
  fireEvent.keyDown(chart(), { key: "End" });
  expect(screen.getByRole("status")).toHaveTextContent("— 倍");
  expect(screen.getByRole("status")).toHaveTextContent("1.00 亿元");
  fireEvent.click(screen.getByRole("button", { name: "2026-12-04 待齐" }));
  fireEvent.keyDown(chart(), { key: "End" });
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-04 15:00");
  expect(screen.getByRole("status")).toHaveTextContent("— 亿元");
});

it("shows no baseline separately from empty data, and labels a contribution using the supplied name placeholder", async () => {
  const data = minuteData();
  data.days.forEach((day) => day.points.forEach((point) => { point.multiple = null; }));
  data.days[4].points[100] = { slotIndex: 100, time: "11:10", amountYuan: 1e8, multiple: null,
    detailKind: "contribution", details: [{ tsCode: "510300.SH", rollingOnly: false, amountYuan: 25_000_000 }] };
  const view = mountWith(data);
  expect(await screen.findByText("暂无可比基准")).toBeInTheDocument();
  expect(chart().querySelector(".etf-minute-peak")).toBeNull();
  selectAt(100);
  const table = screen.getByRole("table", { name: "主要成交额贡献" });
  expect(within(table).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["510300.SH", "—", "0.25"]);
  expect(within(table).queryByText("近 3 分钟放量")).not.toBeInTheDocument();
  view.unmount();
  mountWith({ ...data, status: "empty", days: [] });
  expect(await screen.findByText("暂无可用的盘后分钟数据")).toBeInTheDocument();
});

it("times out on reading the body, retries independently and discards the obsolete response", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  let finishBody!: (data: MajorEtfMinuteVolumeResponse) => void;
  const body = new Promise<MajorEtfMinuteVolumeResponse>((resolve) => { finishBody = resolve; });
  const fetcher = vi.fn<(_url: string, _init: RequestInit) => Promise<Response>>()
    .mockResolvedValueOnce({ ok: true, json: () => body } as Response)
    .mockImplementationOnce(async () => json())
    .mockImplementationOnce(() => new Promise(() => {}));
  vi.stubGlobal("fetch", fetcher);
  const { unmount } = render(<MajorEtfMinuteVolumePanel />);
  expect(screen.getByText("正在读取盘后分钟数据…")).toBeInTheDocument();
  await act(async () => {});
  await act(async () => { vi.advanceTimersByTime(5000); });
  expect(screen.getByRole("alert")).toHaveTextContent("成交额异动监测暂不可读取");
  expect(fetcher.mock.calls[0][1].signal?.aborted).toBe(true);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "重试" })); });
  expect(chart()).toBeInTheDocument();
  await act(async () => { finishBody({ ...minuteData(), status: "empty" }); });
  expect(chart()).toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(2);
  unmount();
  const leaving = render(<MajorEtfMinuteVolumePanel />);
  await act(async () => {});
  leaving.unmount();
  expect(fetcher.mock.calls[2][1].signal?.aborted).toBe(true);
});

it("recovers from a 503 with one new minute request", async () => {
  const fetcher = vi.fn<(_url: string, _init: RequestInit) => Promise<Response>>()
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockImplementationOnce(async () => json());
  vi.stubGlobal("fetch", fetcher);
  render(<MajorEtfMinuteVolumePanel />);
  expect(await screen.findByRole("alert")).toHaveTextContent("成交额异动监测暂不可读取");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  expect(await screen.findByRole("button", { name: DATES[4], pressed: true })).toBeInTheDocument();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([API, API]);
});

it("keeps the current five days across 20:00 and focus, then reads the new target on a page reload", async () => {
  vi.setSystemTime(new Date("2026-12-04T19:59:00+08:00"));
  const data = minuteData();
  const fetcher = vi.fn()
    .mockImplementationOnce(async () => json({ ...data, targetTradeDate: DATES[3], days: data.days.slice(0, 4) }))
    .mockImplementationOnce(async () => json(data));
  vi.stubGlobal("fetch", fetcher);
  const view = render(<MajorEtfMinuteVolumePanel />);
  expect(await screen.findByRole("button", { name: DATES[3], pressed: true })).toBeInTheDocument();
  vi.setSystemTime(new Date("2026-12-04T20:01:00+08:00"));
  await act(async () => { fireEvent.focus(window); });
  expect(screen.queryByRole("button", { name: DATES[4] })).not.toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(1);
  view.unmount();
  render(<MajorEtfMinuteVolumePanel />);
  expect(await screen.findByRole("button", { name: DATES[4], pressed: true })).toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("opens the returned roster, picks the earliest tied peak and switches highlights without a request", async () => {
  const data = minuteData();
  data.days[4].points[0].multiple = 21.7;
  data.days[4].points[240].multiple = 21.7;
  const fetcher = vi.fn(async () => json(data));
  vi.stubGlobal("fetch", fetcher);
  render(<MajorEtfMinuteVolumePanel reviewDate={DATES[4]} indexCount={7} />);
  const button = await screen.findByRole("button", { name: "查看监测名单" });
  expect(button).toHaveTextContent("16 只 ETF · 7 个指数");
  fireEvent.pointerEnter(button);
  const list = screen.getByRole("tooltip");
  expect(within(list).getAllByRole("listitem")).toHaveLength(16);
  for (const code of ["510180", "588080"]) expect(list).toHaveTextContent(code);
  fireEvent.keyDown(button, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).toBeNull();
  const label = chart().querySelector(".etf-minute-peak")!;
  expect(label).toHaveTextContent("09:30 21.70×");
  fireEvent.pointerEnter(label);
  expect(screen.getByRole("status")).toHaveTextContent("2026-12-04 09:30");
  fireEvent.click(screen.getByRole("button", { name: DATES[2] }));
  expect(chart().querySelector(".etf-minute-peak")).toHaveTextContent("10:20 21.70×");
  expect(screen.getByText("复盘至 2026-12-04 · 5 个交易日")).toBeInTheDocument();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("aborts obsolete windows, ignores late success and failure, and retries only the current date", async () => {
  let succeed!: (value: Response) => void;
  let fail!: (reason: Error) => void;
  const fetcher = vi.fn<(_url: string, _init: RequestInit) => Promise<Response>>()
    .mockImplementationOnce(() => new Promise(resolve => { succeed = resolve; }))
    .mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }))
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockImplementation(async () => json());
  vi.stubGlobal("fetch", fetcher);
  const view = render(<MajorEtfMinuteVolumePanel reviewDate={DATES[2]} />);
  await act(async () => {});
  await act(async () => view.rerender(<MajorEtfMinuteVolumePanel reviewDate={DATES[3]} />));
  view.rerender(<MajorEtfMinuteVolumePanel reviewDate={DATES[4]} />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(fetcher.mock.calls.slice(0, 2).map(([, init]) => init.signal?.aborted)).toEqual([true, true]);
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await screen.findByRole("button", { name: DATES[4], pressed: true });
  fireEvent.click(screen.getByRole("button", { name: DATES[0] }));
  selectAt(100);
  await act(async () => {
    succeed(json({ ...minuteData(), status: "empty", days: [] }));
    fail(new Error("obsolete request"));
  });
  expect(screen.getByRole("status")).toHaveTextContent("2026-11-30 11:10");
  view.rerender(<MajorEtfMinuteVolumePanel />);
  expect(screen.queryByRole("button", { name: DATES[0] })).toBeNull();
  expect(await screen.findByRole("button", { name: DATES[4], pressed: true })).toBeInTheDocument();
  expect(screen.queryByRole("status")).toBeNull();
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    API + "?tradeDate=2026-12-02", API + "?tradeDate=2026-12-03",
    API + "?tradeDate=2026-12-04", API + "?tradeDate=2026-12-04", API,
  ]);
});
