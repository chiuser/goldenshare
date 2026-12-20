import { wealthFetch } from "../../../../shared/api/wealthApiClient";

export interface EtfMinuteVolumeInstrument {
  tsCode: string;
  name: string | null;
}

interface EtfMinuteVolumeDetail {
  tsCode: string;
  amountYuan: number;
  rollingOnly: boolean;
}

export interface EtfMinuteVolumePoint {
  slotIndex: number;
  time: string;
  amountYuan: number | null;
  multiple: number | null;
  detailKind: "single" | "contribution" | "none" | "notEvaluated";
  details: EtfMinuteVolumeDetail[];
}

export interface EtfMinuteVolumeDay {
  tradeDate: string;
  status: "ready" | "partial" | "missing";
  readySlots: number;
  points: EtfMinuteVolumePoint[];
}

export interface MajorEtfMinuteVolumeResponse {
  status: "ready" | "empty";
  targetTradeDate: string | null;
  instruments: EtfMinuteVolumeInstrument[];
  days: EtfMinuteVolumeDay[];
}

export async function fetchMajorEtfMinuteVolume(signal: AbortSignal, tradeDate?: string): Promise<MajorEtfMinuteVolumeResponse> {
  const path = "/api/v1/wealth/market/major-etf-monitor/minute-volume";
  const response = await wealthFetch(tradeDate ? `${path}?tradeDate=${tradeDate}` : path, { method: "GET", signal });
  if (!response.ok) throw new Error(`Major ETF minute volume request failed (${response.status})`);
  return await response.json() as MajorEtfMinuteVolumeResponse;
}
