import type { ReactNode } from "react";

import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import type { IndexGroup, MajorEtfMonitorResponse, MajorEtfQuote } from "../api/majorEtfMonitorApi";
import { formatHolding, formatNetSubscription, RECENT_TRADE_DAY_COUNT, RECENT_TWENTY_TRADE_DAY_COUNT } from "../model/formatNetSubscription";
import type { visibleWindow } from "../model/majorEtfTimeline";
import type { DayReview } from "../model/majorEtfWindow";
import { MajorEtfNetSubscriptionPlot } from "./MajorEtfNetSubscriptionPlot";

interface MajorEtfNetSubscriptionProps {
  data: MajorEtfMonitorResponse | null;
  review: DayReview | null;
  onReview: (date: string) => void;
  onStep: (offset: number) => void;
  selected?: MajorEtfQuote;
  group?: IndexGroup;
  view: ReturnType<typeof visibleWindow> | null;
  children: ReactNode;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
  onRetry: () => void;
}

export function MajorEtfNetSubscription({ data, review, onReview, onStep, selected, group, view, selectedDate, onSelectDate, onRetry, children }: MajorEtfNetSubscriptionProps) {
  const subscription = data?.netSubscription;
  const aggregate = (group && review?.indices.get(group.indexName)) || review?.portfolio;
  const fund = selected && review?.funds.get(selected.tsCode);
  const latest = aggregate ? aggregate.day : group ? group.trend.at(-1) : subscription?.latest;
  const totals = aggregate ?? group ?? subscription?.latest;
  const detail = selected?.shareDetail;
  const summary = fund ?? detail ?? totals;
  const reading = fund ? fund.day : detail ?? (aggregate ? aggregate.day : group ?? subscription?.latest);
  const amount = fund ? fund.netSubscriptionAmountYuan : selected ? selected.netSubscriptionAmountYuan
    : latest?.netSubscriptionAmountYuan ?? null;
  const shareDate = review?.date ?? subscription?.shareTradeDate;
  const points = view?.subscription ?? [];
  const threeMonthStart = subscription?.threeMonthStartDate;
  const dailyAxisAmounts = view?.range && !view.range.showYear && threeMonthStart
    ? (detail?.trend ?? group?.trend ?? subscription.trend).filter(day => day.tradeDate >= threeMonthStart).map(day => yuanToYi(day.netSubscriptionAmountYuan ?? 0))
    : points.map(point => yuanToYi(point.day?.netSubscriptionAmountYuan ?? 0));
  const watchlistCount = group?.fundCount ?? data?.watchlistCount;

  return (
    <section className="major-etf-subscription" aria-label="净申购额（估算）">
      <header className="major-etf-subscription-header">
        <h3>净申购额（估算） · 亿元</h3>
        <span className={review ? "major-etf-review-label" : undefined}>{review ? "复盘日" : "份额数据日"} <time className="num" dateTime={shareDate ?? undefined}>{shareDate ?? "—"}</time></span>
      </header>
      {subscription?.status === "unavailable" && (
        <div className="etf-state" role="alert">
          净申购额暂不可读取
          <button className="tab-btn" type="button" onClick={onRetry}>重试</button>
        </div>
      )}
      {subscription?.status === "empty" && <div className="etf-state" role="status">暂无可用的ETF份额数据</div>}
      {summary && subscription?.status === "ready" && watchlistCount !== undefined && (
        <>
          <div className="major-etf-subscription-summary" role="group" aria-label={review ? "复盘日份额数据摘要" : "最新份额数据摘要"}>
            <AmountCard label="当日" amount={amount} />
            <AmountCard label="近 5 日累计" amount={summary.fiveTradeDayNetSubscriptionAmountYuan} />
            <AmountCard label="近 20 日累计" amount={summary.twentyTradeDayNetSubscriptionAmountYuan} />
            <dl><dt>{detail ? "基金规模" : "组合规模"}</dt><dd className="num">{formatHolding(reading?.fundSizeYuan ?? null)}</dd></dl>
            {detail ? <AmountCard label="份额变动（亿份）" amount={fund ? fund.day?.shareChange ?? null : detail.shareChange} /> : (
              <dl className="major-etf-coverage-card">
                <div><dt>申购</dt><dd className="num up">{latest?.subscriptionCount ?? "—"}</dd></div>
                <div><dt>赎回</dt><dd className="num down">{latest?.redemptionCount ?? "—"}</dd></div>
                <div><dt>持平</dt><dd className="num flat">{latest?.unchangedCount ?? "—"}</dd></div>
                <div>
                  <dt>覆盖</dt>
                  <dd className={latest && latest.amountCoverageCount < watchlistCount ? "num major-etf-incomplete-coverage" : "num"}>
                    {latest?.amountCoverageCount ?? "—"} / {watchlistCount}
                  </dd>
                </div>
              </dl>
            )}
          </div>
          {points.length > 0 && (
            <MajorEtfNetSubscriptionPlot points={points} dailyAxisAmounts={dailyAxisAmounts}
              reviewDate={review?.date} onReview={onReview} onStep={onStep}
              single={!!detail} showYear={!!view?.showYear} watchlistCount={watchlistCount} selectedDate={selectedDate} onSelectDate={onSelectDate} />
          )}
        </>
      )}
      {review && !review.portfolio.day && subscription?.status === "ready" &&
        <div className="major-etf-subscription-note">复盘日份额待齐 · 最新份额数据日 {subscription.shareTradeDate}</div>}
      {children}
      {latest && totals && watchlistCount !== undefined && (
        <div className="major-etf-subscription-note">
          <span>按份额变化和当日单位净值估算{!detail && <> · 份额变化覆盖 <span className="num">{latest.shareChangeCoverageCount} / {watchlistCount}</span></>}</span>
          {!detail && totals.fiveTradeDayCoverageCount < RECENT_TRADE_DAY_COUNT && (
            <span>近 5 个交易日有效 <span className="num">{totals.fiveTradeDayCoverageCount} / {RECENT_TRADE_DAY_COUNT}</span> 天</span>
          )}
          {!detail && totals.twentyTradeDayCoverageCount < RECENT_TWENTY_TRADE_DAY_COUNT && (
            <span>近 20 个交易日有效 <span className="num">{totals.twentyTradeDayCoverageCount} / {RECENT_TWENTY_TRADE_DAY_COUNT}</span> 天</span>
          )}
          {selected && !review
            ? <span>行情日 {selected.closePrice === null ? "—" : data?.tradeDate} · 成交额 {formatHolding(selected.amountYuan)} 亿元</span>
            : <span>{selected ? "基金" : "组合"}总份额 {formatHolding(reading?.totalShares ?? null)} 亿份</span>}
        </div>
      )}
    </section>
  );
}

function AmountCard({ label, amount }: { label: string; amount: number | null }) {
  const { text, className } = formatNetSubscription(amount);
  return (
    <dl className="major-etf-amount-card">
      <dt>{label}</dt>
      <dd className={`num ${className}`}>{text}</dd>
    </dl>
  );
}
