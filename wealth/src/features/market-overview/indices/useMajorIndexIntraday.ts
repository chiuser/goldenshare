import { useEffect, useState } from "react";
import { wealthFetch } from "../../../shared/api/wealthApiClient";

interface IntradayResponse {
  tradeDate: string;
  rows: { tsCode: string; closes: number[] }[];
}

const FETCH_TIMEOUT_MS = 5000;

export function useMajorIndexIntraday(tradeDate?: string) {
  const [snapshot, setSnapshot] = useState<{
    tradeDate: string;
    closes: ReadonlyMap<string, readonly number[]>;
  }>();
  const { MODE, DEV } = import.meta.env;
  const enabled = MODE === "local-dg" || (MODE === "development" && DEV);

  useEffect(() => {
    setSnapshot(undefined);
    if (!enabled || !tradeDate) return;

    const controller = new AbortController();
    const { signal } = controller;
    const timeout = window.setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
    const url = new URL("/api/v1/wealth/market/major-indices/intraday", window.location.origin);
    url.searchParams.set("tradeDate", tradeDate);

    // Let React's development-only setup and cleanup finish before starting transport.
    void Promise.resolve().then(async () => {
      if (signal.aborted) return;
      try {
        const response = await wealthFetch(url, { signal });
        if (!response.ok || signal.aborted) return;
        const payload: IntradayResponse = await response.json();
        if (!signal.aborted && payload.tradeDate === tradeDate) {
          setSnapshot({ tradeDate, closes: new Map(payload.rows.map((row) => [row.tsCode, row.closes])) });
        }
      } catch {
        // The chart remains empty while the independent index snapshot stays visible.
      } finally {
        window.clearTimeout(timeout);
      }
    });

    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [enabled, tradeDate]);

  return enabled && snapshot?.tradeDate === tradeDate ? snapshot?.closes : undefined;
}
