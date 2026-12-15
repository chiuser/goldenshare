import { directionClass, directionFromNumber } from "../../../../shared/lib/marketDirection";
import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";

export const RECENT_TRADE_DAY_COUNT = 5;
export const RECENT_TWENTY_TRADE_DAY_COUNT = 20;

const amountFormatter = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatNetSubscription(value: number | null) {
  const className = directionClass(directionFromNumber(value));
  if (value === null) return { text: "—", className };
  const sign = value < 0 ? "−" : value > 0 ? "+" : "";
  return { text: `${sign}${amountFormatter.format(yuanToYi(Math.abs(value)))}`, className };
}

export function formatHolding(value: number | null) {
  return value === null ? "—" : amountFormatter.format(value / 100_000_000);
}
