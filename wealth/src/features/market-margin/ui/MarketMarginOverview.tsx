import { useMemo, useState } from "react";

import { Panel } from "../../../shared/ui/Panel";
import { RangeSwitch } from "../../../shared/ui/RangeSwitch";
import type { MarketMarginPeriod } from "../api/marketMarginApi";
import { formatMarginValue, MARGIN_METRICS, marginPointsInRange, OVERVIEW_RANGES, type MarketMarginMetric } from "../model/marketMargin";
import { useMarketMargin } from "../model/useMarketMargin";
import { MarketMarginChart } from "./MarketMarginChart";
import { MarketMarginDataDate, MarketMarginRequestFeedback } from "./MarketMarginState";
import "./market-margin.css";

export function MarketMarginOverview({ onOpenHistory }: { onOpenHistory: (metric: MarketMarginMetric["key"]) => void }) {
  const { state, retry } = useMarketMargin("overview");
  const [metric, chooseMetric] = useState<MarketMarginMetric>(MARGIN_METRICS[0]);
  const [range, chooseRange] = useState<MarketMarginPeriod>("3m");
  const [activeDate, setActiveDate] = useState<string | null>(null);
  const { data } = state;
  const points = useMemo(() => data ? marginPointsInRange(data, range) : [], [data, range]);

  return (
    <Panel title="沪深两融概览" className="market-margin-panel market-margin-overview" meta={
      data && <div className="market-margin-overview-meta">
        <MarketMarginDataDate data={data} />
        <button className="market-margin-link" type="button" onClick={() => onOpenHistory(metric.key)}>
          完整走势 <span aria-hidden="true">›</span>
        </button>
      </div>
    }>
      {state.status === "loaded" ? (
        <div className="market-margin-overview-content">
          <div className="market-margin-picks" role="group" aria-label="沪深两融指标">
            {MARGIN_METRICS.map((item) => (
              <button key={item.key} className="market-margin-pick" type="button" aria-pressed={item === metric}
                onClick={() => { chooseMetric(item); setActiveDate(null); }}>
                <span>{item.label}</span>
                <span className="num">{formatMarginValue(data?.snapshot?.[item.field] ?? null, item.unit)}</span>
              </button>
            ))}
          </div>
          <div className="market-margin-overview-chart">
            <div className="market-margin-chart-header">
              <h3>{metric.label}走势 <small>（{metric.unit}）</small></h3>
              <RangeSwitch value={range} options={OVERVIEW_RANGES} ariaLabel="两融概览走势区间"
                onChange={(value) => { chooseRange(value as MarketMarginPeriod); setActiveDate(null); }} />
            </div>
            <MarketMarginChart label={`${metric.label}走势`} points={points} primary={metric} activeDate={activeDate}
              onDateChange={setActiveDate} compact />
          </div>
        </div>
      ) : <MarketMarginRequestFeedback status={state.status} retry={retry} />}
    </Panel>
  );
}
