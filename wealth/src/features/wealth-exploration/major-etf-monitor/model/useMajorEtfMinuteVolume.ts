import { fetchMajorEtfMinuteVolume } from "../api/majorEtfMinuteVolumeApi";
import { useMajorEtfRequest } from "./useMajorEtfMonitor";

export function useMajorEtfMinuteVolume() {
  return useMajorEtfRequest(fetchMajorEtfMinuteVolume);
}
