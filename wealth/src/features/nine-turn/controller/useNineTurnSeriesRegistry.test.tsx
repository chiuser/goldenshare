import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { NineTurnPeriod, NineTurnSeriesDto } from "../api/nineTurnApiTypes";
import type { NineTurnSeriesLoader } from "./useNineTurnSeriesRegistry";
import { useNineTurnSeriesRegistry } from "./useNineTurnSeriesRegistry";

describe("useNineTurnSeriesRegistry", () => {
  it("never requests an unsupported stock period", async () => {
    const load = vi.fn<NineTurnSeriesLoader>();
    const { result } = renderHook(() => useNineTurnSeriesRegistry({
      endDate: "2026-08-13",
      load,
      subjectType: "stock",
      supportedPeriods: ["60", "30"],
      supportsNineTurn: true,
      tsCode: "000001.SZ",
    }));

    await act(() => result.current.ensure("5"));

    expect(load).not.toHaveBeenCalled();
    expect(result.current.stateFor("5").phase).toBe("UNSUPPORTED");
  });

  it("caches ready data by the complete period key", async () => {
    const load = vi.fn<NineTurnSeriesLoader>().mockResolvedValue(response("60"));
    const { result } = renderHook(() => useNineTurnSeriesRegistry({
      endDate: "2026-08-13",
      load,
      subjectType: "stock",
      supportedPeriods: ["60"],
      supportsNineTurn: true,
      tsCode: "000001.SZ",
    }));

    await act(() => result.current.ensure("60"));
    await waitFor(() => expect(result.current.stateFor("60").phase).toBe("READY"));
    await act(() => result.current.ensure("60"));

    expect(load).toHaveBeenCalledTimes(1);
    expect(load.mock.calls[0]?.[0]).toEqual({
      endDate: "2026-08-13",
      limit: 500,
      period: "60",
      subjectType: "stock",
      tsCode: "000001.SZ",
    });
  });

  it("loads different period keys concurrently without aborting either request", async () => {
    const deferred = new Map<NineTurnPeriod, PromiseController<NineTurnSeriesDto>>();
    const load = vi.fn<NineTurnSeriesLoader>((request) => {
      const pending = promiseController<NineTurnSeriesDto>();
      deferred.set(request.period, pending);
      return pending.promise;
    });
    const { result } = renderHook(() => useNineTurnSeriesRegistry({
      endDate: "2026-08-13",
      load,
      subjectType: "stock",
      supportedPeriods: ["60", "30"],
      supportsNineTurn: true,
      tsCode: "000001.SZ",
    }));

    let firstPromise: Promise<void>;
    let minutePromise: Promise<void>;
    act(() => {
      firstPromise = result.current.ensure("60");
    });
    const firstSignal = load.mock.calls[0]?.[1].signal;
    act(() => {
      minutePromise = result.current.ensure("30");
    });
    const minuteSignal = load.mock.calls[1]?.[1].signal;
    expect(firstSignal?.aborted).toBe(false);
    expect(minuteSignal?.aborted).toBe(false);
    await act(async () => {
      deferred.get("60")?.resolve(response("60"));
      deferred.get("30")?.resolve(response("30"));
      await Promise.all([firstPromise!, minutePromise!]);
    });

    expect(result.current.stateFor("60").phase).toBe("READY");
    expect(result.current.stateFor("30").phase).toBe("READY");
  });

  it("does not retry an error until retry is explicitly requested", async () => {
    const load = vi.fn<NineTurnSeriesLoader>()
      .mockRejectedValueOnce(new Error("temporary failure"))
      .mockResolvedValueOnce(response("60"));
    const { result } = renderHook(() => useNineTurnSeriesRegistry({
      endDate: "2026-08-13",
      load,
      subjectType: "stock",
      supportedPeriods: ["60"],
      supportsNineTurn: true,
      tsCode: "000001.SZ",
    }));

    await act(() => result.current.ensure("60"));
    await waitFor(() => expect(result.current.stateFor("60").phase).toBe("ERROR"));
    await act(() => result.current.ensure("60"));
    expect(load).toHaveBeenCalledTimes(1);

    await act(() => result.current.retry("60"));
    await waitFor(() => expect(result.current.stateFor("60").phase).toBe("READY"));
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("drops the old minute request and its late response when the cutoff changes", async () => {
    const oldRequest = promiseController<NineTurnSeriesDto>();
    const load = vi.fn<NineTurnSeriesLoader>()
      .mockReturnValueOnce(oldRequest.promise)
      .mockResolvedValueOnce(response("60"));
    const { result, rerender } = renderHook(({ endDate }) => useNineTurnSeriesRegistry({
      endDate, load, subjectType: "stock",
      supportedPeriods: ["60"], supportsNineTurn: true, tsCode: "000001.SZ",
    }), { initialProps: { endDate: "2026-08-12" } });

    let oldPromise: Promise<void>;
    act(() => { oldPromise = result.current.ensure("60"); });
    const oldSignal = load.mock.calls[0]![1].signal;
    rerender({ endDate: "2026-08-13" });
    expect(oldSignal?.aborted).toBe(true);
    expect(result.current.stateFor("60").phase).toBe("IDLE");

    await act(() => result.current.ensure("60"));
    expect(load.mock.calls[1]![0].endDate).toBe("2026-08-13");
    await act(async () => {
      oldRequest.resolve({ ...response("60"), markers: [] });
      await oldPromise!;
    });
    expect(result.current.stateFor("60").markers).toHaveLength(1);
    expect(load).toHaveBeenCalledTimes(2);
    await act(() => result.current.ensure("60"));
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("keeps separate ordinary and research dates and retries only the requested instance", async () => {
    const load = vi.fn<NineTurnSeriesLoader>().mockImplementation(async ({ period, limit, endDate }) => {
      const payload = response(period);
      return { ...payload, subjectType: "index", tsCode: "000001.SH",
        latestMarker: { ...payload.latestMarker!, tradeDate: endDate },
        markers: payload.markers.map(marker => ({ ...marker, tradeDate: endDate })),
        dataStatus: { ...payload.dataStatus, expectedEndDate: endDate, observedEndDate: endDate },
        meta: { ...payload.meta, limit, endDate, observedEndDate: endDate, observedStartDate: endDate },
      };
    });
    const { result } = renderHook(() => {
      const common = { load, subjectType: "index" as const,
        supportedPeriods: ["60"] as const, supportsNineTurn: true, tsCode: "000001.SH" };
      return {
        ordinary: useNineTurnSeriesRegistry({ ...common, endDate: "2026-08-13" }),
        research: useNineTurnSeriesRegistry({ ...common, endDate: "2026-08-12" }),
      };
    });
    await act(() => result.current.ordinary.ensure("60"));
    await act(() => result.current.research.ensure("60"));
    await act(() => result.current.research.retry("60"));
    expect(load.mock.calls.map(([request]) => [request.endDate, request.limit])).toEqual([
      ["2026-08-13", 500], ["2026-08-12", 500], ["2026-08-12", 500],
    ]);
    expect(result.current.ordinary.stateFor("60").phase).toBe("READY");
  });
});

function response(period: NineTurnPeriod): NineTurnSeriesDto {
  const tradeTime = "2026-08-13T10:00:00+08:00";
  return {
    dataStatus: {
      code: null,
      expectedEndDate: "2026-08-13",
      message: null,
      observedEndDate: "2026-08-13",
      status: "READY",
    },
    debugInfo: null,
    latestMarker: {
      completed: false,
      direction: "UP",
      sequenceNumber: 3,
      tradeDate: "2026-08-13",
      tradeTime,
    },
    markers: [{
      completed: false,
      direction: "UP",
      sequenceNumber: 3,
      tradeDate: "2026-08-13",
      tradeTime,
    }],
    meta: {
      comparisonLag: 4,
      endDate: "2026-08-13",
      formulaVersion: 1,
      hasMore: false,
      limit: 500,
      markerCount: 1,
      matchedRowCount: 1,
      missingRowCount: 0,
      nextCursor: null,
      observedEndDate: "2026-08-13",
      observedStartDate: "2026-08-13",
      signalThreshold: 9,
      sourceRowCount: 1,
      startDate: null,
    },
    period,
    subjectType: "stock",
    tsCode: "000001.SZ",
  };
}

interface PromiseController<T> {
  promise: Promise<T>;
  reject: (reason?: unknown) => void;
  resolve: (value: T) => void;
}

function promiseController<T>(): PromiseController<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, reject, resolve };
}
