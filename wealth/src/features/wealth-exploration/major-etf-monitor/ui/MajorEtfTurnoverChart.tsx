import { useMemo, useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { EtfTurnoverPlot } from "../../etf-activity/ui/EtfTurnoverPlot";
import type { MajorEtfQuote } from "../api/majorEtfMonitorApi";
import { formatHolding } from "../model/formatNetSubscription";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "../model/majorEtfRanges";
import { buildTimeline, visibleWindow, type DaySpan } from "../model/majorEtfTimeline";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";
import { MajorEtfNetSubscription } from "./MajorEtfNetSubscription";
import { MajorEtfTimeSlider } from "./MajorEtfTimeSlider";

const RANGES = MAJOR_ETF_RANGES.map(({ value, label }) => ({ value, label }));
const SERIES = [{ field: "amountYuan", label: "合计成交额", color: "amount" }] as const;

interface MajorEtfTurnoverChartProps {
  state: MajorEtfMonitorState;
  onRetry: () => void;
  selected?: MajorEtfQuote;
  onClear: () => void;
}

type Selection = MajorEtfRange | DaySpan;

export function MajorEtfTurnoverChart(props: MajorEtfTurnoverChartProps) {
  const [selection, setSelection] = useState<Selection>(MAJOR_ETF_RANGES[0]);
  // Keep the window across instruments, but reset both chart readouts.
  return <ChartView key={props.selected?.tsCode} {...props} selection={selection} setSelection={setSelection} />;
}

function ChartView({ state, onRetry, selected, onClear, selection, setSelection }: MajorEtfTurnoverChartProps & {
  selection: Selection;
  setSelection: (selection: Selection) => void;
}) {
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [selectedShareDate, setSelectedShareDate] = useState<string | null>(null);
  const { data, status } = state;
  const trend = data?.trend ?? [];
  const detail = selected?.shareDetail;
  const timeline = useMemo(() => data && buildTimeline(data, detail), [data, detail]);
  const view = data && timeline && visibleWindow(data, timeline, selection);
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
    setSelection(MAJOR_ETF_RANGES[0]);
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

  const windowKey = [selected?.tsCode, range?.value, view?.span.start, view?.span.end].join(":");
  const title = selected ? selected.name ?? selected.tsCode : "主要ETF（国家队）成交额趋势";
  return (
    <Panel title={title} className={`etf-activity-panel etf-trend-panel major-etf-trend${detail ? " major-etf-single" : ""}`}
      meta={(
        <>
          {detail && <button type="button" className="major-etf-all" onClick={onClear}>全部</button>}
          <fieldset className="major-etf-ranges" disabled={!canBrowse}>
            <RangeSwitch value={range?.value ?? ""} options={RANGES} onChange={changeRange} ariaLabel="主要ETF 趋势区间" />
          </fieldset>
        </>
      )}>
      {data && <div className="etf-trend-caption">{detail
        ? `${selected.tsCode} · ${detail.indexName} · 份额（亿份）` : `${data.watchlistCount} 只 ETF · 亿元`}</div>}
      {detail && shares.some(point => point.totalShares !== null) ? (
        <EtfTurnoverPlot key={windowKey} points={shares} selectedDate={selectedDate} onSelectDate={setSelectedDate}
          series={[{ field: "totalShares", label: "总份额", color: "amount" }]} turnoverUnit=" 亿份"
          ariaLabel="单只 ETF 份额趋势图，使用左右方向键选择交易日" compact fitValues
          legendValue={`${formatHolding(detail.totalShares)} 亿份`}
          formatDateLabel={view?.showYear ? (date) => date.slice(2, 7) : undefined} />
      ) : hasVisibleTrend ? (
        <EtfTurnoverPlot key={windowKey} points={points} selectedDate={selectedDate} onSelectDate={setSelectedDate}
          series={SERIES} turnoverUnit=" 亿元" ariaLabel="主要ETF 成交额趋势图，使用左右方向键选择交易日"
          formatDateLabel={view?.showYear ? (date) => date.slice(2, 7) : undefined} compact />
      ) : (
        <div className="etf-state major-etf-turnover-state" role={failed ? undefined : "status"}>{message}</div>
      )}
      <MajorEtfNetSubscription data={data} selected={selected} view={view} windowKey={windowKey}
        selectedDate={selectedShareDate} onSelectDate={setSelectedShareDate} onRetry={retry}>
        {canBrowse && timeline && view && view.span.start >= 0 && (
          <MajorEtfTimeSlider timeline={timeline} span={view.span} onChange={changeSpan} onCancel={restoreSelection} />
        )}
      </MajorEtfNetSubscription>
    </Panel>
  );
}
