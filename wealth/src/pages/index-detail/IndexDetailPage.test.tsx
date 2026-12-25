import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { IndexDetailWeightsResponseDto } from "../../features/index-detail/api/indexDetailApiTypes";
import type { IndexDailyHistory } from "../../features/index-detail/controller/useIndexDailyHistory";
import type { IndexPeriodSeries } from "../../features/index-detail/controller/useIndexPeriodSeries";
import { partialQuote } from "../../features/index-detail/testing/indexTimeShareFixture";
import { makeOrdinaryKline, makePageInit } from "../../features/index-detail/testing/indexDetailTestFixtures";
import * as forecastHook from "../../features/index-detail/xxm-forecast/useXxmForecast";
import type { NineTurnDisplayControl } from "../../features/nine-turn/controller/useNineTurnDisplayControl";
import { NineTurnIndicatorToggle } from "../../features/nine-turn/ui/NineTurnIndicatorToggle";
import { DetailChartIndicatorToggles } from "../../shared/charts/detail-workspace/DetailChartIndicatorToggle";
import type { DetailChartIndicatorControls } from "../../shared/charts/detail-workspace/detailChartTypes";
import { IndexDetailPage } from "./IndexDetailPage";
import { IndexDetailDebugPage } from "./IndexDetailDebugPage";

const p4View = vi.hoisted(() => ({ recognitionEnabled: false, history: undefined as IndexDailyHistory | undefined }));

vi.mock("../../features/index-detail/chart/IndexChartWorkspace", () => ({
  IndexPeriodChartWorkspace: ({ period, series }: { period: "week" | "month"; series: IndexPeriodSeries }) => (
    <div aria-label={period === "week" ? "指数周线图表区" : "指数月线图表区"} data-phase={series.phase} />
  ),
  IndexChartWorkspace: ({ history, nineTurnControl, nineTurnLayer, recognitionEnabled, indicatorControls, onOpenPriceTarget }: {
    history?: IndexDailyHistory;
    nineTurnControl: NineTurnDisplayControl;
    nineTurnLayer: { phase: string };
    recognitionEnabled: boolean;
    indicatorControls: DetailChartIndicatorControls;
    onOpenPriceTarget?: (trigger: HTMLButtonElement) => void;
  }) => {
    p4View.history = history;
    p4View.recognitionEnabled = recognitionEnabled;
    return <div aria-label="指数日线图表区" data-nine-turn-phase={nineTurnLayer.phase}>
      <DetailChartIndicatorToggles indicatorControls={indicatorControls} />
      <NineTurnIndicatorToggle control={nineTurnControl} />
      {onOpenPriceTarget && <button type="button" onClick={(event) => onOpenPriceTarget(event.currentTarget)}>单阳测顶</button>}
    </div>;
  },
}));

vi.mock("../../features/index-detail/chart/IndexMinuteChartWorkspace", () => ({
  IndexMinuteChartWorkspace: ({ data, errorMessage, indicatorControls, nineTurnControl, nineTurnLayer, phase }: {
    data: { freq: number } | null;
    errorMessage: string;
    indicatorControls: DetailChartIndicatorControls;
    nineTurnControl: NineTurnDisplayControl;
    nineTurnLayer: { phase: string };
    phase: string;
  }) => (
    <div aria-label="指数分钟图表区" data-freq={data?.freq ?? ""} data-nine-turn-phase={nineTurnLayer.phase} data-phase={phase}>
      {errorMessage}
      {data && <>
        <DetailChartIndicatorToggles indicatorControls={indicatorControls} />
        <NineTurnIndicatorToggle control={nineTurnControl} />
      </>}
    </div>
  ),
}));

describe("IndexDetailPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    window.history.replaceState({}, "", "/wealth/market/overview");
  });

  it("enters 分时 only on click, keeps the same right rail and restores the seeded day without refetch", async () => {
    const code = "000001.SH";
    const init = makePageInit(code);
    init.capabilities.supportsTimeShare = true;
    init.chartDefaults.availablePeriods.push("timeShare");
    const now = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
    const fetchMock = mockFetch(code, {
      pageInit: () => response(init),
      timeShare: () => response({ ...partialQuote, as_of: now + "T09:32:20+08:00", trade_date: now }),
    });
    render(<IndexDetailPage tsCode={code} search="" />);
    const daily = await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("button", { name: "MACD", pressed: true }));
    const rail = screen.getByLabelText("指数右侧信息栏");
    const before = rail.textContent;
    const count = (s: string) => fetchMock.mock.calls.filter(([url]) => String(url).includes(s)).length;
    expect(count("index-rt-min")).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "分时" }));
    const chart = await screen.findByLabelText("分时点位、成交量和量比");
    expect(count("index-rt-min")).toBe(1);
    expect(daily).not.toBeInTheDocument();
    expect(screen.queryByLabelText("指数分钟图表区")).toBeNull();
    expect(screen.queryByRole("button", { name: "单阳测顶" })).toBeNull();
    fireEvent.mouseMove(chart, { clientX: 75, clientY: 200 });
    expect(screen.getByRole("tooltip")).toHaveTextContent("326.28 万手");
    expect(rail.textContent).toBe(before);
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    expect(await screen.findByLabelText("指数日线图表区")).toBeInTheDocument();
    expect(screen.getByLabelText("指数右侧信息栏")).toBe(rail);
    expect(screen.getByRole("button", { name: "MACD", pressed: false })).toBeInTheDocument();
    expect(count("index-detail/page-init")).toBe(1);
    expect(count("index-detail/kline")).toBe(1);
    expect(count("index-detail/minute")).toBe(0);
    expect(count("index-rt-min")).toBe(1);
  });

  it.each([false, true])("drops previous day history on a time-share round trip (delayed=%s)", async delayed => {
    const code = "000001.SH";
    const init = makePageInit(code);
    init.capabilities.supportsTimeShare = true;
    init.chartDefaults.availablePeriods.push("timeShare");
    // Synthetic weekday calendar. The daily endpoint only issues a cursor after a full 500-bar page.
    const daily = makeOrdinaryKline();
    const dates: string[] = [];
    for (let date = Date.UTC(2026, 6, 31); dates.length < 501; date -= 86400000) {
      const day = new Date(date);
      if (![0, 6].includes(day.getUTCDay())) dates.unshift(day.toISOString().slice(0, 10));
    }
    const end = dates[0];
    const seed = { ...daily, bars: dates.slice(1).map(tradeDate => ({ ...daily.bars[0], tradeDate })),
      meta: { ...daily.meta, count: 500, nextEndDate: end } };
    const history = { ...daily, bars: [{ ...daily.bars[0], tradeDate: end }],
      dataStatus: { ...daily.dataStatus, expectedTradeDate: end, observedTradeDate: end },
      meta: { ...daily.meta, count: 1, endDate: end },
      nineTurnDataStatus: { ...daily.nineTurnDataStatus, expectedEndDate: end, observedEndDate: end } };
    let finish!: () => void;
    let signal: AbortSignal | null | undefined;
    const fetchMock = mockFetch(code, {
      pageInit: () => response(init),
      kline: (url, request) => {
        if (url.searchParams.get("endDate") !== end) return response(seed);
        signal = request?.signal;
        return delayed ? new Promise(resolve => { finish = () => resolve(response(history)); }) : response(history);
      },
      timeShare: () => response({ code: "INDEX_MINUTE_NOT_ENABLED" }, 404),
    });
    render(<IndexDetailPage tsCode={code} search="" />);
    await screen.findByLabelText("指数日线图表区");
    act(() => p4View.history!.onViewport({ firstDate: dates[1], leftDate: dates[1], direction: "history",
      remaining: 0, beyondLeft: true, gesture: Symbol() }));
    await waitFor(() => expect(signal).toBeDefined());
    if (!delayed) await waitFor(() => expect(p4View.history?.visible?.candles).toHaveLength(501));
    fireEvent.click(screen.getByRole("button", { name: "分时" }));
    await screen.findByText("该指数尚未启用分时");
    expect(signal?.aborted).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    await screen.findByLabelText("指数日线图表区");
    if (delayed) await act(async () => finish());
    expect(p4View.history?.visible).toBeNull();
    expect(p4View.history?.phase).toBe("idle");
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("/index-detail/kline"))).toHaveLength(2);
  });

  it.each([[true,false], [false,true]])("rejects inconsistent intraday eligibility %s/%s", async (flag, period) => {
    const init = makePageInit("000001.SH");
    init.capabilities.supportsTimeShare = flag;
    if (period) init.chartDefaults.availablePeriods.push("timeShare");
    mockFetch("000001.SH", { pageInit: () => response(init) });
    render(<IndexDetailPage tsCode="000001.SH" search="" />);
    await screen.findByLabelText("指数日线图表区");
    expect(screen.getByRole("button", { name: "分时" })).toBeDisabled();
  });

  it("opens the current index measurement only on the daily chart and clears it on symbol change", async () => {
    const tsCode = "000001.SH";
    const init = makePageInit(tsCode);
    init.capabilities.supportsWeeklyMonthly = true;
    init.chartDefaults.availablePeriods.push("week", "month");
    const fetchMock = mockFetch(tsCode, { pageInit: () => response(init) });
    const { rerender } = render(<IndexDetailPage search="" tsCode={tsCode} />);
    const launch = await screen.findByRole("button", { name: "单阳测顶" });
    fireEvent.click(launch);
    const dialog = within(screen.getByRole("dialog", { name: "单阳测顶" }));
    expect(dialog.getByText(tsCode)).toBeInTheDocument();
    expect(dialog.getByLabelText("测算系数")).toHaveDisplayValue("0.90");
    fireEvent.click(dialog.getByRole("button", { name: "关闭" }));
    expect(launch).toHaveFocus();
    fireEvent.click(screen.getByRole("button", { name: "周K" }));
    expect(screen.queryByRole("button", { name: "单阳测顶" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "月K" }));
    expect(screen.queryByRole("button", { name: "单阳测顶" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    fireEvent.click(await screen.findByRole("button", { name: "单阳测顶" }));
    rerender(<IndexDetailPage search="" tsCode="399006.SZ" />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([input]) => new URL(String(input), "http://localhost").searchParams.get("limit") === "2"))
      .toHaveLength(0);
  });

  it.each([false, true])("uses the local daily K-line markers for the chart and technical summary (debug=%s)", async (debug) => {
    const tsCode = "399001.SZ";
    const daily = makeOrdinaryKline(tsCode);
    const fetchMock = mockFetch(tsCode, {
      kline: () => response({
        ...daily, meta: { ...daily.meta, nextEndDate: null },
        nineTurnMarkers: [{ tradeDate: "2026-07-31", tradeTime: null, direction: "DOWN", sequenceNumber: 9, completed: true }],
      }),
    });
    const Page = debug ? IndexDetailDebugPage : IndexDetailPage;
    render(<Page search="" tsCode={tsCode} />);
    const chart = await screen.findByLabelText("指数日线图表区");
    expect(chart).toHaveAttribute("data-nine-turn-phase", "READY");
    fireEvent.click(within(chart).getByRole("button", { name: "九转序列" }));
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    const summary = within(screen.getByLabelText("九转序列摘要"));
    expect(summary.getByText("下序 9")).toBeInTheDocument();
    expect(summary.getByText("最新标记")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/index-detail/nine-turn"))).toHaveLength(0);
  });

  it("keeps the day summary empty when only an earlier local K-line has a marker", async () => {
    const tsCode = "399001.SZ";
    const daily = makeOrdinaryKline(tsCode);
    const fetchMock = mockFetch(tsCode, {
      kline: () => response({
        ...daily, meta: { ...daily.meta, nextEndDate: null },
        nineTurnMarkers: [{ tradeDate: "2026-07-30", tradeTime: null, direction: "UP", sequenceNumber: 3, completed: false }],
      }),
    });
    render(<IndexDetailPage search="" tsCode={tsCode} />);
    expect(await screen.findByLabelText("指数日线图表区")).toHaveAttribute("data-nine-turn-phase", "READY");
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    const summary = within(screen.getByLabelText("九转序列摘要"));
    expect(summary.queryByText("上序 3")).not.toBeInTheDocument();
    expect(summary.getByText("暂时空缺")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/index-detail/nine-turn"))).toHaveLength(0);
  });

  it("renders the Loaded skeleton, fixed basic fields, three tabs, and lazily cached full weights", async () => {
    const init = makePageInit();
    init.capabilities.supportsTimeShare = true;
    init.chartDefaults.availablePeriods.push("timeShare");
    const fetchMock = mockFetch("000001.SH", {
      pageInit: () => response(init),
      timeShare: () => response({ code: "INDEX_MINUTE_NOT_ENABLED" }, 404),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    expect(await screen.findByText("上证指数 000001.SH")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "返回首页" })).toBeInTheDocument();
    expect(screen.queryByLabelText("部分数据缺失")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("数据更新延迟")).not.toBeInTheDocument();
    expect(screen.getByLabelText("指数日线图表区")).toBeInTheDocument();
    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(screen.getAllByText("下跌数")).toHaveLength(1);
    expect(screen.queryByText("成交状态")).not.toBeInTheDocument();
    expect(screen.queryByText("较昨日")).not.toBeInTheDocument();
    expect(screen.queryByText("前复权")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "5分" })).toBeDisabled();
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/weights"))).toBe(false);

    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    const weightViewport = await screen.findByLabelText("权重股滚动列表");
    expect(weightViewport).toHaveAttribute("data-total-rows", "24");
    fireEvent.scroll(weightViewport, { target: { scrollTop: 320 } });
    await waitFor(() => expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/weights"))).toHaveLength(1));
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    expect(screen.getAllByText("--").length).toBeGreaterThanOrEqual(2);
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/weights"))).toHaveLength(1);
    expect(screen.getByLabelText("权重股滚动列表")).toHaveProperty("scrollTop", 320);
    const list = screen.getByLabelText("权重股滚动列表");
    fireEvent.click(screen.getByRole("button", { name: "分时" }));
    await screen.findByText("该指数尚未启用分时");
    expect(screen.getByLabelText("权重股滚动列表")).toBe(list);
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    expect(screen.getByLabelText("权重股滚动列表")).toBe(list);
    expect(list.scrollTop).toBe(320);
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/weights"))).toHaveLength(1);
  });

  it.each([false, true])("uses the current page's own K-line endpoint for week and month (debug=%s)", async (debug) => {
    const tsCode = "399001.SZ";
    const init = makePageInit(tsCode);
    init.capabilities.supportsWeeklyMonthly = true;
    init.chartDefaults.availablePeriods.push("week", "month");
    const daily = makeOrdinaryKline(tsCode);
    const fetchMock = mockFetch(tsCode, {
      pageInit: () => response(init),
      kline: (url) => {
        const period = url.searchParams.get("period");
        if (period === "day") return response(daily);
        return response({ ...daily, period, bars: daily.bars.slice(-1),
          meta: { ...daily.meta, count: 1, nextEndDate: null } });
      },
    });
    const Page = debug ? IndexDetailDebugPage : IndexDetailPage;
    render(<Page search="" tsCode={tsCode} />);
    await screen.findByLabelText("指数日线图表区");
    const quote = screen.getByLabelText("IndexHeader").textContent;
    const initialCalls = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "周K" }));
    await waitFor(() => expect(screen.getByLabelText("指数周线图表区")).toHaveAttribute("data-phase", "ready"));
    fireEvent.click(screen.getByRole("button", { name: "月K" }));
    await waitFor(() => expect(screen.getByLabelText("指数月线图表区")).toHaveAttribute("data-phase", "ready"));
    expect(screen.getByLabelText("IndexHeader").textContent).toBe(quote);
    expect(screen.queryByLabelText("指数分钟图表区")).not.toBeInTheDocument();
    const newCalls = fetchMock.mock.calls.slice(initialCalls).map(([input]) => new URL(String(input)));
    expect(newCalls).toHaveLength(2);
    expect(newCalls.map(url => url.pathname)).toEqual(Array(2).fill(
      `/api/v1/wealth/market/index-detail/${debug ? "debug/" : ""}kline`,
    ));
    expect(newCalls.map(url => [url.searchParams.get("period"), url.searchParams.get("endDate"),
      url.searchParams.get("limit")])).toEqual([
      ["week", init.asOfTradeDate, "500"], ["month", init.asOfTradeDate, "500"],
    ]);
  });

  it("renders weight rows in the contribution order supplied by the API", async () => {
    const pageInit = makePageInit("399001.SZ");
    const weights = makeWeights(pageInit, "READY");
    weights.rows = [
      { ...weights.rows[0], conCode: "600010.SH", name: "正贡献", weight: 1, contributionPoint: 2 },
      { ...weights.rows[1], conCode: "600020.SH", name: "零贡献", weight: 50, contributionPoint: 0 },
      { ...weights.rows[2], conCode: "600030.SH", name: "负贡献", weight: 99, contributionPoint: -1 },
      { ...weights.rows[3], conCode: "600040.SH", name: "贡献缺失", weight: 100, contributionPoint: null, direction: "UNKNOWN" },
    ];
    weights.coverage = {
      totalCount: 4,
      returnedCount: 4,
      contributionAvailableCount: 3,
      contributionMissingCount: 1,
      isTruncated: false,
    };
    mockFetch("399001.SZ", { weights: () => response(weights) });
    render(<IndexDetailPage search="" tsCode="399001.SZ" />);

    await screen.findByText("深证成指 399001.SZ");
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    const viewport = await screen.findByLabelText("权重股滚动列表");
    expect(Array.from(viewport.querySelectorAll(".index-weight-row small"), (node) => node.textContent)).toEqual([
      "600010.SH",
      "600020.SH",
      "600030.SH",
      "600040.SH",
    ]);
  });

  it.each([false, true])("keeps monthly rows without warnings when quotes are missing (all=%s)", async (allMissing) => {
    // LLD §25: four A-share members; three classified or none classified.
    // Use distinct supported indices so earlier tests' real module cache cannot supply their 24-row response.
    const tsCode = allMissing ? "000510.SH" : "000688.SH";
    const pageInit = makePageInit(tsCode);
    pageInit.constituentBreadth = { ...pageInit.constituentBreadth!, totalConstituentCount: 4,
      matchedCount: allMissing ? 0 : 3, missingCount: allMissing ? 4 : 1,
      upCount: allMissing ? 0 : 1, flatCount: allMissing ? 0 : 1, downCount: allMissing ? 0 : 1 };
    const weights = makeWeights(pageInit, "READY");
    weights.rows = [
      { conCode: "600001.SH", name: "上涨样本", weight: 10, changePct: allMissing ? null : 1, contributionPoint: allMissing ? null : 1, direction: allMissing ? "UNKNOWN" : "UP" },
      { conCode: "600003.SH", name: "停牌样本", weight: 30, changePct: allMissing ? null : 0, contributionPoint: allMissing ? null : 0, direction: allMissing ? "UNKNOWN" : "FLAT" },
      { conCode: "600002.SH", name: "下跌样本", weight: 20, changePct: allMissing ? null : -2, contributionPoint: allMissing ? null : -4, direction: allMissing ? "UNKNOWN" : "DOWN" },
      { conCode: "601059.SH", name: "缺行情样本", weight: 40, changePct: null, contributionPoint: null, direction: "UNKNOWN" },
    ];
    weights.coverage = { totalCount: 4, returnedCount: 4, contributionAvailableCount: allMissing ? 0 : 3, contributionMissingCount: allMissing ? 4 : 1, isTruncated: false };
    const fetchMock = mockFetch(tsCode, { pageInit: () => response(pageInit), weights: () => response(weights) });
    render(<IndexDetailPage search="" tsCode={tsCode} />);
    await screen.findByLabelText("指数日线图表区");
    expect(metricValue("upCount")).toBe(allMissing ? "0" : "1");
    expect(metricValue("flatCount")).toBe(allMissing ? "0" : "1");
    expect(metricValue("downCount")).toBe(allMissing ? "0" : "1");
    expect(screen.queryByLabelText("部分数据缺失")).not.toBeInTheDocument();
    expect(screen.queryByText(/部分基本行情|缺少 .* 个成分行情/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    const viewport = await screen.findByLabelText("权重股滚动列表");
    expect(viewport).toHaveAttribute("data-total-rows", "4");
    expect(viewport.querySelectorAll(".index-weight-row")).toHaveLength(4);
    expect(viewport.querySelector(".index-weight-row:last-child > span:last-child")).toHaveTextContent("--");
    expect(screen.queryByText("部分贡献点暂不可用，缺失值保留为 --。")).not.toBeInTheDocument();
    expect(screen.queryByText("最新价")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "基本行情" }));
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    expect(screen.getByLabelText("权重股滚动列表")).toHaveAttribute("data-total-rows", "4");
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/weights"))).toHaveLength(1);
    expect(screen.queryByLabelText("部分数据缺失")).not.toBeInTheDocument();
  });

  it("returns a direct index detail visit to the Wealth overview", async () => {
    window.history.replaceState({}, "", "/wealth/market/index/000001.SH");
    mockFetch("000001.SH");
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    expect(await screen.findByText("上证指数 000001.SH")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "返回首页" }));

    expect(window.location.pathname).toBe("/wealth/market/overview");
  });

  it("switches local minute periods without refreshing daily modules and reuses the period cache", async () => {
    const local = makePageInit("000001.SH");
    local.capabilities.supportsMinute = true;
    local.capabilities.minuteFrequencies = [1, 5, 15, 30, 60, 90, 120];
    local.capabilities.nineTurnPeriods = ["day", "5", "15", "30", "60", "90", "120"];
    local.chartDefaults.availablePeriods = ["day", "m1", "m5", "m15", "m30", "m60", "m90", "m120"];
    const fetchMock = mockFetch("000001.SH", {
      minuteIndicators: (url) => response(makeMinuteIndicatorResponse(Number(url.searchParams.get("freq")))),
      minutes: (url) => response(makeMinuteResponse(Number(url.searchParams.get("freq")))),
      pageInit: () => response(local),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    const dailyChart = await screen.findByLabelText("指数日线图表区");
    for (const name of ["VOL", "MACD", "KDJ"]) {
      expect(within(dailyChart).getByRole("button", { name, pressed: true })).toHaveClass("active");
    }
    fireEvent.click(within(dailyChart).getByRole("button", { name: "九转序列", pressed: true }));
    fireEvent.click(within(dailyChart).getByRole("button", { name: "KDJ", pressed: true }));
    fireEvent.click(screen.getByRole("button", { name: "5分" }));
    const minuteChart = await screen.findByLabelText("指数分钟图表区");
    await waitFor(() => expect(minuteChart).toHaveAttribute("data-phase", "ready"));
    await waitFor(() => expect(minuteChart).toHaveAttribute("data-nine-turn-phase", "READY"));
    expect(minuteChart).toHaveAttribute("data-freq", "5");
    expect(screen.getByLabelText("IndexHeader")).toHaveTextContent("3940.04");
    expect(within(minuteChart).getByRole("button", { name: "KDJ", pressed: false })).not.toHaveClass("active");
    expect(within(minuteChart).getByRole("button", { name: "九转序列", pressed: false })).toBeEnabled();
    const requestCount = fetchMock.mock.calls.length;
    fireEvent.click(within(minuteChart).getByRole("button", { name: "VOL", pressed: true }));
    fireEvent.click(within(minuteChart).getByRole("button", { name: "MACD", pressed: true }));
    fireEvent.click(within(minuteChart).getByRole("button", { name: "MACD", pressed: false }));
    expect(fetchMock).toHaveBeenCalledTimes(requestCount);

    fireEvent.click(screen.getByRole("button", { name: "15分" }));
    const otherMinuteChart = await screen.findByLabelText("指数分钟图表区");
    await waitFor(() => expect(otherMinuteChart).toHaveAttribute("data-phase", "ready"));
    expect(otherMinuteChart).toHaveAttribute("data-freq", "15");
    expect(within(otherMinuteChart).getByRole("button", { name: "VOL", pressed: false })).toBeInTheDocument();
    expect(within(otherMinuteChart).getByRole("button", { name: "KDJ", pressed: false })).toBeInTheDocument();
    expect(within(otherMinuteChart).getByRole("button", { name: "MACD", pressed: true })).toBeInTheDocument();
    expect(within(otherMinuteChart).getByRole("button", { name: "九转序列", pressed: false })).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    expect(within(screen.getByLabelText("指数日线图表区")).getByRole("button", { name: "KDJ", pressed: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "5分" }));
    await waitFor(() => expect(screen.getByLabelText("指数分钟图表区")).toHaveAttribute("data-phase", "ready"));
    expect(within(screen.getByLabelText("指数分钟图表区")).getByRole("button", { name: "VOL", pressed: false })).toBeInTheDocument();

    for (const endpoint of ["minutes", "minute-indicators"]) {
      const frequencies = fetchMock.mock.calls.map(([input]) => new URL(String(input)))
        .filter((url) => url.pathname.endsWith(`/index-detail/${endpoint}`))
        .map((url) => url.searchParams.get("freq"));
      expect(frequencies).toEqual(["5", "15"]);
    }
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/index-detail/kline"))).toHaveLength(1);
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/minute-nine-turn"))).toHaveLength(0);

    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    const summary = await screen.findByLabelText("九转序列摘要");
    await waitFor(() => {
      expect(Array.from(summary.querySelectorAll(".index-nine-turn-summary-row")).find(
        (row) => row.firstElementChild?.textContent === "15分钟"
      )).toHaveTextContent("上序 3");
      const independent = fetchMock.mock.calls
        .filter(([input]) => String(input).includes("/minute-nine-turn"))
        .map(([input]) => new URL(String(input)).searchParams.get("freq"));
      expect(independent.sort()).toEqual(["120", "30", "60", "90"]);
    });
  });

  it("keeps three panes and renews the limit toast on another rejected click", async () => {
    const fetchMock = mockFetch("000001.SH");
    render(<IndexDetailPage search="" tsCode="000001.SH" />);
    const chart = within(await screen.findByLabelText("指数日线图表区"));
    const requestCount = fetchMock.mock.calls.length;
    const structure = chart.getByRole("button", { name: "量化结构", pressed: false });
    const kdj = chart.getByRole("button", { name: "KDJ", pressed: true });
    const nineTurn = chart.getByRole("button", { name: "九转序列", pressed: true });
    const limitMessage = "最多展示3个技术指标，请取消一个后再打开";
    vi.useFakeTimers();
    try {
      fireEvent.click(structure);
      expect(screen.getByText(limitMessage)).toBeInTheDocument();
      expect(structure).toHaveAttribute("aria-pressed", "false");
      expect(kdj).toHaveAttribute("aria-pressed", "true");
      fireEvent.click(kdj);
      fireEvent.click(structure);
      expect(structure).toHaveAttribute("aria-pressed", "true");
      expect(nineTurn).toHaveAttribute("aria-pressed", "true");
      fireEvent.click(nineTurn);
      expect(nineTurn).toHaveAttribute("aria-pressed", "false");
      expect(structure).toHaveAttribute("aria-pressed", "true");
      fireEvent.click(structure);
      expect(nineTurn).toHaveAttribute("aria-pressed", "false");
      fireEvent.click(structure);
      fireEvent.click(nineTurn);
      expect(structure).toHaveAttribute("aria-pressed", "true");
      expect(nineTurn).toHaveAttribute("aria-pressed", "true");
      act(() => vi.advanceTimersByTime(1000));
      fireEvent.click(kdj);
      expect(kdj).toHaveAttribute("aria-pressed", "false");
      act(() => vi.advanceTimersByTime(800));
      expect(screen.getByText(limitMessage)).toBeInTheDocument();
      act(() => vi.advanceTimersByTime(1000));
      expect(screen.queryByText(limitMessage)).not.toBeInTheDocument();
      expect(fetchMock).toHaveBeenCalledTimes(requestCount);
    } finally {
      vi.useRealTimers();
    }
  });

  it("restores the structure after an unsupported period only while there is space", async () => {
    const local = makePageInit("000001.SH");
    local.capabilities.supportsMinute = true;
    local.capabilities.minuteFrequencies = [5, 90];
    local.chartDefaults.availablePeriods = ["day", "m5", "m90"];
    mockFetch("000001.SH", {
      minutes: (url) => response(makeMinuteResponse(Number(url.searchParams.get("freq")))),
      minuteIndicators: (url) => response(makeMinuteIndicatorResponse(Number(url.searchParams.get("freq")))),
      pageInit: () => response(local),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);
    await screen.findByLabelText("指数日线图表区");
    const structure = () => screen.getByRole("button", { name: "量化结构" });
    fireEvent.click(screen.getByRole("button", { name: "KDJ" }));
    fireEvent.click(structure());
    fireEvent.click(screen.getByRole("button", { name: "5分" }));
    await waitFor(() => expect(structure()).toBeDisabled());
    expect(structure()).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(screen.getByRole("button", { name: "90分" }));
    await waitFor(() => expect(structure()).toHaveAttribute("aria-pressed", "true"));
    fireEvent.click(screen.getByRole("button", { name: "5分" }));
    await waitFor(() => expect(structure()).toBeDisabled());
    fireEvent.click(screen.getByRole("button", { name: "KDJ" }));
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    expect(structure()).toBeEnabled();
    expect(structure()).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "KDJ", pressed: true })).toBeInTheDocument();
  });

  it("resets all indicator toggles on each index change, including a return to the first index", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input));
      const tsCode = url.searchParams.get("tsCode") === "399001.SZ" ? "399001.SZ" : "000001.SH";
      const pageInit = makePageInit(tsCode);
      if (url.pathname.endsWith("/major-indices")) return response(makeMajorIndices(tsCode, pageInit));
      if (url.pathname.endsWith("/page-init")) return response(pageInit);
      if (url.pathname.endsWith("/kline")) return response(makeOrdinaryKline(tsCode));
      return response({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<IndexDetailPage search="" tsCode="000001.SH" />);
    const expectAllOn = () => {
      const chart = within(screen.getByLabelText("指数日线图表区"));
      for (const name of ["VOL", "MACD", "KDJ", "九转序列"]) {
        expect(chart.getByRole("button", { name, pressed: true })).toHaveClass("active");
      }
    };

    expect(await screen.findByText("上证指数 000001.SH")).toBeInTheDocument();
    expectAllOn();
    fireEvent.click(screen.getByRole("button", { name: "KDJ", pressed: true }));
    fireEvent.click(screen.getByRole("button", { name: "九转序列", pressed: true }));
    rerender(<IndexDetailPage search="" tsCode="399001.SZ" />);
    expect(await screen.findByText("深证成指 399001.SZ")).toBeInTheDocument();
    expectAllOn();
    fireEvent.click(screen.getByRole("button", { name: "MACD", pressed: true }));
    rerender(<IndexDetailPage search="" tsCode="000001.SH" />);
    expect(await screen.findByText("上证指数 000001.SH")).toBeInTheDocument();
    expectAllOn();
  });

  it("uses the page-init matrix for index nine-turn and keeps 1 minute at zero requests", async () => {
    const local = makePageInit("000001.SH");
    local.capabilities.supportsMinute = true;
    local.capabilities.minuteFrequencies = [1, 5, 15, 30, 60, 90, 120];
    local.capabilities.nineTurnPeriods = ["day", "5", "15", "30", "60", "90", "120"];
    local.chartDefaults.availablePeriods = ["day", "m1", "m5", "m15", "m30", "m60", "m90", "m120"];
    const fetchMock = mockFetch("000001.SH", {
      minuteIndicators: (url) => response(makeMinuteIndicatorResponse(Number(url.searchParams.get("freq")))),
      minutes: (url) => response(makeMinuteResponse(Number(url.searchParams.get("freq")))),
      pageInit: () => response(local),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("button", { name: "九转序列", pressed: true }));
    fireEvent.click(screen.getByRole("button", { name: "1分" }));
    await waitFor(() => expect(screen.getByLabelText("指数分钟图表区")).toHaveAttribute("data-phase", "ready"));
    expect(screen.getByLabelText("指数分钟图表区")).toHaveAttribute("data-nine-turn-phase", "UNSUPPORTED");
    expect(screen.getByRole("button", { name: "九转序列", pressed: false })).toBeDisabled();
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/minute-nine-turn"))).toHaveLength(0);

    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    const summary = await screen.findByLabelText("九转序列摘要");
    await waitFor(() => expect(summary).toHaveTextContent("上序 3"));
    const rows = Array.from(summary.querySelectorAll(".index-nine-turn-summary-row"));
    expect(rows.map((row) => row.firstElementChild?.textContent)).toEqual(["日线", "15分钟", "30分钟", "60分钟", "90分钟", "120分钟"]);
    await waitFor(() => expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/minute-nine-turn"))).toHaveLength(5));
    const requestedSummaryFrequencies = fetchMock.mock.calls
      .filter(([input]) => String(input).includes("/minute-nine-turn"))
      .map(([input]) => new URL(String(input)).searchParams.get("freq"));
    expect(requestedSummaryFrequencies.sort()).toEqual(["120", "15", "30", "60", "90"]);
    const dailyNineTurn = fetchMock.mock.calls.filter(([input]) => String(input).includes("/index-detail/nine-turn"));
    expect(dailyNineTurn).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "日K" }));
    expect(screen.getByRole("button", { name: "九转序列", pressed: false })).toBeEnabled();
  });

  it("keeps North Exchange 50 minute data and nine-turn as local source-empty states", async () => {
    const local = makePageInit("899050.BJ");
    local.capabilities.supportsMinute = true;
    local.capabilities.minuteFrequencies = [1, 5, 15, 30, 60, 90, 120];
    local.capabilities.nineTurnPeriods = ["day", "5", "15", "30", "60", "90", "120"];
    local.chartDefaults.availablePeriods = ["day", "m1", "m5", "m15", "m30", "m60", "m90", "m120"];
    mockFetch("899050.BJ", {
      minuteNineTurn: (url) => response(makeEmptyIndexNineTurnResponse("899050.BJ", url.searchParams.get("freq") as "5" | "15" | "30" | "60" | "90" | "120")),
      minutes: (url) => response(makeEmptyMinuteResponse(Number(url.searchParams.get("freq")), "899050.BJ")),
      pageInit: () => response(local),
    });
    render(<IndexDetailPage search="" tsCode="899050.BJ" />);

    await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("button", { name: "60分" }));
    const chart = await screen.findByLabelText("指数分钟图表区");
    await waitFor(() => expect(chart).toHaveAttribute("data-phase", "empty"));
    await waitFor(() => expect(chart).toHaveAttribute("data-nine-turn-phase", "SOURCE_EMPTY"));
  });

  it.each(["000001.SH", "399001.SZ", "399006.SZ", "000688.SH", "000300.SH", "000905.SH", "000852.SH", "899050.BJ", "000510.SH", "000016.SH"])(
    "shows the first daily page rails for %s without a separate request",
    async (tsCode) => {
      const fetchMock = mockFetch(tsCode);
      const name = makePageInit(tsCode).index.name;
      render(<IndexDetailPage search="" tsCode={tsCode} />);
      expect(await screen.findByText(`${name} ${tsCode}`)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
      expect(screen.getByText(`${name} · 日线`)).toBeInTheDocument();
      expect(screen.getByText("短期上轨").nextElementSibling).toHaveTextContent("3952.00");
      const urls = fetchMock.mock.calls.map(([input]) => String(input));
      expect(urls.filter(url => url.includes("/index-detail/kline"))).toHaveLength(1);
      expect(urls.some(url => url.includes("/trend-channel"))).toBe(false);
    },
  );

  it("renders the Figma loading skeleton without stale detail values", () => {
    let resolvePageInit: ((value: Response) => void) | undefined;
    mockFetch("000001.SH", { pageInit: () => new Promise((resolve) => { resolvePageInit = resolve; }) });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    expect(screen.getByLabelText("正在加载指数行情")).toBeInTheDocument();
    expect(screen.getByText("正在读取日线与技术指标")).toBeInTheDocument();
    expect(screen.queryByText("3940.04")).not.toBeInTheDocument();
    act(() => resolvePageInit?.(response(makePageInit())));
  });

  it("renders Empty with the stable shell, exactly fifteen placeholder metrics, and no downstream request", async () => {
    const replaceState = vi.spyOn(window.history, "replaceState");
    const empty = makePageInit();
    empty.asOfTradeDate = null;
    empty.quote = null;
    empty.dailyBasic = null;
    empty.constituentBreadth = null;
    empty.dataStatus = { status: "EMPTY", expectedTradeDate: "2026-07-31", observedTradeDate: null };
    const fetchMock = mockFetch("000001.SH", { pageInit: () => response(empty) });
    render(<IndexDetailPage search="?tradeDate=2026-07-31" tsCode="000001.SH" />);

    expect(await screen.findByText("暂无指数日线数据")).toBeInTheDocument();
    expect(screen.getByText("上证指数 000001.SH")).toBeInTheDocument();
    expect(document.querySelectorAll("[data-metric-key]")).toHaveLength(15);
    expect([...document.querySelectorAll("[data-metric-key] b")].every((node) => node.textContent === "--")).toBe(true);
    expect(screen.getByText("暂无数据")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/kline"))).toBe(false);
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/trend-channel"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "查看最近交易日" }));
    expect(replaceState).toHaveBeenCalledWith(expect.any(Object), "", "/wealth/market/index/000001.SH");
    replaceState.mockRestore();
  });

  it("maps 500 to the full-width Error panel and retries the whole page", async () => {
    const fetchMock = mockFetch("000001.SH", {
      pageInit: () => response({ code: "ID_QUERY_FAILED", message: "数据库暂时不可用" }, 500),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    expect(await screen.findByText("指数详情加载失败")).toBeInTheDocument();
    expect(screen.getByText("ERROR · 请求未完成")).toBeInTheDocument();
    expect(screen.getByLabelText("MainContent")).toHaveClass("full");
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));
    await waitFor(() => expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/page-init"))).toHaveLength(2));
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/kline"))).toBe(false);
  });

  it("maps 403 to Forbidden and stops kline, trend, and weights requests", async () => {
    const fetchMock = mockFetch("000001.SH", {
      pageInit: () => response({ code: "HTTP_403", message: "Forbidden" }, 403),
    });
    render(<IndexDetailPage search="" tsCode="000001.SH" />);

    expect(await screen.findByText("暂无访问权限")).toBeInTheDocument();
    expect(screen.getByText("403 · FORBIDDEN")).toBeInTheDocument();
    expect(screen.getByLabelText("MainContent")).toHaveClass("full");
    expect(fetchMock.mock.calls.some(([input]) => /\/index-detail\/(kline|weights)/.test(String(input)))).toBe(false);
    expect(fetchMock.mock.calls.some(([input]) => String(input).includes("/trend-channel"))).toBe(false);
  });

  it("maps ID_NOT_FOUND to the 404 shell and stops downstream requests", async () => {
    const fetchMock = mockFetch("999999.SH", {
      pageInit: () => response({ code: "ID_NOT_FOUND", message: "指数不在正式名单" }, 404),
    });
    render(<IndexDetailPage search="" tsCode="999999.SH" />);

    expect(await screen.findByText("指数不存在")).toBeInTheDocument();
    expect(screen.getByText("404 · NOT FOUND")).toBeInTheDocument();
    expect(screen.getByText("指数详情 999999.SH")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => /\/index-detail\/(kline|weights)/.test(String(input)))).toBe(false);
  });

  it("maps ID_REQUEST_INVALID to the request-error shell", async () => {
    const fetchMock = mockFetch("000001.SH", {
      pageInit: () => response({ code: "ID_REQUEST_INVALID", message: "tradeDate 无效" }, 400),
    });
    render(<IndexDetailPage search="?tradeDate=invalid" tsCode="000001.SH" />);

    expect(await screen.findByText("指数请求无效")).toBeInTheDocument();
    expect(screen.getByText("400 · INVALID REQUEST")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([input]) => /\/index-detail\/(kline|weights)/.test(String(input)))).toBe(false);
  });

  it("keeps Loaded data for Partial and derives the warning from the actual missing fields", async () => {
    const partial = makePageInit("399001.SZ");
    partial.quote = { ...partial.quote!, amount: null };
    partial.dailyBasic = { ...partial.dailyBasic!, peTtm: null };
    partial.constituentBreadth = { ...partial.constituentBreadth!, upCount: 1704, missingCount: 7, matchedCount: 2345 };
    partial.dataStatus = { status: "PARTIAL", expectedTradeDate: "2026-07-31", observedTradeDate: "2026-07-31" };
    mockFetch("399001.SZ", { pageInit: () => response(partial) });
    render(<IndexDetailPage search="" tsCode="399001.SZ" />);

    expect(await screen.findByLabelText("指数日线图表区")).toBeInTheDocument();
    expect(metricValue("amount")).toBe("--");
    expect(metricValue("peTtm")).toBe("--");
    expect(metricValue("preClose")).not.toBe("--");
    const notice = screen.getByLabelText("部分数据缺失");
    expect(notice).toHaveTextContent("金额");
    expect(notice).toHaveTextContent("TTM 市盈率");
    expect(notice).not.toHaveTextContent("成分涨跌统计");
    // The live partial page must scroll its warning with the active tab, above
    // the usable data; an overlay outside the panel used to obscure that data.
    expect(screen.getByRole("tabpanel").firstElementChild).toBe(notice);
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    expect(screen.getByRole("tabpanel").firstElementChild).toBe(notice);
    expect(screen.getByLabelText("指数日线图表区")).toBeInTheDocument();
  });

  it("generates a different Partial warning when a different field is missing", async () => {
    const partial = makePageInit("000300.SH");
    partial.dailyBasic = { ...partial.dailyBasic!, pb: null };
    partial.dataStatus = { status: "PARTIAL", expectedTradeDate: "2026-07-31", observedTradeDate: "2026-07-31" };
    mockFetch("000300.SH", { pageInit: () => response(partial) });
    render(<IndexDetailPage search="" tsCode="000300.SH" />);

    const notice = await screen.findByLabelText("部分数据缺失");
    expect(notice).toHaveTextContent("市净率");
    expect(notice).not.toHaveTextContent("金额、TTM 市盈率、平盘数");
    expect(metricValue("pb")).toBe("--");
  });

  it("renders Delayed with the observed and expected dates while preserving the chart", async () => {
    const delayed = makePageInit("399006.SZ");
    delayed.dataStatus = { status: "DELAYED", expectedTradeDate: "2026-08-03", observedTradeDate: "2026-07-31" };
    mockFetch("399006.SZ", { pageInit: () => response(delayed) });
    render(<IndexDetailPage search="" tsCode="399006.SZ" />);

    expect(await screen.findByLabelText("指数日线图表区")).toBeInTheDocument();
    expect(screen.getByLabelText("数据更新延迟")).toHaveTextContent("数据更新至 2026-07-31，预期交易日为 2026-08-03");
    expect(screen.getByRole("tabpanel").firstElementChild).toBe(screen.getByLabelText("数据更新延迟"));
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    expect(screen.getByRole("tabpanel").firstElementChild).toBe(screen.getByLabelText("数据更新延迟"));
    expect(screen.queryByLabelText("部分数据缺失")).not.toBeInTheDocument();
  });

  it.each([
    { Page: IndexDetailPage, path: "/index-detail/kline" },
    { Page: IndexDetailDebugPage, path: "/index-detail/debug/kline" },
  ])("retries $path when Shenzhen daily rails are missing", async ({ Page, path }) => {
    const tsCode = "399001.SZ";
    let calls = 0;
    const fetchMock = mockFetch(tsCode, {
      kline: () => {
        const data = makeOrdinaryKline(tsCode);
        if (++calls === 1) {
          return response({ ...data, bars: data.bars.map(bar => ({ ...bar,
            factors: { ma: bar.factors.ma, boll: bar.factors.boll, macd: bar.factors.macd, kdj: bar.factors.kdj },
          })) });
        }
        return response(data);
      },
    });
    render(<Page search="" tsCode={tsCode} />);
    expect(await screen.findByRole("button", { name: "重新加载" })).toBeInTheDocument();
    expect(screen.queryByLabelText("指数日线图表区")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重新加载" }));
    expect(await screen.findByLabelText("指数日线图表区")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    expect(screen.getByText("深证成指 · 日线")).toBeInTheDocument();
    expect(screen.getByText("短期上轨").nextElementSibling).toHaveTextContent("3952.00");
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/trend-channel"))).toHaveLength(0);
    const klineRequests = fetchMock.mock.calls.map(([input]) => String(input)).filter(url => url.includes(path));
    expect(klineRequests).toHaveLength(2);
    expect(klineRequests[1]).toBe(klineRequests[0]);
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/page-init"))).toHaveLength(1);
  });

  it("keeps the missing index pre-close warning and retries only the weights module", async () => {
    let weightCalls = 0;
    const pageInit = makePageInit("000905.SH");
    pageInit.quote = { ...pageInit.quote!, preClose: null };
    const partialWeights = makeWeights(pageInit, "PARTIAL");
    partialWeights.rows = partialWeights.rows.map(row => ({ ...row, contributionPoint: null }));
    partialWeights.coverage = { ...partialWeights.coverage, contributionAvailableCount: 0, contributionMissingCount: 24 };
    const readyWeights = makeWeights(pageInit, "READY");
    const fetchMock = mockFetch("000905.SH", {
      weights: () => response(++weightCalls === 1 ? partialWeights : readyWeights),
    });
    render(<IndexDetailPage search="" tsCode="000905.SH" />);

    await screen.findByText("深证成指 000905.SH");
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    expect(await screen.findByText("部分贡献点暂不可用，缺失值保留为 --。")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await waitFor(() => expect(screen.queryByText("部分贡献点暂不可用，缺失值保留为 --。")).not.toBeInTheDocument());
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/weights"))).toHaveLength(2);
    expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("/kline"))).toHaveLength(1);
  });

  it("does not let a stale page-init response overwrite a newly selected index", async () => {
    let resolveFirst: ((value: Response) => void) | undefined;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/major-indices")) return response(makeMajorIndices("399001.SZ", makePageInit("399001.SZ")));
      if (url.includes("tsCode=000001.SH") && url.includes("/page-init")) return new Promise<Response>((resolve) => { resolveFirst = resolve; });
      if (url.includes("tsCode=399001.SZ") && url.includes("/page-init")) return response(makePageInit("399001.SZ"));
      if (url.includes("tsCode=399001.SZ") && url.includes("/kline")) return response(makeOrdinaryKline("399001.SZ"));
      return response({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<IndexDetailPage search="" tsCode="000001.SH" />);
    rerender(<IndexDetailPage search="" tsCode="399001.SZ" />);

    expect(await screen.findByText("深证成指 399001.SZ")).toBeInTheDocument();
    await act(async () => { resolveFirst?.(response(makePageInit("000001.SH"))); });
    expect(screen.queryByText("上证指数 000001.SH")).not.toBeInTheDocument();
    expect(screen.getByText("深证成指 399001.SZ")).toBeInTheDocument();
  });

  it("removes the loaded index immediately while the next index request is pending", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/major-indices")) return response(makeMajorIndices("000001.SH", makePageInit("000001.SH")));
      if (url.includes("tsCode=000001.SH") && url.includes("/page-init")) return response(makePageInit("000001.SH"));
      if (url.includes("tsCode=000001.SH") && url.includes("/kline")) return response(makeOrdinaryKline("000001.SH"));
      if (url.includes("tsCode=399001.SZ") && url.includes("/page-init")) return new Promise<Response>(() => undefined);
      return response({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);
    const { rerender } = render(<IndexDetailPage search="" tsCode="000001.SH" />);
    expect(await screen.findByLabelText("IndexHeader")).toHaveTextContent("3940.04");

    rerender(<IndexDetailPage search="" tsCode="399001.SZ" />);
    expect(screen.getByLabelText("正在加载指数行情")).toBeInTheDocument();
    expect(screen.queryByLabelText("IndexHeader")).not.toBeInTheDocument();
  });
});

interface MockFetchOptions {
  minuteNineTurn?: (url: URL) => Response | Promise<Response>;
  kline?: (url: URL, request?: RequestInit) => Response | Promise<Response>;
  minuteIndicators?: (url: URL) => Response | Promise<Response>;
  minutes?: (url: URL) => Response | Promise<Response>;
  timeShare?: () => Response | Promise<Response>;
  pageInit?: () => Response | Promise<Response>;
  weights?: () => Response | Promise<Response>;
}

function mockFetch(tsCode: string, options: MockFetchOptions = {}) {
  const pageInit = makePageInit(tsCode);
  const kline = makeOrdinaryKline(tsCode);
  const weights = makeWeights(pageInit, "READY");
  const majorIndices = makeMajorIndices(tsCode, pageInit);
  const fetchMock = vi.fn(async (input: RequestInfo | URL, request?: RequestInit) => {
    const url = String(input);
    if (url.includes("/major-indices")) return response(majorIndices);
    if (url.includes("/realtime/index-rt-min")) return options.timeShare?.() ?? response({}, 404);
    if (url.includes("/index-detail/page-init") || url.includes("/index-detail/debug/page-init")) return options.pageInit?.() ?? response(pageInit);
    if (url.includes("/index-detail/kline") || url.includes("/index-detail/debug/kline")) return options.kline?.(new URL(url), request) ?? response(kline);
    if (url.includes("/index-detail/minute-indicators")) return options.minuteIndicators?.(new URL(url)) ?? response({}, 404);
    if (url.includes("/index-detail/minutes")) return options.minutes?.(new URL(url)) ?? response({}, 404);
    if (url.includes("/index-detail/minute-nine-turn")) {
      const parsed = new URL(url);
      return options.minuteNineTurn?.(parsed) ?? response(makeIndexNineTurnResponse(tsCode, parsed.searchParams.get("freq") as "5" | "15" | "30" | "60" | "90" | "120"));
    }
    if (url.includes("/index-detail/weights") || url.includes("/index-detail/debug/weights")) return options.weights?.() ?? response(weights);
    return new Response("{}", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function makeIndexNineTurnResponse(tsCode: string, period: "day" | "5" | "15" | "30" | "60" | "90" | "120", count = 1) {
  const tradeTime = period === "day" ? null : "2026-07-31T09:49:00+08:00";
  const marker = { completed: false, direction: "UP" as const, sequenceNumber: 3 as const, tradeDate: "2026-07-31", tradeTime };
  return {
    dataStatus: { code: null, expectedEndDate: "2026-07-31", message: null, observedEndDate: "2026-07-31", status: "READY" as const },
    debugInfo: null,
    latestMarker: marker,
    markers: [marker],
    meta: { comparisonLag: 4 as const, endDate: "2026-07-31", formulaVersion: 1 as const, hasMore: false, limit: period === "day" ? 300 : 500, markerCount: 1, matchedRowCount: count, missingRowCount: 0, nextCursor: null, observedEndDate: "2026-07-31", observedStartDate: "2026-07-31", signalThreshold: 9 as const, sourceRowCount: count, startDate: null },
    period,
    subjectType: "index" as const,
    tsCode,
  };
}

function makeEmptyIndexNineTurnResponse(tsCode: string, period: "5" | "15" | "30" | "60" | "90" | "120") {
  return {
    dataStatus: { code: "NT_SOURCE_NOT_READY", expectedEndDate: "2026-07-31", message: "当前数据源不覆盖该指数分钟九转。", observedEndDate: null, status: "EMPTY" as const },
    debugInfo: null,
    latestMarker: null,
    markers: [],
    meta: { comparisonLag: 4 as const, endDate: "2026-07-31", formulaVersion: 1 as const, hasMore: false, limit: 500, markerCount: 0, matchedRowCount: 0, missingRowCount: 0, nextCursor: null, observedEndDate: null, observedStartDate: null, signalThreshold: 9 as const, sourceRowCount: 0, startDate: null },
    period,
    subjectType: "index" as const,
    tsCode,
  };
}

function makeMinuteResponse(freq: number, tsCode = "000001.SH") {
  return {
    tsCode,
    freq,
    bars: Array.from({ length: 20 }, (_, index) => ({
      tsCode, freq, tradeDate: "2026-07-31",
      tradeTime: `2026-07-31T09:${String(30 + index).padStart(2, "0")}:00+08:00`,
      open: 10 + index, high: 11 + index, low: 9 + index, close: 10.5 + index,
      vol: 100 + index, amount: 1000 + index, exchange: "SSE",
    })).reverse(),
    nineTurn: freq === 1 ? null : makeIndexNineTurnResponse(tsCode, String(freq) as "5" | "15" | "30" | "60" | "90" | "120", 20),
    meta: { count: 20, limit: 500, hasMore: false, nextCursor: null, startDate: null, endDate: "2026-07-31", observedStartDate: "2026-07-31", observedEndDate: "2026-07-31" },
    dataStatus: { status: "READY", code: null, expectedEndDate: "2026-07-31", observedEndDate: "2026-07-31", message: null },
  };
}

function makeEmptyMinuteResponse(freq: number, tsCode: string) {
  return {
    tsCode,
    freq,
    bars: [],
    nineTurn: freq === 1 ? null : makeEmptyIndexNineTurnResponse(tsCode, String(freq) as "5" | "15" | "30" | "60" | "90" | "120"),
    meta: { count: 0, limit: 500, hasMore: false, nextCursor: null, startDate: null, endDate: "2026-07-31", observedStartDate: null, observedEndDate: null },
    dataStatus: { status: "EMPTY" as const, code: "IM_SOURCE_NOT_READY", expectedEndDate: "2026-07-31", observedEndDate: null, message: "当前数据源不覆盖北证50分钟数据。" },
  };
}

function makeMinuteIndicatorResponse(freq: number, tsCode = "000001.SH") {
  const bars = makeMinuteResponse(freq, tsCode);
  return {
    tsCode: bars.tsCode,
    freq,
    items: bars.bars.map((bar, index) => ({
      tsCode: bar.tsCode, freq, tradeDate: bar.tradeDate, tradeTime: bar.tradeTime,
      ma5: 10 + index, ma10: null, ma20: null, ma30: null, ma60: null, ma90: null, ma250: null,
      bollMiddle: null, bollUpper: null, bollLower: null,
      macdDif: .1, macdDea: .05, macd: .1, kdjK: 50, kdjD: 45, kdjJ: 60,
      paramsKey: "ma_5_10_20_30_60_90_250__boll_20_2__macd_12_26_9__kdj_9_3_3",
      indicatorVersion: 1,
    })),
    meta: bars.meta,
    dataStatus: bars.dataStatus,
  };
}

function makeWeights(pageInit: ReturnType<typeof makePageInit>, status: "READY" | "PARTIAL"): IndexDetailWeightsResponseDto {
  return {
    indexRef: { tsCode: pageInit.index.tsCode, name: pageInit.index.name }, contributionTradeDate: "2026-07-31", weightTradeDate: "2026-07-31", isEstimated: true as const,
    rows: Array.from({ length: 24 }, (_, index) => ({ conCode: `600${String(index).padStart(3, "0")}.SH`, name: `成分股${index + 1}`, weight: 5 - index * .1, changePct: 1, contributionPoint: status === "PARTIAL" && index === 23 ? null : .12 - index * .01, direction: (index % 2 === 0 ? "UP" : "DOWN") as "UP" | "DOWN" })),
    coverage: { totalCount: 24, returnedCount: 24, contributionAvailableCount: status === "READY" ? 24 : 23, contributionMissingCount: status === "READY" ? 0 : 1, isTruncated: false as const },
    dataStatus: { status, expectedTradeDate: "2026-07-31", observedTradeDate: "2026-07-31" },
    note: "基于最新月度权重估算，非指数公司官方归因" as const,
    debugInfo: null,
  };
}

function makeMajorIndices(tsCode: string, pageInit: ReturnType<typeof makePageInit>) {
  return { pageStatus: { status: "READY", displayText: "已就绪" }, majorIndices: { definition: { definitionKey: "major", version: "1", fixedCount: 10 }, rows: [{ subject: { subjectType: "index", subjectCode: tsCode, subjectName: pageInit.index.name }, point: 3940.04, changePct: 1.02, direction: "UP" }] }, tradingDay: pageInit.pageContext };
}

function metricValue(key: string): string | null | undefined {
  return document.querySelector(`[data-metric-key="${key}"] b`)?.textContent;
}

function response(payload: unknown, status = 200) { return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } }); }


describe("ordinary and debug entry points", () => {
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

  it("uses separate basic URLs and caches weights under the requested address", async () => {
    const page = makePageInit("000510.SH");
    page.asOfTradeDate = "2026-07-29";
    const kline = makeOrdinaryKline("000510.SH");
    kline.bars = [{ ...kline.bars[0]!, tradeDate: "2026-07-29" }];
    kline.meta = { ...kline.meta, count: 1, endDate: "2026-07-29" };
    kline.dataStatus = { status: "READY", expectedTradeDate: "2026-07-29", observedTradeDate: "2026-07-29" };
    kline.nineTurnDataStatus = { ...kline.nineTurnDataStatus, expectedEndDate: "2026-07-29", observedEndDate: "2026-07-29" };
    const fetcher = mockFetch("000510.SH", { pageInit: () => response(page), kline: () => response(kline) });
    const { rerender } = render(<IndexDetailPage tsCode="000510.SH" search="" />);
    await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    await screen.findByLabelText("权重股滚动列表");
    rerender(<IndexDetailDebugPage tsCode="000510.SH" search="?debug=1" />);
    await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    await screen.findByLabelText("权重股滚动列表");
    rerender(<IndexDetailPage tsCode="000510.SH" search="" />);
    await screen.findByLabelText("指数日线图表区");
    fireEvent.click(screen.getByRole("tab", { name: "权重股贡献" }));
    await screen.findByLabelText("权重股滚动列表");
    const urls = fetcher.mock.calls.map(([url]) => new URL(String(url), location.origin));
    for (const name of ["page-init", "kline", "weights"]) {
      expect(urls.some(url => url.pathname.endsWith(`/debug/${name}`))).toBe(true);
      expect(urls.some(url => url.pathname.endsWith(`/index-detail/${name}`))).toBe(true);
    }
    expect(urls.filter(url => url.pathname.endsWith("/weights"))).toHaveLength(2);
    expect(urls.some(url => url.searchParams.has("debug"))).toBe(false);
  });

  it.each(["000001.SH","399001.SZ","399006.SZ","000688.SH","000300.SH","000905.SH","000852.SH","000510.SH","000016.SH"])
    ("enables recognition after validating %s", async tsCode => {
      mockFetch(tsCode);
      render(<IndexDetailPage tsCode={tsCode} search="" />);
      await screen.findByLabelText("指数日线图表区");
      expect(p4View.recognitionEnabled).toBe(true);
    });

  it.each(["production", "north-index"])("keeps recognition unavailable for %s", async mode => {
    if (mode === "production") vi.stubEnv("DEV", false);
    const tsCode = mode === "production" ? "000001.SH" : "899050.BJ";
    mockFetch(tsCode);
    render(<IndexDetailPage tsCode={tsCode} search="" />);
    await screen.findByLabelText("指数日线图表区");
    expect(p4View.recognitionEnabled).toBe(false);
  });

  it.each([false, true])("keeps forecast eligible when the main chart switches periods, debug=%s", async debug => {
    const rows = Object.fromEntries(["day","m30","m60","m90","m120"].map(period => [period, { phase: "idle", response: null, error: "" }]));
    const forecast = vi.spyOn(forecastHook, "useXxmForecast").mockReturnValue({
      rows: rows as ReturnType<typeof forecastHook.useXxmForecast>["rows"], retry: vi.fn(),
    });
    const local = makePageInit("000001.SH");
    local.capabilities.supportsMinute = true;
    local.capabilities.minuteFrequencies = [5, 90];
    local.capabilities.nineTurnPeriods = ["day", "5", "90"];
    local.chartDefaults.availablePeriods = ["day", "m5", "m90"];
    mockFetch("000001.SH", { pageInit: () => response(local),
      minutes: url => response(makeMinuteResponse(Number(url.searchParams.get("freq")))),
      minuteIndicators: url => response(makeMinuteIndicatorResponse(Number(url.searchParams.get("freq")))) });
    const Page = debug ? IndexDetailDebugPage : IndexDetailPage;
    render(<Page tsCode="000001.SH" search={debug ? "?debug=1" : ""} />);
    await screen.findByLabelText("指数日线图表区");
    expect(forecast).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("tab", { name: "技术面" }));
    for (const label of ["5分", "90分"]) {
      fireEvent.click(screen.getByRole("button", { name: label }));
      await waitFor(() => expect(screen.getByLabelText("指数分钟图表区")).toHaveAttribute("data-phase", "ready"));
      expect(forecast.mock.lastCall?.[0]).toMatchObject({ active: true, enabled: true, minutes: true });
    }
  });
});
