import { wealthFetch } from "../../../../shared/api/wealthApiClient";
import type { MarketDirection } from "../../../../shared/model/market";

export interface WeeklyDailyBar {
  tradeDate: string;
  open: number;
  high: number;
  low: number;
  close: number;
  direction: Exclude<MarketDirection, "UNKNOWN">;
}

export interface WeeklyIndexRow {
  tsCode: string;
  name: string;
  tradeDate: string | null;
  point: number | null;
  weekChange: number | null;
  weekChangePct: number | null;
  weekQuoteStatus: "READY" | "PENDING" | "NO_DAILY";
  weekDirection: MarketDirection;
  dailyBars: WeeklyDailyBar[];
  weekHigh: number | null;
  weekLow: number | null;
  weekAmplitudePct: number | null;
}

export interface WeeklyIndexTrendResponse {
  weekStartDate: string | null;
  weekEndDate: string | null;
  tradingDates: string[];
  rows: WeeklyIndexRow[];
}

export async function fetchWeeklyIndexTrend(signal: AbortSignal): Promise<WeeklyIndexTrendResponse> {
  const response = await wealthFetch("/api/v1/wealth/market/weekly-review/major-index-trend", { method: "GET", signal });
  if (!response.ok) throw new Error(`Weekly review request failed (${response.status})`);
  return await response.json() as WeeklyIndexTrendResponse;
}
