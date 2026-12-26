import { useState, type ReactNode } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { formatEtfPrice, formatEtfPriceChange, formatTurnover } from "../../etf-activity/model/etfActivityFormatters";
import type { MajorEtfQuote, NetSubscriptionMissingReason } from "../api/majorEtfMonitorApi";
import { formatHolding, formatNetSubscription } from "../model/formatNetSubscription";
import { sortQuotes, type SortField, type QuoteSort } from "../model/majorEtfSort";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";
import type { SubscriptionPoint } from "../model/majorEtfTimeline";
import type { DayReview } from "../model/majorEtfWindow";
import { MajorEtfFlowAnalysis } from "./MajorEtfFlowAnalysis";
import { MajorEtfWindowTable } from "./MajorEtfWindowTable";
import { MajorEtfIndexGroups } from "./MajorEtfIndexGroups";

const VIEWS = [
  { label: "行情", value: "quotes" }, { label: "申赎", value: "flows" }, { label: "指数汇总", value: "indices" },
  { label: "选定区间", value: "window" }, { label: "成本估算", value: "cost" },
];
const FLOW_VIEWS = [
  { label: "明细", value: "detail" }, { label: "热力图", value: "heat" },
  { label: "连续申赎", value: "streak" }, { label: "强度排行", value: "strength" },
];
type Column = { label: string; field?: SortField };
const IDENTITY = [{ label: "ETF 代码" }, { label: "ETF 名称" }];
const QUOTE_COLUMNS: Column[] = [
  ...IDENTITY, { label: "现价（元）" }, { label: "涨跌幅", field: "priceChangePct" },
  { label: "成交额（亿元）", field: "amountYuan" }, { label: "净申购额（估算，亿元）", field: "netSubscriptionAmountYuan" },
];
const FLOW_COLUMNS: Column[] = [
  ...IDENTITY, { label: "跟踪指数" }, { label: "最新份额", field: "totalShares" },
  { label: "份额变动", field: "shareChange" }, { label: "当日净申购", field: "netSubscriptionAmountYuan" },
  { label: "近 5 日", field: "fiveTradeDayNetSubscriptionAmountYuan" },
  { label: "近 20 日", field: "twentyTradeDayNetSubscriptionAmountYuan" },
];
const MISSING_REASONS: Record<NetSubscriptionMissingReason, string> = {
  shareUnavailable: "份额数据不足",
  navUnavailable: "当日单位净值不可用",
  shareUnitChange: "份额单位变更",
};

function SignedCell({ value, reason }: { value: number | null; reason?: string }) {
  const { text, className } = formatNetSubscription(value);
  return <td className={`num ${className}`} title={reason} aria-label={reason}>{text}</td>;
}

function QuoteCells({ quote, flows, review }: { quote: MajorEtfQuote; flows: boolean; review: DayReview | null }) {
  const { closePrice, priceChangePct, amountYuan, shareDetail } = quote;
  const fund = review?.funds.get(quote.tsCode);
  const reading = fund ? fund.day : shareDetail;
  const reason = fund ? fund.day?.netSubscriptionMissingReason : quote.netSubscriptionMissingReason;
  const day = <SignedCell value={fund ? fund.netSubscriptionAmountYuan : quote.netSubscriptionAmountYuan}
    reason={reason ? MISSING_REASONS[reason] : undefined} />;
  if (flows && shareDetail) {
    const periods = fund ?? shareDetail;
    return <>
      <td>{shareDetail.indexName}</td><td className="num">{formatHolding(reading?.totalShares ?? null)}</td>
      <SignedCell value={reading?.shareChange ?? null} />{day}
      <SignedCell value={periods.fiveTradeDayNetSubscriptionAmountYuan} />
      <SignedCell value={periods.twentyTradeDayNetSubscriptionAmountYuan} />
    </>;
  }
  const change = priceChangePct === null ? { text: "—", className: "flat" } : formatEtfPriceChange(priceChangePct);
  return <>
    <td className="num">{closePrice === null ? "—" : formatEtfPrice(closePrice)}</td>
    <td className={`num ${change.className}`}>{change.text}</td>
    <td className="num">{formatTurnover(amountYuan)}</td>{day}
  </>;
}

interface Props {
  state: MajorEtfMonitorState;
  onRetry: () => void;
  selectedTarget: string | null;
  onSelect: (target: string | null) => void;
  review: DayReview | null;
  onReview: (date: string) => void;
  navigation: ReactNode;
  windowDays: SubscriptionPoint[];
  tab: string;
  onTab: (value: string) => void;
  costTable: ReactNode;
}

export function MajorEtfQuotes({ state, review, onReview, navigation, onRetry, selectedTarget, onSelect, windowDays, tab, onTab, costTable }: Props) {
  const [analysis, setAnalysis] = useState("detail");
  const [grouping, setGrouping] = useState("indices");
  const [ranking, setRanking] = useState("indices");
  const [sorts, setSorts] = useState<Record<string, QuoteSort | null>>({
    flows: { field: "netSubscriptionAmountYuan", direction: "descending" }, quotes: null,
  });
  const { data, status } = state;
  const quotes = data?.quotes ?? [];
  const hasQuotes = quotes.length > 0;
  const canExplore = data?.netSubscription.status === "ready";
  const options = VIEWS.filter(({ value }) => {
    if (value === "cost") return hasQuotes && !!data?.tradeDate;
    return value === "quotes" || canExplore;
  });
  const view = options.some(item => item.value === tab) ? tab : "quotes";
  const flows = view === "flows";
  const detail = flows && analysis === "detail";
  const total = review ? review.portfolio : data?.netSubscription.latest;
  const totalDay = review ? review.portfolio.day : data?.netSubscription.trend.at(-1);
  const shares = review ? totalDay?.totalShares : data?.netSubscription.latest?.totalShares;
  const columns = flows ? FLOW_COLUMNS : QUOTE_COLUMNS;
  const sort = sorts[view];
  const tradeDate = quotes.some(({ closePrice }) => closePrice !== null) ? data?.tradeDate : null;
  const shareTradeDate = data?.netSubscription.shareTradeDate;
  const loading = status === "loading";
  const failed = status === "error" || status === "timeout";
  let message = "暂无可用的主要ETF行情";
  if (status === "error") message = "主要ETF行情暂不可读取";
  if (status === "timeout") message = "主要ETF行情请求超时";

  function selectAnalysis(next: string) {
    if (detail) setGrouping(next === "heat" ? "indices" : "funds");
    setAnalysis(next);
  }

  function changeSort(field: SortField) {
    const next: QuoteSort | null = sort?.field !== field ? { field, direction: "descending" }
      : sort.direction === "descending" ? { field, direction: "ascending" } : null;
    setSorts({ ...sorts, [view]: next });
  }

  return (
    <Panel title="主要ETF（国家队）监测" className="etf-activity-panel major-etf-quotes"
      meta={options.length > 1 && <>
        {flows && <span className="major-etf-flow-count">{data?.watchlistCount} 只 ETF</span>}
        <RangeSwitch value={view} options={options} onChange={onTab} ariaLabel="主要ETF 监测视图" />
      </>}>
      {flows && <div className="major-etf-flow-controls">
        {navigation}
        {review && !review.portfolio.day ? <span>份额待齐</span>
          : detail && <span>份额（亿份） · 金额（亿元）</span>}
        <RangeSwitch value={analysis} options={FLOW_VIEWS} onChange={selectAnalysis} ariaLabel="申赎分析视图" />
      </div>}
      {flows && !detail && data && (
        <MajorEtfFlowAnalysis data={data} days={windowDays} analysis={analysis} grouping={grouping}
          onGroup={setGrouping} selected={selectedTarget} onSelect={onSelect} reviewDate={review?.date}
          onReview={onReview} />
      )}
      {flows ? null : view === "cost" ? costTable : <div className="etf-rank-dates" role={loading ? "status" : undefined}>
        {view === "window" ? "跟随左侧时间滑块　·　点击行查看对应趋势" : loading ? "正在读取主要ETF行情…" : (
          <>
            {view === "quotes" && <span>行情日 <time className="num" dateTime={tradeDate ?? undefined}>{tradeDate ?? "—"}</time></span>}
            {view === "indices" || review
              ? navigation
              : <span>份额数据日 <time className="num" dateTime={shareTradeDate ?? undefined}>{shareTradeDate ?? "—"}</time></span>}
            {review && !review.portfolio.day && <span>份额待齐</span>}
            {view === "indices" && <span>{data?.netSubscription.indexGroups.length} 个指数</span>}
            {hasQuotes && data && <span>{data.watchlistCount} 只 ETF</span>}
            {canExplore && view === "quotes" && <span>点击行查看趋势</span>}
          </>
        )}
      </div>}
      {canExplore && (
        <MajorEtfIndexGroups active={view === "indices"} data={data} review={review} selectedTarget={selectedTarget} onSelect={onSelect} />
      )}
      {view === "window" && data && (
        <MajorEtfWindowTable data={data} days={windowDays} ranking={ranking} onRanking={setRanking}
          selectedTarget={selectedTarget} onSelect={onSelect} />
      )}
      {(view === "quotes" || detail) && (
        <div key={view} className={`major-etf-quotes-scroll${flows ? " major-etf-flows" : ""}`}
          role="region" aria-label={flows ? "主要ETF 申赎表体" : "主要ETF 行情表体"} tabIndex={hasQuotes ? 0 : undefined} aria-busy={loading}>
          <table aria-label={flows ? "主要ETF（国家队）申赎" : "主要ETF（国家队）行情"}>
            <colgroup>{columns.map(({ label }) => <col key={label} />)}</colgroup>
            <thead><tr>{columns.map(({ label, field }) => {
              const direction = sort?.field === field ? sort?.direction : undefined;
              return (
                <th key={label} scope="col" aria-sort={direction}>
                  {field && hasQuotes ? (
                    <button className="major-etf-sort-button" type="button" onClick={() => changeSort(field)}>
                      {review && field === "totalShares" ? "当日份额" : label}<span aria-hidden="true">{direction === "descending" ? "↓" : direction === "ascending" ? "↑" : "↕"}</span>
                    </button>
                  ) : label}
                </th>
              );
            })}</tr></thead>
            <tbody>
              {sortQuotes(quotes, sort, flows ? review : null).map(quote => (
                <tr key={quote.tsCode} className={canExplore ? "major-etf-pick" : undefined} data-selected={selectedTarget === quote.tsCode}
                  onClick={canExplore ? () => onSelect(quote.tsCode) : undefined}>
                  <td className="num etf-code">{canExplore
                    ? <button type="button" aria-pressed={selectedTarget === quote.tsCode}>{quote.tsCode}</button> : quote.tsCode}</td>
                  <td className="major-etf-name" title={quote.name ?? undefined}>{quote.name ?? "—"}</td>
                  <QuoteCells quote={quote} flows={flows} review={flows ? review : null} />
                </tr>
              ))}
              {loading && Array.from({ length: 10 }, (_, index) => (
                <tr key={index} aria-hidden="true">{columns.map(({ label }) => <td key={label}><i /></td>)}</tr>
              ))}
            </tbody>
            {detail && total && <tfoot>
              <tr className="major-etf-pick" onClick={() => onSelect(null)}>
                <td colSpan={3}><button type="button">组合合计</button><span>{data?.watchlistCount} 只 ETF</span></td>
                <td className="num">{formatHolding(shares ?? null)}</td>
                <SignedCell value={totalDay?.shareChange ?? null} />
                <SignedCell value={total.netSubscriptionAmountYuan} />
                <SignedCell value={total.fiveTradeDayNetSubscriptionAmountYuan} />
                <SignedCell value={total.twentyTradeDayNetSubscriptionAmountYuan} />
              </tr>
            </tfoot>}
          </table>
          {!hasQuotes && !loading && (
            <div className="etf-state major-etf-quotes-state" role={failed ? "alert" : "status"}>
              {message}
              {failed && <button className="tab-btn" type="button" onClick={onRetry}>重试</button>}
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
