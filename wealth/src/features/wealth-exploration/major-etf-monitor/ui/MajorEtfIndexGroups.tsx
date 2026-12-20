import { Fragment, useState } from "react";

import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { formatHolding, formatNetSubscription } from "../model/formatNetSubscription";
import { compareEtfValues, PERIODS, sortQuotes, type PeriodField } from "../model/majorEtfSort";
import type { DayReview } from "../model/majorEtfWindow";
import { MajorEtfConcentration } from "./MajorEtfConcentration";
import { MajorEtfBar } from "./MajorEtfBar";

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
  review: DayReview | null;
  data: MajorEtfMonitorResponse;
  selectedTarget: string | null;
  onSelect: (target: string | null) => void;
}

export function MajorEtfIndexGroups({ active, review, data, selectedTarget, onSelect }: Props) {
  const [field, setField] = useState<PeriodField>("netSubscriptionAmountYuan");
  const [open, setOpen] = useState<string | null>(null);
  if (!active) return null;
  const { indexGroups } = data.netSubscription;
  const latest = review?.portfolio ?? data.netSubscription.latest;
  const concentration = review ? review.concentration : data.netSubscription.concentration;
  const values = (group: typeof indexGroups[number]) => review?.indices.get(group.indexName) ?? group;
  const groups = [...indexGroups].sort((a, b) => compareEtfValues(values(a)[field], values(b)[field], "descending"));
  const max = Math.max(...groups.map(group => Math.abs(values(group)[field] ?? 0)));
  const members = sortQuotes(data.quotes.filter(row => row.shareDetail?.indexName === open), { field, direction: "descending" }, review);
  const period = PERIODS.find(option => option.field === field)!;
  return (
    <div className="major-etf-indices">
      <div className="major-etf-index-controls">
        <strong>估算净申购额（亿元）</strong><span>点击指数看趋势，点 + 展开成分 ETF</span>
        <RangeSwitch ariaLabel="指数对比周期" value={field} options={OPTIONS} onChange={next => setField(next as PeriodField)} />
      </div>
      <MajorEtfConcentration key={field + (review?.date ?? "")} value={concentration?.[field] ?? null}
        count={groups.length} onSelect={onSelect} />
      <div className="major-etf-detail-scroll" role="region" aria-label="指数汇总表体" tabIndex={0}>
        <table className="major-etf-group-table" aria-label="指数汇总">
          <colgroup><col /><col /><col /><col /><col /><col /></colgroup>
          <thead><tr>
            <th scope="col">跟踪指数</th><th scope="col">ETF 数</th>
            <th scope="col"><span className="major-etf-signs"><span className="down">净赎回</span>0<span className="up">净申购</span></span></th>
            {PERIODS.map(option => <th key={option.field} scope="col" aria-sort={field === option.field ? "descending" : undefined}>
              <button type="button" className="major-etf-sort-button" aria-label={"按" + option.label + "净申购额排序"}
                onClick={() => setField(option.field)}>
                {option.label}{option === PERIODS[0] ? "" : "累计"}{field === option.field && " ↓"}
              </button>
            </th>)}
          </tr></thead>
          <tbody>{groups.map(group => {
            const name = group.indexName;
            const expanded = open === name;
            const value = values(group)[field];
            return (
              <Fragment key={name}>
                <tr className="major-etf-pick" data-selected={selectedTarget === name} onClick={() => onSelect(name)}>
                  <td>
                    <button type="button" aria-expanded={expanded} aria-label={(expanded ? "收起" : "展开") + name + "成分"}
                      onClick={event => { event.stopPropagation(); setOpen(expanded ? null : name); }}>
                      <span aria-hidden="true">{expanded ? "−" : "+"}</span>
                    </button>
                    <button type="button" aria-pressed={selectedTarget === name}>{name}</button>
                  </td>
                  <td className="num">{group.fundCount}</td>
                  <td><MajorEtfBar value={value} max={max} label={`${name} ${period.label} ${formatNetSubscription(value).text}`} /></td>
                  <PeriodCells amounts={values(group)} />
                </tr>
                {expanded && members.map(row => (
                  <tr key={row.tsCode} className="major-etf-pick major-etf-member" data-selected={selectedTarget === row.tsCode}
                    onClick={() => onSelect(row.tsCode)}>
                    <td colSpan={3}>
                      <div><button type="button" className="num etf-code" aria-pressed={selectedTarget === row.tsCode}>{row.tsCode}</button>
                        <span>{row.name ?? "—"}</span><span>份额 {formatHolding(review ? review.funds.get(row.tsCode)?.day?.totalShares ?? null : row.shareDetail!.totalShares)} 亿份</span>
                      </div>
                    </td>
                    <PeriodCells amounts={review?.funds.get(row.tsCode) ?? { ...row.shareDetail!, netSubscriptionAmountYuan: row.netSubscriptionAmountYuan }} />
                  </tr>
                ))}
              </Fragment>
            );
          })}</tbody>
          {latest && <tfoot><tr className="major-etf-pick" onClick={() => onSelect(null)}>
            <td><button type="button">组合合计</button></td><td className="num">{data.watchlistCount}</td>
            <td>按 {data.watchlistCount} 只 ETF 汇总</td><PeriodCells amounts={latest} /></tr></tfoot>}
        </table>
      </div>
    </div>
  );
}
