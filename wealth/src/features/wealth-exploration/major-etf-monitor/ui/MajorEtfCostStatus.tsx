import { useId, useState, type CSSProperties } from "react";

import type { CostGap, CostRow } from "../model/majorEtfCost";

const labels = {
  pending: "份额待更新", shares: "历史份额缺失", minutes: "分钟数据不足",
  unit: "份额单位变更", unavailable: "份额数据不可用",
};

function datesOf(dates: string[], compact = false) {
  if (compact && dates.length > 2) return `${dates.length} 个交易日`;
  const year = dates[0].slice(0, 4);
  const sameYear = dates.every(day => day.startsWith(year));
  return dates.map(day => sameYear ? day.slice(5) : day).join("、");
}

function gapTitle(gaps: CostGap[]) {
  const reason = gaps[0].reason;
  return gaps.every(gap => gap.reason === reason) ? labels[reason] : "部分数据不可用";
}

export function CostScope({ affected, filter }: { affected: CostRow[]; filter: string }) {
  if (!affected.length) {
    return <span>{filter === "increase" ? "仅统计该 ETF 份额较前一交易日增加的日子" : "按单只 ETF 每分钟成交额判断放量"}</span>;
  }
  const gaps = affected.flatMap(row => row.gaps);
  const pending = gaps.filter(gap => gap.reason === "pending");
  const history = gaps.length > pending.length;
  let note = gapTitle(gaps);
  if (pending.length) {
    const dates = [...new Set(pending.map(g => g.tradeDate))].sort();
    note = datesOf(dates, true) + " 份额待更新" + (history ? "，另有缺数" : "");
  }
  return <span className={history ? "etf-cost-warning" : undefined}>{note}　·　影响 {affected.length} 只 ETF</span>;
}

function excluded(gaps: CostGap[]) {
  let minutes = 0;
  for (const gap of gaps) {
    if (gap.minutes === null) return gapTitle(gaps);
    minutes += gap.minutes;
  }
  return (gaps.length > 1 ? "共 " : "") + minutes + " 个爆量分钟";
}

export function CostFootnote({ gaps }: { gaps: CostGap[] }) {
  if (!gaps.length) return <span>按放量分钟成交估算，无法识别买方及其实际持仓成本</span>;
  const pending = gaps.filter(gap => gap.reason === "pending");
  const missing = gaps.length - pending.length;
  let note;
  const dates = datesOf((pending.length ? pending : gaps).map(g => g.tradeDate), true);
  if (!missing) note = dates + " 份额待更新，" + excluded(pending) + "暂未计入";
  else if (pending.length) note = dates + " 份额待更新，另缺 " + missing + " 天";
  else note = dates + " 未计入，" + excluded(gaps);
  return <span className={missing ? "etf-cost-warning" : undefined}>{note}　·　估算不代表实际持仓成本</span>;
}

function GapDetails({ gaps }: { gaps: CostGap[] }) {
  const { reason } = gaps[0];
  const dates = datesOf(gaps.map(g => g.tradeDate));
  if (reason === "minutes") return <span>{dates} · 分钟数据不足，无法确定爆量分钟数。</span>;
  const pending = reason === "pending";
  let explanation;
  if (pending) explanation = "份额尚未更新，暂时无法判断是否净增加。";
  else if (reason === "unit") explanation = "份额单位变更，不能直接比较前后两日份额。";
  else if (reason === "unavailable") explanation = "份额数据不可用，无法判断是否净增加。";
  else {
    const sources = [...new Set(gaps.map(g => g.missingShareDate))];
    const adjacent = sources.length === 1 && gaps.length === 2;
    const year = gaps[0].tradeDate.slice(0, 4);
    const sourceDates = sources.map(day => day?.startsWith(year) ? day.slice(5) : day ?? "前一交易日");
    explanation = sourceDates.join("、") + " 份额缺失，无法判断" + (adjacent ? "当日及下一交易日的增减。" : "份额是否净增加。");
  }
  return <>
    <span className="etf-cost-excluded">{dates} · {excluded(gaps)}{pending ? "暂" : ""}未计入</span>
    <span>{explanation}</span>
  </>;
}

function CostBadge({ row }: { row: CostRow }) {
  const [position, setPosition] = useState<CSSProperties>();
  const id = useId();
  const missing = row.gaps.filter(gap => gap.reason !== "pending").length;
  const label = missing ? "缺 " + missing + " 天" : "待更新";

  function show(anchor: HTMLElement) {
    const region = anchor.closest(".etf-cost-scroll")!;
    const { top, height } = anchor.getBoundingClientRect();
    const center = top + height / 2;
    setPosition({
      "--above": center - region.querySelector("th")!.getBoundingClientRect().bottom + "px",
      "--below": region.getBoundingClientRect().bottom - center + "px",
    } as CSSProperties);
  }

  return <span className="etf-cost-status" onPointerEnter={e => show(e.currentTarget)}
    onPointerLeave={() => setPosition(undefined)} onBlur={() => setPosition(undefined)}
    onKeyDown={e => { if (e.key === "Escape") setPosition(undefined); }}>
    <button type="button" className={missing ? "etf-cost-warning" : undefined}
      aria-describedby={position ? id : undefined} onFocus={e => show(e.currentTarget)}>{label}</button>
    {position && <span role="tooltip" id={id} style={position}>
      <strong className={missing ? "etf-cost-warning" : undefined}>{row.quote.tsCode}　·　{gapTitle(row.gaps)}</strong>
      {Array.from(new Set(row.gaps.map(gap => gap.reason)), reason =>
        <GapDetails key={reason} gaps={row.gaps.filter(gap => gap.reason === reason)} />)}
      <span>{row.minutes ? "本次按已确认的 " + row.minutes + " 个爆量分钟估算。" : "暂无可确认的爆量分钟，暂不估算。"}</span>
    </span>}
  </span>;
}

export function CostMinutes({ row }: { row: CostRow }) {
  return <span className="etf-cost-minutes">
    {row.gaps.length > 0 && <CostBadge row={row} />}
    <span>{row.minutes ?? "—"}</span>
  </span>;
}
