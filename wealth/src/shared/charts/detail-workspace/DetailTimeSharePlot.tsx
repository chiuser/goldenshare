import { memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { timeShareLayout, type TimeShareLayout, type TimeShareModel, type TimeShareRow } from "./detailTimeShareLayout";
import "./detail-time-share.css";

interface Props {
  model: TimeShareModel;
  notice: string;
  retry?: () => void;
}
interface PlotProps {
  layout: TimeShareLayout;
  model: TimeShareModel;
}

function lines(model: TimeShareModel, layout: TimeShareLayout, field: "price" | "ratio", fillId?: string) {
  const panel = layout.panels[field === "price" ? 0 : 2];
  const paths = [];
  for (let i = 0; i <= model.last; i++) {
    if (!model.rows[i]?.[field]) continue;
    const start = i;
    let d = "";
    while (model.rows[i]?.[field]) {
      const value = model.rows[i]![field]!.value;
      d += `${i === start ? "M" : "L"}${layout.x(i)} ${panel.y(value)} `;
      i++;
    }
    const last = i - 1;
    const x = layout.x(last), y = panel.y(model.rows[last]![field]!.value);
    paths.push(<g key={start}>
      {fillId && <path fill={`url(#${fillId})`} d={`${d}L${x} ${panel.bottom} H${layout.x(start)} Z`} />}
      <path data-series={field} d={d} fill="none" stroke="currentColor" strokeWidth={1.7} strokeLinejoin="round" />
      {last === model.last && field === "price" && <circle cx={x} cy={y} r={8} fill="currentColor" opacity=".16" />}
      {(last === start || last === model.last) && <circle cx={x} cy={y} r={3} fill="currentColor" />}
    </g>);
    // The loop increment steps over the first empty position after each segment.
  }
  return paths;
}

const Series = memo(function Series({ model, layout }: PlotProps) {
  const id = useId();
  const { panels: [main, volume], x, right, step } = layout;
  const live = model.live;
  const last = model.rows[model.last];
  return <g data-tone="blue">
    <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
      <stop stopColor="currentColor" stopOpacity=".18" />
      <stop offset="1" stopColor="currentColor" stopOpacity=".008" />
    </linearGradient></defs>
    {lines(model, layout, "price", id)}
    {model.rows.map((row, i) => row?.volume && <line key={i} data-series="volume" data-tone={row.volume.tone}
      x1={x(i)} x2={x(i)} y1={volume.bottom} y2={volume.y(row.volume.value)}
      stroke="currentColor" strokeWidth={Math.min(2, step / 2)} />)}
    {lines(model, layout, "ratio")}
    {live && last && <g data-series="live" stroke="currentColor">
      {model.expected === model.last && <line x1={x(model.last)} y1={main.y(last.price.value)}
        x2={x(live.slot)} y2={main.y(live.price)} strokeDasharray="3 2" />}
      <circle cx={x(live.slot)} cy={main.y(live.price)} r={4} fill="var(--cs-color-bg-panel)" />
      <text x={x(live.slot) + (x(live.slot) > right - 154 ? -10 : 10)}
        textAnchor={x(live.slot) > right - 154 ? "end" : "start"} y={Math.max(main.top + 10, main.y(live.price) - 12)}
        stroke="none">{live.label}</text>
    </g>}
  </g>;
});

function Grid({ layout, model, selected }: PlotProps & { selected: number | null }) {
  const { left, right, height, panels, x } = layout;
  const price = selected === null ? null : model.rows[selected]?.price;
  const priceY = price ? panels[0].y(price.value) : null;
  return <>
    {panels.map((panel, j) => <g key={j}>
      {panel.ticks.map((tick, i) => {
        const y = panel.y(tick.value);
        const hidden = j === 0 && priceY !== null && Math.abs(y - priceY) < 19;
        const baseline = !j && i === 4 && model.close !== "—";
        return <g key={i} data-tone={tick.tone}>
          <line x1={left} x2={right} y1={y} y2={y} className={baseline ? "ts-baseline" : "ts-grid"} />
          {!hidden && <>
            <text x={left - 9} y={y} textAnchor="end">{tick.label}</text>
            <text x={right + 9} y={y}>{tick.right ?? tick.label}</text>
          </>}
        </g>;
      })}
      {model.times.map((t, i) => i % 30 === 0 && <g key={t}>
        <line x1={x(i)} x2={x(i)} y1={panel.top} y2={panel.bottom} className="ts-grid" />
        {j === 2 && (selected === null || Math.abs(x(selected) - x(i)) > 54) &&
          <text x={x(i)} y={height - 18} textAnchor="middle">{t.slice(0, 5)}</text>}
      </g>)}
    </g>)}
  </>;
}

function Cursor({ layout, model, slot }: PlotProps & { slot: number }) {
  const { panels, left, right, height } = layout;
  const x = layout.x(slot);
  const row = model.rows[slot];
  const y = row ? panels[0].y(row.price.value) : 0;
  return <g className="ts-cursor">
    {panels.map((p, i) => {
      const value = row && [row.price, row.volume, row.ratio][i];
      return <g key={i}>
        <line x1={x} x2={x} y1={p.top} y2={p.bottom} />
        {value && <circle cx={x} cy={p.y(value.value)} r={4.5} data-tone={value.tone} />}
      </g>;
    })}
    {row && <>
      <line x1={left} x2={right} y1={y} y2={y} />
      <rect x={2} y={y - 12} width={left - 5} height={24} rx={4} />
      <text x={left - 9} y={y} textAnchor="end">{row.price.label}</text>
      <rect x={right + 3} y={y - 12} width={layout.width - right - 5} height={24} rx={4} />
      <text x={right + 9} y={y}>{row.percent}</text>
    </>}
    <rect x={x - 28} y={height - 30} width={56} height={24} rx={4} />
    <text x={x} y={height - 18} textAnchor="middle">{model.times[slot].slice(0, 5)}</text>
  </g>;
}

function QuoteDetails({ time, row, x, right }: { time: string; row?: TimeShareRow; x: number; right: number }) {
  return <div role="tooltip" className="ts-tip" style={{ left: x + 19 + 188 <= right ? x + 19 : x - 19 - 188 }}>
    <strong>{time.slice(0, 5)}</strong>
    {row ? <dl>
      <dt>点位</dt><dd data-tone="blue">{row.price.label}</dd>
      <dt>涨跌</dt><dd data-tone={row.direction}>{row.change}</dd>
      <dt>涨跌幅</dt><dd data-tone={row.direction}>{row.percent}</dd>
      <dt>成交量</dt><dd data-tone={row.volume?.tone}>{row.volume?.label ?? "—"}</dd>
      <dt>量比</dt><dd data-tone="blue">{row.ratio?.label ?? "—"}</dd>
    </dl> : <div>此分钟暂无数据</div>}
  </div>;
}

export function DetailTimeSharePlot({ model, notice, retry }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 1191, height: 1036 });
  const [slot, select] = useState<number | null>(null);
  useLayoutEffect(() => {
    const node = host.current!;
    const resize = () => {
      if (node.clientWidth && node.clientHeight) setSize({ width: node.clientWidth, height: node.clientHeight });
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    const clear = () => select(null);
    document.addEventListener("visibilitychange", clear);
    return () => document.removeEventListener("visibilitychange", clear);
  }, []);
  const layout = useMemo(() => timeShareLayout(model, size.width, size.height), [model, size]);
  const selected = slot !== null && slot <= model.expected && model.last >= 0 ? slot : null;
  const row = model.rows[selected ?? model.last];
  const until = model.times[model.last];
  const status = [notice, model.status].filter(Boolean).join(" · ");
  return <div className="ts-plot" ref={host} onMouseLeave={() => select(null)}
    onMouseMove={event => {
      const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
      const index = Math.round((x - layout.left) / layout.step);
      select(index < 0 || index >= model.times.length ? null : index);
    }}>
    <svg width="100%" height="100%" role="img" aria-label="分时点位、成交量和量比">
      <Grid model={model} layout={layout} selected={selected} />
      <Series model={model} layout={layout} />
      {selected !== null && <Cursor model={model} layout={layout} slot={selected} />}
    </svg>
    <div className="ts-legend ts-main">
      <strong>{model.name}</strong><b data-tone="blue">{row?.price.label ?? "—"}</b>
      <span data-tone={row?.direction}>{row?.change ?? "—"}　{row?.percent ?? "—"}</span>
      <span className="ts-close">昨收　{model.close}</span>
      <span className="ts-session" data-session={model.session}>{model.session}</span><span>{model.date}</span>
      {until && <span>截至 {until}</span>}
    </div>
    <div className="ts-legend" style={{ top: layout.panels[1].title }}>
      成交量 <span data-tone={row?.volume?.tone}>{row?.volume?.label ?? "—"}</span>
    </div>
    <div className="ts-legend" style={{ top: layout.panels[2].title }}>
      量比 <span data-tone="blue">{row?.ratio?.label ?? "—"}</span>
    </div>
    {status && <div className="ts-notice" role="status">{status}{retry && <button onClick={retry}>重试</button>}</div>}
    {selected !== null && <QuoteDetails time={model.times[selected]} row={row} x={layout.x(selected)} right={layout.right} />}
  </div>;
}
