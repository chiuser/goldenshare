import { useCallback, useMemo, useState } from "react";

import { fetchMajorEtfCost } from "../api/majorEtfCostApi";
import { costWindow, prepareCostFunds, summarizeCost } from "../model/majorEtfCost";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "../model/majorEtfRanges";
import { buildTimeline, placeSpan, visibleWindow, type Selection } from "../model/majorEtfTimeline";
import { reviewDay } from "../model/majorEtfWindow";
import { type useMajorEtfMonitor, useMajorEtfRequest } from "../model/useMajorEtfMonitor";
import { MajorEtfCostChart, MajorEtfCostTable } from "./MajorEtfCost";
import { MajorEtfFlowAnalysis } from "./MajorEtfFlowAnalysis";
import { MajorEtfQuotes } from "./MajorEtfQuotes";
import { MajorEtfTurnoverChart } from "./MajorEtfTurnoverChart";
import "./major-etf-monitor.css";
import "./major-etf-tables.css";
import "./major-etf-cost.css";
import "./major-etf-review.css";
import "./major-etf-flow-analysis.css";

type DateSelection = MajorEtfRange | { first: string; last: string };

// Share dates can extend beyond the price calendar. Carry dates, not array positions, between tabs.
function locate(choice: DateSelection, dates: string[]): Selection {
  if ("value" in choice) return choice;
  const start = dates.findIndex(day => day >= choice.first);
  const after = dates.findIndex(day => day > choice.last);
  const end = after < 0 ? dates.length - 1 : after - 1;
  return start < 0 || end < start ? MAJOR_ETF_RANGES[0] : { start, end };
}

interface Props {
  monitor: ReturnType<typeof useMajorEtfMonitor>;
  reviewDate: string | null;
  onReview: (date: string | null) => void;
}

export function MajorEtfMonitor({ monitor: { state, retry }, reviewDate, onReview }: Props) {
  const [target, setTarget] = useState<string | null>(null);
  const [grouping, setGrouping] = useState("indices");
  const [tab, setTab] = useState("flows");
  const [choice, setChoice] = useState<DateSelection>(MAJOR_ETF_RANGES[0]);
  const [costCode, setCostCode] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");
  const { data } = state;
  const review = useMemo(() => data && reviewDate ? reviewDay(data, reviewDate) : null, [data, reviewDate]);
  const selected = data?.quotes.find(row => row.tsCode === target);
  const group = data?.netSubscription.indexGroups.find(row => row.indexName === target);
  const timeline = useMemo(() => data && buildTimeline(data, selected?.shareDetail, group), [data, selected, group]);
  const selection = useMemo(() => locate(choice, timeline?.dates ?? []), [choice, timeline]);
  const viewingCost = tab === "cost";
  const reviewing = reviewDate !== null;
  const view = useMemo(() => data && timeline
    ? visibleWindow(data, timeline, selection, reviewing) : null, [data, timeline, selection, reviewing]);

  const date = data?.tradeDate;
  const loadCost = useCallback((signal: AbortSignal) => fetchMajorEtfCost(date!, signal), [date]);
  const cost = useMajorEtfRequest(loadCost, !!costCode && !!date);
  const history = cost.state.data?.tradeDate === date ? cost.state.data : null;
  const dates = history?.dates ?? [];
  const funds = useMemo(() => data && history ? prepareCostFunds(history, data, filter === "increase") : [],
    [data, history, filter]);
  const costSelection = locate(choice, dates);
  const period = data && dates.length ? costWindow(data, dates, costSelection) : null;
  const rows = viewingCost && period ? summarizeCost(funds, period.span) : [];
  const current = rows.find(row => row.quote.tsCode === costCode) ?? rows[0];

  function chooseTab(next: string) {
    if (next === "cost" && !viewingCost) setCostCode(selected?.tsCode ?? costCode ?? "512500.SH");
    if (next !== "flows" && next !== "indices") onReview(null);
    setTab(next);
  }

  function setSelection(next: Selection) {
    const axis = viewingCost ? dates : timeline!.dates;
    if (reviewDate && timeline) {
      const start = "value" in next ? timeline.presets.find(item => item.range === next)!.start : next.start;
      const end = "value" in next ? axis.length - 1 : next.end;
      if (reviewDate < axis[start] || reviewDate > axis[end]) onReview(null);
    }
    setChoice("value" in next ? next : { first: axis[next.start], last: axis[next.end] });
  }

  function changeGroup(next: string) {
    if (next === grouping) return;
    setGrouping(next);
    setTarget(null);
  }

  function selectTarget(next: string | null) {
    if (next) setGrouping(data!.quotes.some(row => row.tsCode === next) ? "funds" : "indices");
    if (viewingCost) setTab("flows");
    setTarget(next);
  }

  function selectDate(next: string | null) {
    if (next && tab !== "indices") setTab("flows");
    onReview(next);
  }

  const axis = timeline?.dates ?? [];
  const displayDate = reviewDate ?? data?.netSubscription.shareTradeDate;
  const cursor = displayDate ? axis.indexOf(displayDate) : axis.length - 1;
  function moveDate(offset: number) {
    const next = cursor + offset;
    if (!view || next < 0 || next >= axis.length) return;
    const { start, end } = view.span;
    if (next < start || next > end) {
      const length = end - start + 1;
      const span = placeSpan(next < start ? next : next - length + 1, length, axis.length);
      setChoice({ first: axis[span.start], last: axis[span.end] });
    }
    selectDate(axis[next]);
  }

  function reload() {
    onReview(null);
    setTarget(null);
    setCostCode(null);
    setChoice(MAJOR_ETF_RANGES[0]);
    retry();
  }

  return (
    <div className="etf-activity-workspace major-etf-monitor">
      {viewingCost ? (
        <MajorEtfCostChart row={current} period={period} dates={dates} filter={filter} tradeDate={date!}
          status={cost.state.status} onRetry={cost.retry} selection={costSelection} setSelection={setSelection} />
      ) : (
        <MajorEtfTurnoverChart key={target} state={state} review={review} onReview={selectDate} onStep={moveDate}
          onRetry={reload} selected={selected} group={group}
          onClear={() => setTarget(null)} timeline={timeline} view={view} selection={selection} setSelection={setSelection} />
      )}
      <MajorEtfQuotes state={state} review={review} navigation={axis.length > 0 && (
        <div className="major-etf-review-nav" data-reviewing={!!review} role="group" aria-label="单日复盘">
          <span>{review ? "单日复盘" : "份额数据日"}</span>
          <div>
            <button type="button" aria-label="上一交易日" disabled={cursor <= 0} onClick={() => moveDate(-1)}>‹</button>
            <time className="num" dateTime={displayDate ?? undefined}>
              {displayDate ?? "—"}
            </time>
            <button type="button" aria-label="下一交易日" disabled={cursor >= axis.length - 1}
              onClick={() => moveDate(1)}>›</button>
          </div>
          {review ? <button type="button" onClick={() => selectDate(null)}>回到最新</button> : <span>最新</span>}
        </div>
      )} onRetry={reload} selectedTarget={target} onSelect={selectTarget}
        windowDays={view?.subscription ?? []} tab={tab} onTab={chooseTab}
        costTable={<MajorEtfCostTable rows={rows} selected={current} onSelect={setCostCode} filter={filter}
          onFilter={setFilter} count={data?.watchlistCount} shareDate={data?.netSubscription.shareTradeDate} />} />
      {data?.netSubscription.status === "ready" && view && (
        <MajorEtfFlowAnalysis data={data} days={view.subscription} reviewDate={review?.date}
          grouping={grouping} onGroup={changeGroup}
          selected={target} onSelect={selectTarget} onReview={selectDate} />
      )}
    </div>
  );
}
