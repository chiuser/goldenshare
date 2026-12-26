import { useMemo, useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { flowDates, flowRows, type FlowDates, type FlowRow } from "../model/majorEtfFlowAnalysis";
import type { SubscriptionPoint } from "../model/majorEtfTimeline";
import { MajorEtfFlowHeatmap } from "./MajorEtfFlowHeatmap";
import { MajorEtfFlowTable } from "./MajorEtfFlowTable";

const GROUPS = [{ label: "指数", value: "indices" }, { label: "ETF", value: "funds" }];
const VIEWS = [{ label: "连续申赎", value: "streak" }, { label: "强度排行", value: "strength" }];

interface Props {
  data: MajorEtfMonitorResponse;
  days: SubscriptionPoint[];
  grouping: string;
  onGroup: (value: string) => void;
  selected: string | null;
  onSelect: (target: string | null) => void;
  reviewDate?: string;
  onReview: (date: string) => void;
}

export function MajorEtfFlowAnalysis({ data, days, grouping, onGroup, selected, onSelect, reviewDate, onReview }: Props) {
  const funds = grouping === "funds";
  const { rows, total } = useMemo(() => flowRows(data, funds), [data, funds]);
  const dates = useMemo(() => flowDates(total.trend, days), [days, total]);
  const date = reviewDate ?? data.netSubscription.shareTradeDate;
  // Only the matrix follows the watchlist. Ranked rows keep API order for equal values.
  const ordered = useMemo(() => {
    if (funds) return rows;
    const groups = data.quotes.map(q => q.shareDetail!.indexName);
    return [...rows].sort((a, b) => groups.indexOf(a.name) - groups.indexOf(b.name));
  }, [data, funds, rows]);
  const common = { total, dates, date, selected, onSelect };

  return <>
    <Panel title="净申赎热力图" className="major-etf-analysis" meta={<>
      <RangeSwitch value={grouping} options={GROUPS} onChange={onGroup} ariaLabel="申赎统计对象" />
      <span className="major-etf-heat-legend">净赎回
        <span aria-hidden="true">{[-4, -3, -2, -1, 0, 1, 2, 3, 4].map(n => (
          <i key={n} className={n > 0 ? "up" : n < 0 ? "down" : "flat"} style={{ opacity: Math.abs(n) / 4 || 0.2 }} />
        ))}</span>净申购
      </span>
      <span>亿元</span>
    </>}>
      <MajorEtfFlowHeatmap {...common} rows={ordered} onReview={onReview} />
    </Panel>
    <FlowRanking {...common} rows={rows} funds={funds} reviewDate={reviewDate} />
  </>;
}

interface RankingProps extends Pick<Props, "selected" | "onSelect" | "reviewDate"> {
  rows: FlowRow[];
  total: FlowRow;
  funds: boolean;
  date: string | null;
  dates: FlowDates;
}

function FlowRanking({ rows, total, funds, dates, date, reviewDate, selected, onSelect }: RankingProps) {
  const [analysis, setAnalysis] = useState("streak");
  const streak = analysis === "streak";
  const period = streak && reviewDate ? dates.filter(day => day.tradeDate <= reviewDate) : dates;
  const first = period[0]?.tradeDate;
  const last = period.at(-1)?.tradeDate;
  const offset = first?.slice(0, 4) === last?.slice(0, 4) ? 5 : 0;
  const range = first && last ? first.slice(offset) + " 至 " + last.slice(offset) : "—";

  return (
    <Panel title="主要ETF（国家队）申赎分析" className="major-etf-analysis" meta={<>
      <span>{funds ? "ETF" : "指数"}　·　{streak
        ? range + "　·　" + period.length + " 个交易日"
        : (reviewDate ? "复盘日 " : "份额数据日 ") + (date ?? "—")}　·　亿元</span>
      <RangeSwitch value={analysis} options={VIEWS} onChange={setAnalysis} ariaLabel="申赎排行视图" />
    </>}>
      <MajorEtfFlowTable key={analysis} rows={rows} total={total} dates={period} selected={selected}
        onSelect={onSelect} streak={streak} index={total.trend.findIndex(day => day.tradeDate === date)} />
      <div className="major-etf-heat-caption">
        <span>{streak ? "仅统计选区内连续交易日，持平或缺数时中断" : "净申购强度 = 当日估算净申购额 ÷ 前一交易日基金规模"}</span>
        <span>{streak ? "从左至右为由早到晚，亮色表示当前连续段" : "点击表头切换金额或强度排序"}</span>
      </div>
    </Panel>
  );
}
