import { Fragment, useState } from "react";

import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { formatHolding, formatNetSubscription } from "../model/formatNetSubscription";
import { compareEtfValues, PERIODS, sortQuotes, type PeriodField } from "../model/majorEtfSort";

type Amounts = Record<PeriodField, number | null>;
const OPTIONS = PERIODS.map(({ label, field }) => ({ value: field, label }));

function PeriodCells({ amounts }: { amounts: Amounts }) {
  return PERIODS.map(({ field }) => {
    const formatted = formatNetSubscription(amounts[field]);
    return <td className={`num ${formatted.className}`} key={field}>{formatted.text}</td>;
  });
}

interface Props {
  active: boolean;
  data: MajorEtfMonitorResponse;
  selectedCode: string | null;
  onSelect: (code: string) => void;
}

export function MajorEtfIndexGroups({ active, data, selectedCode, onSelect }: Props) {
  const [field, setField] = useState<PeriodField>("netSubscriptionAmountYuan");
  const [open, setOpen] = useState<string | null>(null);
  if (!active) return null;
  const { indexGroups, latest } = data.netSubscription;
  const groups = [...indexGroups].sort((a, b) => compareEtfValues(a[field], b[field], "descending"));
  const max = Math.max(...groups.map(group => Math.abs(group[field] ?? 0)));
  const members = sortQuotes(data.quotes.filter(row => row.shareDetail?.indexName === open), { field, direction: "descending" });
  const period = PERIODS.find(option => option.field === field)!;
  return (
    <div className="major-etf-indices">
      <div className="major-etf-index-controls">
        <strong>估算净申购额（亿元）</strong><span>点击指数展开成分 ETF</span>
        <RangeSwitch ariaLabel="指数对比周期" value={field} options={OPTIONS} onChange={next => setField(next as PeriodField)} />
      </div>
      <table className="major-etf-group-table" aria-label="指数汇总">
        <colgroup><col /><col /><col /><col /><col /><col /></colgroup>
        <thead><tr>
          <th scope="col">跟踪指数</th><th scope="col">ETF 数</th>
          <th scope="col"><span className="major-etf-signs"><span className="down">净赎回</span>0<span className="up">净申购</span></span></th>
          {PERIODS.map(option => <th key={option.field} scope="col" aria-sort={field === option.field ? "descending" : undefined}>
            {option.label}{option === PERIODS[0] ? "" : "累计"}{field === option.field && " ↓"}
          </th>)}
        </tr></thead>
        <tbody>{groups.map(group => {
          const name = group.indexName;
          const expanded = open === name;
          const value = group[field];
          return (
            <Fragment key={name}>
              <tr className="major-etf-pick" data-selected={expanded} onClick={() => setOpen(expanded ? null : name)}>
                <td><button type="button" aria-expanded={expanded}><span aria-hidden="true">{expanded ? "−" : "+"}</span>{name}</button></td>
                <td className="num">{group.fundCount}</td>
                <td><div className="major-etf-bar" aria-label={`${name} ${period.label} ${formatNetSubscription(value).text}`}>
                  {value !== null && value !== 0 && <i className={value > 0 ? "positive" : "negative"}
                    style={{ width: `${Math.abs(value) / max * 50}%` }} />}
                </div></td>
                <PeriodCells amounts={group} />
              </tr>
              {expanded && members.map(row => (
                <tr key={row.tsCode} className="major-etf-pick major-etf-member" data-selected={selectedCode === row.tsCode}
                  onClick={() => onSelect(row.tsCode)}>
                  <td colSpan={3}>
                    <div><button type="button" className="num etf-code" aria-pressed={selectedCode === row.tsCode}>{row.tsCode}</button>
                      <span>{row.name ?? "—"}</span><span>份额 {formatHolding(row.shareDetail!.totalShares)} 亿份</span>
                    </div>
                  </td>
                  <PeriodCells amounts={{ ...row.shareDetail!, netSubscriptionAmountYuan: row.netSubscriptionAmountYuan }} />
                </tr>
              ))}
            </Fragment>
          );
        })}</tbody>
        {latest && <tfoot><tr><td>组合合计</td><td className="num">{data.watchlistCount}</td>
          <td>按未舍入的单日金额合计</td><PeriodCells amounts={latest} /></tr></tfoot>}
      </table>
    </div>
  );
}
