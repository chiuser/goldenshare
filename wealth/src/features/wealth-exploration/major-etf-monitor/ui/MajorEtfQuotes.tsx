import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { formatEtfPrice, formatEtfPriceChange, formatTurnover } from "../../etf-activity/model/etfActivityFormatters";
import type { MajorEtfQuote, NetSubscriptionMissingReason } from "../api/majorEtfMonitorApi";
import { formatNetSubscription } from "../model/formatNetSubscription";
import type { MajorEtfMonitorState } from "../model/useMajorEtfMonitor";

const TITLE = "主要ETF（国家队）行情";
const COLUMNS = [
  { label: "ETF 代码", field: null },
  { label: "ETF 名称", field: null },
  { label: "现价（元）", field: null },
  { label: "涨跌幅", field: "priceChangePct" },
  { label: "成交额（亿元）", field: "amountYuan" },
  { label: "净申购额（估算，亿元）", field: "netSubscriptionAmountYuan" },
] as const;
type SortField = NonNullable<(typeof COLUMNS)[number]["field"]>;
type QuoteSort = { field: SortField; direction: "ascending" | "descending" };
const MISSING_REASONS: Record<NetSubscriptionMissingReason, string> = {
  shareUnavailable: "份额数据不足",
  navUnavailable: "当日单位净值不可用",
  shareUnitChange: "份额单位变更",
};

function QuoteRow({ quote }: { quote: MajorEtfQuote }) {
  const { tsCode, name, closePrice, priceChangePct, amountYuan, netSubscriptionMissingReason } = quote;
  const change = priceChangePct === null ? { text: "—", className: "flat" } : formatEtfPriceChange(priceChangePct);
  const netSubscription = formatNetSubscription(quote.netSubscriptionAmountYuan);
  const missingReason = netSubscriptionMissingReason === null ? undefined : MISSING_REASONS[netSubscriptionMissingReason];
  return (
    <tr>
      <td className="num etf-code">{tsCode}</td>
      <td className="major-etf-name" title={name ?? undefined}>{name ?? "—"}</td>
      <td className="num">{closePrice === null ? "—" : formatEtfPrice(closePrice)}</td>
      <td className={`num ${change.className}`}>{change.text}</td>
      <td className="num">{formatTurnover(amountYuan)}</td>
      <td className={`num ${netSubscription.className}`} title={missingReason} aria-label={missingReason}>
        {netSubscription.text}
      </td>
    </tr>
  );
}

export function MajorEtfQuotes({ state, onRetry }: { state: MajorEtfMonitorState; onRetry: () => void }) {
  const [sort, setSort] = useState<QuoteSort | null>(null);
  const { data, status } = state;
  const quotes = data?.quotes ?? [];
  const displayedQuotes = sort ? [...quotes].sort((a, b) => compareQuotes(a, b, sort)) : quotes;
  const hasQuotes = quotes.length > 0;
  const tradeDate = quotes.some(({ closePrice }) => closePrice !== null) ? data?.tradeDate : null;
  const shareTradeDate = data?.netSubscription.shareTradeDate;
  const loading = status === "loading";
  const failed = status === "error" || status === "timeout";
  let message = "暂无可用的主要ETF行情";
  if (status === "error") message = "主要ETF行情暂不可读取";
  if (status === "timeout") message = "主要ETF行情请求超时";

  function changeSort(field: SortField) {
    setSort((current) => {
      if (current?.field !== field) return { field, direction: "descending" };
      return current.direction === "descending" ? { field, direction: "ascending" } : null;
    });
  }

  return (
    <Panel title={TITLE} className="etf-activity-panel major-etf-quotes"
      meta={hasQuotes && data && <span className="etf-panel-meta">{data.watchlistCount} 只 ETF</span>}>
      <div className="etf-rank-dates" role={loading ? "status" : undefined}>
        {loading ? "正在读取主要ETF行情…" : (
          <>
            <span>行情日 <time className="num" dateTime={tradeDate ?? undefined}>{tradeDate ?? "—"}</time></span>
            <span>份额数据日 <time className="num" dateTime={shareTradeDate ?? undefined}>{shareTradeDate ?? "—"}</time></span>
          </>
        )}
      </div>
      <div className="major-etf-quotes-scroll" role="region" aria-label="主要ETF 行情表体"
        tabIndex={hasQuotes ? 0 : undefined} aria-busy={loading}>
        <table aria-label={TITLE}>
          <colgroup>{COLUMNS.map(({ label }) => <col key={label} />)}</colgroup>
          <thead><tr>{COLUMNS.map(({ label, field }) => {
            const direction = sort?.field === field ? sort.direction : undefined;
            return (
              <th key={label} scope="col" aria-sort={direction}>
                {field && hasQuotes ? (
                  <button className="major-etf-sort-button" type="button" onClick={() => changeSort(field)}>
                    {label}<span aria-hidden="true">{direction === "descending" ? "↓" : direction === "ascending" ? "↑" : "↕"}</span>
                  </button>
                ) : label}
              </th>
            );
          })}</tr></thead>
          <tbody>
            {displayedQuotes.map((quote) => <QuoteRow key={quote.tsCode} quote={quote} />)}
            {loading && Array.from({ length: 10 }, (_, index) => (
              <tr key={index} aria-hidden="true">{COLUMNS.map(({ label }) => <td key={label}><i /></td>)}</tr>
            ))}
          </tbody>
        </table>
        {!hasQuotes && !loading && (
          <div className="etf-state major-etf-quotes-state" role={failed ? "alert" : "status"}>
            {message}
            {failed && <button className="tab-btn" type="button" onClick={onRetry}>重试</button>}
          </div>
        )}
      </div>
    </Panel>
  );
}

function compareQuotes(a: MajorEtfQuote, b: MajorEtfQuote, { field, direction }: QuoteSort) {
  const left = a[field];
  const right = b[field];
  if (left === right) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  return direction === "ascending" ? left - right : right - left;
}
