import { type KeyboardEvent, type PointerEvent, useState } from "react";

import { formatTurnover, yuanToYi } from "../model/etfActivityFormatters";

type EtfTurnoverSeries<Field extends string> = {
  field: Field;
  label: string;
  color: "amount" | "ma5" | "ma20";
};

// Coordinates use the approved desktop plot as the SVG viewBox.
const WIDTH = 656;
const LEFT = 56;
const RIGHT = 638;

function axisTicks(amounts: (number | null)[], fit: boolean): number[] {
  if (fit && amounts.some(value => value !== null)) {
    const values = amounts.filter((value): value is number => value !== null).map(yuanToYi);
    const low = Math.min(...values);
    const high = Math.max(...values);
    const rough = (high - low || high) / 3;
    const scale = 10 ** Math.floor(Math.log10(rough));
    const step = ([1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 10].find(n => n * scale >= rough) ?? 10) * scale;
    const start = high === low ? 0 : Math.floor(low / step);
    return Array.from({ length: Math.ceil(high / step) - start + 1 }, (_, i) => (start + i) * step);
  }
  const maximum = Math.max(0, ...amounts.map((amount) => amount ?? 0));
  const roughStep = maximum === 0 ? 1 : yuanToYi(maximum) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 5, 10].find((candidate) => candidate * magnitude >= roughStep) ?? 10) * magnitude;
  return [0, step, 2 * step, 3 * step, 4 * step];
}

function lineGeometry(values: (number | null)[], x: (index: number) => number, y: (value: number) => number) {
  const isolated: { x: number; y: number }[] = [];
  const commands = values.flatMap((value, index) => {
    if (value === null) return [];
    const starts = values[index - 1] == null;
    const coords = { x: x(index), y: y(value) };
    if (starts && values[index + 1] == null) isolated.push(coords);
    return `${starts ? "M" : "L"}${coords.x},${coords.y}`;
  });
  return { path: commands.join(" "), isolated };
}

interface EtfTurnoverPlotProps<Field extends string> {
  points: ({ tradeDate: string } & Record<Field, number | null>)[];
  series: readonly EtfTurnoverSeries<Field>[];
  ariaLabel: string;
  turnoverUnit: string;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
  formatDateLabel?: (date: string) => string;
  compact?: boolean;
  fitValues?: boolean;
  legendValue?: string;
  reviewDate?: string;
  onReview?: (date: string) => void;
  onStep?: (offset: number) => void;
}

export function EtfTurnoverPlot<Field extends string>({
  points, series, ariaLabel, turnoverUnit, selectedDate, onSelectDate,
  formatDateLabel = (date) => date.slice(5), compact = false, fitValues = false, legendValue, reviewDate, onReview, onStep,
}: EtfTurnoverPlotProps<Field>) {
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);
  const { height, top, bottom, dateLabelY } = compact
    ? { height: 112, top: 2, bottom: 94, dateLabelY: 109 }
    : { height: 354, top: 11, bottom: 325, dateLabelY: 345 };
  const ticks = axisTicks(points.flatMap((point) => series.map(({ field }) => point[field])), fitValues);
  const last = points.length - 1;
  // A locked day shares the lower chart's slot centres and reserved right-hand axis.
  const right = reviewDate ? 588 : RIGHT;
  const x = (index: number) => reviewDate ? LEFT + (index + 0.5) * (right - LEFT) / points.length
    : last === 0 ? (LEFT + right) / 2 : LEFT + index * (right - LEFT) / last;
  const locked = points.findIndex(p => p.tradeDate === reviewDate);
  const plotY = (value: number) => bottom - (value - ticks[0]) * (bottom - top) / (ticks[ticks.length - 1] - ticks[0]);
  const y = (value: number) => plotY(yuanToYi(value));
  const activeIndex = points.findIndex((point) => point.tradeDate === (hoveredDate ?? (reviewDate ? null : selectedDate)));
  const active = points[activeIndex];
  const labelCount = Math.min(6, points.length);
  const labels = Array.from({ length: labelCount }, (_, index) => Math.round(index * last / Math.max(1, labelCount - 1)));

  function pointUnderPointer(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const fraction = (event.clientX - bounds.left) / bounds.width;
    const index = reviewDate ? Math.floor(fraction * points.length) : Math.round(fraction * last);
    return points[Math.max(0, Math.min(last, index))];
  }

  function selectWithKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Enter" && onReview) {
      event.preventDefault();
      onReview(active?.tradeDate ?? reviewDate ?? points[last].tradeDate);
      setHoveredDate(null);
      return;
    }
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    if (reviewDate) {
      setHoveredDate(null);
      onStep?.(event.key === "ArrowLeft" ? -1 : 1);
      return;
    }
    const next = activeIndex < 0 ? last : Math.max(0, Math.min(last, activeIndex + (event.key === "ArrowLeft" ? -1 : 1)));
    setHoveredDate(null);
    onSelectDate(points[next].tradeDate);
  }

  return (
    <>
      <div className="etf-chart-legend" aria-label="图例">
        {series.map(({ label, color }) => <span key={color} className={`etf-series-${color}`}><i aria-hidden="true" />{label}{legendValue && ` ${legendValue}`}</span>)}
      </div>
      <div className="etf-chart-plot" role="group" tabIndex={0} aria-label={ariaLabel}
        onKeyDown={selectWithKeyboard}>
        <svg viewBox={`0 0 ${WIDTH} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          {ticks.map((value) => (
            <g key={value}>
              <line className={value === 0 ? "etf-chart-zero" : "etf-chart-grid"} x1={LEFT} x2={right} y1={plotY(value)} y2={plotY(value)} />
              <text textAnchor="end" x={46} y={plotY(value) + 4}>{Number(value.toPrecision(fitValues ? 7 : 3))}</text>
            </g>
          ))}
          {labels.map((index) => (
            <g key={index}>
              <line className="etf-chart-grid" x1={x(index)} x2={x(index)} y1={top} y2={bottom} />
              <text textAnchor="middle" x={x(index)} y={dateLabelY}>{formatDateLabel(points[index].tradeDate)}</text>
            </g>
          ))}
          {series.map(({ field, color }) => {
            const { path, isolated } = lineGeometry(points.map((point) => point[field]), x, y);
            return (
              <g key={field} className={`etf-series-${color}`}>
                <path data-series={field} d={path} />
                {isolated.map((dot) => <circle key={dot.x} cx={dot.x} cy={dot.y} r={2.5} />)}
              </g>
            );
          })}
          {locked >= 0 && <line className="major-etf-review-line" data-review-date={reviewDate}
            x1={x(locked)} x2={x(locked)} y1={top} y2={bottom} />}
          {active && <line className="etf-chart-crosshair" x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={bottom} />}
          {series.map(({ field, color }) => {
            const current = active ? activeIndex : locked >= 0 ? locked : last;
            const point = points[current];
            const value = point[field];
            return value !== null && <circle key={field} className={`etf-series-${color}`} cx={x(current)} cy={y(value)} r={3.5} />;
          })}
          <rect className="etf-chart-hit-area" x={LEFT} y={top} width={right - LEFT} height={bottom - top}
            onPointerMove={(event) => setHoveredDate(pointUnderPointer(event)?.tradeDate ?? null)}
            onPointerLeave={() => setHoveredDate(null)}
            onPointerDown={(event) => {
              const point = pointUnderPointer(event);
              if (onReview) setHoveredDate(null);
              if (point) (onReview ?? onSelectDate)(point.tradeDate);
            }} />
        </svg>
        {active && (
          <div className="etf-chart-tooltip" role="status" style={{ left: `clamp(0px, ${100 * x(activeIndex) / WIDTH}% ${activeIndex > last / 2 ? "- 228px" : "+ 16px"}, 100% - 210px)` }}>
            <time className="num" dateTime={active.tradeDate}>{active.tradeDate}</time>
            {series.map(({ field, label, color }) => (
              <div key={field} className={`etf-series-${color}`}>
                <span><i aria-hidden="true" />{label}</span>
                <span className="num">{formatTurnover(active[field])}{active[field] === null ? "" : turnoverUnit}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
