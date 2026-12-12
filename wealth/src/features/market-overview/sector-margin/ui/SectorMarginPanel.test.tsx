import { StrictMode } from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { buildStockDetailPath } from "../../../../app/routes/routerState";
import type { SectorMarginResponse } from "../api/sectorMarginApi";
import { SectorMarginPanel } from "./SectorMarginPanel";

const ready: SectorMarginResponse = {
  status: "ready", targetTradeDate: "2026-12-09", dataTradeDate: "2026-12-09", requestId: "fixture",
  industry: {
    financingBuy: [
      { rank: 1, boardCode: "BK1036.DC", boardName: "半导体", amountYuan: 19378206690,
        leadingStockCode: "688256.SH", leadingStockName: "寒武纪" },
      { rank: 2, boardCode: "BK0448.DC", boardName: "通信设备", amountYuan: 8455359299,
        leadingStockCode: "300308.SZ", leadingStockName: null },
    ],
    securitiesLendingSell: [
      { rank: 1, boardCode: "BK0475.DC", boardName: "银行Ⅱ", shares: 4138000,
        leadingStockCode: "601288.SH", leadingStockName: "农业银行" },
    ],
  },
  concept: {
    financingBuy: [
      { rank: 1, boardCode: "BK0891.DC", boardName: "芯片概念", amountYuan: 30554298978,
        leadingStockCode: "688256.SH", leadingStockName: "寒武纪" },
      { rank: 2, boardCode: "BK1173.DC", boardName: "成分股简称缺失示例", amountYuan: 1,
        leadingStockCode: "600000.SH", leadingStockName: null },
    ],
    securitiesLendingSell: [
      { rank: 1, boardCode: "BK0854.DC", boardName: "华为概念", shares: 8528851,
        leadingStockCode: "000725.SZ", leadingStockName: "京东方Ａ" },
    ],
  },
};

function mount() {
  const select = vi.fn();
  const view = render(
    <StrictMode><SectorMarginPanel stockDetailHref={buildStockDetailPath} onStockSelect={select} /></StrictMode>,
  );
  return { ...view, select };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

it("renders the four lists from a single request and opens a stock by its effective code", async () => {
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json(ready));
  const { select } = mount();
  expect(screen.getByRole("status", { name: "正在读取板块两融数据" })).toBeInTheDocument();
  const panel = screen.getByRole("region", { name: "板块两融榜" });
  expect(panel.querySelector("time")).toBeNull();
  expect(await screen.findByText("半导体")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "行业" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("193.78")).toHaveClass("sector-margin-value--financingBuy");
  expect(screen.getByText("413.80")).toHaveClass("sector-margin-value--securitiesLendingSell");
  const industryBuy = within(screen.getByRole("table", { name: "融资买入额" }));
  const industrySell = within(screen.getByRole("table", { name: "融券卖出量" }));
  expect(industryBuy.getByRole("columnheader", { name: "买入第一" })).toBeInTheDocument();
  expect(industrySell.getByRole("columnheader", { name: "卖出第一" })).toBeInTheDocument();
  expect(industryBuy.getByRole("link", { name: "寒武纪" })).toHaveAttribute("href", "/wealth/market/stock/688256.SH");
  const industryLeader = industrySell.getByRole("link", { name: "农业银行" });
  expect(industryLeader).toHaveAttribute("href", "/wealth/market/stock/601288.SH");
  fireEvent.click(industryLeader);
  expect(select).toHaveBeenCalledExactlyOnceWith("601288.SH");
  expect(industryBuy.getByText("—").closest("a")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "概念" }));
  const buy = within(screen.getByRole("table", { name: "融资买入额" }));
  const sell = within(screen.getByRole("table", { name: "融券卖出量" }));
  expect(buy.getByText("305.54")).toHaveClass("sector-margin-value--financingBuy");
  expect(sell.getByText("852.89")).toHaveClass("sector-margin-value--securitiesLendingSell");
  expect(buy.getByText("<0.01")).toBeInTheDocument();
  expect(buy.getByText("—").closest("a")).toBeNull();
  const leader = buy.getByRole("link", { name: "寒武纪" });
  expect(leader).toHaveAttribute("href", "/wealth/market/stock/688256.SH");
  expect(sell.getByRole("link", { name: "京东方Ａ" })).toHaveAttribute("href", "/wealth/market/stock/000725.SZ");
  fireEvent.click(leader);
  expect(select).toHaveBeenNthCalledWith(2, "688256.SH");
  expect(panel.querySelector("time")).toHaveAttribute("datetime", "2026-12-09");
  expect(fetch).toHaveBeenCalledOnce();
  expect(fetch.mock.calls[0]?.[0]).toBe("/api/v1/wealth/market/sector-margin");
});

it("shows the data date on delayed responses and keeps a zero rank list independent", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({
    ...ready, status: "delayed", targetTradeDate: "2026-12-10",
    industry: { ...ready.industry, securitiesLendingSell: [] },
  }));
  mount();
  expect(await screen.findByText("上一交易日数据待更新")).toBeInTheDocument();
  expect(screen.getByText("2026-12-09")).toBeInTheDocument();
  expect(screen.queryByText("2026-12-10")).not.toBeInTheDocument();
  expect(within(screen.getByRole("table", { name: "融券卖出量" })).getByText("当日无上榜板块")).toBeInTheDocument();
  expect(within(screen.getByRole("table", { name: "融资买入额" })).getByText("半导体")).toBeInTheDocument();
});

it("allows a single retry after 503 and shows the empty state without a date", async () => {
  const fetch = vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockResolvedValueOnce(Response.json({
      ...ready, status: "empty", dataTradeDate: null,
      industry: { financingBuy: [], securitiesLendingSell: [] },
      concept: { financingBuy: [], securitiesLendingSell: [] },
    }));
  const { container } = mount();
  expect(await screen.findByRole("alert")).toHaveTextContent("板块两融榜加载失败");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  expect(await screen.findByText("暂无板块两融数据")).toBeInTheDocument();
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  expect(container.querySelector("time")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("cancels a timed-out request and ignores its late response after retry", async () => {
  vi.useFakeTimers();
  let resolveOld!: (response: Response) => void;
  const oldRequest = new Promise<Response>((resolve) => { resolveOld = resolve; });
  const fetch = vi.spyOn(globalThis, "fetch").mockReturnValueOnce(oldRequest)
    .mockResolvedValueOnce(Response.json(ready));
  const { unmount } = mount();
  await act(async () => {});
  const firstSignal = fetch.mock.calls[0]?.[1]?.signal;
  expect(fetch).toHaveBeenCalledOnce();
  await act(async () => { await vi.advanceTimersByTimeAsync(4999); });
  expect(screen.getByRole("status", { name: "正在读取板块两融数据" })).toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(firstSignal?.aborted).toBe(true);
  expect(screen.getByRole("alert")).toHaveTextContent("板块两融榜加载失败");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await act(async () => {});
  await act(async () => {
    resolveOld(Response.json({ ...ready, dataTradeDate: "2026-12-08" }));
  });
  expect(screen.getByText("2026-12-09")).toBeInTheDocument();
  expect(screen.queryByText("2026-12-08")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(2);
  const secondSignal = fetch.mock.calls[1]?.[1]?.signal;
  unmount();
  expect(secondSignal?.aborted).toBe(true);
});
