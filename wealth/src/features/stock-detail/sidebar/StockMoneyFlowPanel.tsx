import { useState } from "react";

import { formatPoint } from "../../../shared/lib/formatters";
import { directionClass } from "../../../shared/lib/marketDirection";
import type { StockMoneyFlowDto } from "../api/stockDetailApiTypes";
import type { StockMoneyFlowState } from "../controller/useStockMoneyFlow";

type FlowRow = StockMoneyFlowDto["rows"][number];
const sizes = {
  elg: { label: "特大单", color: "#64adff" },
  lg: { label: "大单", color: "#b49aff" },
  md: { label: "中单", color: "#f2bd6c" },
  sm: { label: "小单", color: "#5bcac7" },
};
const messages = {
  loading: "资金数据加载中",
  error: "资金数据加载失败",
  timeout: "资金数据加载超时",
};

function amount(value: number | null, signed = false) {
  if (value === null) return "--";
  return (signed && value > 0 ? "+" : "") + formatPoint(value);
}

function CompositionRing({ rows }: { rows: FlowRow[] }) {
  if (rows.some(row => row.sharePercent === null)) {
    return <span className="stock-flow-no-share">无占比</span>;
  }
  let offset = 0;
  return (
    <svg viewBox="0 0 80 80" role="img" aria-label="各档买卖金额构成">
      {rows.map(({ size, sharePercent }) => {
        const start = offset;
        offset += sharePercent!;
        return <circle key={size} cx="40" cy="40" r="32" pathLength="100" fill="none"
          stroke={sizes[size].color} strokeWidth="12" transform="rotate(-90 40 40)"
          strokeDasharray={`${sharePercent} 100`} strokeDashoffset={-start} />;
      })}
      <text x="40" y="37" textAnchor="middle">买卖额</text>
      <text x="40" y="51" textAnchor="middle">构成</text>
    </svg>
  );
}

function FlowDetails({ data }: { data: StockMoneyFlowDto }) {
  const [hover, setHover] = useState<FlowRow>();
  const [focus, setFocus] = useState<FlowRow>();
  const active = hover ?? focus;
  return (
    <>
      <div className="stock-flow-total">
        <span>资金净流入</span>
        {data.status === "PARTIAL" && <small>部分数据缺失</small>}
        <b className={directionClass(data.direction)}>{amount(data.netAmount, true)}</b>
      </div>
      <div className="stock-flow-summary">
        <CompositionRing rows={data.rows} />
        <div className="stock-flow-rows">
          {data.rows.map(row => (
            <div key={row.size} className="stock-flow-row" tabIndex={0}
              onMouseEnter={() => setHover(row)} onMouseLeave={() => setHover(undefined)}
              onFocus={() => setFocus(row)} onBlur={() => setFocus(undefined)}>
              <span><i style={{ backgroundColor: sizes[row.size].color }} />{sizes[row.size].label}</span>
              <div className="stock-flow-track">
                {row.barPercent !== null && <i className={directionClass(row.direction)}
                  style={{ width: `${row.barPercent}%` }} />}
              </div>
              <b className={directionClass(row.direction)}>{amount(row.netAmount, true)}</b>
            </div>
          ))}
        </div>
      </div>
      <div className="stock-flow-detail" aria-live="polite">
        {active ? <>
          <span>买入 {amount(active.buyAmount)}</span>
          <span>卖出 {amount(active.sellAmount)}</span>
          <span>占比 {active.sharePercent === null ? "--" : `${formatPoint(active.sharePercent)}%`}</span>
        </> : "悬停或聚焦各档净额，查看买卖金额和占比"}
      </div>
    </>
  );
}

export function StockMoneyFlowPanel({ flow, tradeDate }: { flow: StockMoneyFlowState; tradeDate: string }) {
  return (
    <section className="side-section stock-flow" aria-label="个股资金统计" data-source="real">
      <div className="side-section-title">
        个股资金统计 <small>{tradeDate} · 单位：万元</small>
      </div>
      {flow.state !== "ready" ? <span role="status">{messages[flow.state]}</span>
        : flow.data.status === "EMPTY" ? <span role="status">当日资金数据暂未更新</span>
          : <FlowDetails data={flow.data} />}
    </section>
  );
}
