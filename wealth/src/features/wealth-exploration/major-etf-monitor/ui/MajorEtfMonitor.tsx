import { useState } from "react";

import { useMajorEtfMonitor } from "../model/useMajorEtfMonitor";
import { MajorEtfQuotes } from "./MajorEtfQuotes";
import { MajorEtfTurnoverChart } from "./MajorEtfTurnoverChart";
import "./major-etf-monitor.css";
import "./major-etf-tables.css";

export function MajorEtfMonitor() {
  const { state, retry } = useMajorEtfMonitor();
  const [code, setCode] = useState<string | null>(null);
  const selected = state.data?.quotes.find(row => row.tsCode === code);

  function reload() {
    setCode(null);
    retry();
  }

  return (
    <div className="etf-activity-workspace major-etf-monitor">
      <MajorEtfTurnoverChart state={state} onRetry={reload} selected={selected} onClear={() => setCode(null)} />
      <MajorEtfQuotes state={state} onRetry={reload} selectedCode={code} onSelect={setCode} />
    </div>
  );
}
