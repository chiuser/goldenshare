import { useEffect, useState } from "react";

import { fetchStockMoneyFlow } from "../api/stockDetailApiClient";
import type { StockDetailPageInitResponseDto, StockMoneyFlowDto } from "../api/stockDetailApiTypes";

export type StockMoneyFlowState =
  | { state: "loading" | "error" | "timeout" }
  | { state: "ready"; data: StockMoneyFlowDto };

export function useStockMoneyFlow(pageInit: StockDetailPageInitResponseDto | null): StockMoneyFlowState {
  const [result, setResult] = useState<{
    owner: StockDetailPageInitResponseDto;
    flow: StockMoneyFlowState;
  }>();

  // The page keeps this same init object while loading daily bars and switching charts.
  useEffect(() => {
    if (!pageInit) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = window.setTimeout(() => {
      controller.abort();
      setResult({ owner: pageInit, flow: { state: "timeout" } });
    }, 5000);
    void fetchStockMoneyFlow({
      tsCode: pageInit.stock.tsCode, tradeDate: pageInit.pageContext.tradeDate,
    }, { signal }).then(
      (data) => {
        if (!signal.aborted) setResult({ owner: pageInit, flow: { state: "ready", data } });
      },
      () => {
        if (!signal.aborted) setResult({ owner: pageInit, flow: { state: "error" } });
      },
    ).finally(() => window.clearTimeout(timer));
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [pageInit]);

  return result?.owner === pageInit ? result.flow : { state: "loading" };
}
