import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import type { MajorEtfMonitorResponse, NetSubscriptionDay } from "../../features/wealth-exploration/major-etf-monitor/api/majorEtfMonitorApi";
import { buildTimeline, visibleWindow } from "../../features/wealth-exploration/major-etf-monitor/model/majorEtfTimeline";
import { reviewDay, windowRanking } from "../../features/wealth-exploration/major-etf-monitor/model/majorEtfWindow";
import { EtfActivityPage } from "./EtfActivityPage";

const MARKET_API = "/api/v1/wealth/market/etf-activity";
const MAJOR_API = "/api/v1/wealth/market/major-etf-monitor";
const MINUTE_API = `${MAJOR_API}/minute-volume`;
const TREND = "主要ETF（国家队）成交额趋势";
const QUOTES = "主要ETF（国家队）监测";
const HEAT = "净申赎热力图";
const ANALYSIS = "主要ETF（国家队）申赎分析";
const HEADERS = ["ETF 代码", "ETF 名称", "现价（元）", "涨跌幅", "成交额（亿元）", "净申购额（估算，亿元）"];
const CODES = [
  "510300.SH", "510310.SH", "510330.SH", "159919.SZ", "510050.SH", "510180.SH", "510500.SH", "512500.SH",
  "512100.SH", "159845.SZ", "560010.SH", "159629.SZ", "159915.SZ", "159977.SZ", "588000.SH", "588080.SH",
];
const EMPTY_DATES = { oneMonthStartDate: null, threeMonthStartDate: null, sixMonthStartDate: null, oneYearStartDate: null };
const EMPTY: MajorEtfMonitorResponse = {
  status: "empty", tradeDate: null, watchlistCount: 16, ...EMPTY_DATES, trend: [], quotes: [],
  netSubscription: { status: "empty", indexGroups: [], concentration: {}, shareTradeDate: null, ...EMPTY_DATES, trend: [], latest: null },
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
    ...day, totalShares: null, fundSizeYuan: null, concentration: null,
    shareChange: null, oneMonthCumulativeNetSubscriptionAmountYuan: one, threeMonthCumulativeNetSubscriptionAmountYuan: three,
    sixMonthCumulativeNetSubscriptionAmountYuan: six, oneYearCumulativeNetSubscriptionAmountYuan: year,
  };
}
const MISSING_RECENT = {
  fiveTradeDayNetSubscriptionAmountYuan: null, fiveTradeDayCoverageCount: 4,
  twentyTradeDayNetSubscriptionAmountYuan: null, twentyTradeDayCoverageCount: 19,
};
// Same fixed membership as LLD §16. The short series isolates row, period and gap rendering.
const INDEX_NAMES = ["沪深300", "上证50", "上证180", "中证500", "中证1000", "创业板指", "科创50"];
const MEMBERS = [4, 1, 1, 2, 4, 2, 2];
const TRACK = INDEX_NAMES.flatMap((name, i) => Array<string>(MEMBERS[i]).fill(name));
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
    shareDetail: {
      indexName: TRACK[index], totalShares: 3_000_000_000, shareChange: index === 2 ? 0 : -100_000_000,
      fundSizeYuan: 6_000_000_000, fiveTradeDayNetSubscriptionAmountYuan: index === 3 ? null : 120_000_000,
      twentyTradeDayNetSubscriptionAmountYuan: -80_000_000,
      trend: [
        { tradeDate: "2026-10-29", totalShares: null, shareChange: null, netSubscriptionAmountYuan: null, fundSizeYuan: null, netSubscriptionMissingReason: "shareUnavailable" },
        { tradeDate: "2026-11-27", totalShares: 3_100_000_000, shareChange: 200_000_000, netSubscriptionAmountYuan: 200_000_000, fundSizeYuan: 6_200_000_000, netSubscriptionMissingReason: null },
        { tradeDate: "2026-11-30", totalShares: 3_000_000_000, shareChange: -100_000_000, netSubscriptionAmountYuan: -100_000_000, fundSizeYuan: 6_000_000_000, netSubscriptionMissingReason: null },
      ],
    },
  })),
  netSubscription: {
    status: "ready", shareTradeDate: "2026-11-30",
    concentration: {
      netSubscriptionAmountYuan: null, fiveTradeDayNetSubscriptionAmountYuan: null,
      twentyTradeDayNetSubscriptionAmountYuan: {
        positiveCount: 5, positiveAmountYuan: 37, leadingIndexName: "沪深300",
        leadingAmountYuan: 17, leadingSharePct: 45.94594594594594, otherAmountYuan: 16,
      },
    },
    indexGroups: INDEX_NAMES.map((indexName, i) => ({
      totalShares: null, fundSizeYuan: null, fiveTradeDayCoverageCount: i === 0 ? 4 : 5, twentyTradeDayCoverageCount: 20,
      trend: [], turnoverTrend: [],
      indexName, fundCount: MEMBERS[i], netSubscriptionAmountYuan: [0, 2, -3, 4, null, 1, 8][i],
      fiveTradeDayNetSubscriptionAmountYuan: [null, -5, 2, 0, 8, 3, 1][i],
      twentyTradeDayNetSubscriptionAmountYuan: [17, 0, -4, 3, 2, 5, 10][i],
    })),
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
      ...LATEST, totalShares: 48_000_000_000, fundSizeYuan: 96_000_000_000, fiveTradeDayNetSubscriptionAmountYuan: 68_002_639_790, fiveTradeDayCoverageCount: 5,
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
    if (url === MINUTE_API || url.startsWith(MINUTE_API + "?tradeDate=")) return Promise.resolve(json({ status: "empty", targetTradeDate: null, instruments: [], days: [] }));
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
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "行情" }));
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
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "行情" }));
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
      latest: { ...gap, totalShares: null, fundSizeYuan: null, ...MISSING_RECENT },
    },
  }));
  render(<EtfActivityPage />);
  await panel(QUOTES).findByText(CODES[15]);
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "行情" }));
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("—");
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("2026-11-30");
  const cell = panel(QUOTES).getByRole("cell", { name: label });
  expect(cell).toHaveTextContent("—");
  expect(cell).toHaveAttribute("title", label);
  const summary = panel(TREND).getByLabelText("最新份额数据摘要");
  expect(within(summary).getAllByText("—")).toHaveLength(4);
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
  expect(top + height).toBeLessThanOrEqual(104);
  expect(height).toBeGreaterThan(0);
  const dot = netChart().querySelector('[data-series="cumulative"]');
  expect(dot?.tagName).toBe("circle");
  expect(Number(dot?.getAttribute("cy"))).toBeGreaterThanOrEqual(zero);
  expect(Number(dot?.getAttribute("cy"))).toBeLessThanOrEqual(104);
});

it("can browse an all-missing share series with no turnover dates and distinguishes unavailable from empty", async () => {
  const gap = { ...LATEST, netSubscriptionAmountYuan: null, amountCoverageCount: 0, shareChangeCoverageCount: 0,
    subscriptionCount: 0, redemptionCount: 0 };
  const fetchMock = useFetchFixture(vi.fn()
    .mockResolvedValueOnce(json({
      ...READY,
      quotes: READY.quotes.map((quote) => ({ ...quote, netSubscriptionAmountYuan: null, shareDetail: null })),
      netSubscription: { ...EMPTY.netSubscription, status: "unavailable" },
    }))
    .mockResolvedValueOnce(json({
      ...READY, trend: [],
      quotes: READY.quotes.map((quote) => ({
        ...quote, closePrice: null, priceChangePct: null, amountYuan: null,
        netSubscriptionAmountYuan: null, netSubscriptionMissingReason: "shareUnavailable",
        shareDetail: {
          indexName: quote.shareDetail!.indexName, totalShares: null, fundSizeYuan: null, shareChange: null,
          fiveTradeDayNetSubscriptionAmountYuan: null, twentyTradeDayNetSubscriptionAmountYuan: null,
          trend: [{ tradeDate: gap.tradeDate, totalShares: null, shareChange: null, netSubscriptionAmountYuan: null, fundSizeYuan: null, netSubscriptionMissingReason: "shareUnavailable" }],
        },
      })),
      netSubscription: {
        ...READY.netSubscription, trend: [trendDay(gap, null, null, null, null)],
        latest: { ...gap, totalShares: null, fundSizeYuan: null, ...MISSING_RECENT, fiveTradeDayCoverageCount: 0, twentyTradeDayCoverageCount: 0 },
      },
    })));
  render(<EtfActivityPage />);
  expect(await panel(TREND).findByRole("alert")).toHaveTextContent("净申购额暂不可读取");
  expect(panel(QUOTES).getByText("3.959", { selector: "tbody tr:first-child td" })).toBeInTheDocument();
  expect(chart()).toBeInTheDocument();
  expect(panel(QUOTES).getByText("份额数据日")).toHaveTextContent("—");
  expect(screen.queryByRole("region", { name: HEAT })).toBeNull();
  expect(screen.queryByRole("region", { name: ANALYSIS })).toBeNull();
  fireEvent.click(panel(TREND).getByRole("button", { name: "重试" }));
  await panel(TREND).findByRole("group", { name: /主要ETF 净申购额趋势图/ });
  expect(range("3 个月")).toBeEnabled();
  expect(netChart().querySelectorAll(".major-etf-subscription-bar")).toHaveLength(0);
  expect(within(netChart()).getAllByText("0")).toHaveLength(2);
  expect(panel(TREND).getByText("区间累计缺数")).toBeInTheDocument();
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("合计缺失");
  fireEvent.click(panel(QUOTES).getByRole("button", { name: CODES[0] }));
  const single = panel("华泰柏瑞沪深300ETF");
  expect(single.getByText("所选区间暂无可用份额")).toBeInTheDocument();
  const lower = single.getByRole("group", { name: /净申购额趋势图/ });
  fireEvent.keyDown(lower, { key: "ArrowRight" });
  expect(within(lower).getByRole("status")).toHaveTextContent("当日缺数");
  expect(fetchMock.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(2);
});

// Sparse, aligned date slots from the §15.2 contract. Day two lacks the group amount.
// The last four values in yuan add to +0.008 yi, although the two small days each display +0.00.
const SLIDER_DAYS = ["2026-10-26", "2026-10-29", "2026-11-02", "2026-11-24", "2026-11-27", "2026-11-30"];
const SLIDER_AMOUNTS = [-300_000_000, null, 400_000, 400_000, 0, 0];
const SLIDER_CUMULATIVE = [null, null, 400_000, 800_000, 800_000, 800_000];
const SLIDER: MajorEtfMonitorResponse = {
  ...READY, tradeDate: "2026-11-30", oneMonthStartDate: "2026-10-30",
  trend: SLIDER_DAYS.map((tradeDate, index) => ({ tradeDate, amountYuan: (index + 1) * 100_000_000 })),
  netSubscription: {
    ...READY.netSubscription,
    trend: SLIDER_DAYS.map((tradeDate, index) => {
      const day = {
        ...(index >= 4 ? ZERO : LATEST), tradeDate, netSubscriptionAmountYuan: SLIDER_AMOUNTS[index],
        amountCoverageCount: index === 1 ? 15 : 16,
      };
      const long = index === 0 ? -300_000_000 : null;
      return trendDay(day, SLIDER_CUMULATIVE[index], long, long, long);
    }),
    latest: { ...READY.netSubscription.latest!, ...ZERO, tradeDate: "2026-11-30" },
  },
};

async function renderSlider(data = SLIDER) {
  const requests = useFetchFixture(async () => json(data));
  render(<EtfActivityPage />);
  const slider = await screen.findByRole("group", { name: "主要ETF 时间范围" });
  const start = within(slider).getByRole("slider", { name: "开始日" });
  const end = within(slider).getByRole("slider", { name: "结束日" });
  const move = within(slider).getByRole("button", { name: /^平移/ });
  const rail = slider.querySelector<HTMLDivElement>(".major-etf-slider-rail")!;
  // jsdom lacks pointer capture and layout. A slot here is 100 CSS pixels.
  rail.setPointerCapture = vi.fn();
  vi.spyOn(rail, "getBoundingClientRect").mockReturnValue(new DOMRect(20, 0, 600, 28));
  return { requests, slider, start, end, move, rail };
}

it("drags either edge, stops at a gap, rebases after it and restores a cancelled drag", async () => {
  const { slider, start, end, rail } = await renderSlider();
  expect(slider).toHaveTextContent("2026-11-02 至 2026-11-30 · 4 个交易日");
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("+0.01 亿元");
  fireEvent.pointerDown(start, { pointerId: 1, clientX: 220, button: 0 });
  expect(rail.setPointerCapture).toHaveBeenCalledWith(1);
  expect(fireEvent.wheel(rail, { deltaY: 1, cancelable: true })).toBe(true);
  fireEvent.pointerMove(rail, { pointerId: 2, clientX: 20 });
  expect(start).toHaveAttribute("aria-valuetext", "2026-11-02");
  fireEvent.pointerMove(rail, { pointerId: 1, clientX: 120 });
  expect(panel(TREND).getByText("区间累计缺数")).toBeInTheDocument();
  fireEvent.pointerMove(rail, { pointerId: 1, clientX: 0 });
  expect(panel(TREND).getByText("10-29 缺数，累计截至 10-26")).toBeInTheDocument();
  expect(netChart().querySelectorAll("[data-trade-date]")).toHaveLength(5);
  expect(netChart().querySelector('[data-series="cumulative"]')?.tagName).toBe("circle");
  fireEvent.pointerCancel(rail, { pointerId: 1 });
  expect(range("1 个月")).toHaveAttribute("aria-pressed", "true");
  expect(start).toHaveAttribute("aria-valuetext", "2026-11-02");

  fireEvent.pointerDown(end, { pointerId: 3, clientX: 620, button: 0 });
  fireEvent.pointerMove(rail, { pointerId: 3, clientX: 420 });
  fireEvent.pointerUp(rail, { pointerId: 3 });
  expect(slider).toHaveTextContent("2026-11-02 至 2026-11-24 · 2 个交易日");
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("+0.01 亿元");
  expect(range("1 个月")).toHaveAttribute("aria-pressed", "false");
  expect(within(chart()).getByText("11-24")).toBeInTheDocument();
  expect(netChart().querySelectorAll("[data-trade-date]")).toHaveLength(2);
  fireEvent.keyDown(netChart(), { key: "ArrowLeft" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("区间累计+0.01 亿元");
  fireEvent.keyDown(end, { key: "Home" });
  expect(slider).toHaveTextContent("2026-11-02 至 2026-11-02 · 1 个交易日");
  expect(netChart().querySelector('[data-series="cumulative"]')?.tagName).toBe("circle");
  expect(within(netChart()).queryByRole("status")).toBeNull();
  expect(chart().querySelector("circle")).toBeInTheDocument();
  fireEvent.keyDown(end, { key: "End" });
  expect(range("1 个月")).toHaveAttribute("aria-pressed", "true");
});

it("pans a constant number of days, recenters and zooms only inside the rail without changing latest data", async () => {
  const { requests, slider, start, end, rail, move } = await renderSlider();
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "行情" }));
  const preview = rail.querySelector("path")!.getAttribute("d");
  const body = panel(QUOTES).getByRole("region", { name: "主要ETF 行情表体" });
  const summary = panel(TREND).getByRole("group", { name: "最新份额数据摘要" });
  const original = summary.textContent;
  fireEvent.click(panel(QUOTES).getByRole("button", { name: /涨跌幅/ }));
  body.scrollTop = 110;
  fireEvent.pointerDown(move, { pointerId: 4, clientX: 400, button: 0 });
  fireEvent.pointerMove(rail, { pointerId: 4, clientX: 300 });
  fireEvent.pointerMove(rail, { pointerId: 4, clientX: 280 });
  expect(slider).toHaveTextContent("2026-10-29 至 2026-11-27 · 4 个交易日");
  fireEvent.pointerMove(rail, { pointerId: 4, clientX: -100 });
  fireEvent.lostPointerCapture(rail, { pointerId: 4 });
  expect(slider).toHaveTextContent("2026-10-26 至 2026-11-24 · 4 个交易日");
  fireEvent.pointerDown(rail, { pointerId: 5, clientX: 619, button: 0 });
  fireEvent.pointerCancel(rail, { pointerId: 5 });
  expect(slider).toHaveTextContent("2026-10-26 至 2026-11-24 · 4 个交易日");
  fireEvent.pointerDown(rail, { pointerId: 6, clientX: 619, button: 0 });
  fireEvent.pointerUp(rail, { pointerId: 6 });
  expect(start).toHaveAttribute("aria-valuetext", "2026-11-02");
  expect(fireEvent.wheel(rail, { deltaY: -1, clientX: 620, cancelable: true })).toBe(false);
  expect(slider).toHaveTextContent("2026-11-24 至 2026-11-30 · 3 个交易日");
  expect(fireEvent.wheel(rail, { deltaY: 1, ctrlKey: true, cancelable: true })).toBe(true);
  expect(fireEvent.wheel(rail, { deltaY: 1, metaKey: true, cancelable: true })).toBe(true);
  expect(fireEvent.wheel(chart(), { deltaY: 1, cancelable: true })).toBe(true);
  fireEvent.keyDown(move, { key: "Home" });
  fireEvent.keyDown(move, { key: "ArrowRight" });
  expect(slider).toHaveTextContent("2026-10-29 至 2026-11-24 · 3 个交易日");
  fireEvent.wheel(rail, { deltaY: 1, clientX: 120 });
  expect(end).toHaveAttribute("aria-valuetext", "2026-11-27");
  fireEvent.keyDown(start, { key: "End" });
  fireEvent.keyDown(start, { key: "ArrowRight" });
  expect(slider).toHaveTextContent("2026-11-27 至 2026-11-27 · 1 个交易日");
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("0.00 亿元");
  fireEvent.click(range("1 年"));
  expect(slider).toHaveTextContent("2026-10-26 至 2026-11-30 · 6 个交易日");
  expect(rail.querySelector("path")).toHaveAttribute("d", preview);
  expect(summary.textContent).toBe(original);
  expect(body.scrollTop).toBe(110);
  expect(panel(QUOTES).getByRole("columnheader", { name: /涨跌幅/ })).toHaveAttribute("aria-sort", "descending");
  expect(requests.mock.calls.map(([url]) => url).sort()).toEqual([MARKET_API, MAJOR_API, MINUTE_API]);
});

it("uses actual dates across unequal series and resets to independent cutoffs on a preset", async () => {
  const { start, end, slider } = await renderSlider({
    ...SLIDER, tradeDate: "2026-11-27", oneMonthStartDate: "2026-10-27", trend: SLIDER.trend.slice(0, 5),
  });
  expect(slider).toHaveTextContent("2026-10-29 至 2026-11-30 · 5 个交易日");
  expect(within(chart()).queryByText("11-30")).toBeNull();
  fireEvent.keyDown(start, { key: "ArrowUp" });
  expect(range("1 个月")).toHaveAttribute("aria-pressed", "false");
  fireEvent.keyDown(chart(), { key: "ArrowRight" });
  expect(within(chart()).getByRole("status")).toHaveTextContent("2026-11-30合计成交额—");
  expect(netChart().querySelectorAll("[data-trade-date]")).toHaveLength(4);
  fireEvent.keyDown(end, { key: "ArrowDown" });
  expect(netChart().querySelectorAll("[data-trade-date]")).toHaveLength(3);
  fireEvent.click(range("1 个月"));
  expect(within(chart()).queryByRole("status")).toBeNull();
  expect(slider).toHaveTextContent("2026-10-29 至 2026-11-30 · 5 个交易日");
});

it("shows a missing share day at the newer quote cutoff without extending the latest summary", async () => {
  const { start, end, slider } = await renderSlider({
    ...SLIDER,
    netSubscription: {
      ...SLIDER.netSubscription, shareTradeDate: "2026-11-27", oneMonthStartDate: "2026-10-27",
      latest: { ...SLIDER.netSubscription.latest!, tradeDate: "2026-11-27" },
      trend: SLIDER.netSubscription.trend.slice(0, 5).map(day => ({ ...day, shareChange: null, oneMonthCumulativeNetSubscriptionAmountYuan: null })),
    },
  });
  fireEvent.keyDown(start, { key: "ArrowRight" });
  expect(slider).toHaveTextContent("2026-11-02 至 2026-11-30 · 4 个交易日");
  expect(panel(TREND).getByText("11-30 缺数，累计截至 11-27")).toBeInTheDocument();
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  expect(within(netChart()).getByRole("status")).toHaveTextContent("合计缺失");
  expect(within(netChart()).getByRole("status")).toHaveTextContent("金额覆盖— / 16");
  expect(panel(TREND).getByText(/份额数据日/)).toHaveTextContent("2026-11-27");
  fireEvent.keyDown(end, { key: "ArrowLeft" });
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("+0.01 亿元");
});

it("keeps the six headings through loading, HTTP failure, retry and empty response", async () => {
  const response = deferred<Response>();
  const retried = deferred<Response>();
  const request = vi.fn().mockReturnValueOnce(response.promise).mockReturnValueOnce(retried.promise);
  const fetchMock = useFetchFixture(request);
  render(<EtfActivityPage />);
  assertHeaders();
  expect(screen.getByText("正在读取主要ETF成交额…")).toBeInTheDocument();
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.queryByRole("region", { name: HEAT })).toBeNull();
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
  expect(screen.queryByRole("region", { name: HEAT })).toBeNull();
  expect(screen.queryByRole("region", { name: ANALYSIS })).toBeNull();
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
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "行情" }));
  expect(panel(QUOTES).getByText("行情日")).toHaveTextContent("2026-11-26");
  page.unmount();

  const next = render(<EtfActivityPage />);
  await act(async () => {});
  const signal = request.mock.calls[2][0].signal;
  expect(signal?.aborted).toBe(false);
  next.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () => { pendingFetch.resolve(json(READY)); });
  expect(screen.queryByRole("region", { name: QUOTES })).not.toBeInTheDocument();
});

it("sorts the subscription columns numerically, keeps missing values last and restores each table's order", async () => {
  const { requests } = await renderSlider(READY);
  const right = panel(QUOTES);
  const table = right.getByRole("table", { name: "主要ETF（国家队）申赎" });
  const order = () => Array.from(table.querySelectorAll("tbody tr"), row => row.children[0].textContent);
  const header = (name: string) => within(table).getByRole("button", { name });
  expect(right.getByRole("button", { name: "申赎" })).toHaveAttribute("aria-pressed", "true");
  expect(within(table).getAllByRole("columnheader")).toHaveLength(8);
  expect(order().slice(0, 4)).toEqual([CODES[1], CODES[4], CODES[2], CODES[3]]);
  expect([...table.querySelectorAll("tbody tr")[2].children].map(cell => cell.textContent)).toEqual([
    CODES[2], "华夏沪深300ETF", "沪深300", "30.00", "0.00", "0.00", "+1.20", "−0.80",
  ]);
  fireEvent.click(header("当日净申购"));
  expect(order()[0]).toBe(CODES[0]);
  fireEvent.click(header("当日净申购"));
  expect(order()).toEqual(CODES);
  fireEvent.click(header("份额变动"));
  expect(order()[0]).toBe(CODES[2]);
  fireEvent.click(header("当日份额"));
  expect(order()).toEqual(CODES);
  fireEvent.click(header("近 20 日"));
  expect(header("近 20 日").closest("th")).toHaveAttribute("aria-sort", "descending");
  fireEvent.click(header("近 5 日"));
  expect(order().at(-1)).toBe(CODES[3]);
  fireEvent.click(header("近 5 日"));
  expect(order().at(-1)).toBe(CODES[3]);
  fireEvent.click(right.getByRole("button", { name: "行情" }));
  fireEvent.click(right.getByRole("button", { name: /涨跌幅/ }));
  fireEvent.click(right.getByRole("button", { name: "申赎" }));
  expect(right.getByRole("columnheader", { name: /近 5 日/ })).toHaveAttribute("aria-sort", "ascending");
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

const windowLabel = () => screen.getByRole("group", { name: "主要ETF 时间范围" });
const summary = () => screen.getByRole("group", { name: "最新份额数据摘要" });

it("keeps the window through a fund, a gap, a quote pick and back, clearing only the old chart readouts", async () => {
  const { requests } = await renderSlider(READY);
  const right = panel(QUOTES);
  expect(summary()).toHaveTextContent("组合规模960.00");
  expect(panel(TREND).getByText(/组合总份额/)).toHaveTextContent("480.00 亿份");
  fireEvent.keyDown(netChart(), { key: "ArrowRight" });
  fireEvent.click(right.getByRole("button", { name: CODES[5] }));
  const single = panel(CODES[5]);
  expect(single.queryByRole("status")).not.toBeInTheDocument();
  expect(single.getByText(/上证180/)).toHaveTextContent("510180.SH · 上证180 · 份额（亿份）");
  expect(single.getByText(/行情日/)).toHaveTextContent("2026-11-26 · 成交额 34.19 亿元");
  expect(summary()).toHaveTextContent("基金规模60.00");
  expect(summary()).toHaveTextContent("份额变动（亿份）−1.00");
  expect(windowLabel()).toHaveTextContent("2026-11-27 至 2026-11-30 · 2 个交易日");
  expect(single.getByText(/区间合计/)).toHaveTextContent("+1.00 亿元");
  const top = single.getByRole("group", { name: /单只 ETF 份额趋势图/ });
  fireEvent.keyDown(top, { key: "ArrowLeft" });
  expect(within(top).getByRole("status")).toHaveTextContent("30.00 亿份");
  fireEvent.click(single.getByRole("button", { name: "3 个月" }));
  expect(single.getByText("区间累计缺数")).toBeInTheDocument();
  const plot = single.getByRole("group", { name: /净申购额趋势图/ });
  expect(plot.querySelectorAll("[data-trade-date]")).toHaveLength(2);
  fireEvent.keyDown(plot, { key: "ArrowRight" });
  expect(within(plot).getByRole("status")).toHaveTextContent("区间累计—");
  expect(within(plot).getByRole("status")).not.toHaveTextContent("覆盖");
  fireEvent.keyDown(within(windowLabel()).getByRole("slider", { name: "开始日" }), { key: "End" });
  expect(single.getByText(/区间合计/)).toHaveTextContent("−1.00 亿元");
  fireEvent.click(right.getByRole("button", { name: "行情" }));
  expect(right.getByRole("button", { name: CODES[5] })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(right.getByText("华夏沪深300ETF"));
  expect(panel("华夏沪深300ETF").queryByRole("status")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "全部" }));
  expect(windowLabel()).toHaveTextContent("2026-11-30 至 2026-11-30 · 1 个交易日");
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("−143.32 亿元");
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

it("compares all seven indices in the chosen period, expands one group and picks a constituent", async () => {
  const { requests } = await renderSlider(READY);
  const right = panel(QUOTES);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  pick("指数汇总");
  const table = right.getByRole("table", { name: "指数汇总" });
  const cards = () => right.getByRole("group", { name: "资金集中程度" });
  expect(cards().querySelectorAll("strong")).toHaveLength(4);
  expect(Array.from(cards().querySelectorAll("strong"), item => item.textContent)).toEqual(["—", "—", "—", "—"]);
  const groups = () => Array.from(table.querySelectorAll("button[aria-pressed]:not(.etf-code)"), b => b.textContent);
  expect(groups()).toEqual(["科创50", "中证500", "上证50", "创业板指", "沪深300", "上证180", "中证1000"]);
  expect(table.querySelectorAll(".major-etf-bar i")).toHaveLength(5);
  expect(table.querySelector(".positive")).toHaveStyle({ width: "50%" });
  expect(table.querySelector(".negative")).toHaveStyle({ width: "18.75%" });
  expect(table.querySelector("tfoot")).toHaveTextContent("−143.32+680.03+3,086.93");
  pick("近 5 日");
  expect(groups()[0]).toBe("中证1000");
  expect(groups().at(-1)).toBe("沪深300");
  pick("近 20 日");
  expect(groups()[0]).toBe("沪深300");
  expect(cards()).toHaveTextContent("5 / 7");
  expect(cards()).toHaveTextContent("45.9%");
  pick("正向净申购额占比说明");
  expect(right.getByRole("tooltip")).toHaveTextContent("只加总净申购额为正的指数");
  fireEvent.keyDown(right.getByRole("button", { name: "正向净申购额占比说明" }), { key: "Escape" });
  expect(right.queryByRole("tooltip")).toBeNull();
  pick("展开沪深300成分");
  expect(table.querySelectorAll(".major-etf-member")).toHaveLength(4);
  pick("当日");
  expect(table.querySelector(".major-etf-member")).toHaveTextContent(CODES[1]);
  pick("展开科创50成分");
  expect(table.querySelectorAll(".major-etf-member")).toHaveLength(2);
  expect(right.getByRole("button", { name: "展开沪深300成分" })).toHaveAttribute("aria-expanded", "false");
  pick("收起科创50成分");
  expect(table.querySelectorAll(".major-etf-member")).toHaveLength(0);
  pick("展开科创50成分");
  pick("近 20 日");
  pick(CODES[15]);
  expect(panel(CODES[15]).getByText(/科创50/)).toBeInTheDocument();
  pick("申赎");
  expect(right.getByRole("button", { name: CODES[15] })).toHaveAttribute("aria-pressed", "true");
  pick("指数汇总");
  expect(right.getByRole("button", { name: "近 20 日" })).toHaveAttribute("aria-pressed", "true");
  expect(right.getByRole("button", { name: "收起科创50成分" })).toHaveAttribute("aria-expanded", "true");
  expect(right.getByRole("button", { name: CODES[15] })).toHaveAttribute("aria-pressed", "true");
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

// LLD §17.2, two trading days at NAV 1. In 100 million shares the two STAR 50
// funds move by (+3, −1) and (−1, +2). CSI 300 moves by (−2, −3), others by zero.
// Portfolio days therefore net to zero and −2. The first change uses a pre-window day.
function twoDayMonitor() {
  const data = structuredClone(READY);
  const net = data.netSubscription;
  const unit = 100_000_000;
  const dates = ["2026-11-27", "2026-11-30"];
  const pair = (i: number) => i === 0 ? [-2, -3] : i === 14 ? [3, -1] : i === 15 ? [-1, 2] : [0, 0];
  data.tradeDate = dates[1];
  data.trend = dates.map(tradeDate => ({ tradeDate, amountYuan: 16 * unit }));
  data.quotes.forEach((row, i) => {
    const detail = row.shareDetail!;
    detail.trend = dates.map((tradeDate, j) => ({
      tradeDate, totalShares: (30 + pair(i)[0] + (j ? pair(i)[1] : 0)) * unit,
      fundSizeYuan: (30 + pair(i)[0] + (j ? pair(i)[1] : 0)) * unit, netSubscriptionMissingReason: null,
      shareChange: pair(i)[j] * unit, netSubscriptionAmountYuan: pair(i)[j] * unit,
    }));
    detail.totalShares = detail.fundSizeYuan = detail.trend[1].totalShares;
    detail.shareChange = row.netSubscriptionAmountYuan = detail.trend[1].shareChange;
  });
  function day(j: number, i?: number) {
    const count = i === undefined ? 16 : MEMBERS[i];
    const delta = (i === undefined ? [0, -2] : i === 6 ? [2, 1] : pair(i))[j] * unit;
    const subscriptionCount = Number(i === 6 || i === undefined);
    const redemptionCount = Number(i === 0 || i === undefined) + subscriptionCount;
    const priorChange = j && i === 0 ? -2 : j && i === 6 ? 2 : 0;
    const shares = (count * 30 + priorChange) * unit + delta;
    return {
      tradeDate: dates[j], shareChange: delta, netSubscriptionAmountYuan: delta,
      totalShares: shares, fundSizeYuan: shares,
      shareChangeCoverageCount: count, amountCoverageCount: count, subscriptionCount, redemptionCount,
      unchangedCount: count - subscriptionCount - redemptionCount,
    };
  }
  net.indexGroups.forEach((group, i) => {
    group.trend = [day(0, i), day(1, i)];
    group.turnoverTrend = dates.map(tradeDate => ({ tradeDate, amountYuan: MEMBERS[i] * unit }));
    group.netSubscriptionAmountYuan = group.trend[1].netSubscriptionAmountYuan;
    group.fundSizeYuan = group.totalShares = (MEMBERS[i] * 30 + (i === 0 ? -5 : i === 6 ? 3 : 0)) * unit;
  });
  net.trend = [0, 1].map(j => {
    const n = j === 0 ? 0 : -2 * unit;
    return { ...trendDay(day(j), n, n, n, n), ...day(j) };
  });
  Object.assign(net.latest!, day(1), { totalShares: 478 * unit, fundSizeYuan: 478 * unit });
  net.concentration.netSubscriptionAmountYuan = {
    positiveCount: 1, positiveAmountYuan: unit, leadingIndexName: "科创50", leadingAmountYuan: unit,
    leadingSharePct: 100, otherAmountYuan: -3 * unit,
  };
  return data;
}

it("keeps calculation days outside the slider, the three charts and manual rankings", () => {
  const data = twoDayMonitor();
  const net = data.netSubscription;
  const prior = { tradeDate: "2025-11-28", netSubscriptionAmountYuan: 1_000_000_000 };
  // A lagging market year can include a date that is only a seed in the newer share year.
  data.tradeDate = "2026-11-27";
  data.trend = [{ tradeDate: prior.tradeDate, amountYuan: 10 }, data.trend[0]];
  net.trend.unshift({ ...net.trend[0], ...prior });
  for (const group of net.indexGroups) {
    group.trend.unshift({ ...group.trend[0], ...prior });
    group.turnoverTrend = data.trend;
  }
  for (const quote of data.quotes) {
    const series = quote.shareDetail!.trend;
    series.unshift({ ...series[0], ...prior });
  }
  for (const timeline of [buildTimeline(data), buildTimeline(data, null, net.indexGroups[0]),
    buildTimeline(data, data.quotes[0].shareDetail)]) {
    expect(timeline.dates).toEqual(["2026-11-27", "2026-11-30"]);
    expect(timeline.shares.has(prior.tradeDate)).toBe(false);
    expect(timeline.fund?.has(prior.tradeDate)).toBeFalsy();
    const view = visibleWindow(data, timeline, { start: 0, end: 1 });
    expect(view.subscription.map(day => day.tradeDate)).toEqual(timeline.dates);
    for (const funds of [false, true]) {
      expect(windowRanking(data, view.subscription, funds).total.amount).toBe(-200_000_000);
    }
  }
});

it("rebases the annual preset when the newer market year excludes the first share date", () => {
  const data = twoDayMonitor();
  data.tradeDate = "2026-12-03";
  data.oneYearStartDate = "2025-12-03";
  data.trend.push({ tradeDate: "2026-12-03", amountYuan: 1 });
  const net = data.netSubscription;
  net.trend.unshift({ ...net.trend[0], tradeDate: "2025-12-01", netSubscriptionAmountYuan: 100 });
  net.trend[1].oneYearCumulativeNetSubscriptionAmountYuan = 100;
  net.trend[2].oneYearCumulativeNetSubscriptionAmountYuan = -199_999_900;
  const timeline = buildTimeline(data);
  const annual = timeline.presets.find(item => item.range.value === "1y")!;
  expect(timeline.dates).toEqual(["2026-11-27", "2026-11-30", "2026-12-03"]);
  expect(visibleWindow(data, timeline, annual.range).subscription.map(p => p.cumulativeYuan)).toEqual([0, -200_000_000]);
});

function cells(row: Element) {
  return Array.from(row.querySelectorAll("td"), cell => cell.textContent);
}

it("drills into a leading index without expanding it and shares the selected days across both rankings", async () => {
  const { requests } = await renderSlider(twoDayMonitor());
  const right = panel(QUOTES);
  const pick = (name: string | RegExp) => fireEvent.click(right.getByRole("button", { name }));
  pick("指数汇总");
  pick(/净申购额最大/);
  const group = panel("科创50 · 成交额趋势");
  expect(group.getByText(/合计成交额/)).toHaveTextContent("2.00 亿元");
  expect(group.getByText(/区间合计/)).toHaveTextContent("+3.00 亿元");
  expect(summary()).toHaveTextContent("覆盖2 / 2");
  expect(group.getByText(/组合总份额/)).toHaveTextContent("63.00 亿份");
  pick("展开沪深300成分");
  expect(right.getByRole("button", { name: "科创50" })).toHaveAttribute("aria-pressed", "true");
  pick("选定区间");
  const table = () => right.getByRole("table");
  expect(table()).toHaveAccessibleName("指数区间排行");
  expect(cells(table().querySelector("tbody tr")!)).toEqual(["1", "科创50", "2", "+3.00", "2", "0", "+3.00"]);
  expect(cells(table().querySelector("tfoot tr")!).slice(1)).toEqual(["−2.00", "0", "1", "−2.00"]);
  pick("沪深300");
  expect(panel("沪深300 · 成交额趋势").getByText(/区间合计/)).toHaveTextContent("−5.00 亿元");
  pick("ETF");
  expect(table().querySelectorAll("tbody tr")).toHaveLength(16);
  expect(cells(table().querySelector("tbody tr")!)).toEqual(["1", CODES[14], "—", "+2.00", "1", "1", "+2.00"]);
  fireEvent.keyDown(within(windowLabel()).getByRole("slider", { name: "开始日" }), { key: "End" });
  expect(cells(table().querySelector("tbody tr")!)).toEqual(["1", CODES[15], "—", "+2.00", "1", "0", "+2.00"]);
  pick(CODES[15]);
  expect(panel(CODES[15]).getByText(/区间合计/)).toHaveTextContent("+2.00 亿元");
  pick("指数");
  expect(cells(table().querySelector("tbody tr")!).slice(3)).toEqual(["+1.00", "1", "0", "+1.00"]);
  pick("组合合计");
  expect(panel(TREND).getByText(/区间合计/)).toHaveTextContent("−2.00 亿元");
  expect(windowLabel()).toHaveTextContent("1 个交易日");
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

it("keeps known share changes when NAV is missing and leaves incomplete amounts unranked", async () => {
  const data = twoDayMonitor();
  const net = data.netSubscription;
  data.quotes[14].shareDetail!.trend[0].netSubscriptionAmountYuan = null;
  net.indexGroups[6].trend[0].netSubscriptionAmountYuan = null;
  net.indexGroups[6].trend[0].amountCoverageCount = 1;
  net.trend[0].netSubscriptionAmountYuan = null;
  net.trend[0].amountCoverageCount = 15;
  net.trend.forEach(day => { day.oneMonthCumulativeNetSubscriptionAmountYuan = null; });
  await renderSlider(data);
  const right = panel(QUOTES);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  pick("选定区间");
  const last = () => cells(right.getByRole("table").querySelector("tbody tr:last-child")!);
  expect(last()).toEqual(["—", "科创50", "2", "—", "—", "—", "+3.00"]);
  expect(cells(right.getByRole("table").querySelector("tfoot tr")!).slice(1)).toEqual(["—", "—", "—", "−2.00"]);
  pick("科创50");
  expect(panel("科创50 · 成交额趋势").getByText("区间累计缺数")).toBeInTheDocument();
  pick("ETF");
  expect(last()).toEqual(["—", CODES[14], "—", "—", "—", "—", "+2.00"]);
  fireEvent.keyDown(within(windowLabel()).getByRole("slider", { name: "开始日" }), { key: "End" });
  expect(last().slice(3)).toEqual(["−3.00", "0", "1", "−3.00"]);
});

it("distinguishes no positive groups from missing data, and counts quote-only slots only on manual selection", async () => {
  const data = twoDayMonitor();
  const net = data.netSubscription;
  // Independent fixed 5-day summary where every index nets to zero.
  net.indexGroups.forEach(group => {
    group.fiveTradeDayNetSubscriptionAmountYuan = 0;
    group.fiveTradeDayCoverageCount = 5;
  });
  net.latest!.fiveTradeDayNetSubscriptionAmountYuan = 0;
  net.concentration.fiveTradeDayNetSubscriptionAmountYuan = {
    positiveCount: 0, positiveAmountYuan: 0, leadingIndexName: null,
    leadingAmountYuan: null, leadingSharePct: null, otherAmountYuan: null,
  };
  data.tradeDate = "2026-12-01";
  data.oneMonthStartDate = "2026-11-01";
  data.trend.push({ tradeDate: data.tradeDate, amountYuan: 1_600_000_000 });
  net.indexGroups.forEach(group => group.turnoverTrend.push({ tradeDate: "2026-12-01", amountYuan: group.fundCount * 100_000_000 }));
  const { start } = await renderSlider(data);
  const right = panel(QUOTES);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  pick("指数汇总");
  pick("近 5 日");
  const cards = right.getByRole("group", { name: "资金集中程度" });
  expect(Array.from(cards.querySelectorAll("strong"), item => item.textContent)).toEqual(["0 / 7", "—", "—", "—"]);
  expect(right.getByRole("button", { name: "正向净申购额占比说明" })).toBeDisabled();
  pick("选定区间");
  expect(right.getByText(/至/)).toHaveTextContent("2026-11-27 至 2026-11-30");
  fireEvent.keyDown(start, { key: "ArrowRight" });
  expect(right.getByText(/至/)).toHaveTextContent("2026-11-30 至 2026-12-01");
  pick("科创50");
  expect(cells(right.getByRole("table").querySelector("tfoot tr")!).slice(1)).toEqual(["—", "—", "—", "—"]);
  pick("ETF");
  expect(right.getByRole("table").querySelectorAll(".major-etf-bar i")).toHaveLength(0);
  expect(cells(right.getByRole("table").querySelector("tbody tr")!).slice(3)).toEqual(["—", "—", "—", "—"]);
});

it("computes rolling amounts at the first visible day from existing points without including a later day", () => {
  const data = twoDayMonitor();
  const net = data.netSubscription;
  // LLD §19.2. Short synthetic series ending with the first visible Friday and Monday.
  // Only 510300 changes in the prefix (+1 through +19 yuan at NAV 1). Friday's net total is zero.
  const days = ["02", "03", "04", "05", "06", "09", "10", "11", "12", "13", "16", "17", "18", "19", "20", "23", "24", "25", "26"];
  const prefix = days.map((day, i) => ({ tradeDate: "2026-11-" + day, shareChange: i + 1, netSubscriptionAmountYuan: i + 1 }));
  net.oneYearStartDate = data.oneYearStartDate = "2026-11-27";
  net.trend.unshift(...prefix.map(day => ({ ...net.trend[0], ...day })));
  function prepend<T extends { tradeDate: string }>(series: T[], index: number) {
    series.unshift(...prefix.map(p => ({ ...series[0], ...p, ...(index ? { shareChange: 0, netSubscriptionAmountYuan: 0 } : {}) })));
  }
  net.indexGroups.forEach((group, index) => prepend(group.trend, index));
  data.quotes.forEach((quote, index) => prepend(quote.shareDetail!.trend, index));
  expect(buildTimeline(data).dates).toEqual(["2026-11-27", "2026-11-30"]);
  const first = reviewDay(data, "2026-11-27");
  expect(first.portfolio.day).toBe(net.trend[19]);
  expect(first.portfolio).toMatchObject({
    netSubscriptionAmountYuan: 0, fiveTradeDayNetSubscriptionAmountYuan: 70, twentyTradeDayNetSubscriptionAmountYuan: 190,
  });
  expect(first.funds.get(CODES[0])?.day).toBe(data.quotes[0].shareDetail!.trend[19]);
  expect(first.indices.get("沪深300")?.day).toBe(net.indexGroups[0].trend[19]);
  for (const subject of [first.indices.get("沪深300"), first.funds.get(CODES[0])]) {
    expect(subject).toMatchObject({
      fiveTradeDayNetSubscriptionAmountYuan: -199_999_930, twentyTradeDayNetSubscriptionAmountYuan: -199_999_810,
    });
  }
  net.trend[0].netSubscriptionAmountYuan = null;
  expect(reviewDay(data, "2026-11-27").portfolio).toMatchObject({
    fiveTradeDayNetSubscriptionAmountYuan: 70, twentyTradeDayNetSubscriptionAmountYuan: null, twentyTradeDayCoverageCount: 19,
  });
  expect(reviewDay(data, "2026-11-30").portfolio.twentyTradeDayNetSubscriptionAmountYuan).toBe(-199_999_811);
});

const reviewCards = () => Array.from(screen.getByRole("group", { name: "复盘日份额数据摘要" })
  .querySelectorAll("dd"), cell => cell.textContent);

it("locks zero by date, keeps both graphs, sort, members and concentration on Friday and steps across the weekend", async () => {
  const data = twoDayMonitor();
  data.netSubscription.trend[0].concentration = { netSubscriptionAmountYuan: {
    positiveCount: 1, positiveAmountYuan: 200_000_000, leadingIndexName: "科创50",
    leadingAmountYuan: 200_000_000, leadingSharePct: 100, otherAmountYuan: -200_000_000,
  } };
  const { requests } = await renderSlider(data);
  const right = panel(QUOTES);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  const hit = netChart().querySelector(".etf-chart-hit-area")!;
  vi.spyOn(hit, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 200, 60));
  fireEvent.pointerMove(hit, { clientX: 32 });
  expect(summary()).toBeInTheDocument();
  expect(requests).toHaveBeenCalledTimes(3);
  fireEvent.pointerDown(hit, { clientX: 32 });
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(reviewCards()).toEqual(["0.00", "—", "—", "480.00", "1", "2", "13", "16 / 16"]);
  const lines = document.querySelectorAll(".major-etf-review-line");
  expect(lines).toHaveLength(2);
  expect(lines[0].getAttribute("x1")).toEqual(lines[1].getAttribute("x1"));
  expect(right.getByRole("button", { name: "上一交易日" })).toBeDisabled();
  expect(panel(TREND).getByText(/区间起点至复盘日/)).toHaveTextContent("0.00 亿元");
  const table = right.getByRole("table");
  expect(cells(table.querySelector("tbody tr")!)).toEqual([CODES[14], "—", "科创50", "33.00", "+3.00", "+3.00", "—", "—"]);
  pick("当日净申购");
  expect(cells(table.querySelector("tbody tr")!)[0]).toBe(CODES[0]);
  pick("指数汇总");
  expect(right.getByRole("group", { name: "资金集中程度" })).toHaveTextContent("科创50+2.00");
  pick("展开科创50成分");
  expect(right.getByRole("table").querySelector(".major-etf-member")).toHaveTextContent(CODES[14]);
  pick("科创50");
  expect(reviewCards().slice(0, 4)).toEqual(["+2.00", "—", "—", "62.00"]);
  pick(CODES[14]);
  expect(reviewCards()).toEqual(["+3.00", "—", "—", "33.00", "+3.00"]);
  pick("申赎");
  expect(requests).toHaveBeenCalledTimes(4);
  pick("下一交易日");
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(reviewCards()[0]).toBe("−1.00");
  expect(right.getByRole("button", { name: "下一交易日" })).toBeDisabled();
  pick("回到最新");
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(summary()).toBeInTheDocument();
  expect(requests.mock.calls.slice(3).map(([url]) => url)).toEqual([
    MINUTE_API + "?tradeDate=2026-11-27", MINUTE_API + "?tradeDate=2026-11-30", MINUTE_API,
  ]);
});

it("uses the displayed share date as the cursor, never carrying a previous amount into a price-only date", async () => {
  const data = twoDayMonitor();
  data.tradeDate = "2026-12-01";
  data.trend.push({ tradeDate: data.tradeDate, amountYuan: null });
  const { requests } = await renderSlider(data);
  const right = panel(QUOTES);
  fireEvent.click(right.getByRole("button", { name: "下一交易日" }));
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(right.getByText("份额待齐")).toBeInTheDocument();
  expect(reviewCards()).toEqual(["—", "—", "—", "—", "—", "—", "—", "— / 16"]);
  for (const row of right.getByRole("table").querySelectorAll("tbody tr")) {
    expect(cells(row).slice(3)).toEqual(["—", "—", "—", "—", "—"]);
  }
  fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(reviewCards()[0]).toBe("−2.00");
  fireEvent.click(right.getByRole("button", { name: "行情" }));
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(summary()).toBeInTheDocument();
  expect(requests.mock.calls.slice(3).map(([url]) => url)).toEqual([
    MINUTE_API + "?tradeDate=2026-12-01", MINUTE_API + "?tradeDate=2026-11-30", MINUTE_API,
  ]);
});

it("steps out of a one-day window, exits when dragged away and keeps the slider on return", async () => {
  const { requests, start, end } = await renderSlider(twoDayMonitor());
  fireEvent.keyDown(start, { key: "ArrowRight" });
  fireEvent.keyDown(chart(), { key: "ArrowLeft" });
  expect(requests).toHaveBeenCalledTimes(3);
  fireEvent.keyDown(chart(), { key: "Enter" });
  expect(reviewCards()[0]).toBe("−2.00");
  netChart().focus();
  fireEvent.keyDown(netChart(), { key: "ArrowLeft" });
  expect(netChart()).toHaveFocus();
  expect(reviewCards()[0]).toBe("0.00");
  for (const handle of [start, end]) expect(handle).toHaveAttribute("aria-valuetext", "2026-11-27");
  fireEvent.click(screen.getByRole("button", { name: "回到最新" }));
  expect(summary()).toBeInTheDocument();
  expect(end).toHaveAttribute("aria-valuetext", "2026-11-27");
  fireEvent.keyDown(netChart(), { key: "Enter" });
  fireEvent.keyDown(end, { key: "ArrowRight" });
  expect(reviewCards()[0]).toBe("0.00");
  fireEvent.keyDown(start, { key: "ArrowRight" });
  expect(summary()).toBeInTheDocument();
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
  await screen.findByText("暂无可用的盘后分钟数据");
});

it("keeps a missing NAV last in either order, retains the independent share change and exits on a shorter range", async () => {
  const data = twoDayMonitor();
  const net = data.netSubscription;
  // Display fixture: the Friday NAV is missing, Monday's is available.
  data.oneMonthStartDate = net.oneMonthStartDate = "2026-11-30";
  Object.assign(data.quotes[14].shareDetail!.trend[0], {
    netSubscriptionAmountYuan: null, netSubscriptionMissingReason: "navUnavailable",
  });
  Object.assign(net.indexGroups[6].trend[0], { netSubscriptionAmountYuan: null, amountCoverageCount: 1 });
  Object.assign(net.trend[0], { netSubscriptionAmountYuan: null, amountCoverageCount: 15 });
  const { requests } = await renderSlider(data);
  fireEvent.click(range("1 年"));
  const hit = chart().querySelector(".etf-chart-hit-area")!;
  vi.spyOn(hit, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 200, 60));
  fireEvent.pointerDown(hit, { clientX: 5 });
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(reviewCards()[0]).toBe("—");
  expect(reviewCards().at(-1)).toBe("15 / 16");
  const right = panel(QUOTES);
  const last = () => right.getByRole("table").querySelector<HTMLTableRowElement>("tbody tr:last-child")!;
  expect(cells(last())[0]).toBe(CODES[14]);
  expect(cells(last()).slice(-4)).toEqual(["+3.00", "—", "—", "—"]);
  expect(within(last()).getByTitle("当日单位净值不可用")).toHaveTextContent("—");
  fireEvent.click(right.getByRole("button", { name: "当日净申购" }));
  expect(cells(last())[0]).toBe(CODES[14]);
  fireEvent.click(range("1 个月"));
  expect(summary()).toBeInTheDocument();
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(requests.mock.calls.slice(3).map(([url]) => url)).toEqual([MINUTE_API + "?tradeDate=2026-11-27", MINUTE_API]);
});

it("unlocks for the interval and cost tabs, and requests cost only for the actual quote day", async () => {
  const data = twoDayMonitor();
  const fetcher = vi.fn(async (url: string) => {
    if (url === MARKET_API) return json(MARKET);
    if (url === MAJOR_API) return json(data);
    if (url.startsWith(MINUTE_API)) return json({ status: "empty", targetTradeDate: null, days: [], instruments: [] });
    return json({ tradeDate: data.tradeDate, dates: [], funds: [] });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<EtfActivityPage />);
  await screen.findByRole("group", { name: "最新份额数据摘要" });
  const pick = (name: string) => fireEvent.click(panel(QUOTES).getByRole("button", { name }));
  for (const tab of ["选定区间", "成本估算"]) {
    pick("上一交易日");
    await screen.findByText("暂无可用的盘后分钟数据");
    expect(reviewCards()[0]).toBe("0.00");
    pick(tab);
    await screen.findByText("暂无可用的盘后分钟数据");
    expect(screen.queryByRole("button", { name: "回到最新" })).toBeNull();
    pick("申赎");
    expect(summary()).toBeInTheDocument();
  }
  const paths = fetcher.mock.calls.map(([url]) => url);
  expect(paths.filter(url => url.startsWith(MINUTE_API))).toEqual([
    MINUTE_API, MINUTE_API + "?tradeDate=2026-11-27", MINUTE_API, MINUTE_API + "?tradeDate=2026-11-27", MINUTE_API,
  ]);
  expect(paths.filter(url => url.startsWith(MAJOR_API) && !url.startsWith(MINUTE_API)))
    .toEqual([MAJOR_API, MAJOR_API + "/cost?tradeDate=2026-11-30"]);
});

// LLD §20. The existing twoDayMonitor fixture uses Friday and Monday at NAV 1.
// The index and portfolio results below are computed from the two constituents by hand.
it("places the shared heatmap and analysis below the monitor and above minutes without hiding subscription details", async () => {
  const { requests } = await renderSlider(twoDayMonitor());
  const monitor = panel(QUOTES);
  expect(monitor.queryByLabelText("申赎分析视图")).toBeNull();
  expect(monitor.queryByRole("button", { name: "热力图" })).toBeNull();
  const details = monitor.getByRole("table", { name: "主要ETF（国家队）申赎" });
  const panels = screen.getAllByRole("region").filter(n => n.matches("section.panel"));
  expect(panels.slice(-5).map(n => n.getAttribute("aria-label"))).toEqual([
    TREND, QUOTES, HEAT, ANALYSIS, "主要ETF成交额异动监测",
  ]);
  expect(screen.getAllByLabelText("申赎统计对象")).toHaveLength(1);
  const heat = panel(HEAT);
  const analysis = panel(ANALYSIS);
  const matrix = heat.getByRole("table", { name: "指数申赎热力图" });
  expect(analysis.getByRole("table", { name: "连续申赎" }).querySelectorAll("tbody tr")).toHaveLength(7);
  expect(analysis.queryByRole("table", { name: "强度排行" })).toBeNull();
  fireEvent.click(analysis.getByRole("button", { name: "科创50" }));
  fireEvent.click(analysis.getByRole("button", { name: "强度排行" }));
  expect(analysis.getByRole("button", { name: "科创50" })).toHaveAttribute("aria-pressed", "true");
  expect(heat.getByRole("button", { name: /科创50.*2 只/ })).toHaveAttribute("aria-pressed", "true");
  expect(analysis.queryByRole("table", { name: "连续申赎" })).toBeNull();
  expect(heat.getByRole("table")).toBe(matrix);
  expect(monitor.getByRole("table")).toBe(details);
  fireEvent.click(monitor.getByRole("button", { name: "行情" }));
  expect(heat.getByRole("table")).toBe(matrix);
  expect(analysis.getByRole("table", { name: "强度排行" })).toBeInTheDocument();
  expect(requests).toHaveBeenCalledTimes(3);
});

it("exposes a linked row between the fixed header and footer without scrolling unrelated content", async () => {
  await renderSlider(twoDayMonitor());
  const details = panel(QUOTES).getByRole("region", { name: "主要ETF 申赎表体" });
  const heat = panel(HEAT);
  fireEvent.click(heat.getByRole("button", { name: "ETF" }));
  const ranking = panel(ANALYSIS).getByRole("region", { name: "连续申赎表体" });
  // jsdom has no layout. Provide separate geometry for rows above and below the visible body.
  for (const [box, top] of [[details, 5], [ranking, 245]] as const) {
    const table = box.querySelector("table")!;
    vi.spyOn(box, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 848, 287));
    Object.defineProperty(table.tHead!, "offsetHeight", { value: 30 });
    Object.defineProperty(table.tFoot!, "offsetHeight", { value: 36 });
    const row = within(table).getByRole("button", { name: /^510300/ }).closest("tr")!;
    vi.spyOn(row, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 848, 32));
    box.scrollTop = 50;
  }
  fireEvent.click(heat.getByRole("button", { name: /^510300/ }));
  expect(details.scrollTop).toBe(25);
  expect(ranking.scrollTop).toBe(76);
  fireEvent.click(heat.getByRole("button", { name: "ETF" }));
  expect(panel(ANALYSIS).getByRole("button", { name: "510300" })).toHaveAttribute("aria-pressed", "true");
  expect(details.scrollTop).toBe(25);
});

it("keeps the complete portfolio footer while sorting, inspecting an ETF and reviewing a day from the heatmap", async () => {
  const { requests } = await renderSlider(twoDayMonitor());
  const right = panel(QUOTES);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  const footer = () => cells(right.getByRole("table").querySelector("tfoot tr")!).slice(1);
  expect(footer().slice(0, 3)).toEqual(["478.00", "−2.00", "−2.00"]);
  pick("份额变动");
  pick(CODES[0]);
  expect(footer().slice(0, 3)).toEqual(["478.00", "−2.00", "−2.00"]);
  pick("组合合计");
  expect(panel(TREND).getByText(/组合总份额/)).toBeInTheDocument();
  const heat = panel(HEAT);
  const analysis = panel(ANALYSIS);
  expect(heat.getByRole("button", { name: "ETF" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(heat.getByRole("button", { name: "指数" }));
  const matrix = heat.getByRole("table", { name: "指数申赎热力图" });
  expect(matrix.querySelectorAll("tbody tr")).toHaveLength(7);
  const friday = heat.getByRole("button", { name: /2026-11-27\s+科创50\s+净申购 \+2.00/ });
  fireEvent.mouseEnter(friday);
  expect(heat.getByRole("status")).toHaveTextContent("2026-11-27 科创50 净申购 +2.00 亿元");
  fireEvent.keyDown(friday, { key: "ArrowRight" });
  expect(document.activeElement).toHaveAccessibleName(/2026-11-30\s+科创50\s+净申购 \+1.00/);
  expect(requests).toHaveBeenCalledTimes(3);
  fireEvent.click(friday);
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(panel("科创50 · 成交额趋势").getByText("复盘日")).toHaveTextContent("2026-11-27");
  expect(friday.closest("tr")!.lastElementChild).toHaveTextContent("+3.00");
  expect(analysis.getByRole("button", { name: "科创50" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(heat.getByRole("button", { name: "ETF" }));
  expect(panel(TREND).getByText("复盘日")).toHaveTextContent("2026-11-27");
  expect(analysis.getByRole("table").querySelectorAll("tbody tr")).toHaveLength(16);
  expect(heat.getByRole("table").querySelectorAll("tbody tr")).toHaveLength(16);
  fireEvent.click(heat.getByRole("button", { name: /2026-11-27\s+510300\s+.*净赎回 −2.00/ }));
  expect(panel("华泰柏瑞沪深300ETF").getByText(/510300.SH/)).toBeInTheDocument();
  expect(analysis.getByRole("button", { name: "510300" })).toHaveAttribute("aria-pressed", "true");
  expect(footer()).toEqual(["480.00", "0.00", "0.00", "—", "—"]);
  pick("组合合计");
  expect(panel(TREND).getByText(/组合总份额/)).toHaveTextContent("480.00");
  expect(requests.mock.calls.slice(3).map(([url]) => url)).toEqual([MINUTE_API + "?tradeDate=2026-11-27"]);
});

it("limits streaks to visible days through review, and ranks ratios using the previous trading day outside the slider", async () => {
  const { requests, start } = await renderSlider(twoDayMonitor());
  const right = panel(ANALYSIS);
  const heat = panel(HEAT);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  const row = (name: string) => cells(right.getByRole("button", { name }).closest("tr")!);
  const matrix = heat.getByRole("table", { name: "指数申赎热力图" });
  expect(row("科创50").slice(1, 5)).toEqual(["净申购 2 天", "+3.00", "2 天", "0 天"]);
  expect(row("沪深300").slice(1, 5)).toEqual(["净赎回 2 天", "−5.00", "0 天", "2 天"]);
  expect(row("组合合计").slice(1, 5)).toEqual(["净赎回 1 天", "−2.00", "0 天", "1 天"]);
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "上一交易日" }));
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(row("科创50").slice(1, 3)).toEqual(["净申购 1 天", "+2.00"]);
  expect(right.getByText(/11-27 至 11-27/)).toHaveTextContent("1 个交易日");
  expect(matrix.querySelectorAll("thead th")).toHaveLength(4);
  pick("强度排行");
  expect(right.getByText(/复盘日/)).toHaveTextContent("2026-11-27");
  expect(heat.getByRole("table")).toBe(matrix);
  pick("连续申赎");
  expect(row("组合合计").slice(1, 3)).toEqual(["持平", "0.00"]);
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "回到最新" }));
  await screen.findByText("暂无可用的盘后分钟数据");
  fireEvent.keyDown(start, { key: "End" });
  expect(row("科创50").slice(1, 3)).toEqual(["净申购 1 天", "+1.00"]);
  pick("强度排行");
  expect(row("科创50").slice(2)).toEqual(["+1.00", "62.00", "+1.61%"]);
  expect(row("组合合计").slice(1)).toEqual(["−2.00", "480.00", "−0.42%"]);
  fireEvent.click(heat.getByRole("button", { name: "ETF" }));
  expect(row("588080").slice(2)).toEqual(["+2.00", "29.00", "+6.90%"]);
  expect(row("588080")[0]).toBe("1");
  pick("当日净申购");
  pick("当日净申购");
  expect(row("510300")[0]).toBe("1");
  pick("净申购强度");
  expect(row("588080")[0]).toBe("1");
  expect(requests.mock.calls.filter(([url]) => url === MAJOR_API)).toHaveLength(1);
});

it("keeps valid zero, unavailable strength, missing daily amounts and a pending review date distinct", async () => {
  const data = twoDayMonitor();
  data.tradeDate = "2026-12-01";
  data.trend.push({ tradeDate: data.tradeDate, amountYuan: null });
  // Negative samples for an absent size and an absent NAV. Keep the independently valid share change.
  data.quotes[0].shareDetail!.trend[0].fundSizeYuan = null;
  Object.assign(data.quotes[14].shareDetail!.trend[0], {
    netSubscriptionAmountYuan: null, netSubscriptionMissingReason: "navUnavailable",
  });
  for (const trend of [data.netSubscription.indexGroups[6].trend, data.netSubscription.trend]) {
    trend[0].netSubscriptionAmountYuan = null;
    trend[0].amountCoverageCount--;
  }
  await renderSlider(data);
  const right = panel(ANALYSIS);
  const heat = panel(HEAT);
  const pick = (name: string) => fireEvent.click(right.getByRole("button", { name }));
  pick("强度排行");
  fireEvent.click(heat.getByRole("button", { name: "ETF" }));
  const first = () => cells(right.getByRole("button", { name: "510300" }).closest("tr")!);
  expect(first().slice(2)).toEqual(["−3.00", "—", "—"]);
  expect(first()[0]).toBe("—");
  pick("净申购强度");
  expect(right.getByRole("table").querySelector("tbody tr:last-child")).toHaveTextContent("510300");
  pick("当日净申购");
  expect(first()[0]).toBe("16");
  const missing = heat.getByRole("button", { name: /2026-11-27\s+588000\s+.*缺数/ });
  expect(missing).toHaveTextContent("—");
  expect(missing.closest("tr")!.lastElementChild).toHaveTextContent("—");
  expect(heat.getByRole("button", { name: /2026-11-27\s+510310\s+.*持平/ })).toHaveTextContent("0.00");
  fireEvent.click(panel(QUOTES).getByRole("button", { name: "下一交易日" }));
  await screen.findByText("暂无可用的盘后分钟数据");
  expect(panel(QUOTES).getByText("份额待齐")).toBeInTheDocument();
  expect(heat.getByRole("button", { name: /2026-12-01\s+510300\s+.*缺数/ })).toHaveTextContent("—");
  pick("连续申赎");
  expect(first().slice(1, 3)).toEqual(["—", "—"]);
  expect(cells(panel(QUOTES).getByRole("table").querySelector("tfoot tr")!).slice(1)).toEqual(["—", "—", "—", "—", "—"]);
});
