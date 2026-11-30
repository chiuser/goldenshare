import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fetchIndexDetailKline, fetchIndexDetailPageInit, IndexDetailApiError } from "../api/indexDetailApiClient";
import type { IndexDetailKlineResponseDto, IndexDetailPageInitResponseDto } from "../api/indexDetailApiTypes";
import { makeKline, makeOrdinaryKline, makePageInit } from "../testing/indexDetailTestFixtures";
import { useIndexDetailController } from "./useIndexDetailController";

vi.mock("../api/indexDetailApiClient", async (importOriginal) => ({
  ...await importOriginal<typeof import("../api/indexDetailApiClient")>(),
  fetchIndexDetailPageInit: vi.fn(),
  fetchIndexDetailKline: vi.fn(),
}));

const requestedCode = "399001.SZ";
beforeEach(() => vi.resetAllMocks());

// Producer: index_detail_page_query_service.py:73-109, index_detail.py:168-180.
// A legal EMPTY response retains its index and has no quote/asOf/basic/breadth.
function emptyPageInit(tsCode: string): IndexDetailPageInitResponseDto {
  return {
    ...makePageInit(tsCode),
    asOfTradeDate: null,
    quote: null,
    dailyBasic: null,
    constituentBreadth: null,
    dataStatus: { status: "EMPTY", expectedTradeDate: "2026-07-31", observedTradeDate: null },
  };
}

// Producer: index_detail_kline_query_service.py:99-133/177-197, index_detail.py:246-265.
// Match this controller's limit=500 and no startDate; EMPTY has zero bars/count.
function dailyKline(tsCode: string, empty: boolean): IndexDetailKlineResponseDto {
  const response = makeKline(tsCode);
  return {
    ...response,
    bars: empty ? [] : response.bars,
    meta: { ...response.meta, count: empty ? 0 : 2, limit: 500 },
    nineTurnDataStatus: empty
      ? { ...response.nineTurnDataStatus, status: "EMPTY", observedEndDate: null }
      : response.nineTurnDataStatus,
    dataStatus: empty
      ? { status: "EMPTY", expectedTradeDate: "2026-07-31", observedTradeDate: null }
      : response.dataStatus,
  };
}

describe("current index identity is checked before empty data", () => {
  it.each([
    { label: "same-code EMPTY", responseCode: "399001.SZ", empty: true, phase: "empty", errorCode: "" },
    { label: "wrong-code EMPTY", responseCode: "000001.SH", empty: true, phase: "error", errorCode: "ID_QUERY_FAILED" },
    { label: "wrong-code nonempty", responseCode: "000001.SH", empty: false, phase: "error", errorCode: "ID_QUERY_FAILED" },
  ])("page-init $label does not start downstream requests", async ({ responseCode, empty, phase, errorCode }) => {
    // Wrong-code cases substitute another valid index response, not missing fields.
    vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(empty ? emptyPageInit(responseCode) : makePageInit(responseCode));

    const { result } = renderHook(() => useIndexDetailController(requestedCode, undefined));
    await waitFor(() => expect(result.current.phase).toBe(phase));

    expect(result.current.errorCode).toBe(errorCode);
    expect(fetchIndexDetailPageInit).toHaveBeenCalledTimes(1);
    expect(fetchIndexDetailPageInit).toHaveBeenCalledWith(
      { tsCode: "399001.SZ", tradeDate: undefined },
      { signal: expect.any(AbortSignal) },
    );
    expect(fetchIndexDetailKline).not.toHaveBeenCalled();
    if (phase === "empty") {
      expect(result.current.viewModel?.identity.tsCode).toBe("399001.SZ");
      expect(result.current.viewModel?.chart.candles).toEqual([]);
    } else {
      expect(result.current.viewModel).toBeNull();
    }
  });

  it.each([
    { label: "same-code EMPTY", responseCode: "399001.SZ", empty: true, phase: "empty", errorCode: "" },
    { label: "wrong-code EMPTY", responseCode: "000001.SH", empty: true, phase: "error", errorCode: "ID_QUERY_FAILED" },
    { label: "wrong-code nonempty", responseCode: "000001.SH", empty: false, phase: "error", errorCode: "ID_QUERY_FAILED" },
  ])("kline $label after valid page-init keeps the correct terminal state", async ({ responseCode, empty, phase, errorCode }) => {
    vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(makePageInit(requestedCode));
    vi.mocked(fetchIndexDetailKline).mockResolvedValue(dailyKline(responseCode, empty));

    const { result } = renderHook(() => useIndexDetailController(requestedCode, undefined));
    await waitFor(() => expect(result.current.phase).toBe(phase));

    expect(result.current.errorCode).toBe(errorCode);
    expect(fetchIndexDetailPageInit).toHaveBeenCalledTimes(1);
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(1);
    expect(fetchIndexDetailKline).toHaveBeenCalledWith(
      { tsCode: "399001.SZ", period: "day", endDate: "2026-07-31", limit: 500 },
      { signal: expect.any(AbortSignal) },
    );
    if (phase === "empty") {
      expect(result.current.viewModel?.identity.tsCode).toBe("399001.SZ");
      expect(result.current.viewModel?.chart.candles).toEqual([]);
    } else {
      expect(result.current.viewModel).toBeNull();
    }
  });
});

describe("ordinary index daily history", () => {
  const code = "000001.SH";
  const firstEnd = "2026-07-31";

  // Input shape follows the implemented local page contract. Weekday dates are
  // sufficient to verify the cursor supplied by the server and the drag threshold.
  function page(
    endDate: string, count: number, nextEndDate: string | null, tsCode = code,
  ): Extract<IndexDetailKlineResponseDto, { period: "day" }> {
    const initial = makeOrdinaryKline(tsCode);
    const rows = [];
    const date = new Date(endDate);
    while (rows.length < count) {
      if (date.getUTCDay() !== 0 && date.getUTCDay() !== 6) {
        rows.push({ ...initial.bars[0]!, tradeDate: date.toISOString().slice(0, 10) });
      }
      date.setUTCDate(date.getUTCDate() - 1);
    }
    return {
      ...initial, bars: rows.reverse(),
      nineTurnDataStatus: { ...initial.nineTurnDataStatus, status: count ? "READY" : "EMPTY",
        expectedEndDate: endDate, observedEndDate: count ? endDate : null },
      meta: { count, limit: 500, startDate: null, endDate, nextEndDate },
      dataStatus: count === 0
        ? { status: "EMPTY", expectedTradeDate: endDate, observedTradeDate: null }
        : { status: "READY", expectedTradeDate: endDate, observedTradeDate: endDate },
    };
  }

  function mountFirstPage(tsCode = code) {
    const sample = page(firstEnd, 500, null);
    const firstDate = sample.bars[0]!.tradeDate;
    const friday = new Date(firstDate);
    friday.setUTCDate(friday.getUTCDate() - 3);
    expect(new Date(firstDate).getUTCDay()).toBe(1);
    const olderEnd = friday.toISOString().slice(0, 10);
    const initial = page(firstEnd, 500, olderEnd, tsCode);
    vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(makePageInit(tsCode));
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(initial);
    const hook = renderHook(({ tsCode }) => useIndexDetailController(tsCode, undefined), { initialProps: { tsCode } });
    const move = (remaining: number, direction: "history" | "recent", gesture = Symbol(), beyondLeft = false) =>
      act(() => hook.result.current.history.onViewport({
        firstDate, leftDate: initial.bars[remaining - 1]!.tradeDate,
        remaining, direction, gesture, beyondLeft,
      }));
    return { ...hook, move, olderEnd };
  }

  it("retains the local cursor after an incomplete response and uses the retried page's own markers", async () => {
    const tsCode = "399001.SZ";
    const { result, move, olderEnd } = mountFirstPage(tsCode);
    const older = page(olderEnd, 2, null, tsCode);
    const marker = { tradeDate: olderEnd, tradeTime: null, sequenceNumber: 7, direction: "UP", completed: false } as const;
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce({ ...older, nineTurnDataStatus: { ...older.nineTurnDataStatus, status: "ERROR" } } as unknown as IndexDetailKlineResponseDto)
      .mockResolvedValueOnce({ ...older, nineTurnMarkers: [marker] });
    await waitFor(() => expect(result.current.history.active).toBe(true));
    expect(result.current.dailyNineTurn?.nineTurnMarkers).toEqual([]);
    move(100, "history");
    await waitFor(() => expect(result.current.history.phase).toBe("error"));
    expect(result.current.history.visible).toBeNull();
    move(100, "history", Symbol(), true);
    await waitFor(() => expect(result.current.history.visible?.nineTurnMarkers).toEqual([marker]));
    expect(result.current.history.visible?.candles).toHaveLength(502);
    expect(result.current.dailyNineTurn?.nineTurnMarkers).toEqual([]);
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(3);
    expect(fetchIndexDetailKline).toHaveBeenLastCalledWith(
      { tsCode, period: "day", limit: 500, endDate: olderEnd }, { signal: expect.any(AbortSignal) },
    );
  });

  it.each([
    "000001.SH", "399001.SZ", "399006.SZ", "000688.SH", "000300.SH",
    "000905.SH", "000852.SH", "899050.BJ", "000510.SH", "000016.SH",
  ])("%s caches a short page with its own rails and markers and stops paging", async (tsCode) => {
    const { result, move, olderEnd } = mountFirstPage(tsCode);
    const older = page(olderEnd, 2, null, tsCode);
    const startDate = older.bars[0]!.tradeDate;
    const olderBar = older.bars[1]!;
    olderBar.factors = { ...olderBar.factors, trendChannel: { shortUpper: 4125, shortLower: 4015, longUpper: 4160, longLower: 4007 } };
    let complete!: (value: IndexDetailKlineResponseDto) => void;
    vi.mocked(fetchIndexDetailKline).mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
    const marker = { tradeDate: olderEnd, tradeTime: null, sequenceNumber: 7, direction: "UP", completed: false } as const;
    await waitFor(() => expect(result.current.history.active).toBe(true));
    move(101, "history");
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(1);
    move(100, "history");
    move(99, "history");
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(2);
    expect(fetchIndexDetailKline).toHaveBeenLastCalledWith(
      { tsCode, period: "day", limit: 500, endDate: olderEnd }, { signal: expect.any(AbortSignal) },
    );
    move(140, "recent");
    await act(async () => complete({ ...older, nineTurnMarkers: [marker] }));
    expect(result.current.history.visible).toBeNull();
    move(100, "history");
    const visible = result.current.history.visible;
    expect(visible?.candles).toHaveLength(502);
    expect(visible?.candles.slice(0, 2).map(bar => bar.time)).toEqual([startDate, olderEnd]);
    expect(visible?.trendPoints.map(point => point.time)).toEqual([startDate, olderEnd]);
    expect(visible?.trendPoints.at(-1)).toMatchObject(olderBar.factors.trendChannel);
    expect(result.current.dailyTrendPoints.at(-1)).toMatchObject({ time: firstEnd, shortUpper: 3951 });
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(2);
    expect(result.current.history.visible?.nineTurnMarkers).toEqual([marker]);
    act(() => result.current.history.onViewport({
      firstDate: startDate, leftDate: startDate, remaining: 1, direction: "history", beyondLeft: true, gesture: Symbol(),
    }));
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(2);
  });

  it.each(["missing", "nan", "date"])("keeps the old cursor and summary after a %s four-rail history page", async (fault) => {
    const tsCode = "399001.SZ";
    const { result, move, olderEnd } = mountFirstPage(tsCode);
    const older = { ...page(olderEnd, 2, null, tsCode), nineTurnMarkers: [] };
    const invalid = structuredClone(older);
    if (fault === "date") invalid.bars[0]!.tradeDate = "invalid";
    else Object.assign(invalid.bars[0]!.factors, { trendChannel: fault === "missing" ? undefined : {
      shortUpper: NaN, shortLower: 1, longUpper: 3, longLower: 2,
    } });
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(invalid).mockResolvedValueOnce(older);
    await waitFor(() => expect(result.current.history.active).toBe(true));
    const summary = result.current.dailyTrendPoints.at(-1);
    move(100, "history");
    await waitFor(() => expect(result.current.history.phase).toBe("error"));
    expect(result.current.history.visible).toBeNull();
    expect(result.current.dailyTrendPoints.at(-1)).toBe(summary);
    move(100, "history", Symbol(), true);
    await waitFor(() => expect(result.current.history.visible?.trendPoints).toHaveLength(2));
    expect(result.current.dailyTrendPoints.at(-1)).toBe(summary);
    expect(fetchIndexDetailKline).toHaveBeenLastCalledWith(
      { tsCode, period: "day", limit: 500, endDate: olderEnd }, { signal: expect.any(AbortSignal) },
    );
  });

  it("rejects a legacy response without a cursor and stops on a valid short page", async () => {
    vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(makePageInit("000510.SH"));
    const legacy = dailyKline("000510.SH", false);
    Reflect.deleteProperty(legacy.meta, "nextEndDate");
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(legacy)
      .mockResolvedValueOnce(page(firstEnd, 2, null, "000510.SH"));
    const { result } = renderHook(() => useIndexDetailController("000510.SH", undefined));
    await waitFor(() => expect(result.current.phase).toBe("error"));
    expect(result.current.history.active).toBe(false);
    act(() => { result.current.retry(); result.current.retry(); });
    await waitFor(() => expect(result.current.history.active).toBe(true));
    const firstDate = result.current.viewModel!.chart.candles[0]!.time;
    act(() => result.current.history.onViewport({
      firstDate, leftDate: firstDate, remaining: 1, direction: "history", beyondLeft: true, gesture: Symbol(),
    }));
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(2);
  });

  it.each(["missing markers", "missing status", "duplicate", "outside page", "wrong end"])(
    "rejects a daily page with %s and retries the exact request",
    async fault => {
      const valid = page(firstEnd, 2, null);
      const marker = { tradeDate: firstEnd, tradeTime: null, sequenceNumber: 2, direction: "UP", completed: false } as const;
      const invalid = structuredClone(valid);
      if (fault === "missing markers") Reflect.deleteProperty(invalid, "nineTurnMarkers");
      if (fault === "missing status") Reflect.deleteProperty(invalid, "nineTurnDataStatus");
      if (fault === "duplicate") invalid.nineTurnMarkers = [marker, marker];
      if (fault === "outside page") invalid.nineTurnMarkers = [{ ...marker, tradeDate: "2026-07-28" }];
      if (fault === "wrong end") invalid.meta.endDate = "2026-07-30";
      vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(makePageInit(code));
      vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(invalid).mockResolvedValueOnce(valid);

      const { result } = renderHook(() => useIndexDetailController(code, undefined));
      await waitFor(() => expect(result.current.phase).toBe("error"));
      expect(result.current.viewModel).toBeNull();
      act(() => result.current.retry());
      await waitFor(() => expect(result.current.phase).toBe("ready"));
      expect(fetchIndexDetailPageInit).toHaveBeenCalledTimes(1);
      expect(vi.mocked(fetchIndexDetailKline).mock.calls.map(([params]) => params))
        .toEqual(Array(2).fill({ tsCode: code, period: "day", endDate: firstEnd, limit: 500 }));
    },
  );

  it("rejects a continuation returned for a different index", async () => {
    const { result, move, olderEnd } = mountFirstPage("899050.BJ");
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(page(olderEnd, 2, null, "000510.SH"));
    await waitFor(() => expect(result.current.history.active).toBe(true));
    move(100, "history");
    await waitFor(() => expect(result.current.history.phase).toBe("error"));
    expect(result.current.history.visible).toBeNull();
    expect(result.current.viewModel?.identity.tsCode).toBe("899050.BJ");
    expect(result.current.viewModel?.chart.candles).toHaveLength(500);
  });

  it("retries the same date only on a new left-edge gesture and stops on a successful empty page", async () => {
    const { result, move, olderEnd } = mountFirstPage();
    vi.mocked(fetchIndexDetailKline).mockRejectedValueOnce(new IndexDetailApiError(
      "000001.SH 2024-01-01 收盘价缺失", 500, "ID_QUERY_FAILED",
    )).mockResolvedValueOnce(page(olderEnd, 0, null));
    await waitFor(() => expect(result.current.history.active).toBe(true));
    const firstGesture = Symbol();
    move(1, "history", firstGesture, true);
    await waitFor(() => expect(result.current.history.phase).toBe("error"));
    expect(result.current.history.error).toContain("收盘价缺失");
    move(1, "history", firstGesture, true);
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(2);
    move(1, "history", Symbol(), true);
    await waitFor(() => expect(result.current.history.phase).toBe("idle"));
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(3);
    expect(vi.mocked(fetchIndexDetailKline).mock.calls.slice(1).map(([request]) => request.endDate)).toEqual([olderEnd, olderEnd]);
    expect(result.current.history.visible).toBeNull();
    expect(result.current.viewModel?.chart.candles).toHaveLength(500);
    move(1, "history", Symbol(), true);
    expect(fetchIndexDetailKline).toHaveBeenCalledTimes(3);
  });

  it("cancels old history and ignores its response after switching the index", async () => {
    const { result, rerender, move, olderEnd } = mountFirstPage("899050.BJ");
    let complete!: (value: IndexDetailKlineResponseDto) => void;
    vi.mocked(fetchIndexDetailKline).mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
    vi.mocked(fetchIndexDetailKline).mockResolvedValueOnce(page(firstEnd, 2, null, "399001.SZ"));
    await waitFor(() => expect(result.current.history.active).toBe(true));
    move(100, "history");
    const signal = vi.mocked(fetchIndexDetailKline).mock.calls[1]?.[1]?.signal;
    vi.mocked(fetchIndexDetailPageInit).mockResolvedValue(makePageInit("399001.SZ"));
    rerender({ tsCode: "399001.SZ" });
    await waitFor(() => expect(result.current.viewModel?.identity.tsCode).toBe("399001.SZ"));
    expect(signal?.aborted).toBe(true);
    await act(async () => complete(page(olderEnd, 2, null, "899050.BJ")));
    expect(result.current.history.visible).toBeNull();
  });
});
