import { Panel } from "../../../../shared/ui/Panel";
import { SkeletonBlock } from "../../../../shared/ui/SkeletonBlock";
import { useWeeklyIndexTrend } from "../model/useWeeklyIndexTrend";
import { WeeklyIndexCard } from "./WeeklyIndexCard";
import "./weekly-index-trend.css";

function formatWeekRange(start: string, end: string): string {
  const endLabel = start.slice(0, 4) === end.slice(0, 4) ? end.slice(5) : end;
  return `${start.replaceAll("-", ".")} – ${endLabel.replaceAll("-", ".")}`;
}

export function WeeklyIndexTrendPanel({ onIndexSelect }: { onIndexSelect: (code: string) => void }) {
  const state = useWeeklyIndexTrend();
  const data = state.status === "ready" ? state.data : null;
  const hasDaily = data?.rows.some((row) => row.weekQuoteStatus !== "NO_DAILY");
  const week = data?.weekStartDate && data.weekEndDate
    ? <span className="weekly-index-trend__week num">{formatWeekRange(data.weekStartDate, data.weekEndDate)}</span>
    : null;

  return (
    <Panel title="主要指数周走势" meta={week} className="weekly-index-trend">
      {state.status === "loading" && (
        <div className="weekly-index-trend__skeleton" role="status" aria-label="正在读取主要指数周走势">
          <SkeletonBlock /><SkeletonBlock /><SkeletonBlock />
        </div>
      )}
      {state.status === "error" && (
        <div className="weekly-index-trend__feedback" role="alert">
          <span>主要指数周走势暂不可读取</span>
          <button className="tab-btn" type="button" onClick={state.retry}>重试</button>
        </div>
      )}
      {data && (hasDaily ? (
        <div className="weekly-index-trend__grid">
          {data.rows.map((row) => (
            <WeeklyIndexCard row={row} tradingDates={data.tradingDates} onSelect={onIndexSelect} key={row.tsCode} />
          ))}
        </div>
      ) : <div className="weekly-index-trend__feedback" role="status">展示周暂无正式指数日线</div>)}
    </Panel>
  );
}
