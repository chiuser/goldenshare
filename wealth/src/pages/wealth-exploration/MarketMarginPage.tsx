import { useMemo, useState } from "react";

import { DEFAULT_WEALTH_PATH, navigateWealth } from "../../app/routes/routerState";
import type { MarketMarginPeriod } from "../../features/market-margin/api/marketMarginApi";
import {
  formatMarginValue, HISTORY_RANGES, MARGIN_METRICS, marginPointsInRange, readMarketMarginMetric,
} from "../../features/market-margin/model/marketMargin";
import { useMarketMargin } from "../../features/market-margin/model/useMarketMargin";
import { MarketMarginChart } from "../../features/market-margin/ui/MarketMarginChart";
import { MarketMarginDataDate, MarketMarginRequestFeedback } from "../../features/market-margin/ui/MarketMarginState";
import { Panel } from "../../shared/ui/Panel";
import { RangeSwitch } from "../../shared/ui/RangeSwitch";
import { WealthExplorationShell } from "./layout/WealthExplorationShell";
import "../../features/market-margin/ui/market-margin.css";
import "./wealth-exploration-page.css";

const [financing, lending, financingShare, marginShare, buyShare] = MARGIN_METRICS;
const CHARTS = [
  { label: "融资余额走势", primary: financing },
  { label: "融券余额走势", primary: lending },
  { label: "余额占流通市值走势", primary: financingShare, comparison: marginShare },
  { label: "融资买入占比走势", primary: buyShare },
] as const;

export function MarketMarginPage({ search = "" }: { search?: string }) {
  const { state, retry } = useMarketMargin("history");
  const [range, chooseRange] = useState<MarketMarginPeriod>("3y");
  const [activeDate, setActiveDate] = useState<string | null>(null);
  const focused = readMarketMarginMetric(search);
  const { data } = state;
  const points = useMemo(() => data ? marginPointsInRange(data, range) : [], [data, range]);

  return (
    <WealthExplorationShell activeShortcutKey="market-margin" currentPageLabel="沪深两融走势" showMarketContext={false}
      breadcrumbEndSlot={
        <button className="market-margin-link" type="button" onClick={() => navigateWealth(DEFAULT_WEALTH_PATH)}>
          <span aria-hidden="true">‹ </span>返回市场总览
        </button>
      }>
      {() => (
        <div className="market-margin-history">
          <Panel title="沪深两融走势" className="market-margin-panel market-margin-history-summary" meta={data && (
            <RangeSwitch options={HISTORY_RANGES} value={range} ariaLabel="完整走势区间"
              onChange={(value) => { chooseRange(value as MarketMarginPeriod); setActiveDate(null); }} />
          )}>
            {state.status === "loaded" ? (
              <>
                <div className="market-margin-history-caption">
                  <span>沪深两市 · 日度</span><MarketMarginDataDate data={state.data} />
                </div>
                <dl className="market-margin-history-snapshot" aria-label="五项最新指标">
                  {MARGIN_METRICS.map((metric) => (
                    <div key={metric.key} data-focused={metric.key === focused}>
                      <dt>{metric.label}</dt>
                      <dd className="num">{formatMarginValue(data?.snapshot?.[metric.field] ?? null, metric.unit)}</dd>
                    </div>
                  ))}
                </dl>
              </>
            ) : <MarketMarginRequestFeedback status={state.status} retry={retry} />}
          </Panel>
          {data && (
            <div className="market-margin-history-charts">
              {CHARTS.map(({ label, primary, ...chart }) => {
                const comparison = "comparison" in chart ? chart.comparison : undefined;
                const selected = focused === primary.key || focused === comparison?.key;
                return (
                  <section className="panel market-margin-panel market-margin-history-chart" key={label} aria-label={label}
                    data-focused={selected}>
                    <div className="market-margin-chart-header">
                      <h3>{label} <small>（{primary.unit}）</small></h3>
                      {comparison ? (
                        <div className="market-margin-legend" aria-label="余额占比图例">
                          <span>{primary.label}</span><span>{comparison.label}</span>
                        </div>
                      ) : <strong className="num">{formatMarginValue(data.snapshot?.[primary.field] ?? null, primary.unit)}</strong>}
                    </div>
                    <MarketMarginChart label={label} points={points} primary={primary} comparison={comparison} activeDate={activeDate}
                      onDateChange={setActiveDate} />
                  </section>
                );
              })}
            </div>
          )}
        </div>
      )}
    </WealthExplorationShell>
  );
}
