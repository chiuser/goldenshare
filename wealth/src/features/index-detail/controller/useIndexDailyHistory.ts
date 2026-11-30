import type { IndexKlineLoader } from "../api/indexDetailApiClient";
import { useCallback, useEffect, useMemo, useState } from "react";

import { DAILY_CHART_PAGE_SIZE, SSE_DAILY_PREFETCH_REMAINING } from "../../../shared/charts/dailyChartRequestLimits";
import type { DetailChartHistoryViewport } from "../../../shared/charts/detail-workspace/detailChartTypes";
import type { NineTurnMarkerDto } from "../../nine-turn/api/nineTurnApiTypes";
import type { IndexDailyNineTurn, IndexDetailKlineResponseDto } from "../api/indexDetailApiTypes";
import { fetchIndexDetailKline } from "../api/indexDetailApiClient";
import { buildIndexDailyTrendChannelPoints, toCandlePoint } from "../api/indexDetailViewModelAdapter";
import type { IndexCandlePoint, IndexDetailViewModel, TrendChannelPoint } from "../model/indexDetailTypes";
export interface IndexDailyHistorySeed {
  nextEndDate: string | null;
  viewModel: IndexDetailViewModel;
}

interface HistoryPage {
  candles: IndexCandlePoint[];
  nearDate: string;
  nineTurn: IndexDailyNineTurn;
  trendPoints: TrendChannelPoint[];
}
interface HistorySession {
  seed: IndexDailyHistorySeed;
  pages: HistoryPage[];
  shown: number;
  candles: IndexCandlePoint[];
  signal: AbortSignal | null;
  nextEndDate: string | null;
  viewport: DetailChartHistoryViewport | null;
  phase: "idle" | "loading" | "error";
  failedGesture?: symbol;
  error?: string;
}
interface VisibleHistory {
  candles: IndexCandlePoint[];
  nineTurnMarkers: NineTurnMarkerDto[];
  trendPoints: TrendChannelPoint[];
  nineTurnIssue: IndexDailyNineTurn | undefined;
}

export function readIndexDailyPage(response: IndexDetailKlineResponseDto, tsCode: string, endDate: string) {
  const { meta, bars } = response;
  const first = bars[0]?.tradeDate;
  const last = bars.at(-1)?.tradeDate;
  if (response.indexRef.tsCode !== tsCode || response.period !== "day" ||
      meta.endDate !== endDate || meta.limit !== DAILY_CHART_PAGE_SIZE ||
      meta.count !== bars.length || bars.length > DAILY_CHART_PAGE_SIZE ||
      bars.some(({ tradeDate }, index) => !isTradeDate(tradeDate) ||
        (index > 0 && tradeDate <= bars[index - 1]!.tradeDate)) ||
      (last !== undefined && last > endDate) ||
      (meta.nextEndDate !== null && (!isTradeDate(meta.nextEndDate) ||
        bars.length !== DAILY_CHART_PAGE_SIZE || first === undefined || meta.nextEndDate >= first))) {
    throw new Error("指数日线分页信息与请求不一致");
  }

  const { nineTurnMarkers, nineTurnDataStatus } = response;
  const dates = new Set(bars.map(bar => bar.tradeDate));
  if (!Array.isArray(nineTurnMarkers) || !nineTurnDataStatus ||
      !["READY", "DELAYED", "PARTIAL", "EMPTY"].includes(nineTurnDataStatus.status) ||
      !isTradeDate(nineTurnDataStatus.expectedEndDate) ||
      nineTurnDataStatus.expectedEndDate !== response.dataStatus.expectedTradeDate ||
      (nineTurnDataStatus.observedEndDate !== null && !dates.has(nineTurnDataStatus.observedEndDate)) ||
      (nineTurnDataStatus.code !== null && typeof nineTurnDataStatus.code !== "string") ||
      (nineTurnDataStatus.message !== null && typeof nineTurnDataStatus.message !== "string") ||
      nineTurnMarkers.some((marker, index) =>
        !marker || !dates.has(marker.tradeDate) ||
        (index > 0 && marker.tradeDate <= nineTurnMarkers[index - 1]!.tradeDate) ||
        marker.tradeTime !== null || !["UP", "DOWN"].includes(marker.direction) ||
        !Number.isInteger(marker.sequenceNumber) || marker.sequenceNumber < 1 || marker.sequenceNumber > 9 ||
        marker.completed !== (marker.sequenceNumber === 9))) {
    throw new Error("指数日线九转结果与本页行情不一致");
  }
  return {
    nextEndDate: meta.nextEndDate,
    nineTurn: { nineTurnMarkers, nineTurnDataStatus },
    trendPoints: buildIndexDailyTrendChannelPoints(response),
  };
}

function isTradeDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function useIndexDailyHistory(seed: IndexDailyHistorySeed | null, active: boolean,
    loadDailyKline: IndexKlineLoader = fetchIndexDetailKline) {
  const session = useMemo<HistorySession | null>(() => seed && active ? {
    seed, pages: [], shown: 0, candles: seed.viewModel.chart.candles, signal: null,
    nextEndDate: seed.nextEndDate, viewport: null, phase: "idle",
  } : null, [seed, active]);
  const [state, setState] = useState<{
    session: HistorySession;
    visible: VisibleHistory | null;
    phase: HistorySession["phase"];
    error?: string;
  } | null>(null);

  useEffect(() => {
    setState(current => current?.session === session ? current : null);
    if (!session) return;
    const controller = new AbortController();
    session.signal = controller.signal;
    return () => controller.abort();
  }, [session]);

  const publish = useCallback((owner: HistorySession) => {
    const nearDate = owner.viewport?.leftDate;
    let changed = false;
    if (nearDate && owner.viewport?.direction !== "recent") {
      while (owner.shown < owner.pages.length && nearDate <= owner.pages[owner.shown]!.nearDate) {
        const page = owner.pages[owner.shown++]!;
        owner.candles = [...page.candles, ...owner.candles];
        changed = true;
      }
    }
    const visible = changed ? visibleHistory(owner) : undefined;
    setState(current => {
      if (!visible && current?.session === owner && current.phase === owner.phase && current.error === owner.error) {
        return current;
      }
      return {
        session: owner,
        visible: visible ?? (current?.session === owner ? current.visible : null),
        phase: owner.phase,
        error: owner.error,
      };
    });
  }, []);

  const loadPage = useCallback(async (owner: HistorySession) => {
    const { nextEndDate: endDate, signal } = owner;
    if (!endDate || !signal || signal.aborted || owner.phase === "loading") return;
    owner.phase = "loading";
    owner.error = undefined;
    publish(owner);
    const { identity: { tsCode } } = owner.seed.viewModel;
    try {
      const response = await loadDailyKline(
        { tsCode, period: "day", endDate, limit: DAILY_CHART_PAGE_SIZE },
        { signal },
      );
      if (signal.aborted) return;
      const { nextEndDate, nineTurn, trendPoints } = readIndexDailyPage(response, tsCode, endDate);
      const last = response.bars.at(-1);
      const earliest = owner.pages.at(-1)?.candles[0]?.time ?? owner.candles[0]?.time;
      if (last && earliest !== undefined && last.tradeDate >= earliest) {
        throw new Error("指数日线续页与已加载的K线日期重叠");
      }
      const page: HistoryPage | null = last ? {
        candles: response.bars.map(toCandlePoint),
        nearDate: owner.candles[Math.min(SSE_DAILY_PREFETCH_REMAINING, owner.candles.length) - 1]!.time,
        nineTurn,
        trendPoints,
      } : null;
      owner.nextEndDate = nextEndDate;
      owner.phase = "idle";
      if (page) owner.pages.push(page);
      publish(owner);
    } catch (error) {
      if (signal.aborted) return;
      owner.phase = "error";
      owner.failedGesture = owner.viewport?.gesture;
      owner.error = error instanceof Error ? error.message : undefined;
      publish(owner);
    }
  }, [publish, loadDailyKline]);

  const onViewport = useCallback((viewport: DetailChartHistoryViewport) => {
    if (!session?.signal || session.signal.aborted || viewport.firstDate !== session.candles[0]?.time) return;
    session.viewport = viewport.direction === "stationary" && session.viewport
      ? { ...viewport, direction: session.viewport.direction, gesture: session.viewport.gesture }
      : viewport;
    if (viewport.direction !== "history") return;
    const before = session.shown;
    // A response received while looking at newer dates stays in the cache until
    // a real drag reaches that page's prefetch range.
    if (session.shown < session.pages.length) publish(session);
    if (before !== session.shown || session.shown < session.pages.length ||
        viewport.remaining > SSE_DAILY_PREFETCH_REMAINING) return;
    if (session.phase === "error" &&
        (!viewport.beyondLeft || !viewport.gesture || viewport.gesture === session.failedGesture)) return;
    void loadPage(session);
  }, [loadPage, publish, session]);

  const current = state?.session === session ? state : null;
  return { active: session !== null, visible: current?.visible ?? null, phase: current?.phase ?? "idle",
    error: current?.error, onViewport };
}

export type IndexDailyHistory = ReturnType<typeof useIndexDailyHistory>;

function visibleHistory(owner: HistorySession): VisibleHistory {
  const pages = owner.pages.slice(0, owner.shown).reverse();
  return {
    candles: owner.candles,
    nineTurnMarkers: pages.flatMap(page => page.nineTurn.nineTurnMarkers),
    trendPoints: pages.flatMap(page => page.trendPoints),
    nineTurnIssue: pages.find(page => page.nineTurn.nineTurnDataStatus.status !== "READY")?.nineTurn,
  };
}
