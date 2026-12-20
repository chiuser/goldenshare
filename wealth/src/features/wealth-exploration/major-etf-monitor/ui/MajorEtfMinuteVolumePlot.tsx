import { type KeyboardEvent, type PointerEvent, useLayoutEffect, useMemo, useRef, useState } from "react";

import type { EtfMinuteVolumeDay, EtfMinuteVolumeInstrument } from "../api/majorEtfMinuteVolumeApi";
import { MajorEtfMinuteVolumeTooltip } from "./MajorEtfMinuteVolumeTooltip";

const LAST_SLOT = 240;
const HEIGHT = 280;
const LEFT = 40;
const RIGHT_MARGIN = 28;
const TOP = 35;
const BOTTOM = HEIGHT - 36;
const TIME_TICKS = ["09:30", "10:00", "10:30", "11:00", "11:30", "13:30", "14:00", "14:30", "15:00"];

function minuteLabel(slot: number) {
  const minuteOfDay = slot + (slot <= 120 ? 570 : 660);
  return `${String(Math.floor(minuteOfDay / 60)).padStart(2, "0")}:${String(minuteOfDay % 60).padStart(2, "0")}`;
}

function plotGeometry(days: EtfMinuteVolumeDay[], width: number) {
  const right = width - RIGHT_MARGIN;
  const multiples = days.flatMap(({ points }) => points.flatMap(({ multiple }) => multiple === null ? [] : [multiple]));
  const max = Math.max(1, ...multiples);
  const roughStep = max / 6;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 5, 10].find((n) => n * magnitude >= roughStep) ?? 10) * magnitude;
  const topTick = Math.ceil(max / step);
  const ticks = Array.from({ length: topTick + 1 }, (_, index) => index * step);
  const x = (slot: number) => LEFT + slot / LAST_SLOT * (right - LEFT);
  const y = (value: number) => BOTTOM - value / (topTick * step) * (BOTTOM - TOP);
  const paths = days.map(({ points }) => {
    let lastSlot = -2;
    return points.map(({ slotIndex, multiple }) => {
      if (multiple === null) return "";
      const command = slotIndex === lastSlot + 1 ? "L" : "M";
      lastSlot = slotIndex;
      const coordinate = `${x(slotIndex).toFixed(2)} ${y(multiple).toFixed(2)}`;
      // A one-point segment still needs a short stroke so an isolated minute is visible.
      const next = points[slotIndex + 1]?.multiple ?? null;
      return command === "M" && next === null ? `M${coordinate}l0 0.01` : `${command}${coordinate}`;
    }).join("");
  });
  return { right, x, y, ticks, paths, hasMultiples: multiples.length > 0 };
}

interface Selection {
  dayIndex: number;
  slot: number;
}

interface MajorEtfMinuteVolumePlotProps {
  days: EtfMinuteVolumeDay[];
  instruments: EtfMinuteVolumeInstrument[];
  selectedDate: string | null;
}

export function MajorEtfMinuteVolumePlot({ days, instruments, selectedDate }: MajorEtfMinuteVolumePlotProps) {
  const plot = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(760);
  const [selection, setSelection] = useState<Selection | null>(null);
  const { right, x, y, ticks, paths, hasMultiples } = useMemo(() => plotGeometry(days, width), [days, width]);
  const names = useMemo(() => new Map(instruments.map(({ tsCode, name }) => [tsCode, name])), [instruments]);
  const preferredDay = Math.max(0, days.findIndex(({ tradeDate }) => tradeDate === selectedDate));
  const activeDay = selection ? days[selection.dayIndex] : null;
  const activePoint = selection ? activeDay?.points[selection.slot] : undefined;
  const highlight = activeDay?.tradeDate ?? selectedDate;
  const peak = useMemo(() => {
    let best: EtfMinuteVolumeDay["points"][number] | undefined;
    for (const point of days[preferredDay].points) {
      if (point.multiple !== null && point.multiple > (best?.multiple ?? -Infinity)) best = point;
    }
    return best;
  }, [days, preferredDay]);

  useLayoutEffect(() => {
    const container = plot.current;
    if (!container) return;
    const update = () => {
      if (container.clientWidth > LEFT + RIGHT_MARGIN) setWidth(container.clientWidth);
    };
    update();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(update);
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  function pickMinute(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    const slot = Math.max(0, Math.min(LAST_SLOT, Math.round((event.clientX - bounds.left) / bounds.width * LAST_SLOT)));
    const mouseY = TOP + (event.clientY - bounds.top) / bounds.height * (BOTTOM - TOP);
    let dayIndex = preferredDay;
    let bestDistance = Infinity;
    // Newest first means an exact tie keeps the newer date unless the selected date is tied.
    for (let i = days.length - 1; i >= 0; i -= 1) {
      const multiple = days[i].points[slot]?.multiple ?? null;
      if (multiple === null) continue;
      const distance = Math.abs(y(multiple) - mouseY);
      if (distance < bestDistance || (distance === bestDistance && i === preferredDay)) {
        bestDistance = distance;
        dayIndex = i;
      }
    }
    setSelection((previous) => previous?.slot === slot && previous.dayIndex === dayIndex ? previous : { dayIndex, slot });
  }

  function pickWithKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && selection) {
      event.preventDefault();
      event.stopPropagation();
      setSelection(null);
      return;
    }
    if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const offset = event.key === "ArrowLeft" ? -1 : 1;
    const current = selection?.dayIndex === preferredDay ? selection.slot : null;
    const slot = event.key === "Home" ? 0 : event.key === "End" || current === null
      ? LAST_SLOT : Math.max(0, Math.min(LAST_SLOT, current + offset));
    setSelection({ dayIndex: preferredDay, slot });
  }

  const peakX = peak ? Math.max(LEFT + 56, Math.min(right - 56, x(peak.slotIndex))) : 0;
  const peakY = peak ? y(peak.multiple!) : 0;
  const anchoredX = selection ? x(selection.slot) : 0;
  const anchoredY = activePoint?.multiple != null ? y(activePoint.multiple) : (TOP + BOTTOM) / 2;
  return (
    <>
      <div ref={plot} className="etf-minute-plot" role="group" tabIndex={0}
        aria-label="主要ETF分钟成交额放量倍数图，使用左右方向键选择分钟"
        onKeyDown={pickWithKeyboard}
        onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setSelection(null); }}
        onPointerLeave={() => setSelection(null)}>
        {!hasMultiples && <div className="etf-minute-no-baseline" role="status">暂无可比基准</div>}
        <svg viewBox={`0 0 ${width} ${HEIGHT}`} aria-label="放量倍数，按北京时间每 30 分钟标记" role="img"
          onPointerMove={(event) => { if (event.target === event.currentTarget) setSelection(null); }}>
          <text className="etf-minute-axis-title" x={6} y={14}>放量倍数</text>
          <text className="etf-minute-axis-label" x={right} y={14} textAnchor="end">悬停峰值查看放量明细</text>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className={tick === 0 ? "etf-minute-axis-line" : "etf-minute-grid"}
                x1={LEFT} x2={right} y1={y(tick)} y2={y(tick)} />
              <text className="etf-minute-axis-label num" x={LEFT - 15} y={y(tick) + 4} textAnchor="end">
                {Number(tick.toPrecision(4))}
              </text>
            </g>
          ))}
          {TIME_TICKS.map((label, index) => (
            <g key={label}>
              <line className="etf-minute-grid" x1={x(index * 30)} x2={x(index * 30)} y1={TOP} y2={BOTTOM} />
              <text className="etf-minute-axis-label num" x={x(index * 30)} y={BOTTOM + 22} textAnchor="middle">{label}</text>
            </g>
          ))}
          <line className="etf-minute-baseline" x1={LEFT} x2={right} y1={y(1)} y2={y(1)} />
          <text className="etf-minute-baseline-label" x={right - 5} y={y(1) - 7} textAnchor="end">1 倍基准</text>
          {days.map((day, index) => paths[index] && (
            <path key={day.tradeDate} d={paths[index]} data-series={index} data-trade-date={day.tradeDate}
              className={highlight === day.tradeDate ? "highlight" : highlight ? "dim" : undefined} />
          ))}
          {peak && !selection && <g data-series={preferredDay}>
            <line className="etf-minute-crosshair" x1={x(peak.slotIndex)} x2={x(peak.slotIndex)}
              y1={peakY} y2={BOTTOM} />
            <circle className="etf-minute-marker" cx={x(peak.slotIndex)} cy={peakY} r={4} />
          </g>}
          {selection && (
            <g data-series={selection.dayIndex}>
              <line className="etf-minute-crosshair" x1={anchoredX} x2={anchoredX} y1={TOP} y2={BOTTOM} />
              {activePoint?.multiple != null && <circle className="etf-minute-marker" cx={anchoredX} cy={anchoredY} r={4} />}
            </g>
          )}
          <rect className="etf-minute-hit-area" x={LEFT} y={TOP} width={right - LEFT} height={BOTTOM - TOP}
            onPointerMove={pickMinute} onPointerDown={pickMinute} />
          {peak && !selection && (
            <g data-series={preferredDay} className="etf-minute-peak"
              onPointerEnter={() => setSelection({ dayIndex: preferredDay, slot: peak.slotIndex })}
              transform={`translate(${peakX} ${peakY < TOP + 36 ? peakY + 24 : peakY - 24})`}>
              <rect x={-55} y={-12} width={110} height={24} rx={5} />
              <text className="num" textAnchor="middle" y={4}>{peak.time}　{peak.multiple!.toFixed(2)}×</text>
            </g>
          )}
        </svg>
        {selection && activeDay && (
          <MajorEtfMinuteVolumeTooltip plot={plot} anchorX={anchoredX} anchorY={anchoredY} series={selection.dayIndex}
            date={activeDay.tradeDate} time={activePoint?.time ?? minuteLabel(selection.slot)}
            point={activePoint} names={names} />
        )}
      </div>
      <div className="etf-minute-footer">
        <span>1 倍 = 此前 20 个交易日同一分钟 {instruments.length} 只 ETF 合计成交额的中位数</span>
        <span>北京时间 · 1 分钟</span>
      </div>
    </>
  );
}
