import { useState } from "react";

import type { Concentration } from "../api/majorEtfMonitorApi";
import { formatHolding, formatNetSubscription } from "../model/formatNetSubscription";

interface Props {
  value: Concentration | null;
  count: number;
  onSelect: (name: string) => void;
}

export function MajorEtfConcentration({ value, count, onSelect }: Props) {
  const [explain, setExplain] = useState(false);
  const leader = value?.leadingIndexName;
  const amount = formatNetSubscription(value?.leadingAmountYuan ?? null);
  const remainder = formatNetSubscription(value?.otherAmountYuan ?? null);
  const pct = value?.leadingSharePct;
  return (
    <div className="major-etf-concentration" role="group" aria-label="资金集中程度">
      <div>
        <span>净申购指数</span>
        <strong className="num">{value ? value.positiveCount + " / " + count : "—"}</strong>
      </div>
      <button type="button" disabled={!leader} onClick={() => leader && onSelect(leader)}>
        <span>净申购额最大（亿元）</span>
        <strong>{leader}<span className={"num " + amount.className}>{amount.text}</span></strong>
      </button>
      <button type="button" disabled={pct == null} aria-label="正向净申购额占比说明" aria-expanded={explain}
        onClick={() => setExplain(!explain)} onBlur={() => setExplain(false)}
        onKeyDown={event => { if (event.key === "Escape") setExplain(false); }}>
        <span>{leader && leader + " "}占正向净申购额 {leader && <b>?</b>}</span>
        <strong className="num">{pct == null ? "—" : <>
          {pct.toFixed(1)}%<span className="major-etf-share-track"><i style={{ width: pct + "%" }} /></span>
        </>}</strong>
      </button>
      <div>
        <span>其余 {count - 1} 个指数合计（亿元）</span>
        <strong className={"num " + remainder.className}>{remainder.text}</strong>
      </div>
      {explain && value && pct != null && <div role="tooltip" className="major-etf-share-explanation">
        <b>只加总净申购额为正的指数</b>
        <span>{leader} {formatHolding(value.leadingAmountYuan)} 亿元 ÷ {value.positiveCount} 个指数合计 {formatHolding(value.positiveAmountYuan)} 亿元 = {pct.toFixed(1)}%</span>
      </div>}
    </div>
  );
}
