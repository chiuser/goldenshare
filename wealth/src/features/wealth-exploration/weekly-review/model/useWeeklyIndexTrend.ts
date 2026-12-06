import { useEffect, useState } from "react";

import { fetchWeeklyIndexTrend, type WeeklyIndexTrendResponse } from "../api/weeklyReviewApi";

const REQUEST_TIMEOUT_MS = 5000;

type WeeklyIndexTrendState =
  | { status: "loading" | "error" }
  | { status: "ready"; data: WeeklyIndexTrendResponse };

export function useWeeklyIndexTrend() {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<WeeklyIndexTrendState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const deadline = performance.now() + REQUEST_TIMEOUT_MS;
    const timeout = window.setTimeout(() => {
      controller.abort();
      setState({ status: "error" });
    }, REQUEST_TIMEOUT_MS);

    async function load() {
      if (signal.aborted) return;
      try {
        const data = await fetchWeeklyIndexTrend(signal);
        if (!signal.aborted) {
          setState(performance.now() >= deadline ? { status: "error" } : { status: "ready", data });
        }
      } catch {
        if (!signal.aborted) setState({ status: "error" });
      } finally {
        window.clearTimeout(timeout);
      }
    }

    // Let Strict Mode dispose its initial effect before opening a request.
    queueMicrotask(() => void load());
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [attempt]);

  function retry() {
    setState({ status: "loading" });
    setAttempt((previous) => previous + 1);
  }

  return { ...state, retry };
}
