import { useMemo } from "react";

import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { flowDates, flowRows } from "../model/majorEtfFlowAnalysis";
import type { SubscriptionPoint } from "../model/majorEtfTimeline";
import { MajorEtfFlowHeatmap } from "./MajorEtfFlowHeatmap";
import { MajorEtfFlowTable } from "./MajorEtfFlowTable";

const GROUPS = [{ label: "指数", value: "indices" }, { label: "ETF", value: "funds" }];

interface Props {
  data: MajorEtfMonitorResponse;
  days: SubscriptionPoint[];
  analysis: string;
  grouping: string;
  onGroup: (value: string) => void;
  selected: string | null;
  onSelect: (target: string | null) => void;
  reviewDate?: string;
  onReview: (date: string) => void;
}

export function MajorEtfFlowAnalysis({ data, days, analysis, grouping, onGroup, selected, onSelect, reviewDate, onReview }: Props) {
  const heat = analysis === "heat";
  const streak = analysis === "streak";
  const { rows, total } = useMemo(() => flowRows(data, grouping === "funds"), [data, grouping]);
  const dates = useMemo(() => {
    const window = flowDates(total.trend, days);
    return streak && reviewDate ? window.filter(day => day.tradeDate <= reviewDate) : window;
  }, [days, total, streak, reviewDate]);
  const date = reviewDate ?? data.netSubscription.shareTradeDate;
  const first = dates[0]?.tradeDate;
  const last = dates.at(-1)?.tradeDate;
  const offset = first?.slice(0, 4) === last?.slice(0, 4) ? 5 : 0;
  const period = first && last ? first.slice(offset) + " 至 " + last.slice(offset) : "—";
  // Only the matrix follows the watchlist. Ranked rows keep API order for equal values.
  const ordered = useMemo(() => {
    if (!heat || grouping === "funds") return rows;
    const groups = data.quotes.map(q => q.shareDetail!.indexName);
    return [...rows].sort((a, b) => groups.indexOf(a.name) - groups.indexOf(b.name));
  }, [data, grouping, heat, rows]);
  const common = { rows: ordered, total, dates, selected, onSelect };

  return (
    <div className="major-etf-analysis">
      <div className="major-etf-flow-tools">
        <RangeSwitch value={grouping} options={GROUPS} onChange={onGroup} ariaLabel="申赎统计对象" />
        {heat ? <>
          <span className="num">{period}　·　{dates.length} 个交易日</span>
          <span className="major-etf-heat-legend">净赎回
            <span aria-hidden="true">{[-4, -3, -2, -1, 0, 1, 2, 3, 4].map(n => (
              <i key={n} className={n > 0 ? "up" : n < 0 ? "down" : "flat"} style={{ opacity: Math.abs(n) / 4 || 0.2 }} />
            ))}</span>净申购
          </span>
          <span>亿元</span>
        </> : <span>{streak ? period + "　·　选区内连续交易日" : "当日净申购额 ÷ 前一交易日基金规模"}　·　金额（亿元）</span>}
      </div>
      {heat ? <MajorEtfFlowHeatmap {...common} date={date} onReview={onReview} /> : (
        <MajorEtfFlowTable key={analysis} {...common} streak={streak}
          index={total.trend.findIndex(day => day.tradeDate === date)} />
      )}
    </div>
  );
}
