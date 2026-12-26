import { useState } from "react";

import { formatEtfPriceChange } from "../../etf-activity/model/etfActivityFormatters";
import { formatHolding, formatNetSubscription } from "../model/formatNetSubscription";
import { flowStrength, flowStreak, type FlowDates, type FlowRow } from "../model/majorEtfFlowAnalysis";
import { compareEtfValues, type QuoteSort } from "../model/majorEtfSort";
import { MajorEtfBar } from "./MajorEtfBar";
import { useVisibleFlowRow } from "./useVisibleFlowRow";

interface Props {
  rows: FlowRow[];
  total: FlowRow;
  selected: string | null;
  onSelect: (target: string | null) => void;
  dates: FlowDates;
  index: number;
  streak: boolean;
}

function StreakCells({ row, stats, recent }: {
  row: FlowRow; stats: ReturnType<typeof flowStreak>; recent: FlowDates;
}) {
  const { run, sum, positive, negative, incomplete } = stats;
  const cash = formatNetSubscription(sum);
  const direction = run === null ? "—" : !run ? "持平" : (run > 0 ? "净申购 " : "净赎回 ") + Math.abs(run) + " 天";
  return <>
    <td><span className={"major-etf-streak " + cash.className}>{direction}</span></td>
    <td className={"num " + cash.className}>{cash.text}</td>
    <td className="num">{positive === null ? "—" : positive + " 天"}</td>
    <td className="num">{negative === null ? "—" : negative + " 天"}</td>
    <td><div className="major-etf-directions">
      {incomplete && <span title="选区内有缺数，只统计已知连续段">缺数</span>}
      {recent.map(({ tradeDate, index }, i) => {
        const amount = row.trend[index]?.netSubscriptionAmountYuan ?? null;
        const { text, className } = formatNetSubscription(amount);
        const label = tradeDate + " " + (amount === null ? "缺数" : text + " 亿元");
        return <i key={tradeDate} role="img" title={label} aria-label={label} className={className}
          data-current={i >= recent.length - Math.abs(run ?? 0)}>{amount === null && "—"}</i>;
      })}
    </div></td>
  </>;
}

function StrengthCells({ stats, max }: { stats: ReturnType<typeof flowStrength>; max: number }) {
  const cash = formatNetSubscription(stats.amount);
  const pct = stats.strength === null ? null : formatEtfPriceChange(stats.strength);
  return <>
    <td className={"num " + cash.className}>{cash.text}</td>
    <td className="num">{formatHolding(stats.previous)}</td>
    <td><div className="major-etf-window-amount">
      <MajorEtfBar value={stats.strength} max={max} />
      <span className={"num " + (pct?.className ?? "secondary")}>{pct?.text ?? "—"}</span>
    </div></td>
  </>;
}

type Sort = { field: "strength" | "amount"; direction: QuoteSort["direction"] };

export function MajorEtfFlowTable({ rows, total, selected, onSelect, dates, index, streak }: Props) {
  const [sort, setSort] = useState<Sort>({ field: "strength", direction: "descending" });
  function heading(field: Sort["field"], label: string) {
    const direction = sort.field === field ? sort.direction : undefined;
    return <th scope="col" aria-sort={direction}>
      <button type="button" className="major-etf-sort-button" onClick={() =>
        setSort({ field, direction: direction === "descending" ? "ascending" : "descending" })}>
        {label}<span aria-hidden="true">{direction === "ascending" ? "↑" : direction ? "↓" : "↕"}</span>
      </button>
    </th>;
  }

  const recent = dates.slice(-10);
  const calculate = (row: FlowRow) => streak ? flowStreak(row, dates) : flowStrength(row, index);
  type Stats = ReturnType<typeof calculate>;
  const values = rows.map(row => ({ row, stats: calculate(row) }));
  const portfolio = calculate(total);
  const primary = (stats: Stats) => "run" in stats ? stats.run : stats[sort.field];
  values.sort(({ stats: a }, { stats: b }) =>
    compareEtfValues(primary(a), primary(b), streak ? "descending" : sort.direction)
    || (streak ? compareEtfValues(a.amount, b.amount, "descending") : 0));
  const viewport = useVisibleFlowRow(selected, values.findIndex(({ row }) => row.key === selected));
  const magnitude = (stats: Stats) => "strength" in stats ? Math.abs(stats.strength ?? 0) : 0;
  const max = Math.max(magnitude(portfolio), ...values.map(({ stats }) => magnitude(stats)));

  function renderRow(row: FlowRow, stats: Stats, rank?: number) {
    const fund = !row.count;
    const title = fund ? row.key!.slice(0, 6) : row.name;
    return (
      <tr key={row.key} className="major-etf-pick" data-selected={row.key !== null && row.key === selected}
        onClick={() => onSelect(row.key)}>
        {!streak && row.key && <td className="num">{primary(stats) === null ? "—" : rank}</td>}
        <td className="major-etf-flow-label" colSpan={!streak && !row.key ? 2 : 1}>
          <button type="button" className={fund ? "num etf-code" : undefined}
            aria-pressed={row.key === selected}>{title}</button>
          <span title={fund ? row.name : undefined}>{fund ? row.name : row.count + " 只 ETF"}</span>
        </td>
        {"run" in stats ? <StreakCells row={row} stats={stats} recent={recent} /> : <StrengthCells stats={stats} max={max} />}
      </tr>
    );
  }

  const title = streak ? "连续申赎" : "强度排行";
  return (
    <div key={rows[0]?.key} ref={viewport} className="major-etf-detail-scroll" role="region" aria-label={title + "表体"} tabIndex={0}>
      <table aria-label={title} className={streak ? "major-etf-streak-table" : "major-etf-strength-table"}>
        <colgroup>{Array.from({ length: streak ? 6 : 5 }, (_, i) => <col key={i} />)}</colgroup>
        <thead><tr>
          {!streak && <th scope="col">排名</th>}
          <th scope="col" className="major-etf-flow-label">标的</th>
          {streak ? <>
            <th scope="col" aria-sort="descending">当前连续 ↓</th><th scope="col">连续期累计</th>
            <th scope="col">最长净申购</th><th scope="col">最长净赎回</th><th scope="col">近 10 日方向</th>
          </> : <>
            {heading("amount", "当日净申购")}<th scope="col">昨日规模</th>{heading("strength", "净申购强度")}
          </>}
        </tr></thead>
        <tbody>{values.map(({ row, stats }, i) => renderRow(row, stats, i + 1))}</tbody>
        <tfoot>{renderRow(total, portfolio)}</tfoot>
      </table>
    </div>
  );
}
