import { useMemo, useState } from "react";

import { MAJOR_ETF_RANGES } from "../model/majorEtfRanges";
import { buildTimeline, visibleWindow, type Selection } from "../model/majorEtfTimeline";
import { useMajorEtfMonitor } from "../model/useMajorEtfMonitor";
import { MajorEtfQuotes } from "./MajorEtfQuotes";
import { MajorEtfTurnoverChart } from "./MajorEtfTurnoverChart";
import "./major-etf-monitor.css";
import "./major-etf-tables.css";

export function MajorEtfMonitor() {
  const { state, retry } = useMajorEtfMonitor();
  const [target, setTarget] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection>(MAJOR_ETF_RANGES[0]);
  const { data } = state;
  const selected = data?.quotes.find(row => row.tsCode === target);
  const group = data?.netSubscription.indexGroups.find(row => row.indexName === target);
  const timeline = useMemo(() => data && buildTimeline(data, selected?.shareDetail, group), [data, selected, group]);
  const view = data && timeline && visibleWindow(data, timeline, selection);

  function reload() {
    setTarget(null);
    setSelection(MAJOR_ETF_RANGES[0]);
    retry();
  }

  return (
    <div className="etf-activity-workspace major-etf-monitor">
      <MajorEtfTurnoverChart key={target} state={state} onRetry={reload} selected={selected} group={group}
        onClear={() => setTarget(null)} timeline={timeline} view={view} selection={selection} setSelection={setSelection} />
      <MajorEtfQuotes state={state} onRetry={reload} selectedTarget={target} onSelect={setTarget} windowDays={view?.subscription ?? []} />
    </div>
  );
}
