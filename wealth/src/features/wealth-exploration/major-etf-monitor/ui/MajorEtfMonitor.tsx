import { useState } from "react";

import { useMajorEtfMonitor } from "../model/useMajorEtfMonitor";
import { MajorEtfQuotes } from "./MajorEtfQuotes";
import { MajorEtfTurnoverChart } from "./MajorEtfTurnoverChart";
import "./major-etf-monitor.css";

export function MajorEtfMonitor() {
  const { state, retry } = useMajorEtfMonitor();
  const [range, setRange] = useState("1m");
  return (
    <div className="etf-activity-workspace major-etf-monitor">
      <MajorEtfTurnoverChart state={state} range={range} onChangeRange={setRange} onRetry={retry} />
      <MajorEtfQuotes state={state} onRetry={retry} />
    </div>
  );
}
