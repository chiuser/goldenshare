import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import type { MajorEtfCostResponse } from "../../features/wealth-exploration/major-etf-monitor/api/majorEtfCostApi";
import type { MajorEtfMonitorResponse } from "../../features/wealth-exploration/major-etf-monitor/api/majorEtfMonitorApi";
import { prepareCostFunds, summarizeCost } from "../../features/wealth-exploration/major-etf-monitor/model/majorEtfCost";
import { useMajorEtfMonitor } from "../../features/wealth-exploration/major-etf-monitor/model/useMajorEtfMonitor";
import { MajorEtfMonitor } from "../../features/wealth-exploration/major-etf-monitor/ui/MajorEtfMonitor";

const url = "/api/v1/wealth/market/major-etf-monitor";
const dates = ["2026-12-16", "2026-12-17"];
const tradeDate = dates[1];
const starts = { oneMonthStartDate: "2026-11-17", threeMonthStartDate: "2026-09-17",
  sixMonthStartDate: "2026-06-17", oneYearStartDate: "2025-12-17" };
const periods = { fiveTradeDayNetSubscriptionAmountYuan: null, twentyTradeDayNetSubscriptionAmountYuan: null };

// LLD §18.2 projected to three rows. An earlier share-only date deliberately offsets the arrays.
const monitor: MajorEtfMonitorResponse = {
  ...starts, status: "ready", watchlistCount: 3, tradeDate,
  trend: dates.map(tradeDate => ({ tradeDate, amountYuan: 1000 })),
  quotes: ["588080.SH", "510180.SH", "512500.SH"].map((tsCode, i) => ({
    tsCode, name: ["科创50ETF", "上证180ETF", "华夏中证500ETF"][i], closePrice: 5.25, amountYuan: 500,
    priceChangePct: 0, netSubscriptionAmountYuan: null, netSubscriptionMissingReason: "navUnavailable",
    shareDetail: {
      ...periods, indexName: ["科创50", "上证180", "中证500"][i], totalShares: 10, shareChange: 0, fundSizeYuan: null,
      trend: ["2026-12-15", ...dates].map((tradeDate, j) => ({
        tradeDate, shareChange: [[1, 1, 1], [1, 1, 0], [-1, 1, -1]][i][j],
        totalShares: [[8, 9, 10], [9, 10, 10], [10, 11, 10]][i][j],
        netSubscriptionAmountYuan: null, fundSizeYuan: null, netSubscriptionMissingReason: "navUnavailable",
      })),
    },
  })),
  netSubscription: { ...starts, status: "ready", shareTradeDate: tradeDate, trend: [], latest: null,
    indexGroups: [], concentration: {} },
};
const cost: MajorEtfCostResponse = {
  dates, tradeDate, funds: [
    { tsCode: "512500.SH", days: [
      { closePrice: 4, bursts: [{ amountYuan: 320, volume: 80 }, { amountYuan: 20, volume: 10 }] },
      { closePrice: 5.25, bursts: [{ amountYuan: 80, volume: 10 }] },
    ] },
    { tsCode: "510180.SH", days: [{ closePrice: null, bursts: [] },
      { closePrice: 5.25, bursts: [{ amountYuan: 105, volume: 20 }] }] },
    { tsCode: "588080.SH", days: [{ closePrice: null, bursts: null }, { closePrice: null, bursts: null }] },
  ],
};

const button = (name: string) => screen.getByRole("button", { name });
const table = () => within(screen.getByRole("table", { name: "主要ETF（国家队）成本估算" }));
const values = () => Array.from(screen.getByRole("group", { name: "放量成交成本估算" })
  .querySelectorAll("dd"), node => node.textContent);

async function mount(fetchCost = async (_signal: AbortSignal) => Response.json(cost), data = monitor) {
  const request = vi.fn((path: string, init: RequestInit) =>
    path === url ? Promise.resolve(Response.json(data)) : fetchCost(init.signal!));
  vi.stubGlobal("fetch", request);
  function TestMonitor() {
    return <MajorEtfMonitor monitor={useMajorEtfMonitor()} reviewDate={null} onReview={vi.fn()} />;
  }
  render(<TestMonitor />);
  await screen.findByRole("button", { name: "成本估算" });
  expect(request).toHaveBeenCalledTimes(1);
  return request;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("uses weighted minute prices, rebases on the same dates and does not fetch while switching or sliding", async () => {
  const request = await mount();
  fireEvent.click(button("成本估算"));
  await screen.findByText("3 分钟 / 2 天");
  expect(request.mock.calls[1][0]).toBe(url + "/cost?tradeDate=2026-12-17");
  // Sorted prices 2,4,8 carry 10,80,10 shares. Boundaries land exactly at 10 and 90 shares.
  expect(values()).toEqual(["4.200", "2.000 – 4.000", "+25.00%", "3 分钟 / 2 天"]);
  expect(table().getAllByRole("columnheader")).toHaveLength(8);
  expect(table().getAllByRole("row")[1]).toHaveTextContent("510180.SH");
  expect(table().getAllByRole("row")[1]).toHaveTextContent("0.00%");
  fireEvent.click(button("偏离率"));
  expect(table().getAllByRole("row")[1]).toHaveTextContent("512500.SH");
  expect(table().getAllByRole("row")[3]).toHaveTextContent("588080.SH");
  fireEvent.click(button("份额净增加日"));
  expect(values()).toEqual(["3.778", "2.000 – 4.000", "+38.97%", "2 分钟 / 1 天"]);
  expect(document.querySelectorAll(".etf-cost-dot")).toHaveLength(1);
  fireEvent.click(button("全部爆量分钟"));
  fireEvent.keyDown(screen.getByRole("slider", { name: "结束日" }), { key: "Home" });
  expect(values()).toEqual(["3.778", "2.000 – 4.000", "+38.97%", "2 分钟 / 1 天"]);
  expect(screen.getByRole("slider", { name: "结束日" })).toHaveAttribute("aria-valuetext", dates[0]);
  fireEvent.click(button("510180.SH"));
  expect(values()).toEqual(["—", "—", "—", "0 分钟 / 0 天"]);
  expect(document.querySelector(".etf-cost-mean")).toBeNull();
  fireEvent.click(button("行情"));
  fireEvent.click(button("成本估算"));
  expect(screen.getByRole("slider", { name: "结束日" })).toHaveAttribute("aria-valuetext", dates[0]);
  fireEvent.keyDown(screen.getByRole("slider", { name: "结束日" }), { key: "End" });
  expect(values()).toEqual(["5.250", "—", "0.00%", "1 分钟 / 1 天"]);
  expect(document.querySelector(".etf-cost-band")).toBeNull();
  expect(document.querySelector(".etf-cost-mean")).toBeInTheDocument();
  fireEvent.click(button("588080.SH"));
  expect(values()).toEqual(["—", "—", "—", "—"]);
  expect(table().getByText("缺 2 天")).toBeInTheDocument();
  fireEvent.focus(table().getByText("缺 2 天"));
  expect(table().getByRole("tooltip")).toHaveTextContent("分钟数据不足");
  expect(table().getByRole("tooltip")).not.toHaveTextContent("0 个爆量分钟");
  expect(screen.getByRole("img").innerHTML).not.toMatch(/NaN|Infinity/);
  expect(request).toHaveBeenCalledTimes(2);
});

it("uses the previous trading day's delta even without NAV and marks unknown shares without losing valid days", () => {
  const quotes = structuredClone(monitor.quotes);
  Object.assign(quotes[2].shareDetail!.trend[1], { shareChange: null, netSubscriptionMissingReason: "shareUnitChange" });
  quotes[2].shareDetail!.trend[2].shareChange = 20;
  quotes[2].shareDetail!.trend[2].totalShares = 31;
  quotes[2].closePrice = null;
  const filtered = summarizeCost(prepareCostFunds(cost, { ...monitor, quotes }, true), { start: 0, end: 1 });
  expect(filtered[0]).toMatchObject({ gaps: [{ tradeDate: dates[0], reason: "unit", minutes: 2 }],
    average: 8, deviation: null, minutes: 1, lower: null, upper: null });
  expect(filtered[0].days[0].amount).toBeNull();
  expect(filtered[1]).toMatchObject({ minutes: 0, amount: 0, gaps: [] });
  expect(filtered[2]).toMatchObject({ minutes: null, amount: null, gaps: [{ reason: "minutes" }, { reason: "minutes" }] });
});

it("does not use a pre-year share increase when the cost window starts earlier", () => {
  const source = { ...monitor, netSubscription: { ...monitor.netSubscription, oneYearStartDate: dates[1] } };
  const funds = prepareCostFunds(cost, source, true);
  expect(funds[0].points[0].bursts).toBeNull();
  expect(funds[0].points[1].bursts).toEqual([]);
  expect(prepareCostFunds(cost, source, false)[0].points[0].bursts).toEqual(cost.funds[0].days[0].bursts);
});

it("keeps the unfiltered view available during a share outage and handles retry, timeout and late responses", async () => {
  const data = { ...monitor, quotes: monitor.quotes.map(quote => ({ ...quote, shareDetail: null })),
    netSubscription: { ...monitor.netSubscription, status: "unavailable" as const, shareTradeDate: null } };
  let finish!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => { finish = resolve; });
  const request = await mount(vi.fn().mockResolvedValueOnce(new Response(null, { status: 503 }))
    .mockReturnValueOnce(pending).mockResolvedValueOnce(Response.json(cost)), data);
  fireEvent.click(button("成本估算"));
  await screen.findByText("成本估算暂不可读取");
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(within(screen.getByRole("alert", { name: "" })).getByText("重试")); });
  expect(screen.getByText("正在读取放量分钟…")).toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(screen.getByText("成本估算请求超时")).toBeInTheDocument();
  expect(request.mock.calls[2][1].signal!.aborted).toBe(true);
  vi.useRealTimers();
  fireEvent.click(button("重试"));
  await screen.findByText("3 分钟 / 2 天");
  await act(async () => { finish(Response.json({ ...cost, dates: [], funds: [] })); });
  expect(values()[0]).toBe("4.200");
  fireEvent.click(button("份额净增加日"));
  expect(values()).toEqual(["—", "—", "—", "—"]);
  expect(table().queryByText("待更新")).toBeNull();
  fireEvent.focus(within(button("512500.SH").closest("tr")!).getByText("缺 2 天"));
  expect(table().getByRole("tooltip")).toHaveTextContent("份额数据不可用");
  expect(request.mock.calls.filter(([path]) => path === url)).toHaveLength(1);
});

it("labels only bursts after the share cutoff as pending and clears the hint outside the window", async () => {
  const data = structuredClone(monitor);
  data.netSubscription.shareTradeDate = dates[0];
  data.quotes.forEach(quote => quote.shareDetail!.trend.pop());
  // No burst on the pending day is a known zero. The default nulls represent missing minutes.
  const history = structuredClone(cost);
  history.funds[2].days.forEach(day => { day.bursts = []; });
  const request = await mount(async () => Response.json(history), data);
  fireEvent.click(button("成本估算"));
  await screen.findByText("3 分钟 / 2 天");
  expect(screen.getByText(/行情日.*2026-12-17/)).toBeInTheDocument();
  expect(screen.getByText(/份额数据日.*2026-12-16/)).toBeInTheDocument();
  fireEvent.click(button("份额净增加日"));
  expect(screen.getByText(/12-17 份额待更新.*影响 2 只 ETF/)).toBeInTheDocument();
  expect(within(button("588080.SH").closest("tr")!).queryByText("待更新")).toBeNull();
  expect(table().getAllByText("待更新")).toHaveLength(2);
  const badge = within(button("512500.SH").closest("tr")!).getByText("待更新");
  fireEvent.pointerEnter(badge);
  expect(table().getByRole("tooltip")).toHaveTextContent("12-17 · 1 个爆量分钟暂未计入");
  expect(table().getByRole("tooltip")).toHaveTextContent("已确认的 2 个爆量分钟");
  fireEvent.pointerLeave(badge);
  expect(table().queryByRole("tooltip")).toBeNull();
  expect(document.querySelector(".etf-cost-volume")).toHaveTextContent("可用日合计");
  expect(values()).toEqual(["3.778", "2.000 – 4.000", "+38.97%", "2 分钟 / 1 天"]);
  fireEvent.keyDown(screen.getByRole("slider", { name: "结束日" }), { key: "Home" });
  expect(table().queryByText("待更新")).toBeNull();
  fireEvent.keyDown(screen.getByRole("slider", { name: "结束日" }), { key: "End" });
  fireEvent.click(button("全部爆量分钟"));
  expect(values()[0]).toBe("4.200");
  expect(table().queryByText("待更新")).toBeNull();
  expect(request).toHaveBeenCalledTimes(2);
});

it("explains one absent share count affecting consecutive trading days and preserves selection on sort", async () => {
  // _SHARE_SQL joins each current and previous open day independently. The 17th still has its own shares.
  const data = structuredClone(monitor);
  const trend = data.quotes[2].shareDetail!.trend;
  trend[1].totalShares = null;
  for (const point of trend.slice(1)) {
    point.shareChange = null;
    point.netSubscriptionMissingReason = "shareUnavailable";
  }
  const history = structuredClone(cost);
  history.funds[2].days.forEach(day => { day.bursts = []; });
  const request = await mount(async () => Response.json(history), data);
  fireEvent.click(button("成本估算"));
  await screen.findByText("3 分钟 / 2 天");
  fireEvent.click(button("份额净增加日"));
  expect(screen.getByText(/历史份额缺失.*影响 1 只 ETF/)).toBeInTheDocument();
  expect(values()).toEqual(["—", "—", "—", "—"]);
  expect(document.querySelectorAll(".etf-cost-dot")).toHaveLength(0);
  expect(document.querySelector(".etf-cost-plot path")).toBeInTheDocument();
  const badge = table().getByText("缺 2 天");
  fireEvent.focus(badge);
  expect(table().getByRole("tooltip")).toHaveTextContent("12-16、12-17 · 共 3 个爆量分钟未计入");
  expect(table().getByRole("tooltip")).toHaveTextContent("12-16 份额缺失，无法判断当日及下一交易日的增减");
  fireEvent.keyDown(badge, { key: "Escape" });
  expect(table().queryByRole("tooltip")).toBeNull();
  fireEvent.click(button("偏离率"));
  fireEvent.click(button("510180.SH"));
  expect(document.querySelector(".etf-cost-chart .etf-cost-foot")).toHaveTextContent("无法识别买方");
  fireEvent.click(badge);
  expect(button("512500.SH")).toHaveAttribute("aria-pressed", "true");
  fireEvent.keyDown(screen.getByRole("slider", { name: "开始日" }), { key: "End" });
  fireEvent.pointerEnter(table().getByText("缺 1 天"));
  expect(table().getByRole("tooltip")).toHaveTextContent("12-17 · 1 个爆量分钟未计入");
  expect(table().getByRole("tooltip")).toHaveTextContent("12-16 份额缺失");
  expect(request).toHaveBeenCalledTimes(2);
});

it("counts an ETF once when an earlier gap and a pending day coexist, and excludes known non-increases", async () => {
  const data = structuredClone(monitor);
  data.netSubscription.shareTradeDate = dates[0];
  data.quotes.forEach(quote => quote.shareDetail!.trend.pop());
  Object.assign(data.quotes[2].shareDetail!.trend[1],
    { totalShares: null, shareChange: null, netSubscriptionMissingReason: "shareUnavailable" });
  data.quotes[0].shareDetail!.trend[1].shareChange = 0;
  const history = structuredClone(cost);
  history.funds[2].days[1].bursts = [];
  await mount(async () => Response.json(history), data);
  fireEvent.click(button("成本估算"));
  await screen.findByText("3 分钟 / 2 天");
  fireEvent.click(button("份额净增加日"));
  expect(screen.getByText(/12-17 份额待更新，另有缺数.*影响 2 只 ETF/)).toBeInTheDocument();
  expect(button("588080.SH").closest("tr")!.lastElementChild).toHaveTextContent(/^0$/);
  fireEvent.pointerEnter(table().getByText("缺 1 天"));
  expect(table().getByRole("tooltip")).toHaveTextContent("12-16 · 2 个爆量分钟未计入");
  expect(table().getByRole("tooltip")).toHaveTextContent("12-17 · 1 个爆量分钟暂未计入");
  expect(document.querySelector(".etf-cost-chart .etf-cost-foot")).toHaveTextContent("12-17 份额待更新，另缺 1 天");
});
