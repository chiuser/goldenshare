import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { WealthRouter } from "../../app/routes/WealthRouter";
import { AuthProvider } from "../../features/auth/model/AuthProvider";
import type { WeeklyIndexRow, WeeklyIndexTrendResponse } from "../../features/wealth-exploration/weekly-review/api/weeklyReviewApi";
import { WeeklyReviewPage } from "./WeeklyReviewPage";

const API = "/api/v1/wealth/market/weekly-review/major-index-trend";
const PAGE = "/wealth/exploration/weekly-review";
const DAY = "2026-11-30";
const EMPTY: WeeklyIndexRow = {
  tsCode: "399001.SZ", name: "深证成指", point: null, tradeDate: null, weekChange: null, weekChangePct: null,
  weekQuoteStatus: "NO_DAILY", weekDirection: "UNKNOWN", dailyBars: [], weekHigh: null, weekLow: null, weekAmplitudePct: null,
};
// Source fields and phase transitions follow LLD §3.3 and acceptance case W1.
const PENDING: WeeklyIndexRow = {
  ...EMPTY, tsCode: "000001.SH", name: "上证指数", point: 110, tradeDate: DAY, weekQuoteStatus: "PENDING",
  dailyBars: [{ tradeDate: DAY, open: 100, high: 115, low: 95, close: 110, direction: "UP" }], weekHigh: 115, weekLow: 95,
  weekAmplitudePct: 20,
};
const READY: WeeklyIndexRow = {
  ...PENDING, point: 110.25, weekChange: 12.2022, weekChangePct: 0.34, weekQuoteStatus: "READY", weekDirection: "UP",
};
const OTHER_CODES = ["399006.SZ", "000688.SH", "000300.SH", "000905.SH", "000852.SH", "899050.BJ", "000510.SH", "000016.SH"];

function payload(first: WeeklyIndexRow): WeeklyIndexTrendResponse {
  return {
    weekStartDate: DAY, weekEndDate: "2026-12-06", tradingDates: [DAY, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"],
    rows: [first, EMPTY, ...OTHER_CODES.map((tsCode) => ({ ...EMPTY, tsCode, name: tsCode }))],
  };
}

function json(body: WeeklyIndexTrendResponse, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function deferred<T>() {
  let resolve!: (item: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  window.localStorage.clear();
  window.history.replaceState({}, "", "/wealth/exploration");
});

it("requests once through the authenticated local route and shows the payload's week and index statuses", async () => {
  vi.stubEnv("MODE", "local-dg");
  window.localStorage.setItem("wealth.auth.access-token", "isolated-session");
  window.history.replaceState({}, "", `${PAGE}?tradeDate=2020-01-01`);
  const response = deferred<Response>();
  const fetchMock = vi.fn((_url: string, _init: RequestInit) => response.promise);
  vi.stubGlobal("fetch", fetchMock);
  render(<StrictMode><AuthProvider><WealthRouter /></AuthProvider></StrictMode>);
  expect(screen.getByRole("status", { name: "正在读取主要指数周走势" })).toBeInTheDocument();
  response.resolve(json(payload(PENDING)));
  const card = await screen.findByRole("button", { name: /上证指数 000001.SH/ });
  expect(fetchMock).toHaveBeenCalledOnce();
  expect(fetchMock.mock.calls[0][0]).toBe(API);
  expect(new Headers(fetchMock.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer isolated-session");
  expect(screen.getByText("2026.11.30 – 12.06")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /查看主要指数周涨跌/ })).toHaveClass("selected");
  expect(screen.getByLabelText("Breadcrumb")).toHaveTextContent("财势探查");
  expect(within(card).getByText("110.00")).toBeInTheDocument();
  expect(within(card).getByText("周涨跌待更新")).toBeInTheDocument();
  expect(within(card).getByText("最高：")).toHaveTextContent("最高：115.00");
  expect(within(card).getByText("最低：")).toHaveTextContent("最低：95.00");
  expect(within(card).getByText("振幅：")).toHaveTextContent("振幅：20.00%");
  const unavailable = screen.getByRole("button", { name: /深证成指 399001.SZ/ });
  expect(within(unavailable).getByText("振幅：")).toHaveTextContent("振幅：—");
  expect(within(card).getByRole("img")).toHaveAccessibleName("当周日线 1 根，最高 115.00，最低 95.00");
  expect(screen.getAllByText("暂无日线")).toHaveLength(9);
  expect(screen.queryByText("等待新一周日线")).not.toBeInTheDocument();
});

it("uses weekly values and direction, and opens the correct index details", async () => {
  const bearish = { ...READY, dailyBars: [{ ...READY.dailyBars[0], open: 112, direction: "DOWN" as const }] };
  vi.stubGlobal("fetch", vi.fn(async () => json(payload(bearish))));
  render(<WeeklyReviewPage />);
  const card = await screen.findByRole("button", { name: /上证指数 000001.SH/ });
  expect(within(card).getByText("110.25")).toHaveClass("up");
  expect(within(card).getByText("+0.34%").nextElementSibling).toHaveTextContent("+12.20");
  expect(card.querySelector("[data-candle-date]")).toHaveClass("down");
  expect(within(card).queryByText("周涨跌待更新")).not.toBeInTheDocument();
  fireEvent.click(card);
  expect(window.location.pathname).toBe("/wealth/market/index/000001.SH");
});

it("renders a valid zero amplitude as a percentage", async () => {
  const flat: WeeklyIndexRow = {
    ...PENDING, point: 100, weekHigh: 100, weekLow: 100, weekAmplitudePct: 0,
    dailyBars: [{ tradeDate: DAY, open: 100, high: 100, low: 100, close: 100, direction: "FLAT" }],
  };
  vi.stubGlobal("fetch", vi.fn(async () => json(payload(flat))));
  render(<WeeklyReviewPage />);
  const card = await screen.findByRole("button", { name: /上证指数 000001.SH/ });
  expect(within(card).getByText("振幅：")).toHaveTextContent("振幅：0.00%");
});

it("keeps the confirmed long quote text intact in the same group", async () => {
  // Long quotation in the approved Shenzhen Component Index Figma sample.
  const longQuote = { ...READY, tsCode: "399001.SZ", name: "深证成指", point: 10814.02, weekChange: 557.63, weekChangePct: 5.44 };
  vi.stubGlobal("fetch", vi.fn(async () => json({ ...payload(longQuote), rows: [longQuote] })));
  render(<WeeklyReviewPage />);
  const card = await screen.findByRole("button", { name: /深证成指 399001.SZ/ });
  const point = within(card).getByText("10814.02");
  const percent = within(card).getByText("+5.44%");
  expect(point).toHaveAttribute("data-compact", "true");
  expect(percent.parentElement).toHaveAttribute("data-compact", "true");
  expect(percent.nextElementSibling).toHaveTextContent("+557.63");
  expect(within(card).getByRole("img")).toBeInTheDocument();
});

it("keeps the selected week on a successful empty response", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => json(payload({ ...EMPTY, tsCode: "000001.SH", name: "上证指数" }))));
  render(<WeeklyReviewPage />);
  expect(await screen.findByText("展示周暂无正式指数日线")).toBeInTheDocument();
  expect(screen.getByText("2026.11.30 – 12.06")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("E2 times out while parsing JSON, retries once, and ignores the old response", async () => {
  vi.useFakeTimers();
  const oldJson = deferred<WeeklyIndexTrendResponse>();
  const retryResponse = deferred<Response>();
  const fetchMock = vi.fn((_url: string, _init: RequestInit) => retryResponse.promise)
    .mockResolvedValueOnce({ ok: true, status: 200, json: () => oldJson.promise } as Response);
  vi.stubGlobal("fetch", fetchMock);
  render(<WeeklyReviewPage />);
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.getByRole("alert")).toHaveTextContent("主要指数周走势暂不可读取");
  expect(fetchMock.mock.calls[0][1].signal?.aborted).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  expect(screen.getByRole("status", { name: "正在读取主要指数周走势" })).toBeInTheDocument();
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
    retryResponse.resolve(json(payload(READY)));
  });
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(screen.getByText("110.25")).toBeInTheDocument();
  await act(async () => { oldJson.resolve(payload(PENDING)); });
  expect(screen.getByText("110.25")).toBeInTheDocument();
  expect(screen.queryByText("周涨跌待更新")).not.toBeInTheDocument();
});

it("E3 cancels the active request on exit", async () => {
  const pending = deferred<Response>();
  const fetchMock = vi.fn((_url: string, _init: RequestInit) => pending.promise);
  vi.stubGlobal("fetch", fetchMock);
  const view = render(<WeeklyReviewPage />);
  await act(async () => { await Promise.resolve(); });
  view.unmount();
  expect(fetchMock.mock.calls[0][1].signal?.aborted).toBe(true);
  await act(async () => { pending.resolve(json(payload(READY))); });
  expect(screen.queryByText("110.25")).not.toBeInTheDocument();
});
