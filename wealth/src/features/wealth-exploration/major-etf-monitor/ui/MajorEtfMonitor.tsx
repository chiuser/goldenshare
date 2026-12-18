import { useCallback, useMemo, useState } from "react";

import { fetchMajorEtfCost } from "../api/majorEtfCostApi";
import { costWindow, prepareCostFunds, summarizeCost } from "../model/majorEtfCost";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "../model/majorEtfRanges";
import { buildTimeline, visibleWindow, type Selection } from "../model/majorEtfTimeline";
import { useMajorEtfMonitor, useMajorEtfRequest } from "../model/useMajorEtfMonitor";
import { MajorEtfCostChart, MajorEtfCostTable } from "./MajorEtfCost";
import { MajorEtfQuotes } from "./MajorEtfQuotes";
import { MajorEtfTurnoverChart } from "./MajorEtfTurnoverChart";
import "./major-etf-monitor.css";
import "./major-etf-tables.css";
import "./major-etf-cost.css";

type DateSelection = MajorEtfRange | { first: string; last: string };

// Share dates can extend beyond the price calendar. Carry dates, not array positions, between tabs.
function locate(choice: DateSelection, dates: string[]): Selection {
  if ("value" in choice) return choice;
  const start = dates.findIndex(day => day >= choice.first);
  const after = dates.findIndex(day => day > choice.last);
  const end = after < 0 ? dates.length - 1 : after - 1;
  return start < 0 || end < start ? MAJOR_ETF_RANGES[0] : { start, end };
}

export function MajorEtfMonitor() {
  const { state, retry } = useMajorEtfMonitor();
  const [target, setTarget] = useState<string | null>(null);
  const [tab, setTab] = useState("flows");
  const [choice, setChoice] = useState<DateSelection>(MAJOR_ETF_RANGES[0]);
  const [costCode, setCostCode] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");
  const { data } = state;
  const selected = data?.quotes.find(row => row.tsCode === target);
  const group = data?.netSubscription.indexGroups.find(row => row.indexName === target);
  const timeline = useMemo(() => data && buildTimeline(data, selected?.shareDetail, group), [data, selected, group]);
  const selection = locate(choice, timeline?.dates ?? []);
  const viewingCost = tab === "cost";
  const view = !viewingCost && data && timeline ? visibleWindow(data, timeline, selection) : null;

  const date = data?.tradeDate;
  const loadCost = useCallback((signal: AbortSignal) => fetchMajorEtfCost(date!, signal), [date]);
  const cost = useMajorEtfRequest(loadCost, !!costCode && !!date);
  const history = cost.state.data?.tradeDate === date ? cost.state.data : null;
  const dates = history?.dates ?? [];
  const funds = useMemo(() => data && history ? prepareCostFunds(history, data.quotes, filter === "increase") : [],
    [data, history, filter]);
  const costSelection = locate(choice, dates);
  const period = data && dates.length ? costWindow(data, dates, costSelection) : null;
  const rows = viewingCost && period ? summarizeCost(funds, period.span) : [];
  const current = rows.find(row => row.quote.tsCode === costCode) ?? rows[0];

  function chooseTab(next: string) {
    if (next === "cost" && !viewingCost) setCostCode(selected?.tsCode ?? costCode ?? "512500.SH");
    setTab(next);
  }

  function setSelection(next: Selection) {
    const axis = viewingCost ? dates : timeline!.dates;
    setChoice("value" in next ? next : { first: axis[next.start], last: axis[next.end] });
  }

  function reload() {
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
        <MajorEtfTurnoverChart key={target} state={state} onRetry={reload} selected={selected} group={group}
          onClear={() => setTarget(null)} timeline={timeline} view={view} selection={selection} setSelection={setSelection} />
      )}
      <MajorEtfQuotes state={state} onRetry={reload} selectedTarget={target} onSelect={setTarget}
        windowDays={view?.subscription ?? []} tab={tab} onTab={chooseTab}
        costTable={<MajorEtfCostTable rows={rows} selected={current} onSelect={setCostCode} filter={filter}
          onFilter={setFilter} count={data?.watchlistCount} shareDate={data?.netSubscription.shareTradeDate} />} />
    </div>
  );
}
