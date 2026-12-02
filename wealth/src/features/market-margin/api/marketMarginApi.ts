import { wealthFetch } from "../../../shared/api/wealthApiClient";

export type MarketMarginWindow = "overview" | "history";
export type MarketMarginPeriod = "1m" | "3m" | "1y" | "3y";

export interface MarketMarginPoint {
  tradeDate: string;
  financeBalanceYuan: number | null;
  securitiesLendingBalanceYuan: number | null;
  financeBalanceToFloatMarketCapPct: number | null;
  marginBalanceToFloatMarketCapPct: number | null;
  financeBuyToStockTurnoverPct: number | null;
}

export interface MarketMarginResponse {
  window: MarketMarginWindow;
  status: "ready" | "delayed" | "partial" | "empty";
  targetTradeDate: string | null;
  rangeStarts: Partial<Record<MarketMarginPeriod, string>>;
  snapshot: MarketMarginPoint | null;
  points: MarketMarginPoint[];
  requestId: string | null;
}

export async function fetchMarketMargin(
  window: MarketMarginWindow, signal: AbortSignal,
): Promise<MarketMarginResponse> {
  const response = await wealthFetch(`/api/v1/wealth/market/market-margin?window=${window}`, { method: "GET", signal });
  if (!response.ok) throw new Error(`Market margin request failed (${response.status})`);
  return await response.json() as MarketMarginResponse;
}
