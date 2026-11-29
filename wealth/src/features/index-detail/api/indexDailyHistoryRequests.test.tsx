import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useIndexDetailController } from "../controller/useIndexDetailController";
import { makeKline, makeOrdinaryKline, makePageInit } from "../testing/indexDetailTestFixtures";
import { fetchDebugKline } from "../debug/apiClient";
import { fetchStockDetailKline } from "../../stock-detail/api/stockDetailApiClient";
import { fetchStockMinuteChart } from "../../stock-detail/api/stockMinuteApiClient";
import {
  fetchIndexDetailKline, fetchIndexDetailMinuteIndicators, fetchIndexDetailMinutes,
} from "./indexDetailApiClient";
import { loadIndexNineTurnSeries } from "./indexNineTurnLoader";
import { buildIndexDetailViewModel, toCandlePoint } from "./indexDetailViewModelAdapter";

// Inputs follow the current Kline/PageInit DTO through the existing fixture
// builders. Expected request parameters below
// are literal values from LLD 15.4.1, not derived from the page constant.
afterEach(() => vi.unstubAllGlobals());

describe("index daily history requests", () => {
  it("sends only the supported minute query parameters including the minute nine-turn lookup", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(Response.json({})));
    vi.stubGlobal("fetch", fetch);
    const minute = {
      tsCode: "000001.SH", freq: 30 as const, startDate: "2026-07-30",
      endDate: "2026-07-31", limit: 300, cursor: "next-page",
    };
    await fetchIndexDetailMinutes(minute);
    await fetchIndexDetailMinuteIndicators(minute);
    await fetchStockMinuteChart({ ...minute, tsCode: "600000.SH" });
    await loadIndexNineTurnSeries({
      subjectType: "index", tsCode: minute.tsCode, period: "30",
      endDate: minute.endDate, limit: 500,
    }, {});

    const urls = fetch.mock.calls.map(([input]) => new URL(String(input)));
    for (const url of urls.slice(0, 3)) {
      expect(url.searchParams.has("startDate")).toBe(false);
      expect(url.searchParams.get("endDate")).toBe("2026-07-31");
      expect(url.searchParams.get("limit")).toBe("300");
      expect(url.searchParams.get("cursor")).toBe("next-page");
    }
    expect(urls[3]!.pathname).toBe("/api/v1/wealth/market/index-detail/minute-nine-turn");
    expect(Object.fromEntries(urls[3]!.searchParams)).toEqual({ tsCode: "000001.SH", freq: "30",
      endDate: "2026-07-31", limit: "500" });
  });

  it("sends only the supported K-line inputs and keeps the 500-bar limit and abort signal", async () => {
    const fetch = vi.fn().mockImplementation(async () => Response.json(makeKline()));
    vi.stubGlobal("fetch", fetch);
    const controller = new AbortController();
    const params = { tsCode: "000001.SH", period: "day" as const,
      startDate: "2023-10-24", endDate: "2026-10-21", limit: 500 };

    await fetchIndexDetailKline(params, { signal: controller.signal });
    await fetchDebugKline(params, { signal: controller.signal });
    await fetchStockDetailKline({ ...params, tsCode: "600519.SH", limit: 500 }, { signal: controller.signal });

    const path = "/api/v1/wealth/market/";
    expect(fetch.mock.calls.map(([input]) => new URL(String(input)).pathname)).toEqual([
      path + "index-detail/kline", path + "index-detail/debug/kline", path + "stock-detail/kline",
    ]);
    for (const [index, [input, options]] of fetch.mock.calls.entries()) {
      const url = new URL(String(input));
      expect(Object.fromEntries(url.searchParams)).toEqual({ tsCode: index === 2 ? "600519.SH" : "000001.SH",
        period: "day", endDate: "2026-10-21", limit: "500" });
      expect(options.signal).toBe(controller.signal);
    }
  });

  it("gets four rails from the same 500 Klines on a same-parameter retry", async () => {
    let klineCalls = 0;
    const fetch = vi.fn().mockImplementation(async (input: RequestInfo | URL) => {
      const path = new URL(String(input)).pathname;
      if (path.endsWith("/page-init")) return Response.json(makePageInit());
      if (path.endsWith("/kline")) return ++klineCalls === 1
        ? Response.json({ code: "ID_QUERY_FAILED", message: "日 K 暂时不可用" }, { status: 500 })
        : Response.json(makeOrdinaryKline());
      throw new Error(`Unexpected request: ${path}`);
    });
    vi.stubGlobal("fetch", fetch);
    const { result } = renderHook(() => useIndexDetailController("000001.SH", undefined));
    await waitFor(() => expect(result.current.phase).toBe("error"));
    act(() => result.current.retry());
    await waitFor(() => expect(requests("/kline")).toHaveLength(2));
    await waitFor(() => expect(result.current.phase).toBe("ready"));

    expect(requests("/kline").map(url => [url.searchParams.get("limit"), url.searchParams.get("endDate")]))
      .toEqual([["500", "2026-07-31"], ["500", "2026-07-31"]]);
    expect(requests("/page-init")).toHaveLength(1);
    expect(requests("/trend-channel")).toHaveLength(0);
    expect(result.current.dailyTrendPoints).toHaveLength(2);
    expect(result.current.viewModel?.chart.candles).toHaveLength(2);

    function requests(suffix: string) {
      return fetch.mock.calls.map(([input]) => new URL(String(input))).filter(url => url.pathname.endsWith(suffix));
    }
  });

  it("keeps all returned bars and maps the original MACD values without rounding or reseeding", () => {
    const kline = makeKline();
    const base = kline.bars[0]!;
    const bars = Array.from({ length: 500 }, (_, offset) => ({
      ...base,
      tradeDate: new Date(Date.UTC(2023, 0, 1 + offset)).toISOString().slice(0, 10),
      close: 100 + offset,
      factors: { ...base.factors, macd: { dif: -0.873123, dea: -1.110111, macd: 0.473976 } },
    }));
    const lastDate = bars.at(-1)!.tradeDate;
    const page = { ...kline, bars,
      meta: { ...kline.meta, count: 500, limit: 500, endDate: lastDate },
      dataStatus: { ...kline.dataStatus, expectedTradeDate: lastDate, observedTradeDate: lastDate },
      nineTurnDataStatus: { ...kline.nineTurnDataStatus, expectedEndDate: lastDate, observedEndDate: lastDate } };
    const full = buildIndexDetailViewModel(makePageInit(), page);
    const previous = buildIndexDetailViewModel(makePageInit(), { ...page, bars: bars.slice(-300),
      meta: { ...page.meta, count: 300, limit: 300 } });

    expect(full.chart.candles).toHaveLength(500);
    expect(full.chart.candles[0]?.close).toBe(100);
    expect(full.chart.candles.at(-1)?.close).toBe(599);
    expect(full.chart.candles.slice(-300)).toEqual(previous.chart.candles);
    expect(toCandlePoint(bars[0]!)).toMatchObject({ close: 100, dif: -0.873123,
      dea: -1.110111, macd: 0.473976 });
  });
});
