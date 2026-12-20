import { type KeyboardEvent, type PointerEvent, useState } from "react";

import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import { formatNetSubscription } from "../model/formatNetSubscription";
import type { SubscriptionPoint } from "../model/majorEtfTimeline";

// Keep the left margin aligned with turnover and reserve space for the right axis.
const WIDTH = 656;
const HEIGHT = 123;
const LEFT = 56;
const RIGHT = 588;
const TOP = 9;
const BOTTOM = 104;
const axisFormatter = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 3 });

function roundedStep(roughStep: number) {
  if (roughStep === 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  return ([1, 2, 2.5, 3, 5, 10].find((value) => value * magnitude >= roughStep) ?? 10) * magnitude;
}

function axisTicks(amounts: number[]) {
  const min = Math.min(0, ...amounts);
  const max = Math.max(0, ...amounts);
  if (min === max) return [-1, 0, 1];
  const step = roundedStep((max - min) / 4);
  const first = Math.floor(min / step);
  const last = Math.ceil(max / step);
  return Array.from({ length: last - first + 1 }, (_, index) => (first + index) * step);
}

function cumulativeAxisStep(amounts: number[], zeroIndex: number, intervals: number) {
  const above = intervals - zeroIndex;
  const positiveStep = above > 0 ? Math.max(0, ...amounts) / above : 0;
  const negativeStep = zeroIndex > 0 ? -Math.min(0, ...amounts) / zeroIndex : 0;
  return roundedStep(Math.max(positiveStep, negativeStep));
}

interface MajorEtfNetSubscriptionPlotProps {
  points: SubscriptionPoint[];
  dailyAxisAmounts: number[];
  showYear: boolean;
  watchlistCount: number;
  single?: boolean;
  reviewDate?: string;
  onReview: (date: string) => void;
  onStep: (offset: number) => void;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
}

export function MajorEtfNetSubscriptionPlot({
  points, dailyAxisAmounts, showYear, watchlistCount, single, selectedDate, onSelectDate, reviewDate, onReview, onStep,
}: MajorEtfNetSubscriptionPlotProps) {
  const [hoveredDate, setHoveredDate] = useState<string | null>(null);
  const locked = points.findIndex(point => point.tradeDate === reviewDate);
  const preview = hoveredDate ?? (reviewDate ? null : selectedDate);
  const activeIndex = points.findIndex(point => point.tradeDate === preview);
  const active = points[activeIndex];
  const ticks = axisTicks(dailyAxisAmounts);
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
  const firstMissing = points.findIndex((point) => point.cumulativeYuan === null);
  const through = firstMissing === -1 ? points.length : firstMissing;
  const cumulativeAmounts = points.slice(0, through).flatMap((point) => {
    const amount = point.cumulativeYuan;
    return amount === null ? [] : [yuanToYi(amount)];
  });
  const zeroIndex = ticks.indexOf(0);
  const intervals = ticks.length - 1;
  const rightStep = cumulativeAxisStep(cumulativeAmounts, zeroIndex, intervals);
  const cumulativeY = (value: number) => zero - (value / rightStep) * (BOTTOM - TOP) / intervals;
  const cumulativePath = cumulativeAmounts.map((value, index) => `${index ? "L" : "M"}${x(index)},${cumulativeY(value)}`).join(" ");
  const cumulativeNotice = firstMissing === -1 ? null : firstMissing === 0 ? "区间累计缺数"
    : `${points[firstMissing].tradeDate.slice(5)} 缺数，累计截至 ${points[firstMissing - 1].tradeDate.slice(5)}`;

  function indexUnderPointer(event: PointerEvent<SVGRectElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(last, Math.floor((event.clientX - bounds.left) / bounds.width * points.length)));
  }

  function selectWithKeyboard(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Enter") {
      event.preventDefault();
      setHoveredDate(null);
      onReview(active?.tradeDate ?? reviewDate ?? points[last].tradeDate);
      return;
    }
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const offset = event.key === "ArrowLeft" ? -1 : 1;
    if (reviewDate) {
      setHoveredDate(null);
      onStep(offset);
      return;
    }
    const next = activeIndex < 0 ? last : Math.max(0, Math.min(last, activeIndex + offset));
    setHoveredDate(null);
    onSelectDate(points[next].tradeDate);
  }

  const coverage = active?.day && "amountCoverageCount" in active.day ? active.day : null;
  const amount = formatNetSubscription(active?.day?.netSubscriptionAmountYuan ?? null);
  const cumulative = formatNetSubscription(active?.cumulativeYuan ?? null);
  const total = formatNetSubscription(points[locked >= 0 ? locked : last].cumulativeYuan);
  return (
    <>
      <div className="major-etf-subscription-legend" aria-label="净申赎图例">
        <span><i className="major-etf-daily-key" aria-hidden="true" />单日（左轴）</span>
        <span><i className="major-etf-cumulative-key" aria-hidden="true" />区间累计（右轴）</span>
        {cumulativeNotice && (locked < 0 || locked >= through)
          ? <span className="major-etf-cumulative-notice" role="status">{cumulativeNotice}</span>
          : <span className="major-etf-cumulative-total">{reviewDate ? "区间起点至复盘日" : "区间合计"} <span className="num">{total.text} 亿元</span></span>}
      </div>
      <div className="etf-chart-plot major-etf-subscription-plot" role="group" tabIndex={0}
        aria-label="主要ETF 净申购额趋势图，使用左右方向键选择交易日" onKeyDown={selectWithKeyboard}>
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true">
          <line className="etf-chart-grid" x1={RIGHT} x2={RIGHT} y1={TOP} y2={BOTTOM} />
          {ticks.map((tick, index) => (
            <g key={tick}>
              <line className={tick === 0 ? "etf-chart-zero" : "etf-chart-grid"} x1={LEFT} x2={RIGHT} y1={y(tick)} y2={y(tick)} />
              <text textAnchor="end" x={46} y={y(tick) + 4}>{axisFormatter.format(tick)}</text>
              <text className="major-etf-cumulative-tick" textAnchor="end" x={WIDTH - 2} y={y(tick) + 4}>
                {axisFormatter.format((index - zeroIndex) * rightStep)}
              </text>
            </g>
          ))}
          {labels.map((index) => (
            <g key={index}>
              <line className="etf-chart-grid" x1={x(index)} x2={x(index)} y1={TOP} y2={BOTTOM} />
              {(locked < 0 || Math.abs(x(index) - x(locked)) >= 48) && (
                <text textAnchor="middle" x={x(index)} y={HEIGHT - 5}>
                  {showYear ? points[index].tradeDate.slice(2, 7) : points[index].tradeDate.slice(5)}
                </text>
              )}
            </g>
          ))}
          {points.map(({ tradeDate, day }, index) => {
            const value = day?.netSubscriptionAmountYuan;
            if (value == null) return null;
            const valueY = y(yuanToYi(value));
            const color = value === 0 ? "flat" : value > 0 ? "up" : "down";
            return <rect key={tradeDate} data-trade-date={tradeDate} className={`major-etf-subscription-bar ${color}`}
              x={x(index) - barWidth / 2} y={value === 0 ? zero - 1 : Math.min(zero, valueY)}
              width={barWidth} height={value === 0 ? 2 : Math.abs(valueY - zero)} />;
          })}
          {cumulativeAmounts.length > 1 && <path className="major-etf-cumulative-line" data-series="cumulative" d={cumulativePath} />}
          {cumulativeAmounts.length === 1 && <circle className="major-etf-cumulative-dot" data-series="cumulative"
            cx={x(0)} cy={cumulativeY(cumulativeAmounts[0])} r={2.5} />}
          {locked >= 0 && <g className="major-etf-locked" data-review-date={reviewDate}>
            <line className="major-etf-review-line" x1={x(locked)} x2={x(locked)} y1={TOP} y2={BOTTOM} />
            {locked < through && <circle className="major-etf-cumulative-dot" cx={x(locked)}
              cy={cumulativeY(cumulativeAmounts[locked])} r={3} />}
            <rect x={x(locked) - 24} y={BOTTOM + 1} width={48} height={18} rx={3} />
            <text textAnchor="middle" x={x(locked)} y={HEIGHT - 5}>{reviewDate?.slice(5)}</text>
          </g>}
          {active && <line className="etf-chart-crosshair" x1={x(activeIndex)} x2={x(activeIndex)} y1={TOP} y2={BOTTOM} />}
          {active && activeIndex < through && cumulativeAmounts.length > 1 && <circle className="major-etf-cumulative-dot"
            cx={x(activeIndex)} cy={cumulativeY(cumulativeAmounts[activeIndex])} r={3} />}
          <rect className="etf-chart-hit-area" x={LEFT} y={TOP} width={RIGHT - LEFT} height={BOTTOM - TOP}
            onPointerMove={(event) => setHoveredDate(points[indexUnderPointer(event)].tradeDate)}
            onPointerLeave={() => setHoveredDate(null)}
            onPointerDown={(event) => {
              setHoveredDate(null);
              onReview(points[indexUnderPointer(event)].tradeDate);
            }} />
        </svg>
        {active && (
          <div className="etf-chart-tooltip" role="status" style={{ left: `clamp(0px, ${100 * x(activeIndex) / WIDTH}% ${activeIndex > last / 2 ? "- 228px" : "+ 16px"}, 100% - 210px)` }}>
            <time className="num" dateTime={active.tradeDate}>{active.tradeDate}</time>
            <div><span>净申购额（估算）</span><span className={`num ${amount.className}`}>
              {active.day?.netSubscriptionAmountYuan == null ? (single ? "当日缺数" : "合计缺失") : `${amount.text} 亿元`}
            </span></div>
            <div><span>区间累计</span><span className="num major-etf-cumulative-readout">
              {cumulative.text === "—" ? cumulative.text : `${cumulative.text} 亿元`}
            </span></div>
            {!single && <>
              <div><span>净申购 / 净赎回 / 持平</span><span className="num">
                {coverage ? `${coverage.subscriptionCount} / ${coverage.redemptionCount} / ${coverage.unchangedCount}` : "—"}
              </span></div>
              <div><span>金额覆盖</span><span className="num">{coverage?.amountCoverageCount ?? "—"} / {watchlistCount}</span></div>
              <div><span>份额变化覆盖</span><span className="num">{coverage?.shareChangeCoverageCount ?? "—"} / {watchlistCount}</span></div>
            </>}
          </div>
        )}
      </div>
    </>
  );
}
