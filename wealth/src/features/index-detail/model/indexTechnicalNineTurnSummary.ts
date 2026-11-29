import type { NineTurnMarkerDto, NineTurnPeriod } from "../../nine-turn/api/nineTurnApiTypes";
import type { IndexDailyNineTurn } from "../api/indexDetailApiTypes";
import type { NineTurnLayerViewModel } from "../../nine-turn/model/nineTurnTypes";

export const INDEX_TECHNICAL_NINE_TURN_PERIODS = [
  { label: "日线", period: "day" },
  { label: "15分钟", period: "15" },
  { label: "30分钟", period: "30" },
  { label: "60分钟", period: "60" },
  { label: "90分钟", period: "90" },
  { label: "120分钟", period: "120" },
] as const satisfies ReadonlyArray<{ label: string; period: NineTurnPeriod }>;

export type IndexTechnicalNineTurnPeriod = typeof INDEX_TECHNICAL_NINE_TURN_PERIODS[number]["period"];

export interface IndexTechnicalNineTurnLayer extends NineTurnLayerViewModel {
  latestMarker?: NineTurnMarkerDto | null;
  statusText?: string;
}

export type IndexTechnicalNineTurnSummary = Record<IndexTechnicalNineTurnPeriod, IndexTechnicalNineTurnLayer>;

export function buildIndexDailyNineTurnLayer({ nineTurnMarkers, nineTurnDataStatus }: IndexDailyNineTurn,
    lastDate?: string): IndexTechnicalNineTurnLayer {
  const { status, code, message, observedEndDate, expectedEndDate } = nineTurnDataStatus;
  const lastMarker = nineTurnMarkers.at(-1);
  const base = {
    canRetry: false,
    data: null,
    errorCode: code,
    latestMarker: lastMarker?.tradeDate === lastDate ? lastMarker ?? null : null,
    markers: nineTurnMarkers,
    period: "day" as const,
  };
  if (status === "READY") {
    return { ...base, phase: nineTurnMarkers.length ? "READY" : "EMPTY",
      message: nineTurnMarkers.length ? null : "当前窗口暂无九转标记。" };
  }
  const statusText = status === "DELAYED" ? "数据延迟" : status === "PARTIAL" ? "部分缺失" : "数据源未覆盖";
  const dates = `（实际 ${observedEndDate ?? "无"}，期望 ${expectedEndDate}）`;
  return { ...base, phase: status === "EMPTY" ? "SOURCE_EMPTY" : "PARTIAL", statusText,
    message: `${message ?? statusText}${dates}` };
}
