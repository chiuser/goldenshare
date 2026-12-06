import { formatPoint, formatSignedPercent } from "../../../../shared/lib/formatters";
import { directionClass } from "../../../../shared/lib/marketDirection";
import type { WeeklyIndexRow } from "../api/weeklyReviewApi";
import { WeeklyIndexCandles } from "./WeeklyIndexCandles";

interface WeeklyIndexCardProps {
  row: WeeklyIndexRow;
  tradingDates: readonly string[];
  onSelect: (code: string) => void;
}

function formatSignedPoint(value: number): string {
  return `${value > 0 ? "+" : ""}${formatPoint(value)}`;
}

export function WeeklyIndexCard({ row, tradingDates, onSelect }: WeeklyIndexCardProps) {
  const direction = directionClass(row.weekDirection);

  return (
    <button type="button" className="weekly-index-card" aria-label={`${row.name} ${row.tsCode} 指数详情`}
      data-index-code={row.tsCode} data-week-quote-status={row.weekQuoteStatus} onClick={() => onSelect(row.tsCode)}>
      <span className="weekly-index-card__header">
        <span className="weekly-index-card__name">{row.name}</span>
        <span className="weekly-index-card__code num">{row.tsCode}</span>
      </span>
      <span className="weekly-index-card__quote">
        <strong className={`weekly-index-card__point num ${row.weekDirection === "UNKNOWN" ? "" : direction}`}>
          {row.point === null ? "—" : formatPoint(row.point)}
        </strong>
        {row.weekQuoteStatus === "PENDING" ? (
          <span className="weekly-index-card__summary weekly-index-card__pending">周涨跌待更新</span>
        ) : (
          <span className={`weekly-index-card__summary num ${direction}`}>
            <span>{row.weekChangePct === null ? "—" : formatSignedPercent(row.weekChangePct)}</span>
            <span>{row.weekChange === null ? "—" : formatSignedPoint(row.weekChange)}</span>
          </span>
        )}
      </span>
      <span className="weekly-index-card__details">
        <span className="weekly-index-card__range">
          <span>最高：<span className="num">{row.weekHigh === null ? "—" : formatPoint(row.weekHigh)}</span></span>
          <span>最低：<span className="num">{row.weekLow === null ? "—" : formatPoint(row.weekLow)}</span></span>
          <span>振幅：<span className="num">{row.weekAmplitudePct === null ? "—" : `${formatPoint(row.weekAmplitudePct)}%`}</span></span>
        </span>
        {row.weekHigh !== null && row.weekLow !== null ? (
          <WeeklyIndexCandles tradingDates={tradingDates} bars={row.dailyBars} high={row.weekHigh} low={row.weekLow} />
        ) : <span className="weekly-index-card__empty">暂无日线</span>}
      </span>
    </button>
  );
}
