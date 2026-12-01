import { type KeyboardEvent, type PointerEvent, useState } from "react";

import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import type { NetSubscriptionDay } from "../api/majorEtfMonitorApi";
import { formatNetSubscription, MAJOR_ETF_COUNT } from "../model/formatNetSubscription";

// Match the horizontal plot bounds of the turnover chart above.
const WIDTH = 656;
const HEIGHT = 157;
const LEFT = 56;
const RIGHT = 638;
const TOP = 9;
const BOTTOM = 137;

function axisTicks(amounts: number[]) {
  const min = Math.min(0, ...amounts);
  const max = Math.max(0, ...amounts);
  if (min === max) return [-1, 0, 1];
  const roughStep = (max - min) / 4;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const step = ([1, 2, 2.5, 3, 5, 10].find((value) => value * magnitude >= roughStep) ?? 10) * magnitude;
  const first = Math.floor(min / step);
  const last = Math.ceil(max / step);
  return Array.from({ length: last - first + 1 }, (_, index) => (first + index) * step);
}

interface MajorEtfNetSubscriptionPlotProps {
  points: NetSubscriptionDay[];
  fullWindowAmounts: number[];
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
}

export function MajorEtfNetSubscriptionPlot({ points, fullWindowAmounts, selectedDate, onSelectDate }: MajorEtfNetSubscriptionPlotProps) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);
  const activeIndex = hoveredIndex ?? points.findIndex(({ tradeDate }) => tradeDate === selectedDate);
  const active = points[activeIndex];
  const ticks = axisTicks(fullWindowAmounts);
  const low = ticks[0];
  const high = ticks[ticks.length - 1];
  const y = (value: number) => BOTTOM - (value - low) * (BOTTOM - TOP) / (high - low);
  const zero = y(0);
  const last = points.length - 1;
  const slot = (RIGHT - LEFT) / points.length;
  const x = (index: number) => LEFT + (index + 0.5) * slot;
  const barWidth = Math.min(14, 0.56 * slot);
  const labelCount = Math.min(6, points.length);
  const labels = Array.from({ length: labelCount }, (_, index) => Math.round(index * last / Math.max(1, labelCount - 1)));

  function indexUnderPointer(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(last, Math.floor((event.clientX - bounds.left) / bounds.width * points.length)));
  }

  function selectWithKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const offset = event.key === "ArrowLeft" ? -1 : 1;
    const next = activeIndex < 0 ? last : Math.max(0, Math.min(last, activeIndex + offset));
    setHoveredIndex(null);
    onSelectDate(points[next].tradeDate);
  }

  const amount = active ? formatNetSubscription(active.netSubscriptionAmountYuan) : null;
  return (
    <div className="etf-chart-plot major-etf-subscription-plot" role="group" tabIndex={0}
      aria-label="主要ETF 净申购额趋势图，使用左右方向键选择交易日" onKeyDown={selectWithKeyboard}>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
        {ticks.map((tick) => (
          <g key={tick}>
            <line className={tick === 0 ? "etf-chart-zero" : "etf-chart-grid"} x1={LEFT} x2={RIGHT} y1={y(tick)} y2={y(tick)} />
            <text textAnchor="end" x={46} y={y(tick) + 4}>{tick > 0 ? "+" : ""}{Number(tick.toPrecision(3))}</text>
          </g>
        ))}
        {labels.map((index) => (
          <g key={index}>
            <line className="etf-chart-grid" x1={x(index)} x2={x(index)} y1={TOP} y2={BOTTOM} />
            <text textAnchor="middle" x={x(index)} y={152}>{points[index].tradeDate.slice(5)}</text>
          </g>
        ))}
        {points.map(({ tradeDate, netSubscriptionAmountYuan: value }, index) => {
          if (value === null) return null;
          const valueY = y(yuanToYi(value));
          const color = value === 0 ? "flat" : value > 0 ? "up" : "down";
          return <rect key={tradeDate} data-trade-date={tradeDate} className={`major-etf-subscription-bar ${color}`}
            x={x(index) - barWidth / 2} y={value === 0 ? zero - 1 : Math.min(zero, valueY)}
            width={barWidth} height={value === 0 ? 2 : Math.abs(valueY - zero)} />;
        })}
        {active && <line className="etf-chart-crosshair" x1={x(activeIndex)} x2={x(activeIndex)} y1={TOP} y2={BOTTOM} />}
        <rect className="etf-chart-hit-area" x={LEFT} y={TOP} width={RIGHT - LEFT} height={BOTTOM - TOP}
          onPointerMove={(event) => setHoveredIndex(indexUnderPointer(event))}
          onPointerLeave={() => setHoveredIndex(null)}
          onPointerDown={(event) => onSelectDate(points[indexUnderPointer(event)].tradeDate)} />
      </svg>
      {active && amount && (
        <div className="etf-chart-tooltip" role="status" style={{ left: `clamp(0px, ${100 * x(activeIndex) / WIDTH}% ${activeIndex > last / 2 ? "- 228px" : "+ 16px"}, 100% - 210px)` }}>
          <time className="num" dateTime={active.tradeDate}>{active.tradeDate}</time>
          <div><span>净申购额（估算）</span><span className={`num ${amount.className}`}>
            {active.netSubscriptionAmountYuan === null ? "合计缺失" : `${amount.text} 亿元`}
          </span></div>
          <div><span>净申购 / 净赎回 / 持平</span><span className="num">
            {active.subscriptionCount} / {active.redemptionCount} / {active.unchangedCount}
          </span></div>
          <div><span>金额覆盖</span><span className="num">{active.amountCoverageCount} / {MAJOR_ETF_COUNT}</span></div>
          <div><span>份额变化覆盖</span><span className="num">{active.shareChangeCoverageCount} / {MAJOR_ETF_COUNT}</span></div>
        </div>
      )}
    </div>
  );
}
