import { useId, useMemo, type KeyboardEvent, type PointerEvent } from "react";

import type { MarketMarginPoint } from "../api/marketMarginApi";
import { formatMarginValue, marginDisplayValue, type MarketMarginMetric } from "../model/marketMargin";

interface Props {
  label: string;
  points: readonly MarketMarginPoint[];
  primary: MarketMarginMetric;
  comparison?: MarketMarginMetric;
  activeDate: string | null;
  onDateChange: (date: string | null) => void;
  compact?: boolean;
}

const axisNumber = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 4 });
const LEFT = 56;
const TOP = 10;

function axisTicks(values: number[]) {
  if (!values.length) return [0, 1];
  const low = Math.min(...values);
  const high = Math.max(...values);
  if (low === high && high === 0) return [0, 1];
  const distance = high === low ? high / 4 : high - low;
  const roughStep = distance / 3;
  const power = 10 ** Math.floor(Math.log10(roughStep));
  const step = power * ([1, 2, 2.5, 5, 10].find((n) => n * power >= roughStep) ?? 10);
  const first = Math.max(0, Math.floor(low / step) - Number(low === high));
  const last = Math.max(first + 1, Math.ceil(high / step) + Number(low === high));
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

function plotSeries(
  points: readonly MarketMarginPoint[], metric: MarketMarginMetric,
  x: (index: number) => number, y: (value: number) => number, bottom: number,
) {
  const segments: { x: number; y: number }[][] = [];
  let current: { x: number; y: number }[] | undefined;
  for (const [index, point] of points.entries()) {
    const value = point[metric.field];
    if (value === null) {
      current = undefined;
      continue;
    }
    if (!current) {
      current = [];
      segments.push(current);
    }
    current.push({ x: x(index), y: y(marginDisplayValue(value, metric.unit)) });
  }
  const path = segments.map((segment) => segment.map((point, i) => `${i ? "L" : "M"}${point.x},${point.y}`).join(" "));
  return {
    path: path.join(" "),
    area: segments.map((segment, index) => `${path[index]} L${segment.at(-1)!.x},${bottom} L${segment[0].x},${bottom} Z`).join(" "),
    isolated: segments.filter((segment) => segment.length === 1).map((segment) => segment[0]),
  };
}

export function MarketMarginChart({
  label, points, primary, comparison, activeDate, onDateChange, compact = false,
}: Props) {
  const gradient = useId();
  const width = compact ? 488 : 748;
  const height = compact ? 171 : 197;
  const right = width - 12;
  const bottom = height - 27;
  const last = points.length - 1;
  const plot = useMemo(() => {
    const metrics = comparison ? [primary, comparison] : [primary];
    const values = points.flatMap((point) => metrics.flatMap((metric) => {
      const value = point[metric.field];
      return value === null ? [] : [marginDisplayValue(value, metric.unit)];
    }));
    const ticks = axisTicks(values);
    const low = ticks[0];
    const high = ticks.at(-1)!;
    const x = (index: number) => last === 0 ? (LEFT + right) / 2 : LEFT + (right - LEFT) * index / last;
    const y = (value: number) => bottom - (bottom - TOP) * (value - low) / (high - low);
    return { hasValues: values.length > 0, metrics, ticks, x, y,
      series: metrics.map((metric) => plotSeries(points, metric, x, y, bottom)) };
  }, [comparison, primary, points, last, right, bottom]);

  if (!plot.hasValues) return <div className="market-margin-chart-empty" role="status">暂无可用数据</div>;

  const { metrics, ticks, x, y, series } = plot;
  const activeIndex = points.findIndex((point) => point.tradeDate === activeDate);
  const active = points[activeIndex];
  const markerIndex = activeIndex >= 0 ? activeIndex : last;
  const labelCount = Math.min(compact ? 4 : 7, points.length);
  const labels = Array.from({ length: labelCount }, (_, i) => Math.round(last * i / Math.max(1, labelCount - 1)));
  const showYear = last >= 0 && points[0].tradeDate.slice(0, 4) !== points[last].tradeDate.slice(0, 4);

  function inspect(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (!bounds.width) return;
    const index = Math.max(0, Math.min(last, Math.round((event.clientX - bounds.left) * last / bounds.width)));
    onDateChange(points[index].tradeDate);
  }

  function inspectFromKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      onDateChange(null);
      return;
    }
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = activeIndex < 0 ? last : Math.max(0, Math.min(last, activeIndex + (event.key === "ArrowLeft" ? -1 : 1)));
    onDateChange(points[next].tradeDate);
  }

  return (
    <div className="market-margin-chart" role="group" tabIndex={0} aria-label={`${label}，使用左右方向键查看交易日`}
      onKeyDown={inspectFromKeyboard} onBlur={() => onDateChange(null)}>
      <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <linearGradient id={gradient} x2="0" y2="100%">
            <stop offset="0" stopColor="var(--cs-color-info)" stopOpacity="0.14" />
            <stop offset="1" stopColor="var(--cs-color-info)" stopOpacity="0.06" />
          </linearGradient>
        </defs>
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="market-margin-gridline" x1={LEFT} x2={right} y1={y(tick)} y2={y(tick)} />
            <text x={LEFT - 8} y={y(tick) + 4} textAnchor="end">{axisNumber.format(tick)}</text>
          </g>
        ))}
        {labels.map((i) => (
          <text key={i} x={x(i)} y={height - 7} textAnchor={i === 0 && last > 0 ? "start" : i === last && last > 0 ? "end" : "middle"}>
            {showYear ? points[i].tradeDate.slice(0, 7) : points[i].tradeDate.slice(5)}
          </text>
        ))}
        <path d={series[0].area} fill={`url(#${gradient})`} />
        {metrics.map((metric, index) => (
          <g className={index ? "market-margin-series market-margin-series--comparison" : "market-margin-series"} key={metric.key}>
            <path data-series={metric.key} d={series[index].path} />
            {series[index].isolated.map((dot) => <circle key={dot.x} cx={dot.x} cy={dot.y} r={2.5} />)}
            {points[markerIndex][metric.field] !== null && (
              <circle cx={x(markerIndex)} cy={y(marginDisplayValue(points[markerIndex][metric.field]!, metric.unit))} r={3} />
            )}
          </g>
        ))}
        {active && <line className="market-margin-crosshair" x1={x(activeIndex)} x2={x(activeIndex)} y1={TOP} y2={bottom} />}
        <rect className="market-margin-hit-area" x={LEFT} y={TOP} width={right - LEFT} height={bottom - TOP}
          onPointerMove={inspect} onPointerDown={inspect} onPointerLeave={() => onDateChange(null)} />
      </svg>
      {active && (
        <div className="market-margin-tooltip" role="status"
          style={{ left: `clamp(8px, calc(${100 * x(activeIndex) / width}% ${activeIndex > last / 2 ? "- 198px" : "+ 10px"}), 100% - 186px)` }}>
          <time className="num" dateTime={active.tradeDate}>{active.tradeDate}</time>
          {metrics.map((metric) => (
            <div key={metric.key}><span>{metric.label}</span><span className="num">{formatMarginValue(active[metric.field], metric.unit)}</span></div>
          ))}
        </div>
      )}
    </div>
  );
}
