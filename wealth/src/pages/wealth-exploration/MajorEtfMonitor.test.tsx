import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import type { MajorEtfMonitorResponse, NetSubscriptionDay } from "../../features/wealth-exploration/major-etf-monitor/api/majorEtfMonitorApi";
import { EtfActivityPage } from "./EtfActivityPage";

const MARKET_API = "/api/v1/wealth/market/etf-activity";
const MAJOR_API = "/api/v1/wealth/market/major-etf-monitor";
const MINUTE_API = `${MAJOR_API}/minute-volume`;
const TREND = "主要ETF（国家队）成交额趋势";
const QUOTES = "主要ETF（国家队）行情";
const HEADERS = ["ETF 代码", "ETF 名称", "现价（元）", "涨跌幅", "成交额（亿元）", "净申购额（估算，亿元）"];
const CODES = [
  "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
  "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH", "588080.SH",
];
const EMPTY_DATES = { oneMonthStartDate: null, threeMonthStartDate: null, sixMonthStartDate: null, oneYearStartDate: null };
const EMPTY: MajorEtfMonitorResponse = {
  status: "empty", tradeDate: null, watchlistCount: 16, ...EMPTY_DATES, trend: [], quotes: [],
  netSubscription: { status: "empty", shareTradeDate: null, ...EMPTY_DATES, trend: [], latest: null },
};
// Sparse display samples follow the four-window contract in LLD §14.2. The
// historic daily values originate in §8. Coverage and added dates are synthetic.
const LATEST = {
  tradeDate: "2026-11-30", netSubscriptionAmountYuan: -14_332_370_320,
  amountCoverageCount: 16, shareChangeCoverageCount: 16, subscriptionCount: 3, redemptionCount: 13, unchangedCount: 0,
};
const HISTORICAL = {
  ...LATEST, tradeDate: "2026-10-29", netSubscriptionAmountYuan: 10_880_000_000,
  subscriptionCount: 6, redemptionCount: 10,
};
// Deliberate display-only counterexample for a true zero versus a missing amount.
const ZERO = {
  ...LATEST, tradeDate: "2026-11-27", netSubscriptionAmountYuan: 0,
  subscriptionCount: 0, redemptionCount: 0, unchangedCount: 16,
};
function trendDay(day: NetSubscriptionDay, one: number | null, three: number | null, six: number | null, year: number | null) {
  return {
    ...day, oneMonthCumulativeNetSubscriptionAmountYuan: one, threeMonthCumulativeNetSubscriptionAmountYuan: three,
    sixMonthCumulativeNetSubscriptionAmountYuan: six, oneYearCumulativeNetSubscriptionAmountYuan: year,
  };
}
const MISSING_RECENT = {
  fiveTradeDayNetSubscriptionAmountYuan: null, fiveTradeDayCoverageCount: 4,
  twentyTradeDayNetSubscriptionAmountYuan: null, twentyTradeDayCoverageCount: 19,
};
const READY: MajorEtfMonitorResponse = {
  status: "ready", tradeDate: "2026-11-26", watchlistCount: 16,
  oneMonthStartDate: "2026-10-26", threeMonthStartDate: "2026-08-26",
  sixMonthStartDate: "2026-05-26", oneYearStartDate: "2025-11-26",
  trend: [
    { tradeDate: "2025-12-02", amountYuan: 60_000_000_000 },
    { tradeDate: "2026-06-01", amountYuan: 71_000_000_000 },
    { tradeDate: "2026-08-26", amountYuan: 109_000_000_000 },
    { tradeDate: "2026-10-26", amountYuan: 0 },
    { tradeDate: "2026-11-24", amountYuan: null },
    { tradeDate: "2026-11-25", amountYuan: 20_000_000_000 },
    { tradeDate: "2026-11-26", amountYuan: 44_382_245_742.60 },
  ],
  quotes: CODES.map((tsCode, index) => ({
    tsCode,
    name: ["华泰柏瑞沪深300ETF", "易方达沪深300ETF", "华夏沪深300ETF"][index] ?? null,
    closePrice: index === 3 ? null : 3.959,
    priceChangePct: index === 3 ? null : ([-0.28, 1.23, -0.001][index] ?? 0),
    amountYuan: index === 3 ? null : 3_419_450_769,
    netSubscriptionAmountYuan: [-8_273_750_400, 100_000_000, 0, -1, 1][index] ?? -100_000_000,
    netSubscriptionMissingReason: null,
  })),
  netSubscription: {
    status: "ready", shareTradeDate: "2026-11-30",
    oneMonthStartDate: "2026-10-30", threeMonthStartDate: "2026-08-30",
    sixMonthStartDate: "2026-05-30", oneYearStartDate: "2025-11-30",
    trend: [
      trendDay({ ...LATEST, tradeDate: "2025-12-02", netSubscriptionAmountYuan: -30_000_000_000 }, null, null, null, -30_000_000_000),
      trendDay({ ...LATEST, tradeDate: "2026-06-01", netSubscriptionAmountYuan: 5_000_000_000 }, null, null, 5_000_000_000, -25_000_000_000),
      trendDay(HISTORICAL, null, 10_880_000_000, 15_880_000_000, -14_120_000_000),
      trendDay(ZERO, 0, 10_880_000_000, 15_880_000_000, -14_120_000_000),
      trendDay(LATEST, -14_332_370_320, -3_452_370_320, 1_547_629_680, -28_452_370_320),
    ],
    latest: {
      ...LATEST, fiveTradeDayNetSubscriptionAmountYuan: 68_002_639_790, fiveTradeDayCoverageCount: 5,
      twentyTradeDayNetSubscriptionAmountYuan: 308_693_445_440, twentyTradeDayCoverageCount: 20,
    },
  },
};
const MARKET = {
  tradeDate: "2026-11-26", previousTradeDate: "2026-11-25", oneMonthStartDate: "2026-10-26",
  trend: [{ tradeDate: "2026-11-26", amountYuan: 180_000_000_000, ma5Yuan: 175_000_000_000, ma20Yuan: 170_000_000_000 }],
  ranking: { status: "empty", error: null, rows: [] },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => { resolve = done; });
  return { promise, resolve };
}

function useFetchFixture(majorRequest: (init: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn((url: string, init: RequestInit) => {
    if (url === MAJOR_API) return majorRequest(init);
    if (url === MINUTE_API) return Promise.resolve(json({ status: "empty", targetTradeDate: null, instruments: [], days: [] }));
    expect(url).toBe(MARKET_API);
    return Promise.resolve(json(MARKET));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function panel(title: string) {
  return within(screen.getByRole("region", { name: title }));
}

function chart() {
  return panel(TREND).getByRole("group", { name: /主要ETF 成交额趋势图/ });
}

function netChart() {
  return panel(TREND).getByRole("group", { name: /主要ETF 净申购额趋势图/ });
}

function range(name: string) {
  return panel(TREND).getByRole("button", { name });
}

function assertHeaders() {
  expect(panel(QUOTES).getAllByRole("columnheader")).toHaveLength(6);
  for (const name of HEADERS) expect(panel(QUOTES).getByRole("columnheader", { name })).toBeInTheDocument();
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("renders six fields and switches both monitor charts without moving the table or requesting again", async () => {
  const fetchMock = useFetchFixture(async () => json(READY));
  render(<EtfActivityPage />);
  await panel(QUOTES).findByText(CODES[15]);
  assertHeaders();
  const body = panel(QUOTES).getByRole("region", { name: "主要ETF 行情表体" });
  const rows = within(body).getAllByRole("row").slice(1);
  expect(rows.map((row) => within(row).getAllByRole("cell")[0].textContent)).toEqual(CODES);
  expect(within(rows[0]).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
    "510300.SH", "华泰柏瑞沪深300ETF", "3.959", "−0.28%", "34.19", "−82.74",
  ]);
  expect(within(rows[0]).getByText("−0.28%")).toHaveClass("down");
  expect(within(rows[1]).getByText("+1.23%")).toHaveClass("up");
  expect(within(rows[2]).getByText("0.00%")).toHaveClass("flat");
  expect(within(rows[2]).getByText("0.00")).toHaveClass("flat");
  expect(within(rows[3]).getByText("−0.00")).toHaveClass("down");
  expect(within(rows[4]).getByText("+0.00")).toHaveClass("up");
  expect(within(rows[3]).getAllByText("—")).toHaveLength(4);
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("2026-11-26");
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("2026-11-30");
  expect(panel(QUOTES).getByText("16 只 ETF")).toBeInTheDocument();

  body.scrollTop = 112;
  expect(range("1 个月")).toHaveAttribute("aria-pressed", "true");
  expect(within(chart()).getByText("10-26")).toBeInTheDocument();
  expect(within(chart()).queryByText("08-26")).not.toBeInTheDocument();
  expect(chart().querySelectorAll("path")).toHaveLength(1);
  expect(chart().querySelector("path")).toHaveAttribute("d", expect.stringMatching(/^M56,94 M[\d.]+,[\d.]+ L/));
  expect(chart().querySelector(".etf-chart-zero")).toHaveAttribute("y1", "94");
  const netZeroLine = netChart().querySelector(".etf-chart-zero")?.getAttribute("y1");
  expect(within(netChart()).queryByText("10-29")).not.toBeInTheDocument();
  expect(netChart().querySelector('[data-trade-date="2026-11-27"]')).toHaveClass("flat");
  expect(netChart().querySelector('[data-trade-date="2026-11-30"]')).toHaveClass("down");
  fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  expect(within(chart()).getByRole("status")).toHaveTextContent("443.82 亿元");
  expect(within(netChart()).queryByRole("status")).not.toBeInTheDocument();
  fireEvent.keyDown(netChart(), { key: "ArrowLeft" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("−143.32 亿元");
  expect(within(chart()).getByRole("status")).toHaveTextContent("2026-11-26");
  fireEvent.click(range("3 个月"));
  expect(within(chart()).getByText("08-26")).toBeInTheDocument();
  expect(within(chart()).getByRole("status")).toHaveTextContent("2026-11-26");
  expect(within(netChart()).getByText("10-29")).toBeInTheDocument();
  expect(within(netChart()).getByRole("status")).toHaveTextContent("2026-11-30");
  expect(within(netChart()).getByRole("status")).toHaveTextContent("区间累计−34.52 亿元");
  expect(netChart().querySelector(".etf-chart-zero")).toHaveAttribute("y1", netZeroLine);
  fireEvent.keyDown(netChart(), { key: "ArrowLeft" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("0.00 亿元");
  fireEvent.keyDown(netChart(), { key: "ArrowLeft" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("+108.80 亿元");
  expect(within(netChart()).getByRole("status")).toHaveTextContent("6 / 10 / 0");
  expect(netChart().querySelector('[data-trade-date="2026-10-29"]')).toHaveClass("up");
  expect(panel(TREND).getByText("+680.03")).toHaveClass("up");
  expect(panel(TREND).getByText("+3,086.93")).toHaveClass("up");
  expect(panel(TREND).getByText("−143.32")).toHaveClass("down");
  for (let index = 0; index < 4; index++) fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  expect(within(chart()).getByRole("status")).toHaveTextContent("2026-08-26");
  fireEvent.click(range("6 个月"));
  expect(within(chart()).getByText("26-06")).toBeInTheDocument();
  expect(within(chart()).queryByText("25-12")).not.toBeInTheDocument();
  fireEvent.click(range("1 年"));
  expect(within(chart()).getByText("25-12")).toBeInTheDocument();
  expect(within(netChart()).getByText("25-12")).toBeInTheDocument();
  expect(within(netChart()).getByRole("status")).toHaveTextContent("区间累计−141.20 亿元");
  fireEvent.click(range("1 个月"));
  expect(within(chart()).queryByRole("status")).not.toBeInTheDocument();
  fireEvent.click(range("3 个月"));
  expect(within(chart()).queryByRole("status")).not.toBeInTheDocument();
  expect(within(netChart()).queryByRole("status")).not.toBeInTheDocument();

  expect(panel(QUOTES).getByRole("region", { name: "主要ETF 行情表体" })).toBe(body);
  expect(body.scrollTop).toBe(112);
  expect(panel("ETF 日成交额趋势").getByRole("button", { name: "1 个月" })).toHaveAttribute("aria-pressed", "true");
  expect(fetchMock.mock.calls.map(([url]) => url).sort()).toEqual([MARKET_API, MAJOR_API, MINUTE_API]);
});

it("preserves zero and null dates without treating an incomplete total as zero", async () => {
  useFetchFixture(async () => json({
    ...READY, quotes: [], trend: READY.trend.slice(3, 5), netSubscription: EMPTY.netSubscription,
  }));
  render(<EtfActivityPage />);
  await screen.findByText("暂无可用的主要ETF行情");
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("—");
  assertHeaders();
  fireEvent.keyDown(chart(), { key: "ArrowRight" });
  expect(within(chart()).getByRole("status")).toHaveTextContent("2026-11-24");
  expect(within(chart()).getByRole("status")).toHaveTextContent("—");
  fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  expect(within(chart()).getByRole("status")).toHaveTextContent("0.00 亿元");
  expect(chart().querySelector("path")).toHaveAttribute("d", "M56,94");
  expect(chart().querySelector("circle")).toHaveAttribute("cy", "94");
  expect(within(chart()).getByText("4")).toBeInTheDocument();
});

it("stops the cumulative line at the first gap and keeps later bars and the shorter window", async () => {
  const gap = { ...HISTORICAL, netSubscriptionAmountYuan: null, amountCoverageCount: 15 };
  useFetchFixture(async () => json({
    ...READY, netSubscription: {
      ...READY.netSubscription,
      trend: [
        ...READY.netSubscription.trend.slice(0, 2), trendDay(gap, null, null, null, null),
        trendDay(ZERO, 0, null, null, null), trendDay(LATEST, -14_332_370_320, null, null, null),
      ],
    },
  }));
  render(<EtfActivityPage />);
  await panel(TREND).findByRole("group", { name: /主要ETF 净申购额趋势图/ });
  fireEvent.click(range("1 年"));
  expect(panel(TREND).getByText("10-29 缺数，累计截至 06-01")).toBeInTheDocument();
  expect(netChart().querySelector('[data-series="cumulative"]')?.getAttribute("d")?.match(/[ML]/g)).toEqual(["M", "L"]);
  expect(netChart().querySelector('[data-trade-date="2026-10-29"]')).toBeNull();
  expect(netChart().querySelector('[data-trade-date="2026-11-30"]')).toHaveClass("down");
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("区间累计—");
  fireEvent.click(range("3 个月"));
  expect(netChart().querySelector('[data-series="cumulative"]')).toBeNull();
  expect(panel(TREND).getByText("区间累计缺数")).toBeInTheDocument();
  fireEvent.click(range("1 个月"));
  expect(panel(TREND).queryByText(/缺数，累计截至|区间累计缺数/)).not.toBeInTheDocument();
  expect(within(netChart()).getByRole("status")).toHaveTextContent("区间累计−143.32 亿元");
});

it("sorts all three numeric columns by raw values with stable ties and missing values last", async () => {
  const values = [10, null, 1, 10, 0, 2];
  const fetchMock = useFetchFixture(async () => json({
    ...READY,
    quotes: READY.quotes.map((quote, index) => ({
      ...quote, priceChangePct: values[index] ?? null, amountYuan: values[index] ?? null,
      netSubscriptionAmountYuan: values[index] ?? null,
    })),
  }));
  render(<EtfActivityPage />);
  await panel(QUOTES).findByText(CODES[15]);
  const order = () => panel(QUOTES).getAllByRole("row").slice(1)
    .map((row) => within(row).getAllByRole("cell")[0].textContent);
  const columns = HEADERS.slice(3);
  const descending = [0, 3, 5, 2, 4, 1].map((index) => CODES[index]).concat(CODES.slice(6));
  const ascending = [4, 2, 5, 0, 3, 1].map((index) => CODES[index]).concat(CODES.slice(6));
  for (const name of columns) {
    const header = panel(QUOTES).getByRole("columnheader", { name });
    const button = within(header).getByRole("button", { name });
    fireEvent.click(button);
    expect(order()).toEqual(descending);
    expect(header).toHaveAttribute("aria-sort", "descending");
    fireEvent.click(button);
    expect(order()).toEqual(ascending);
    expect(header).toHaveAttribute("aria-sort", "ascending");
    fireEvent.click(button);
    expect(order()).toEqual(CODES);
    expect(header).not.toHaveAttribute("aria-sort");
  }
  fireEvent.click(panel(QUOTES).getByRole("button", { name: columns[2] }));
  fireEvent.click(range("1 年"));
  expect(order()).toEqual(descending);
  expect(fetchMock.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

it("allows switching out of an empty month when the three-month window has data", async () => {
  useFetchFixture(async () => json({
    ...READY, trend: [READY.trend[2], { tradeDate: READY.tradeDate, amountYuan: null }],
  }));
  render(<EtfActivityPage />);
  await screen.findByText("暂无可用的主要ETF成交额数据");
  expect(range("3 个月")).toBeEnabled();
  expect(panel(QUOTES).getByText(CODES[15])).toBeInTheDocument();
  fireEvent.click(range("3 个月"));
  expect(within(chart()).getByText("08-26")).toBeInTheDocument();
});

it.each([
  ["navUnavailable", "当日单位净值不可用", 16],
  ["shareUnavailable", "份额数据不足", 15],
  ["shareUnitChange", "份额单位变更", 15],
] as const)("keeps the share date and displays a missing total for %s", async (reason, label, shareCoverage) => {
  const gap: NetSubscriptionDay = {
    ...LATEST, netSubscriptionAmountYuan: null, amountCoverageCount: 15, shareChangeCoverageCount: shareCoverage,
    redemptionCount: shareCoverage - LATEST.subscriptionCount,
  };
  useFetchFixture(async () => json({
    ...READY,
    quotes: READY.quotes.map((quote, index) => ({
      ...quote, closePrice: null, priceChangePct: null, amountYuan: null,
      netSubscriptionAmountYuan: index === 0 ? null : quote.netSubscriptionAmountYuan,
      netSubscriptionMissingReason: index === 0 ? reason : null,
    })),
    netSubscription: {
      ...READY.netSubscription, trend: [...READY.netSubscription.trend.slice(0, -1), trendDay(gap, null, null, null, null)],
      latest: { ...gap, ...MISSING_RECENT },
    },
  }));
  render(<EtfActivityPage />);
  await panel(QUOTES).findByText(CODES[15]);
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("—");
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("2026-11-30");
  const cell = panel(QUOTES).getByRole("cell", { name: label });
  expect(cell).toHaveTextContent("—");
  expect(cell).toHaveAttribute("title", label);
  const summary = panel(TREND).getByLabelText("最新份额数据摘要");
  expect(within(summary).getAllByText("—")).toHaveLength(3);
  expect(within(summary).getByText("15 / 16")).toHaveClass("major-etf-incomplete-coverage");
  expect(panel(TREND).getByText(/近 5 个交易日有效/)).toHaveTextContent("4 / 5 天");
  expect(panel(TREND).getByText(/近 20 个交易日有效/)).toHaveTextContent("19 / 20 天");
  expect(panel(TREND).getByText(/按份额变化和当日单位净值估算/)).toHaveTextContent(`${shareCoverage} / 16`);
  expect(netChart().querySelector('[data-trade-date="2026-11-30"]')).not.toBeInTheDocument();
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  const tooltip = within(netChart()).getByRole("status");
  expect(tooltip).toHaveTextContent("合计缺失");
  expect(tooltip).toHaveTextContent(`3 / ${shareCoverage - 3} / 0`);
  expect(tooltip).toHaveTextContent("区间累计—");
  expect(tooltip).toHaveTextContent("金额覆盖15 / 16");
  expect(tooltip).toHaveTextContent(`份额变化覆盖${shareCoverage} / 16`);
});

it.each([0, -120_000_000_000])("keeps zero and the full signed amount %s inside the plot", async (value) => {
  const point = trendDay({ ...LATEST, netSubscriptionAmountYuan: value }, value, value, value, value);
  useFetchFixture(async () => json({
    ...READY,
    netSubscription: { ...READY.netSubscription, trend: [point] },
  }));
  render(<EtfActivityPage />);
  await panel(TREND).findByRole("group", { name: /主要ETF 净申购额趋势图/ });
  const zero = Number(netChart().querySelector(".etf-chart-zero")?.getAttribute("y1"));
  const bar = netChart().querySelector(".major-etf-subscription-bar");
  const top = Number(bar?.getAttribute("y"));
  const height = Number(bar?.getAttribute("height"));
  const labels = within(netChart()).getAllByText("0");
  expect(labels).toHaveLength(2);
  expect(labels[0].getAttribute("y")).toBe(labels[1].getAttribute("y"));
  expect(bar).toHaveClass(value === 0 ? "flat" : "down");
  expect(top).toBe(value === 0 ? zero - 1 : zero);
  expect(top + height).toBeLessThanOrEqual(137);
  expect(height).toBeGreaterThan(0);
  const dot = netChart().querySelector('[data-series="cumulative"]');
  expect(dot?.tagName).toBe("circle");
  expect(Number(dot?.getAttribute("cy"))).toBeGreaterThanOrEqual(zero);
  expect(Number(dot?.getAttribute("cy"))).toBeLessThanOrEqual(137);
});

it("can browse an all-missing share series with no turnover dates and distinguishes unavailable from empty", async () => {
  const gap = { ...LATEST, netSubscriptionAmountYuan: null, amountCoverageCount: 0, shareChangeCoverageCount: 0,
    subscriptionCount: 0, redemptionCount: 0 };
  const fetchMock = useFetchFixture(vi.fn()
    .mockResolvedValueOnce(json({
      ...READY,
      quotes: READY.quotes.map((quote) => ({ ...quote, netSubscriptionAmountYuan: null })),
      netSubscription: { ...EMPTY.netSubscription, status: "unavailable" },
    }))
    .mockResolvedValueOnce(json({
      ...READY, trend: [],
      quotes: READY.quotes.map((quote) => ({
        ...quote, closePrice: null, priceChangePct: null, amountYuan: null,
        netSubscriptionAmountYuan: null, netSubscriptionMissingReason: "shareUnavailable",
      })),
      netSubscription: {
        ...READY.netSubscription, trend: [trendDay(gap, null, null, null, null)],
        latest: { ...gap, ...MISSING_RECENT, fiveTradeDayCoverageCount: 0, twentyTradeDayCoverageCount: 0 },
      },
    })));
  render(<EtfActivityPage />);
  expect(await panel(TREND).findByRole("alert")).toHaveTextContent("净申购额暂不可读取");
  expect(panel(QUOTES).getByText("3.959", { selector: "tbody tr:first-child td" })).toBeInTheDocument();
  expect(chart()).toBeInTheDocument();
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("—");
  fireEvent.click(panel(TREND).getByRole("button", { name: "重试" }));
  await panel(TREND).findByRole("group", { name: /主要ETF 净申购额趋势图/ });
  expect(range("3 个月")).toBeEnabled();
  expect(netChart().querySelectorAll(".major-etf-subscription-bar")).toHaveLength(0);
  expect(within(netChart()).getAllByText("0")).toHaveLength(2);
  expect(panel(TREND).getByText("区间累计缺数")).toBeInTheDocument();
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("合计缺失");
  expect(fetchMock.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(2);
});

it("keeps the six headings through loading, HTTP failure, retry and empty response", async () => {
  const response = deferred<Response>();
  const retried = deferred<Response>();
  const request = vi.fn().mockReturnValueOnce(response.promise).mockReturnValueOnce(retried.promise);
  const fetchMock = useFetchFixture(request);
  render(<EtfActivityPage />);
  assertHeaders();
  expect(screen.getByText("正在读取主要ETF成交额…")).toBeInTheDocument();
  expect(screen.getByText("正在读取主要ETF行情…")).toBeInTheDocument();
  expect(panel(QUOTES).getByRole("table").querySelectorAll("tbody tr")).toHaveLength(10);
  expect(range("3 个月")).toBeDisabled();
  response.resolve(json({ code: "MAJOR_ETF_MONITOR_SOURCE_UNAVAILABLE" }, 503));
  expect(await panel(QUOTES).findByRole("alert")).toHaveTextContent("主要ETF行情暂不可读取");
  expect(screen.getByText("主要ETF成交额趋势暂不可读取")).toBeInTheDocument();
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("—");
  assertHeaders();
  const originalChart = panel("ETF 日成交额趋势").getByRole("group");
  fireEvent.keyDown(originalChart, { key: "ArrowLeft" });
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "重试" }));
  expect(screen.getByText("正在读取主要ETF行情…")).toBeInTheDocument();
  retried.resolve(json(EMPTY));
  await panel(QUOTES).findByText("暂无可用的主要ETF行情");
  assertHeaders();
  expect(screen.getByText("暂无可用的主要ETF成交额数据")).toBeInTheDocument();
  expect(screen.getByText("暂无可用的ETF份额数据")).toBeInTheDocument();
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("—");
  expect(range("3 个月")).toBeDisabled();
  expect(within(originalChart).getByRole("status")).toHaveTextContent("1800.00 亿");
  const paths = fetchMock.mock.calls.map(([url]) => url);
  expect(paths.slice(0, 3).sort()).toEqual([MARKET_API, MAJOR_API, MINUTE_API]);
  expect(paths.slice(3)).toEqual([MAJOR_API]);
});

it("times out JSON reading, ignores a late response after retry and aborts a pending visit on unmount", async () => {
  vi.useFakeTimers();
  const slowBody = deferred<MajorEtfMonitorResponse>();
  const pendingFetch = deferred<Response>();
  const first = { ok: true, status: 200, json: vi.fn(() => slowBody.promise) };
  const request = vi.fn<(init: RequestInit) => Promise<Response>>()
    .mockResolvedValueOnce(first as unknown as Response)
    .mockResolvedValueOnce(json(READY))
    .mockReturnValueOnce(pendingFetch.promise);
  useFetchFixture(request);
  const page = render(<EtfActivityPage />);
  await act(async () => {});
  expect(first.json).toHaveBeenCalledOnce();
  await act(async () => { await vi.advanceTimersByTimeAsync(4999); });
  expect(panel(QUOTES).getByText("正在读取主要ETF行情…")).toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(1); });
  expect(panel(QUOTES).getByRole("alert")).toHaveTextContent("主要ETF行情请求超时");
  expect(request.mock.calls[0][0].signal?.aborted).toBe(true);
  await act(async () => { fireEvent.click(panel(QUOTES).getByRole("button", { name: "重试" })); });
  await act(async () => { slowBody.resolve({ ...READY, tradeDate: "2026-08-26" }); });
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("2026-11-26");
  page.unmount();

  const next = render(<EtfActivityPage />);
  await act(async () => {});
  const signal = request.mock.calls[2][0].signal;
  expect(signal?.aborted).toBe(false);
  next.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () => { pendingFetch.resolve(json(READY)); });
  expect(screen.queryByRole("table", { name: QUOTES })).not.toBeInTheDocument();
});
