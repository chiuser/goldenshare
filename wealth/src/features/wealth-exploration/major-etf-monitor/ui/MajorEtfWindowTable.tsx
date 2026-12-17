import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { formatNetSubscription } from "../model/formatNetSubscription";
import type { SubscriptionPoint } from "../model/majorEtfTimeline";
import { windowRanking } from "../model/majorEtfWindow";
import { MajorEtfBar } from "./MajorEtfBar";

const RANKINGS = [{ label: "指数", value: "indices" }, { label: "ETF", value: "funds" }];

interface Props {
  data: MajorEtfMonitorResponse;
  days: SubscriptionPoint[];
  ranking: string;
  onRanking: (ranking: string) => void;
  selectedTarget: string | null;
  onSelect: (target: string | null) => void;
}

function Metrics({ values, max }: { values: ReturnType<typeof windowRanking>["total"]; max?: number }) {
  const cash = formatNetSubscription(values.amount);
  const change = formatNetSubscription(values.change);
  return <>
    <td><div className="major-etf-window-amount">
      {max !== undefined && <MajorEtfBar max={max} value={values.amount} />}
      <span className={"num " + cash.className}>{cash.text}</span>
    </div></td>
    <td className="num">{values.positive ?? "—"}</td>
    <td className="num">{values.negative ?? "—"}</td>
    <td className={"num " + change.className}>{change.text}</td>
  </>;
}

export function MajorEtfWindowTable({ data, days, ranking, onRanking, selectedTarget, onSelect }: Props) {
  const funds = ranking === "funds";
  const { rows, max, total } = windowRanking(data, days, funds);
  const cash = formatNetSubscription(total.amount);
  const title = funds ? "ETF 区间排行" : "指数区间排行";
  return (
    <div className="major-etf-window">
      <div className="major-etf-index-controls">
        <strong className="num">{days.length ? days[0].tradeDate + " 至 " + days.at(-1)!.tradeDate : "—"}</strong>
        <span>{days.length} 个交易日</span>
        <span className="major-etf-window-summary">组合净申购额（估算）
          <b className={"num " + cash.className}>{cash.text}{total.amount !== null && " 亿元"}</b>
        </span>
        <RangeSwitch value={ranking} options={RANKINGS} onChange={onRanking} ariaLabel="区间排行分组" />
      </div>
      <div key={ranking} className="major-etf-detail-scroll" role="region" aria-label={title + "表体"} tabIndex={0}>
        <table className={"major-etf-window-table" + (funds ? " by-fund" : "")} aria-label={title}>
          <colgroup><col /><col /><col /><col /><col /><col /><col /></colgroup>
          <thead><tr>
            <th scope="col">排名</th><th scope="col">{funds ? "ETF 代码" : "跟踪指数"}</th>
            <th scope="col">{funds ? "ETF 名称" : "ETF 数"}</th>
            <th scope="col" aria-sort="descending">累计净申购额（亿元） ↓</th>
            <th scope="col">净申购天数</th><th scope="col">净赎回天数</th><th scope="col">份额变动（亿份）</th>
          </tr></thead>
          <tbody>{rows.map((row, index) => (
            <tr key={row.key} className="major-etf-pick" onClick={() => onSelect(row.key)} data-selected={selectedTarget === row.key}>
              <td className="num">{row.amount == null ? "—" : index + 1}</td>
              <td><button type="button" className={funds ? "num etf-code" : undefined}
                aria-pressed={selectedTarget === row.key}>{row.key}</button></td>
              <td className={funds ? "major-etf-name" : "num"} title={funds ? String(row.detail) : undefined}>{row.detail}</td>
              <Metrics values={row} max={max} />
            </tr>
          ))}</tbody>
          <tfoot><tr className="major-etf-pick" onClick={() => onSelect(null)}>
            <td colSpan={3}><button type="button">组合合计</button><span>按组合每天的净额统计天数</span></td>
            <Metrics values={total} />
          </tr></tfoot>
        </table>
      </div>
    </div>
  );
}
