import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { EtfTurnoverPlot } from "../../etf-activity/ui/EtfTurnoverPlot";
import type { IndexGroup, MajorEtfQuote } from "../api/majorEtfMonitorApi";
import { formatHolding } from "../model/formatNetSubscription";
import { MAJOR_ETF_RANGES } from "../model/majorEtfRanges";
import type { DaySpan, Selection, Timeline, visibleWindow } from "../model/majorEtfTimeline";
import type { DayReview } from "../model/majorEtfWindow";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";
import { MajorEtfNetSubscription } from "./MajorEtfNetSubscription";
import { MajorEtfTimeSlider } from "./MajorEtfTimeSlider";

const RANGES = MAJOR_ETF_RANGES.map(({ value, label }) => ({ value, label }));
const SERIES = [{ field: "amountYuan", label: "合计成交额", color: "amount" }] as const;

interface MajorEtfTurnoverChartProps {
  state: MajorEtfMonitorState;
  review: DayReview | null;
  onReview: (date: string | null) => void;
  onStep: (offset: number) => void;
  onRetry: () => void;
  selected?: MajorEtfQuote;
  group?: IndexGroup;
  onClear: () => void;
  timeline: Timeline | null;
  view: ReturnType<typeof visibleWindow> | null;
  selection: Selection;
  setSelection: (selection: Selection) => void;
}

export function MajorEtfTurnoverChart({ state, review, onReview, onStep, onRetry, selected, group, onClear, timeline, view, selection, setSelection }: MajorEtfTurnoverChartProps) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [selectedShareDate, setSelectedShareDate] = useState<string | null>(null);
  const { data, status } = state;
  const reviewDate = review?.date;
  function lock(day: string) {
    setSelectedDate(null);
    setSelectedShareDate(null);
    onReview(day);
  }
  const interaction = { reviewDate, onReview: lock, onStep };
  const trend = timeline?.market ?? [];
  const detail = selected?.shareDetail;
  const points = view?.points ?? [];
  const range = view ? view.range : MAJOR_ETF_RANGES[0];
  const netSubscription = data?.netSubscription;
  const canBrowse = trend.some(({ amountYuan }) => amountYuan !== null) || !!netSubscription?.trend.length;
  const shares = view?.fundPoints ?? [];
  const hasVisibleTrend = points.some(({ amountYuan }) => amountYuan !== null);
  const failed = status === "error" || status === "timeout";
  let message = "暂无可用的主要ETF成交额数据";
  if (detail) message = "所选区间暂无可用份额";
  if (status === "loading") message = "正在读取主要ETF成交额…";
  if (failed) message = "主要ETF成交额趋势暂不可读取";

  function retry() {
    setSelectedDate(null);
    setSelectedShareDate(null);
    onRetry();
  }

  function changeRange(value: string) {
    const next = MAJOR_ETF_RANGES.find((option) => option.value === value);
    if (!next || next === range) return;
    setSelection(next);
    const quoteStart = detail ? netSubscription?.[next.start] : data?.[next.start];
    const quoteEnd = detail ? netSubscription?.shareTradeDate : data?.tradeDate;
    const shareStart = netSubscription?.[next.start];
    if (selectedDate && quoteStart && quoteEnd && (selectedDate < quoteStart || selectedDate > quoteEnd)) {
      setSelectedDate(null);
    }
    const shareEnd = netSubscription?.shareTradeDate;
    if (selectedShareDate && shareStart && shareEnd && (selectedShareDate < shareStart || selectedShareDate > shareEnd)) {
      setSelectedShareDate(null);
    }
  }

  // The slider retains the callback from pointerdown, including both chart readouts.
  function restoreSelection() {
    setSelection(selection);
    if (reviewDate) onReview(reviewDate);
    setSelectedDate(selectedDate);
    setSelectedShareDate(selectedShareDate);
  }

  function changeSpan(next: DaySpan) {
    if (!timeline || !view) return;
    if (next.start === view.span.start && next.end === view.span.end) return;
    setSelection(next);
    const outside = (date: string) => date < timeline.dates[next.start] || date > timeline.dates[next.end];
    if (selectedDate && outside(selectedDate)) setSelectedDate(null);
    if (selectedShareDate && outside(selectedShareDate)) setSelectedShareDate(null);
  }

  const chartValue = reviewDate ? points.find(p => p.tradeDate === reviewDate) : points.at(-1);
  const shareValue = reviewDate ? shares.find(p => p.tradeDate === reviewDate) : shares.at(-1);
  const label = reviewDate ? reviewDate.slice(5) + "  " : "";
  const title = selected ? selected.name ?? selected.tsCode
    : group ? `${group.indexName} · 成交额趋势` : "主要ETF（国家队）成交额趋势";
  return (
    <Panel title={title} className={`etf-activity-panel etf-trend-panel major-etf-trend${detail || group ? " major-etf-single" : ""}`}
      meta={(
        <>
          {(detail || group) && <button type="button" className="major-etf-all" onClick={onClear}>全部</button>}
          <fieldset className="major-etf-ranges" disabled={!canBrowse}>
            <RangeSwitch value={range?.value ?? ""} options={RANGES} onChange={changeRange} ariaLabel="主要ETF 趋势区间" />
          </fieldset>
        </>
      )}>
      {data && <div className="etf-trend-caption">{detail
        ? `${selected.tsCode} · ${detail.indexName} · 份额（亿份）` : `${group?.fundCount ?? data.watchlistCount} 只 ETF · 亿元`}
        {canBrowse && !detail && !group && <span className={reviewDate ? "major-etf-review-label" : undefined}>
          {reviewDate ? `单日复盘  ${reviewDate.slice(5)}` : "点击柱形复盘单日"}
        </span>}
      </div>}
      {detail && shares.length > 0 && (review || shares.some(point => point.totalShares !== null)) ? (
        <EtfTurnoverPlot {...interaction} points={shares} selectedDate={selectedDate} onSelectDate={setSelectedDate}
          series={[{ field: "totalShares", label: "总份额", color: "amount" }]} turnoverUnit=" 亿份"
          ariaLabel="单只 ETF 份额趋势图，使用左右方向键选择交易日" compact fitValues
          legendValue={`${label}${formatHolding(shareValue?.totalShares ?? null)} 亿份`}
          formatDateLabel={view?.showYear ? (date) => date.slice(2, 7) : undefined} />
      ) : hasVisibleTrend || (review && points.length > 0) ? (
        <EtfTurnoverPlot {...interaction} points={points} selectedDate={selectedDate} onSelectDate={setSelectedDate}
          series={SERIES} turnoverUnit=" 亿元" ariaLabel="主要ETF 成交额趋势图，使用左右方向键选择交易日"
          legendValue={`${label}${formatHolding(chartValue?.amountYuan ?? null)} 亿元`}
          formatDateLabel={view?.showYear ? (date) => date.slice(2, 7) : undefined} compact />
      ) : (
        <div className="etf-state major-etf-turnover-state" role={failed ? undefined : "status"}>{message}</div>
      )}
      <MajorEtfNetSubscription review={review} onReview={lock} onStep={onStep} data={data} selected={selected} group={group} view={view}
        selectedDate={selectedShareDate} onSelectDate={setSelectedShareDate} onRetry={retry}>
        {canBrowse && timeline && view && view.span.start >= 0 && (
          <MajorEtfTimeSlider timeline={timeline} fit={!!timeline.fund} span={view.span} onChange={changeSpan} onCancel={restoreSelection} />
        )}
      </MajorEtfNetSubscription>
    </Panel>
  );
}
