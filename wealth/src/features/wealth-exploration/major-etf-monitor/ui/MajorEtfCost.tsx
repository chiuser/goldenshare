import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { COST_FILTERS, costChange, costPrice, type CostRow, type costWindow } from "../model/majorEtfCost";
import { MAJOR_ETF_RANGES } from "../model/majorEtfRanges";
import { compareEtfValues, type QuoteSort } from "../model/majorEtfSort";
import type { Selection } from "../model/majorEtfTimeline";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";
import { MajorEtfCostPlot } from "./MajorEtfCostPlot";
import { CostFootnote, CostMinutes, CostScope } from "./MajorEtfCostStatus";
import { MajorEtfTimeSlider } from "./MajorEtfTimeSlider";

function CostSummary({ row }: { row: CostRow }) {
  const { lower, upper, average, minutes, tradingDays } = row;
  const change = costChange(row.deviation);
  return (
    <div className="etf-cost-metrics" role="group" aria-label="放量成交成本估算" tabIndex={0}>
      <dl><dt>估算均价（元）</dt><dd className="num">{costPrice(average)}</dd></dl>
      <dl><dt>集中区间（元）</dt><dd className="num">{lower === null ? "—" : costPrice(lower) + " – " + costPrice(upper)}</dd></dl>
      <dl><dt>现价偏离率</dt><dd className={"num " + change.className}>{change.text}</dd></dl>
      <dl><dt>爆量分钟 / 交易日</dt><dd>{minutes === null ? "—" : minutes + " 分钟 / " + tradingDays + " 天"}</dd></dl>
      <div role="tooltip">
        <strong>放量成交成本估算</strong>
        <div>估算均价　入选分钟的总成交额 ÷ 总成交份额</div>
        <div>集中区间　按成交量加权的分钟均价第 10 至 90 百分位</div>
        <div>现价偏离率　（现价 ÷ 估算均价 − 1）× 100%</div>
      </div>
    </div>
  );
}

interface ChartProps {
  row?: CostRow;
  period: ReturnType<typeof costWindow> | null;
  filter: string;
  dates: string[];
  tradeDate: string;
  status: MajorEtfMonitorState["status"];
  onRetry: () => void;
  selection: Selection;
  setSelection: (selection: Selection) => void;
}

export function MajorEtfCostChart({ row, period, dates, filter, tradeDate, status, onRetry, selection, setSelection }: ChartProps) {
  const title = row ? (row.quote.name ?? row.quote.tsCode) + " · 成本估算" : "主要ETF · 成本估算";
  const failed = status === "error" || status === "timeout";
  return (
    <Panel title={title} className="etf-activity-panel etf-trend-panel major-etf-trend etf-cost-chart"
      meta={period && <div className="major-etf-ranges">
        <RangeSwitch value={period.range?.value ?? ""} options={[...MAJOR_ETF_RANGES]} ariaLabel="成本估算区间"
          onChange={value => setSelection(MAJOR_ETF_RANGES.find(range => range.value === value)!)} />
      </div>}>
      {row && period ? <>
        <div className="etf-trend-caption">
          {row.quote.tsCode}　·　{row.quote.shareDetail?.indexName && row.quote.shareDetail.indexName + "　·　"}
          现价 {costPrice(row.quote.closePrice)} 元
        </div>
        <CostSummary row={row} />
        <MajorEtfCostPlot row={row} filter={filter} />
        <MajorEtfTimeSlider timeline={{ dates, overview: row.overview }} fit span={period.span}
          onChange={setSelection} onCancel={() => setSelection(selection)} />
        <div className="etf-cost-foot"><CostFootnote gaps={row.gaps} /><span>行情日　{tradeDate}</span></div>
      </> : (
        <div className="etf-state" role={failed ? "alert" : "status"}>
          {status === "loading" ? "正在读取放量分钟…" : status === "timeout" ? "成本估算请求超时"
            : failed ? "成本估算暂不可读取" : "暂无可用的交易日"}
          {failed && <button type="button" className="tab-btn" onClick={onRetry}>重试</button>}
        </div>
      )}
    </Panel>
  );
}

interface TableProps {
  rows: CostRow[];
  selected?: CostRow;
  onSelect: (code: string) => void;
  filter: string;
  onFilter: (value: string) => void;
  count?: number;
  shareDate?: string | null;
}

export function MajorEtfCostTable({ rows, selected, onSelect, filter, onFilter, count, shareDate }: TableProps) {
  const [direction, setDirection] = useState<QuoteSort["direction"]>("ascending");
  const sorted = [...rows].sort((a, b) => compareEtfValues(a.deviation, b.deviation, direction));
  const days = selected?.days ?? [];
  const affected = rows.filter(row => row.gaps.length);
  return (
    <>
      <div className="etf-trend-caption">{count} 只 ETF　·　价格（元）　·　点击行查看成本区间</div>
      <div className="major-etf-index-controls etf-cost-controls">
        {days.length > 0 && <>
          <strong className="num">{days[0].tradeDate}　至　{days.at(-1)!.tradeDate}</strong>
          <span>{days.length} 个交易日</span>
          <CostScope affected={affected} filter={filter} />
        </>}
        <RangeSwitch value={filter} options={COST_FILTERS} onChange={onFilter} ariaLabel="纳入的爆量分钟" />
      </div>
      <div className="major-etf-quotes-scroll etf-cost-scroll" role="region" aria-label="主要ETF 成本估算表体" tabIndex={0}>
        <table aria-label="主要ETF（国家队）成本估算">
          <colgroup>{[101, 196, 80, 87, 92, 94, 93, 105].map((w, i) => <col key={i} style={{ width: (w / 848 * 100) + "%" }} />)}</colgroup>
          <thead><tr>
            {["ETF 代码", "ETF 名称", "现价", "下沿", "估算均价", "上沿"].map(text => <th key={text} scope="col">{text}</th>)}
            <th scope="col" aria-sort={direction}>
              <button className="major-etf-sort-button" type="button"
                onClick={() => setDirection(direction === "ascending" ? "descending" : "ascending")}>
                偏离率<span aria-hidden="true">{direction === "ascending" ? "↑" : "↓"}</span>
              </button>
            </th>
            <th scope="col">爆量分钟数</th>
          </tr></thead>
          <tbody>
            {sorted.map(row => {
              const { quote, average, lower, upper, deviation } = row;
              const active = selected?.quote.tsCode === quote.tsCode;
              const change = costChange(deviation);
              return <tr key={quote.tsCode} className="major-etf-pick" data-selected={active} onClick={() => onSelect(quote.tsCode)}>
                <td className="num etf-code"><button type="button" aria-pressed={active}>{quote.tsCode}</button></td>
                <td className="major-etf-name" title={quote.name ?? undefined}>{quote.name ?? "—"}</td>
                <td className="num">{costPrice(quote.closePrice)}</td>
                <td className="num">{costPrice(lower)}</td>
                <td className="num">{costPrice(average)}</td>
                <td className="num">{costPrice(upper)}</td>
                <td className={"num " + change.className}>{change.text}</td>
                <td className="num"><CostMinutes row={row} /></td>
              </tr>;
            })}
          </tbody>
        </table>
      </div>
      <div className="etf-cost-foot">
        <span>{rows.length > 0 && <>有放量 {rows.filter(row => row.minutes).length} / {count} 只　·　{affected.length ? "仅统计可用日　·　悬停状态标签查看明细" : "仅 1 个放量分钟时只显示均价"}</>}</span>
        <span>份额数据日　{shareDate ?? "—"}</span>
      </div>
    </>
  );
}
