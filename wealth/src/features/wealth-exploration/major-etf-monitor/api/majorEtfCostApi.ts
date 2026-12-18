import { wealthFetch } from "../../../../shared/api/wealthApiClient";

export interface EtfBurst {
  amountYuan: number;
  volume: number;
}

export interface EtfCostDay {
  closePrice: number | null;
  bursts: EtfBurst[] | null;
}

export interface MajorEtfCostResponse {
  tradeDate: string;
  dates: string[];
  funds: { tsCode: string; days: EtfCostDay[] }[];
}

export async function fetchMajorEtfCost(tradeDate: string, signal: AbortSignal): Promise<MajorEtfCostResponse> {
  const query = new URLSearchParams({ tradeDate });
  const response = await wealthFetch("/api/v1/wealth/market/major-etf-monitor/cost?" + query, { method: "GET", signal });
  if (!response.ok) throw new Error("Major ETF cost request failed (" + response.status + ")");
  return await response.json() as MajorEtfCostResponse;
}
