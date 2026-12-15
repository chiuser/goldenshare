import type { ReactNode } from "react";

import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import type { MajorEtfMonitorResponse } from "../api/majorEtfMonitorApi";
import { formatNetSubscription, RECENT_TRADE_DAY_COUNT, RECENT_TWENTY_TRADE_DAY_COUNT } from "../model/formatNetSubscription";
import type { visibleWindow } from "../model/majorEtfTimeline";
import { MajorEtfNetSubscriptionPlot } from "./MajorEtfNetSubscriptionPlot";

interface MajorEtfNetSubscriptionProps {
  data: MajorEtfMonitorResponse | null;
  view: ReturnType<typeof visibleWindow> | null;
  windowKey: string;
  children: ReactNode;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
  onRetry: () => void;
}

export function MajorEtfNetSubscription({ data, view, windowKey, selectedDate, onSelectDate, onRetry, children }: MajorEtfNetSubscriptionProps) {
  const subscription = data?.netSubscription;
  const latest = subscription?.latest;
  const shareDate = subscription?.shareTradeDate;
  const points = view?.subscription ?? [];
  const threeMonthStart = subscription?.threeMonthStartDate;
  const dailyAxisAmounts = view?.range && !view.range.showYear && threeMonthStart
    ? subscription.trend.filter(day => day.tradeDate >= threeMonthStart).map(day => yuanToYi(day.netSubscriptionAmountYuan ?? 0))
    : points.map(point => yuanToYi(point.day?.netSubscriptionAmountYuan ?? 0));
  const watchlistCount = data?.watchlistCount;

  return (
    <section className="major-etf-subscription" aria-label="净申购额（估算）">
      <header className="major-etf-subscription-header">
        <h3>净申购额（估算） · 亿元</h3>
        <span>份额数据日 <time className="num" dateTime={shareDate ?? undefined}>{shareDate ?? "—"}</time></span>
      </header>
      {subscription?.status === "unavailable" && (
        <div className="etf-state" role="alert">
          净申购额暂不可读取
          <button className="tab-btn" type="button" onClick={onRetry}>重试</button>
        </div>
      )}
      {subscription?.status === "empty" && <div className="etf-state" role="status">暂无可用的ETF份额数据</div>}
      {latest && watchlistCount !== undefined && (
        <>
          <div className="major-etf-subscription-summary" role="group" aria-label="最新份额数据摘要">
            <AmountCard label="当日" amount={latest.netSubscriptionAmountYuan} />
            <AmountCard label="近 5 个交易日累计" amount={latest.fiveTradeDayNetSubscriptionAmountYuan} />
            <AmountCard label="近 20 个交易日累计" amount={latest.twentyTradeDayNetSubscriptionAmountYuan} />
            <dl className="major-etf-coverage-card">
              <div><dt>净申购</dt><dd className="num up">{latest.subscriptionCount}</dd></div>
              <div><dt>净赎回</dt><dd className="num down">{latest.redemptionCount}</dd></div>
              <div><dt>持平</dt><dd className="num flat">{latest.unchangedCount}</dd></div>
              <div>
                <dt>金额覆盖</dt>
                <dd className={latest.amountCoverageCount < watchlistCount ? "num major-etf-incomplete-coverage" : "num"}>
                  {latest.amountCoverageCount} / {watchlistCount}
                </dd>
              </div>
            </dl>
          </div>
          {points.length > 0 && (
            <MajorEtfNetSubscriptionPlot key={windowKey} points={points} dailyAxisAmounts={dailyAxisAmounts}
              showYear={!!view?.showYear} watchlistCount={watchlistCount} selectedDate={selectedDate} onSelectDate={onSelectDate} />
          )}
        </>
      )}
      {children}
      {latest && watchlistCount !== undefined && (
        <div className="major-etf-subscription-note">
          <span>按份额变化和当日单位净值估算 · 份额变化覆盖 <span className="num">{latest.shareChangeCoverageCount} / {watchlistCount}</span></span>
          {latest.fiveTradeDayCoverageCount < RECENT_TRADE_DAY_COUNT && (
            <span>近 5 个交易日有效 <span className="num">{latest.fiveTradeDayCoverageCount} / {RECENT_TRADE_DAY_COUNT}</span> 天</span>
          )}
          {latest.twentyTradeDayCoverageCount < RECENT_TWENTY_TRADE_DAY_COUNT && (
            <span>近 20 个交易日有效 <span className="num">{latest.twentyTradeDayCoverageCount} / {RECENT_TWENTY_TRADE_DAY_COUNT}</span> 天</span>
          )}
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
