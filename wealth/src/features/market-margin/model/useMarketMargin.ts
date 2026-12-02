import { useEffect, useState } from "react";

import { fetchMarketMargin, type MarketMarginResponse, type MarketMarginWindow } from "../api/marketMarginApi";

const REQUEST_TIMEOUT_MS = 5000;

export type MarketMarginRequestState =
  | { status: "loading" | "error" | "timeout"; data: null }
  | { status: "loaded"; data: MarketMarginResponse };

export function useMarketMargin(view: MarketMarginWindow) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<MarketMarginRequestState>({ status: "loading", data: null });

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const deadline = performance.now() + REQUEST_TIMEOUT_MS;
    const timeout = () => {
      controller.abort();
      setState({ status: "timeout", data: null });
    };
    const timer = window.setTimeout(timeout, REQUEST_TIMEOUT_MS);

    async function load() {
      if (signal.aborted) return;
      try {
        const data = await fetchMarketMargin(view, signal);
        if (signal.aborted) return;
        if (performance.now() >= deadline) timeout();
        else setState({ status: "loaded", data });
      } catch {
        if (signal.aborted) return;
        if (performance.now() >= deadline) timeout();
        else setState({ status: "error", data: null });
      } finally {
        window.clearTimeout(timer);
      }
    }

    // Strict Mode tears down its probe effect before the microtask starts the request.
    queueMicrotask(() => void load());
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [view, attempt]);

  function retry() {
    setState({ status: "loading", data: null });
    setAttempt((previous) => previous + 1);
  }

  return { state, retry };
}
