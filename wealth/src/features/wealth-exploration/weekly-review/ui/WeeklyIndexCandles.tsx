import { formatPoint } from "../../../../shared/lib/formatters";
import { directionClass } from "../../../../shared/lib/marketDirection";
import type { WeeklyDailyBar } from "../api/weeklyReviewApi";

interface WeeklyIndexCandlesProps {
  tradingDates: readonly string[];
  bars: readonly WeeklyDailyBar[];
  high: number;
  low: number;
}

export function WeeklyIndexCandles({ tradingDates, bars, high, low }: WeeklyIndexCandlesProps) {
  const priceOffset = (price: number) => high === low ? 50 : ((high - price) / (high - low)) * 100;

  return (
    <span className="weekly-candle-plot" role="img" aria-label={`当周日线 ${bars.length} 根，最高 ${formatPoint(high)}，最低 ${formatPoint(low)}`}>
      {bars.map((bar) => {
        const x = ((tradingDates.indexOf(bar.tradeDate) + 0.5) / tradingDates.length) * 100;
        const wickTop = priceOffset(bar.high);
        const bodyTop = priceOffset(Math.max(bar.open, bar.close));
        const flat = bar.open === bar.close;

        return (
          <span key={bar.tradeDate} data-candle-date={bar.tradeDate} aria-hidden="true"
            className={`weekly-candle ${directionClass(bar.direction)}`} style={{ left: `${x}%` }}>
            <span className="weekly-candle__wick" style={{ top: `${wickTop}%`, height: `${priceOffset(bar.low) - wickTop}%` }} />
            <span className={`weekly-candle__body${flat ? " weekly-candle__body--flat" : ""}`}
              style={{ top: `${bodyTop}%`, height: flat ? undefined : `${priceOffset(Math.min(bar.open, bar.close)) - bodyTop}%` }} />
          </span>
        );
      })}
    </span>
  );
}
