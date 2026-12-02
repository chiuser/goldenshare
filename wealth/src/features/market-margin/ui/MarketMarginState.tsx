import { SkeletonBlock } from "../../../shared/ui/SkeletonBlock";
import type { MarketMarginResponse } from "../api/marketMarginApi";
import type { MarketMarginRequestState } from "../model/useMarketMargin";

export function MarketMarginDataDate({ data }: { data: MarketMarginResponse }) {
  const date = data.snapshot?.tradeDate;
  return (
    <span className="market-margin-meta" aria-label="两融数据日期">
      <span>数据日期 {date ? <time className="num" dateTime={date}>{date}</time> : "—"}</span>
      {!date ? <span className="market-margin-status">暂无完整日数据</span> : null}
      {data.status === "delayed" ? <span className="market-margin-status" role="status">上一交易日数据待更新</span> : null}
    </span>
  );
}

export function MarketMarginRequestFeedback({
  status, retry,
}: { status: Exclude<MarketMarginRequestState["status"], "loaded">; retry: () => void }) {
  if (status === "loading") {
    return <div role="status" aria-label="正在读取两融数据"><SkeletonBlock /></div>;
  }
  return (
    <div className="market-margin-request-error" role="alert">
      {status === "timeout" ? "两融数据读取超时，请重试" : "两融数据暂不可读取，请重试"}
      <button className="tab-btn" type="button" onClick={retry}>重试</button>
    </div>
  );
}
