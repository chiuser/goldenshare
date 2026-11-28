import { wealthFetch } from "../../../shared/api/wealthApiClient";
import { indexDetailRequests, type IndexDetailRequestScheduler } from "./indexDetailRequestScheduler";
import type {
  IndexDetailKlineResponseDto, IndexDetailSseDailyKlineResponseDto,
  IndexKlinePeriod,
  IndexDetailMinuteFrequency,
  IndexMinuteIndicatorsResponseDto,
  IndexDetailPageInitResponseDto,
  IndexDetailWeightsResponseDto,
  IndexMinutesResponseDto,
} from "./indexDetailApiTypes";

interface FetchOptions {
  signal?: AbortSignal;
}

export class IndexDetailApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, status: number, code = `HTTP_${status}`) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function fetchIndexDetailPageInit(
  params: { tsCode: string; tradeDate?: string },
  options: FetchOptions = {},
): Promise<IndexDetailPageInitResponseDto> {
  return fetchIndexDetail<IndexDetailPageInitResponseDto>("page-init", params, options);
}

export type IndexKlineLoader = (
  params: { tsCode: string; period: IndexKlinePeriod; startDate?: string; endDate?: string; limit?: number },
  options?: FetchOptions,
) => Promise<IndexDetailKlineResponseDto>;

export function fetchIndexDetailKline(
  params: { tsCode: "000001.SH"; period: "day"; startDate?: never; endDate?: string; limit: 500 },
  options?: FetchOptions,
): Promise<IndexDetailSseDailyKlineResponseDto>;
export function fetchIndexDetailKline(
  params: { tsCode: string; period: IndexKlinePeriod; startDate?: string; endDate?: string; limit?: number },
  options?: FetchOptions,
): Promise<IndexDetailKlineResponseDto>;
export function fetchIndexDetailKline(
  params: { tsCode: string; period: IndexKlinePeriod; startDate?: string; endDate?: string; limit?: number },
  options: FetchOptions = {},
): Promise<IndexDetailKlineResponseDto> {
  return fetchIndexDetail<IndexDetailKlineResponseDto>("kline", params, options);
}

export function fetchIndexDetailMinutes(
  { tsCode, freq, endDate, limit, cursor }: {
    tsCode: string;
    freq: IndexDetailMinuteFrequency;
    endDate?: string;
    limit?: number;
    cursor?: string;
  },
  options: FetchOptions = {},
  requests: IndexDetailRequestScheduler = indexDetailRequests,
): Promise<IndexMinutesResponseDto> {
  return requests.run("chart", () => fetchIndexDetail<IndexMinutesResponseDto>(
    "minutes", { tsCode, freq, endDate, limit, cursor }, options,
  ), options.signal);
}

export function fetchIndexDetailMinuteIndicators(
  { tsCode, freq, endDate, limit, cursor }: {
    tsCode: string;
    freq: IndexDetailMinuteFrequency;
    endDate?: string;
    limit?: number;
    cursor?: string;
  },
  options: FetchOptions = {},
  requests: IndexDetailRequestScheduler = indexDetailRequests,
): Promise<IndexMinuteIndicatorsResponseDto> {
  return requests.run("chart", () => fetchIndexDetail<IndexMinuteIndicatorsResponseDto>(
    "minute-indicators", { tsCode, freq, endDate, limit, cursor }, options,
  ), options.signal);
}

export function fetchIndexDetailWeights(
  params: { tsCode: string; tradeDate?: string },
  options: FetchOptions = {},
): Promise<IndexDetailWeightsResponseDto> {
  return fetchIndexDetail<IndexDetailWeightsResponseDto>("weights", params, options);
}

export async function fetchIndexDetail<T>(
  endpoint: "page-init" | "kline" | "minute-indicators" | "minutes" | "weights" | "debug/page-init" | "debug/kline" | "debug/weights",
  params: Record<string, string | number | undefined>,
  options: FetchOptions,
): Promise<T> {
  const url = new URL(`/api/v1/wealth/market/index-detail/${endpoint}`, window.location.origin);
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined) url.searchParams.set(key, String(value));
  });
  const response = await wealthFetch(url, { method: "GET", signal: options.signal });
  if (!response.ok) throw await readIndexDetailError(response);
  return (await response.json()) as T;
}

async function readIndexDetailError(response: Response): Promise<IndexDetailApiError> {
  let code = `HTTP_${response.status}`;
  let message = `指数详情请求失败：${response.status}`;
  try {
    const payload = (await response.json()) as { code?: string; message?: string };
    if (payload.code) code = payload.code;
    if (payload.message) message = payload.message;
  } catch {
    // Keep the stable status-based fallback when the body is not JSON.
  }
  return new IndexDetailApiError(message, response.status, code);
}
