import type { IndexKlineLoader } from "../api/indexDetailApiClient";
import { useCallback, useEffect, useRef, useState } from "react";

import type { IndexDailyNineTurn, IndexDetailPageInitResponseDto } from "../api/indexDetailApiTypes";
import {
  fetchIndexDetailKline,
  fetchIndexDetailPageInit,
  IndexDetailApiError,
} from "../api/indexDetailApiClient";
import {
  buildEmptyIndexDetailViewModel,
  buildIndexDetailViewModel, buildIndexDailyTrendChannelPoints,
} from "../api/indexDetailViewModelAdapter";
import { DAILY_CHART_PAGE_SIZE } from "../../../shared/charts/dailyChartRequestLimits";
import { readIndexDailyPage, useIndexDailyHistory, type IndexDailyHistory, type IndexDailyHistorySeed } from "./useIndexDailyHistory";
import {
  collectIndexPartialReasons,
  normalizeIndexTsCode,
  resolveIndexDataPagePhase,
} from "../model/indexDetailState";
import type {
  IndexDataPagePhase,
  IndexDetailViewModel,
  IndexPagePhase,
  TrendChannelPoint,
} from "../model/indexDetailTypes";

interface IndexDetailControllerSnapshot {
  basePhase: IndexDataPagePhase;
  dailyNineTurn: IndexDailyNineTurn | null;
  errorCode: string;
  errorMessage: string;
  pagePartialReasons: string[];
  partialReasons: string[];
  phase: IndexPagePhase;
  requestKey: string;
  historySeed: IndexDailyHistorySeed | null;
  dailyTrendPoints: TrendChannelPoint[];
  viewModel: IndexDetailViewModel | null;
}

export interface IndexDetailControllerState extends IndexDetailControllerSnapshot {
  history: IndexDailyHistory;
  retry: () => void;
  refresh: () => void;
}

export function useIndexDetailController(tsCode: string, tradeDate: string | undefined, dailyActive = true,
    loadPageInit = fetchIndexDetailPageInit, loadDailyKline: IndexKlineLoader = fetchIndexDetailKline): IndexDetailControllerState {
  const normalizedTsCode = normalizeIndexTsCode(tsCode);
  const [retryToken, setRetryToken] = useState(0);
  const scope = `${normalizedTsCode}|${tradeDate ?? ""}`;
  const requestKey = `${scope}|${retryToken}`;
  const [state, setState] = useState<IndexDetailControllerSnapshot>(() => createInitialState(requestKey));
  const requestIdRef = useRef(0);
  const failedDaily = useRef<{ scope: string; pageInit: IndexDetailPageInitResponseDto } | null>(null);
  const retryFor = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const requestId = ++requestIdRef.current;
    const resume = failedDaily.current?.scope === scope ? failedDaily.current.pageInit : null;
    failedDaily.current = null;
    setState(createInitialState(requestKey));

    async function load() {
      let loadedPageInit: IndexDetailPageInitResponseDto | null = null;
      try {
        const pageInit = resume ?? await loadPageInit(
          { tsCode: normalizedTsCode, tradeDate },
          { signal: controller.signal },
        );
        if (!isCurrent(requestIdRef, requestId, controller.signal)) return;
        if (pageInit.index.tsCode !== normalizedTsCode) throw new Error("指数详情返回的代码与请求不一致");

        if (pageInit.dataStatus.status === "EMPTY" || !pageInit.quote || !pageInit.asOfTradeDate) {
          setState({
            ...createInitialState(requestKey),
            phase: "empty",
            viewModel: buildEmptyIndexDetailViewModel(pageInit),
          });
          return;
        }

        loadedPageInit = pageInit;
        const kline = await loadDailyKline(
          { tsCode: normalizedTsCode, period: "day", endDate: pageInit.asOfTradeDate, limit: DAILY_CHART_PAGE_SIZE },
          { signal: controller.signal },
        );
        if (!isCurrent(requestIdRef, requestId, controller.signal)) return;
        const { nextEndDate, nineTurn } = readIndexDailyPage(kline, normalizedTsCode, pageInit.asOfTradeDate);
        if (kline.dataStatus.status === "EMPTY" || kline.bars.length === 0) {
          setState({
            ...createInitialState(requestKey),
            phase: "empty",
            viewModel: buildEmptyIndexDetailViewModel(pageInit),
          });
          return;
        }

        const basePhase = resolveIndexDataPagePhase(pageInit, kline);
        const pagePartialReasons = collectIndexPartialReasons(pageInit, kline);
        const dailyTrendPoints = buildIndexDailyTrendChannelPoints(kline);
        const viewModel = buildIndexDetailViewModel(pageInit, kline);
        setState((current) => {
          return {
            ...current,
            basePhase,
            dailyNineTurn: nineTurn, dailyTrendPoints,
            errorCode: "",
            errorMessage: "",
            pagePartialReasons,
            partialReasons: pagePartialReasons,
            phase: basePhase,
            historySeed: { viewModel, nextEndDate },
            viewModel,
          };
        });
      } catch (error) {
        if (!isCurrent(requestIdRef, requestId, controller.signal)) return;
        const failure = resolvePageFailure(error);
        if (loadedPageInit && failure.phase === "error") failedDaily.current = { scope, pageInit: loadedPageInit };
        setState({
          ...createInitialState(requestKey),
          ...failure,
        });
      }
    }

    void load();
    return () => {
      controller.abort();
    };
  }, [normalizedTsCode, scope, requestKey, tradeDate, loadPageInit, loadDailyKline]);

  const visibleState = state.requestKey === requestKey ? state : createInitialState(requestKey);
  const reload = useCallback((refresh: boolean) => {
    if (visibleState.phase === "loading" || retryFor.current === requestKey) return;
    retryFor.current = requestKey;
    if (refresh) failedDaily.current = null;
    setRetryToken((value) => value + 1);
  }, [requestKey, visibleState.phase]);
  const history = useIndexDailyHistory(visibleState.historySeed, dailyActive, loadDailyKline);
  return { ...visibleState, history, retry: () => reload(false), refresh: () => reload(true) };
}

function createInitialState(requestKey: string): IndexDetailControllerSnapshot {
  return {
    basePhase: "ready",
    dailyNineTurn: null,
    errorCode: "",
    errorMessage: "",
    historySeed: null,
    pagePartialReasons: [],
    partialReasons: [],
    phase: "loading",
    requestKey,
    dailyTrendPoints: [],
    viewModel: null,
  };
}

function resolvePageFailure(error: unknown): Pick<IndexDetailControllerSnapshot, "errorCode" | "errorMessage" | "phase"> {
  if (error instanceof IndexDetailApiError) {
    if (error.status === 403) return { errorCode: error.code, errorMessage: error.message, phase: "forbidden" };
    if (error.status === 400 || error.status === 404) {
      return { errorCode: error.code, errorMessage: error.message, phase: "notFound" };
    }
    return { errorCode: error.code, errorMessage: error.message, phase: "error" };
  }
  return {
    errorCode: "ID_QUERY_FAILED",
    errorMessage: error instanceof Error ? error.message : "指数详情数据加载失败",
    phase: "error",
  };
}

function isCurrent(requestIdRef: { current: number }, requestId: number, signal: AbortSignal): boolean {
  return requestIdRef.current === requestId && !signal.aborted;
}
