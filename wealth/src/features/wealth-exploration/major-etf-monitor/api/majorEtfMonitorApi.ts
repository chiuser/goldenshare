import { wealthFetch } from "../../../../shared/api/wealthApiClient";

export interface MajorEtfTrendPoint {
  tradeDate: string;
  amountYuan: number | null;
}

export type NetSubscriptionMissingReason = "shareUnavailable" | "navUnavailable" | "shareUnitChange";

export interface MajorEtfQuote {
  tsCode: string;
  name: string | null;
  closePrice: number | null;
  priceChangePct: number | null;
  amountYuan: number | null;
  netSubscriptionAmountYuan: number | null;
  netSubscriptionMissingReason: NetSubscriptionMissingReason | null;
}

export interface NetSubscriptionDay {
  tradeDate: string;
  netSubscriptionAmountYuan: number | null;
  amountCoverageCount: number;
  shareChangeCoverageCount: number;
  subscriptionCount: number;
  redemptionCount: number;
  unchangedCount: number;
}

export interface NetSubscriptionTrendPoint extends NetSubscriptionDay {
  oneMonthCumulativeNetSubscriptionAmountYuan: number | null;
  threeMonthCumulativeNetSubscriptionAmountYuan: number | null;
  sixMonthCumulativeNetSubscriptionAmountYuan: number | null;
  oneYearCumulativeNetSubscriptionAmountYuan: number | null;
}

interface MajorEtfWindowStarts {
  oneMonthStartDate: string | null;
  threeMonthStartDate: string | null;
  sixMonthStartDate: string | null;
  oneYearStartDate: string | null;
}

export interface NetSubscription extends MajorEtfWindowStarts {
  status: "ready" | "empty" | "unavailable";
  shareTradeDate: string | null;
  trend: NetSubscriptionTrendPoint[];
  latest: (NetSubscriptionDay & {
    fiveTradeDayNetSubscriptionAmountYuan: number | null;
    fiveTradeDayCoverageCount: number;
    twentyTradeDayNetSubscriptionAmountYuan: number | null;
    twentyTradeDayCoverageCount: number;
  }) | null;
}

export interface MajorEtfMonitorResponse extends MajorEtfWindowStarts {
  status: "ready" | "empty";
  tradeDate: string | null;
  watchlistCount: number;
  trend: MajorEtfTrendPoint[];
  quotes: MajorEtfQuote[];
  netSubscription: NetSubscription;
}

export async function fetchMajorEtfMonitor(signal: AbortSignal): Promise<MajorEtfMonitorResponse> {
  const response = await wealthFetch("/api/v1/wealth/market/major-etf-monitor", { method: "GET", signal });
  if (!response.ok) throw new Error(`Major ETF monitor request failed (${response.status})`);
  return await response.json() as MajorEtfMonitorResponse;
}
