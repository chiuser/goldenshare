import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { EtfTurnoverPlot } from "../../etf-activity/ui/EtfTurnoverPlot";
import { MAJOR_ETF_RANGES, type MajorEtfRange } from "../model/majorEtfRanges";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";
import { MajorEtfNetSubscription } from "./MajorEtfNetSubscription";

const RANGES = MAJOR_ETF_RANGES.map(({ value, label }) => ({ value, label }));
const SERIES = [{ field: "amountYuan", label: "合计成交额", color: "amount" }] as const;

interface MajorEtfTurnoverChartProps {
  state: MajorEtfMonitorState;
  onRetry: () => void;
}

export function MajorEtfTurnoverChart({ state, onRetry }: MajorEtfTurnoverChartProps) {
  const [range, setRange] = useState<MajorEtfRange>(MAJOR_ETF_RANGES[0]);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [selectedShareDate, setSelectedShareDate] = useState<string | null>(null);
  const { data, status } = state;
  const trend = data?.trend ?? [];
  const start = data?.[range.start];
  const points = start ? trend.filter(({ tradeDate }) => tradeDate >= start) : [];
  const netSubscription = data?.netSubscription;
  const canBrowse = trend.some(({ amountYuan }) => amountYuan !== null) || !!netSubscription?.trend.length;
  const hasVisibleTrend = points.some(({ amountYuan }) => amountYuan !== null);
  const failed = status === "error" || status === "timeout";
  let message = "暂无可用的主要ETF成交额数据";
  if (status === "loading") message = "正在读取主要ETF成交额…";
  if (failed) message = "主要ETF成交额趋势暂不可读取";

  function changeRange(value: string) {
    const next = MAJOR_ETF_RANGES.find((option) => option.value === value);
    if (!next || next === range) return;
    setRange(next);
    const quoteStart = data?.[next.start];
    const shareStart = netSubscription?.[next.start];
    if (quoteStart && selectedDate && selectedDate < quoteStart) setSelectedDate(null);
    if (shareStart && selectedShareDate && selectedShareDate < shareStart) setSelectedShareDate(null);
  }

  return (
    <Panel title="主要ETF（国家队）成交额趋势" className="etf-activity-panel etf-trend-panel major-etf-trend"
      meta={(
        <fieldset className="major-etf-ranges" disabled={!canBrowse}>
          <RangeSwitch value={range.value} options={RANGES} onChange={changeRange} ariaLabel="主要ETF 趋势区间" />
        </fieldset>
      )}>
      {data && <div className="etf-trend-caption">{data.watchlistCount} 只 ETF · 亿元</div>}
      {hasVisibleTrend ? (
        <EtfTurnoverPlot key={range.value} points={points} selectedDate={selectedDate} onSelectDate={setSelectedDate}
          series={SERIES} turnoverUnit=" 亿元" ariaLabel="主要ETF 成交额趋势图，使用左右方向键选择交易日"
          formatDateLabel={range.showYear ? (date) => date.slice(2, 7) : undefined} compact />
      ) : (
        <div className="etf-state major-etf-turnover-state" role={failed ? undefined : "status"}>{message}</div>
      )}
      <MajorEtfNetSubscription data={data} range={range}
        selectedDate={selectedShareDate} onSelectDate={setSelectedShareDate} onRetry={onRetry} />
    </Panel>
  );
}
