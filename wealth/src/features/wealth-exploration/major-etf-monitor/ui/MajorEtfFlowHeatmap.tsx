import { useLayoutEffect, useRef, type CSSProperties, type KeyboardEvent } from "react";

import { formatNetSubscription } from "../model/formatNetSubscription";
import { heatScale, type FlowDates, type FlowRow } from "../model/majorEtfFlowAnalysis";
import { summarize } from "../model/majorEtfWindow";

interface Props {
  rows: FlowRow[];
  total: FlowRow;
  dates: FlowDates;
  date: string | null;
  selected: string | null;
  onSelect: (target: string | null) => void;
  onReview: (date: string) => void;
}

const HELP = "悬停查看金额，点击色块复盘当日";

function moveFocus(event: KeyboardEvent<HTMLButtonElement>) {
  const cell = event.currentTarget.closest("td")!;
  const row = cell.closest("tr")!;
  const table = row.closest("table")!;
  let x = cell.cellIndex;
  let y = row.rowIndex;
  switch (event.key) {
    case "ArrowLeft": x--; break;
    case "ArrowRight": x++; break;
    case "ArrowUp": y--; break;
    case "ArrowDown": y++; break;
    case "Home": x = 1; break;
    case "End": x = row.cells.length - 2; break;
    default: return;
  }
  event.preventDefault();
  table.rows[y]?.cells[x]?.querySelector<HTMLButtonElement>(".major-etf-tile")?.focus();
}

export function MajorEtfFlowHeatmap({ rows, total, dates, date, selected, onSelect, onReview }: Props) {
  const scroll = useRef<HTMLDivElement>(null);
  const readout = useRef<HTMLOutputElement>(null);
  const scale = heatScale(rows, dates);
  const visible = new Set(dates.map(day => day.tradeDate));
  const short = dates.length <= 5;
  const funds = !rows[0]?.count;
  const cursor = visible.has(date ?? "") ? date : dates.at(-1)?.tradeDate;

  // Keep the chosen day between the two pinned columns without moving the outer page.
  useLayoutEffect(() => {
    const box = scroll.current!;
    const active = box.querySelector<HTMLElement>("thead [aria-current]");
    if (!active) {
      box.scrollLeft = box.scrollWidth;
      return;
    }
    const left = active.offsetLeft - box.scrollLeft;
    const right = left + active.offsetWidth;
    const header = active.parentElement!;
    if (left < header.firstElementChild!.clientWidth) box.scrollLeft += left - header.firstElementChild!.clientWidth;
    else if (right > box.clientWidth - header.lastElementChild!.clientWidth) {
      box.scrollLeft += right + header.lastElementChild!.clientWidth - box.clientWidth;
    }
  }, [cursor, dates.length]);

  function renderRow(row: FlowRow) {
    const cash = formatNetSubscription(summarize(row.trend, visible).amount);
    const active = row.key === selected;
    const label = row.count ? row.name : row.key!.slice(0, 6) + " " + row.name;
    return (
      <tr key={row.key} data-selected={active && row.key !== null}>
        <th scope="row">
          <button type="button" title={label} aria-pressed={active} onClick={() => onSelect(row.key)}>
            {row.count ? row.name : <>
              <span className="num etf-code">{row.key!.slice(0, 6)}</span><span>{row.name.replace(/ETF$/, "")}</span>
            </>}
            {row.count && row.key && <small>{row.count} 只</small>}
          </button>
        </th>
        {dates.map(({ tradeDate, index }, i) => {
          const amount = row.trend[index]?.netSubscriptionAmountYuan ?? null;
          const { text, className } = formatNetSubscription(amount);
          const ratio = amount ? scale(amount) : 0;
          const reading = amount === null ? "缺数" : (amount > 0 ? "净申购 " : amount < 0 ? "净赎回 " : "持平 ") + text + " 亿元";
          const description = tradeDate + "　" + label + "　" + reading;
          const show = () => { readout.current!.textContent = description; };
          const newMonth = i > 0 && dates[i - 1].tradeDate.slice(0, 7) !== tradeDate.slice(0, 7);
          return (
            <td key={tradeDate} data-month={newMonth}>
              <button type="button" aria-label={description} className={"major-etf-tile " + className}
                aria-pressed={active && date === tradeDate} tabIndex={cursor === tradeDate ? 0 : -1}
                onMouseEnter={show} onFocus={show} onKeyDown={moveFocus}
                onClick={() => { onSelect(row.key); onReview(tradeDate); }}>
                <i style={{ opacity: amount === null ? 0 : amount === 0 ? 0.23 : 0.14 + 0.81 * ratio }} />
                {(short || amount === null) && <span className="num" data-dark={ratio > 0.6}>{text}</span>}
              </button>
            </td>
          );
        })}
        <td className={"num " + cash.className}>{cash.text}</td>
      </tr>
    );
  }
  function clear() { readout.current!.textContent = HELP; }

  return (
    <div className="major-etf-heat">
      <div className="major-etf-matrix" ref={scroll} onMouseLeave={clear} onBlur={clear}>
        <table aria-label={funds ? "ETF 申赎热力图" : "指数申赎热力图"} data-funds={funds}
          style={{ "--days": dates.length } as CSSProperties}>
          <thead><tr>
            <th scope="col">{funds ? "ETF 代码　名称" : "跟踪指数"}</th>
            {dates.map(({ tradeDate }) => <th key={tradeDate} scope="col" className="num" title={tradeDate}
              aria-current={tradeDate === date ? "date" : undefined}>{tradeDate.slice(short ? 5 : 8)}</th>)}
            <th scope="col">区间合计</th>
          </tr></thead>
          <tbody>{rows.map(renderRow)}</tbody>
          <tfoot>{renderRow(total)}</tfoot>
        </table>
      </div>
      <div className="major-etf-heat-caption">
        <output ref={readout} key={groupKey(rows, dates)}>{HELP}</output>
        <span>颜色越深，金额越大　·　横线表示缺数</span>
      </div>
    </div>
  );
}

function groupKey(rows: FlowRow[], dates: FlowDates) {
  return [rows[0]?.key, dates[0]?.tradeDate, dates.at(-1)?.tradeDate].join("/");
}
