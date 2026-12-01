import { directionClass, directionFromNumber } from "../../../../shared/lib/marketDirection";
import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";

export const MAJOR_ETF_COUNT = 14;
export const RECENT_TRADE_DAY_COUNT = 5;

export function formatNetSubscription(value: number | null) {
  const className = directionClass(directionFromNumber(value));
  if (value === null) return { text: "—", className };
  const sign = value < 0 ? "−" : value > 0 ? "+" : "";
  return { text: `${sign}${yuanToYi(Math.abs(value)).toFixed(2)}`, className };
}
