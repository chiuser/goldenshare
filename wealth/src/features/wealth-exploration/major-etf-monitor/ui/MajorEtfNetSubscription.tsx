import { yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import type { NetSubscription } from "../api/majorEtfMonitorApi";
import { formatNetSubscription, MAJOR_ETF_COUNT, RECENT_TRADE_DAY_COUNT } from "../model/formatNetSubscription";
import { MajorEtfNetSubscriptionPlot } from "./MajorEtfNetSubscriptionPlot";

interface MajorEtfNetSubscriptionProps {
  data: NetSubscription | undefined;
  oneMonth: boolean;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
  onRetry: () => void;
}

export function MajorEtfNetSubscription({ data, oneMonth, selectedDate, onSelectDate, onRetry }: MajorEtfNetSubscriptionProps) {
  const latest = data?.latest;
  const shareDate = data?.shareTradeDate;
  const start = oneMonth ? data?.oneMonthStartDate : null;
  const points = start ? data?.trend.filter(({ tradeDate }) => tradeDate >= start) : data?.trend;
  const fullWindowAmounts = data?.trend.map(({ netSubscriptionAmountYuan }) => yuanToYi(netSubscriptionAmountYuan ?? 0)) ?? [];
  const daily = formatNetSubscription(latest?.netSubscriptionAmountYuan ?? null);
  const recent = formatNetSubscription(latest?.fiveTradeDayNetSubscriptionAmountYuan ?? null);

  return (
    <section className="major-etf-subscription" aria-label="净申购额（估算）">
      <header className="major-etf-subscription-header">
        <h3>净申购额（估算）</h3>
        <span>份额数据日 <time className="num" dateTime={shareDate ?? undefined}>{shareDate ?? "—"}</time></span>
      </header>
      {data?.status === "unavailable" && (
        <div className="etf-state" role="alert">
          净申购额暂不可读取
          <button className="tab-btn" type="button" onClick={onRetry}>重试</button>
        </div>
      )}
      {data?.status === "empty" && <div className="etf-state" role="status">暂无可用的ETF份额数据</div>}
      {latest && (
        <>
          <dl className="major-etf-subscription-summary" aria-label="最新份额数据摘要">
            <div><dt>当日（亿元）</dt><dd className={`num ${daily.className}`}>{daily.text}</dd></div>
            <div><dt>近 5 个交易日（亿元）</dt><dd className={`num ${recent.className}`}>{recent.text}</dd></div>
            <div><dt>净申购</dt><dd className="num up">{latest.subscriptionCount}</dd></div>
            <div><dt>净赎回</dt><dd className="num down">{latest.redemptionCount}</dd></div>
            <div><dt>持平</dt><dd className="num flat">{latest.unchangedCount}</dd></div>
            <div>
              <dt>金额覆盖</dt>
              <dd className={latest.amountCoverageCount < MAJOR_ETF_COUNT ? "num major-etf-incomplete-coverage" : "num"}>
                {latest.amountCoverageCount} / {MAJOR_ETF_COUNT}
              </dd>
            </div>
          </dl>
          {points && points.length > 0 && (
            <MajorEtfNetSubscriptionPlot points={points} fullWindowAmounts={fullWindowAmounts}
              selectedDate={selectedDate} onSelectDate={onSelectDate} />
          )}
          <div className="major-etf-subscription-note">
            <span>按份额变化和当日单位净值估算 · 份额变化覆盖 <span className="num">{latest.shareChangeCoverageCount} / {MAJOR_ETF_COUNT}</span></span>
            {latest.fiveTradeDayCoverageCount < RECENT_TRADE_DAY_COUNT && (
              <span>近 5 个交易日有效 <span className="num">{latest.fiveTradeDayCoverageCount} / {RECENT_TRADE_DAY_COUNT}</span> 天</span>
            )}
          </div>
        </>
      )}
    </section>
  );
}
