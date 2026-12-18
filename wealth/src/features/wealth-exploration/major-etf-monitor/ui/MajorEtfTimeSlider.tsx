import { memo, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { moveSpan, placeSpan, zoomSpan, type DaySpan, type DragTarget, type Timeline } from "../model/majorEtfTimeline";
import "./major-etf-time-slider.css";

interface SliderProps {
  timeline: Pick<Timeline, "dates" | "overview">;
  fit: boolean;
  span: DaySpan;
  onChange: (span: DaySpan) => void;
  onCancel: () => void;
}

interface Drag {
  target: DragTarget;
  pointerId: number;
  origin: DaySpan;
  restore: () => void;
  x: number;
  width: number;
}

const TrendOverview = memo(function TrendOverview({ points, fit }: { points: Timeline["overview"]; fit: boolean }) {
  const values = points.filter(value => value !== null);
  const min = fit && values.length ? Math.min(...values) : 0;
  const max = Math.max(0, ...values);
  const lines: string[] = [];
  const areas: string[] = [];
  let segment = "";
  let start = 0;
  points.forEach((value, index) => {
    if (value === null) return;
    const y = max > min ? 22 - (value - min) / (max - min) * 20 : fit ? 12 : 22;
    if (!segment) start = index;
    segment += `${segment ? "L" : "M"}${index + 0.5},${y}`;
    if (points[index + 1] == null) {
      lines.push(start === index ? `M${index},${y}h1` : segment);
      areas.push(`${segment}V24H${start + 0.5}Z`);
      segment = "";
    }
  });
  return (
    <svg aria-hidden="true" viewBox={`0 0 ${points.length} 24`} preserveAspectRatio="none">
      <path className="major-etf-overview-area" d={areas.join(" ")} />
      <path className="major-etf-overview-line" d={lines.join(" ")} vectorEffect="non-scaling-stroke" />
    </svg>
  );
});

export function MajorEtfTimeSlider({ timeline, fit, span, onChange, onCancel }: SliderProps) {
  const rail = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [active, setActive] = useState<DragTarget | null>(null);
  const { dates, overview } = timeline;
  const count = dates.length;
  const { start, end } = span;
  const length = end - start + 1;
  const label = `${dates[start]} 至 ${dates[end]} · ${length} 个交易日`;

  useEffect(() => {
    const node = rail.current!;
    function wheel(event: WheelEvent) {
      if (drag.current || event.ctrlKey || event.metaKey || !event.deltaY) return;
      event.preventDefault();
      const box = node.getBoundingClientRect();
      onChange(zoomSpan(span, (event.clientX - box.left) * count / box.width, event.deltaY, count));
    }
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, [count, span, onChange]);

  function begin(event: PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || drag.current) return;
    const node = event.currentTarget;
    const { left, width } = node.getBoundingClientRect();
    const target = (event.target as HTMLElement).dataset.drag as DragTarget | undefined;
    const origin = target ? span : placeSpan((event.clientX - left) * count / width - length / 2, length, count);
    event.preventDefault();
    node.setPointerCapture(event.pointerId);
    drag.current = {
      pointerId: event.pointerId, target: target ?? "move", x: event.clientX, width, origin,
      restore: onCancel,
    };
    setActive(drag.current.target);
    if (!target) onChange(origin);
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || event.pointerId !== current.pointerId) return;
    const delta = Math.round((event.clientX - current.x) * count / current.width);
    onChange(moveSpan(current.origin, current.target, delta, count));
  }

  function finish(event: PointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || event.pointerId !== current.pointerId) return;
    drag.current = null;
    setActive(null);
    if (event.type === "pointercancel") current.restore();
  }

  function keyDown(event: KeyboardEvent, target: DragTarget) {
    const offsets: Record<string, number> = {
      ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, Home: -count, End: count,
    };
    if (drag.current || !(event.key in offsets)) return;
    event.preventDefault();
    onChange(moveSpan(span, target, offsets[event.key], count));
  }

  function handle(target: "start" | "end") {
    const first = target === "start";
    return (
      <button type="button" className="major-etf-slider-handle" role="slider" data-drag={target}
        aria-label={first ? "开始日" : "结束日"} aria-valuenow={span[target] + 1} aria-valuetext={dates[span[target]]}
        aria-valuemin={first ? 1 : start + 1} aria-valuemax={first ? end + 1 : count}
        onKeyDown={event => keyDown(event, target)} />
    );
  }

  return (
    <div className="major-etf-slider" role="group" aria-label="主要ETF 时间范围" data-active={active ?? undefined}>
      <div className="major-etf-slider-rail" ref={rail}
        onPointerDown={begin} onPointerMove={move} onPointerUp={finish}
        onPointerCancel={finish} onLostPointerCapture={finish}>
        <TrendOverview points={overview} fit={fit} />
        <div className="major-etf-slider-selection" style={{ left: `${start * 100 / count}%`, width: `${length * 100 / count}%` }}>
          {handle("start")}
          <button type="button" className="major-etf-slider-move" data-drag="move"
            aria-label={`平移 ${label}`} onKeyDown={event => keyDown(event, "move")} />
          {handle("end")}
        </div>
      </div>
      <div className="major-etf-slider-labels num">
        <span>{dates[0].slice(0, 7)}</span>
        <span aria-live="polite">{label}</span>
        <span>{dates[count - 1].slice(0, 7)}</span>
      </div>
    </div>
  );
}
