import { StrictMode } from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_WEALTH_PATH } from "../../app/routes/routerState";
import type { MarketMarginPoint, MarketMarginResponse } from "../../features/market-margin/api/marketMarginApi";
import { MarketMarginPage } from "./MarketMarginPage";

// The response fields, percent units and open left boundary are defined in the LLD §3.
const snapshot: MarketMarginPoint = {
  tradeDate: "2026-12-01",
  financeBalanceYuan: 123450000000,
  securitiesLendingBalanceYuan: 0,
  financeBalanceToFloatMarketCapPct: 1.2,
  marginBalanceToFloatMarketCapPct: 1.25,
  financeBuyToStockTurnoverPct: 9.3,
};
const history: MarketMarginResponse = {
  window: "history",
  status: "partial",
  targetTradeDate: "2026-12-01",
  snapshot,
  rangeStarts: { "3m": "2026-09-01", "1y": "2025-12-01", "3y": "2023-12-01" },
  points: [
    { ...snapshot, tradeDate: "2025-08-08" },
    { ...snapshot, tradeDate: "2026-09-01" },
    { ...snapshot, tradeDate: "2026-11-30", financeBalanceToFloatMarketCapPct: null },
    snapshot,
  ],
  requestId: "history-fixture",
};

function response(data: MarketMarginResponse) {
  return new Response(JSON.stringify(data), { headers: { "content-type": "application/json" } });
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", DEFAULT_WEALTH_PATH);
});

describe("MarketMarginPage", () => {
  it("loads history once, keeps zero, breaks a missing ratio and synchronizes the four charts", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL) => response(history));
    vi.stubGlobal("fetch", fetchMock);
    window.history.replaceState({}, "", "/wealth/exploration/market-margin?metric=lending");
    const { container } = render(<StrictMode><MarketMarginPage search="?metric=lending" /></StrictMode>);

    expect(screen.getByLabelText("正在读取两融数据")).toBeInTheDocument();
    const group = await screen.findByLabelText("五项最新指标");
    expect(screen.getByLabelText("两融数据日期")).toHaveTextContent("2026-12-01");
    expect(Array.from(group.querySelectorAll("dd"), (value) => value.textContent)).toEqual(
      ["1,234.50 亿元", "0.00 亿元", "1.20%", "1.25%", "9.30%"],
    );
    expect(group.querySelector('[data-focused="true"]')).toHaveTextContent("融券余额");
    expect(screen.getByRole("region", { name: "融券余额走势" })).toHaveAttribute("data-focused", "true");
    expect(screen.getByRole("button", { name: "近 3 年" })).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelectorAll(".market-margin-history-chart")).toHaveLength(4);
    const compare = screen.getByRole("region", { name: "余额占流通市值走势" });
    expect(within(compare).getByLabelText("余额占比图例")).toHaveTextContent("融资余额占比两融余额占比");
    expect(compare.querySelector('[data-series="financingShare"]')?.getAttribute("d")?.match(/M/g)).toHaveLength(2);
    expect(compare.querySelector('[data-series="marginShare"]')?.getAttribute("d")?.match(/M/g)).toHaveLength(1);
    expect(container.querySelectorAll(".market-margin-tooltip")).toHaveLength(0);
    const chart = screen.getByRole("group", { name: "融资余额走势，使用左右方向键查看交易日" });
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    const tooltips = Array.from(container.querySelectorAll(".market-margin-tooltip"));
    expect(tooltips).toHaveLength(4);
    expect(tooltips.map((tooltip) => tooltip.querySelector("time")?.dateTime)).toEqual(Array(4).fill("2026-11-30"));
    expect(within(compare).getByText("—")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "融券余额走势" })).getAllByText("0.00 亿元")).toHaveLength(2);

    expect(chart).toHaveTextContent("2025-08");
    fireEvent.click(screen.getByRole("button", { name: "近 1 年" }));
    expect(chart).not.toHaveTextContent("2025-08");
    expect(chart).toHaveTextContent("09-01");
    fireEvent.click(screen.getByRole("button", { name: "近 3 月" }));
    expect(chart).not.toHaveTextContent("09-01");
    expect(container.querySelectorAll(".market-margin-tooltip")).toHaveLength(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain("/api/v1/wealth/market/market-margin?window=history");

    fireEvent.click(screen.getByRole("button", { name: "返回市场总览" }));
    expect(window.location.pathname).toBe(DEFAULT_WEALTH_PATH);
  });

  it("keeps curves when the window has data but no complete snapshot", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => response({
      ...history, status: "partial", snapshot: null,
      points: [{ ...snapshot, financeBuyToStockTurnoverPct: null }],
    })));
    render(<MarketMarginPage search="?metric=unknown" />);
    const date = await screen.findByLabelText("两融数据日期");
    expect(date).toHaveTextContent("数据日期 —");
    expect(date).toHaveTextContent("暂无完整日数据");
    expect(date).not.toHaveTextContent("2026-12-01");
    expect(within(screen.getByLabelText("五项最新指标")).getAllByText("—")).toHaveLength(5);
    expect(screen.getByRole("region", { name: "融资余额走势" })).toHaveAttribute("data-focused", "true");
    expect(screen.getByRole("group", { name: "融资余额走势，使用左右方向键查看交易日" })).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "融资买入占比走势" })).getByText("暂无可用数据")).toBeInTheDocument();
  });

  it("waits for a manual retry after failure", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockImplementationOnce(async () => response(history));
    vi.stubGlobal("fetch", fetchMock);
    render(<MarketMarginPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("两融数据暂不可读取，请重试");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByLabelText("五项最新指标")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("aborts at five seconds, and cancels a pending manual retry on exit", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    const fetchMock = vi.fn((_url: RequestInfo | URL, _init?: RequestInit) => new Promise<Response>(() => {}));
    vi.stubGlobal("fetch", fetchMock);
    const mounted = render(<MarketMarginPage />);
    await act(async () => { await vi.advanceTimersByTimeAsync(4999); });
    expect(screen.getByLabelText("正在读取两融数据")).toBeInTheDocument();
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(screen.getByRole("alert")).toHaveTextContent("两融数据读取超时，请重试");
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await act(async () => { await Promise.resolve(); });
    expect(fetchMock.mock.calls[1][1]?.signal?.aborted).toBe(false);
    mounted.unmount();
    expect(fetchMock.mock.calls[1][1]?.signal?.aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
