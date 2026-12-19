import { wealthFetch } from "../../../shared/api/wealthApiClient";
import type { StockDetailDailyKlineResponseDto, StockDetailKlineResponseDto, StockDetailPageInitResponseDto, StockDetailPeriodKlineResponseDto, StockKlinePeriod, StockMoneyFlowDto } from "./stockDetailApiTypes";

export interface StockDetailFetchOptions {
  signal?: AbortSignal;
}

export class StockDetailApiError extends Error {
  code: string;

  constructor(message: string, code = "STOCK_DETAIL_API_ERROR") {
    super(message);
    this.code = code;
  }
}

function buildUrl(path: string, params: Record<string, string | number | undefined>): string {
  const url = new URL(`/api/v1/wealth/market/stock-detail/${path}`, window.location.origin);
  Object.entries(params).forEach(([key, value]) => {
    if (typeof value !== "undefined") url.searchParams.set(key, String(value));
  });
  return url.toString();
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.ok) return (await response.json()) as T;

  let message = `请求失败：${response.status}`;
  let code = `HTTP_${response.status}`;
  try {
    const payload = (await response.json()) as { code?: string; message?: string };
    if (payload.message) message = payload.message;
    if (payload.code) code = payload.code;
  } catch {
    // keep fallback error
  }
  throw new StockDetailApiError(message, code);
}

export async function fetchStockDetailPageInit(
  params: { tsCode: string; tradeDate?: string; debug?: 0 | 1 },
  options: StockDetailFetchOptions = {},
): Promise<StockDetailPageInitResponseDto> {
  const response = await wealthFetch(buildUrl("page-init", params), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal: options.signal,
  });
  return parseResponse<StockDetailPageInitResponseDto>(response);
}

export async function fetchStockMoneyFlow(
  params: { tsCode: string; tradeDate: string },
  options: StockDetailFetchOptions = {},
): Promise<StockMoneyFlowDto> {
  const response = await wealthFetch(buildUrl("money-flow", params), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal: options.signal,
  });
  return parseResponse<StockMoneyFlowDto>(response);
}

type StockDetailKlineParams = {
  tsCode: string;
  period?: StockKlinePeriod;
  adjustment?: "forward";
  tradeDate?: string;
  endDate?: string;
  limit?: number;
  debug?: 0 | 1;
};

export function fetchStockDetailKline(
  params: StockDetailKlineParams & { period?: "day" }, options?: StockDetailFetchOptions,
): Promise<StockDetailDailyKlineResponseDto>;
export function fetchStockDetailKline(
  params: StockDetailKlineParams & { period: "week" | "month" }, options?: StockDetailFetchOptions,
): Promise<StockDetailPeriodKlineResponseDto>;
export function fetchStockDetailKline(
  params: StockDetailKlineParams, options?: StockDetailFetchOptions,
): Promise<StockDetailKlineResponseDto>;
export async function fetchStockDetailKline(
  { tsCode, period, adjustment, tradeDate, endDate, limit, debug }: StockDetailKlineParams,
  options: StockDetailFetchOptions = {},
): Promise<StockDetailKlineResponseDto> {
  const response = await wealthFetch(buildUrl("kline", { tsCode, period, adjustment, tradeDate, endDate, limit, debug }), {
    method: "GET",
    headers: { Accept: "application/json" },
    signal: options.signal,
  });
  return parseResponse<StockDetailKlineResponseDto>(response);
}
