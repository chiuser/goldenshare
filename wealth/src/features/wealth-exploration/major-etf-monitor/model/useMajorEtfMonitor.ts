import { useEffect, useState } from "react";

import { fetchMajorEtfMonitor, type MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";

const REQUEST_TIMEOUT_MS = 5000;

type MajorEtfRequestState<T> =
  | { status: "loading" | "error" | "timeout"; data: null }
  | { status: "loaded"; data: T };

export type MajorEtfMonitorState = MajorEtfRequestState<MajorEtfMonitorResponse>;

export function useMajorEtfMonitor() {
  return useMajorEtfRequest(fetchMajorEtfMonitor);
}

export function useMajorEtfRequest<T>(fetchData: (signal: AbortSignal) => Promise<T>, enabled = true) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<MajorEtfRequestState<T>>({ status: "loading", data: null });

  useEffect(() => {
    if (!enabled) {
      setState(previous => previous.status === "loading" ? previous : { status: "loading", data: null });
      return;
    }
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
        const data = await fetchData(signal);
        if (signal.aborted) return;
        if (performance.now() >= deadline) {
          timeout();
        } else {
          setState({ status: "loaded", data });
        }
      } catch {
        if (signal.aborted) return;
        if (performance.now() >= deadline) {
          timeout();
        } else {
          setState({ status: "error", data: null });
        }
      } finally {
        window.clearTimeout(timer);
      }
    }

    // Let Strict Mode clean up its first effect before starting the request.
    queueMicrotask(() => void load());
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [attempt, enabled, fetchData]);

  function retry() {
    setState({ status: "loading", data: null });
    setAttempt((previous) => previous + 1);
  }

  return { state, retry };
}
