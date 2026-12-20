import { useCallback } from "react";

import { fetchMajorEtfMinuteVolume } from "../api/majorEtfMinuteVolumeApi";
import { useMajorEtfRequest } from "./useMajorEtfMonitor";

export function useMajorEtfMinuteVolume(reviewDate: string | null) {
  const load = useCallback((signal: AbortSignal) => fetchMajorEtfMinuteVolume(signal, reviewDate ?? undefined), [reviewDate]);
  return useMajorEtfRequest(load);
}
