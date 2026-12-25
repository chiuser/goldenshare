import { wealthFetch } from "../../../shared/api/wealthApiClient";
import { IndexDetailApiError } from "./indexDetailApiClient";
import { adaptIndexTimeShare, TimeShareContractError } from "./indexTimeShareAdapter";

export async function fetchIndexTimeShare(tsCode: string, { signal }: { signal: AbortSignal }, checkDeadline?: () => void) {
  const response = await wealthFetch(`/api/v1/realtime/index-rt-min?ts_code=${encodeURIComponent(tsCode)}`,
    { signal, cache: "no-store" }, { checkDeadline });
  checkDeadline?.();
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new IndexDetailApiError("分时行情请求失败", response.status, body?.code);
  }
  const data: unknown = await response.json().catch((error: unknown) => {
    if (error instanceof SyntaxError) throw new TimeShareContractError("JSON");
    throw error;
  });
  signal.throwIfAborted();
  checkDeadline?.();
  return adaptIndexTimeShare(data, tsCode);
}
