import { wealthFetch } from "../../../../shared/api/wealthApiClient";

export interface MajorEtfTrendPoint {
  tradeDate: string;
  amountYuan: number | null;
}

export type NetSubscriptionMissingReason = "shareUnavailable" | "navUnavailable" | "shareUnitChange";

export interface FundDay {
  fundSizeYuan: number | null;
  netSubscriptionMissingReason: NetSubscriptionMissingReason | null;
  tradeDate: string;
  totalShares: number | null;
  shareChange: number | null;
  netSubscriptionAmountYuan: number | null;
}

interface Periods {
  fiveTradeDayNetSubscriptionAmountYuan: number | null;
  twentyTradeDayNetSubscriptionAmountYuan: number | null;
}

export interface ShareDetail extends Periods {
  indexName: string;
  totalShares: number | null;
  shareChange: number | null;
  fundSizeYuan: number | null;
  trend: FundDay[];
}

export interface IndexGroup extends Periods {
  indexName: string;
  fundCount: number;
  netSubscriptionAmountYuan: number | null;
  totalShares: number | null;
  fundSizeYuan: number | null;
  fiveTradeDayCoverageCount: number;
  twentyTradeDayCoverageCount: number;
  turnoverTrend: MajorEtfTrendPoint[];
  trend: GroupDay[];
}

export interface Concentration {
  positiveCount: number;
  positiveAmountYuan: number;
  leadingIndexName: string | null;
  leadingAmountYuan: number | null;
  leadingSharePct: number | null;
  otherAmountYuan: number | null;
}

export interface MajorEtfQuote {
  shareDetail: ShareDetail | null;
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

export interface GroupDay extends NetSubscriptionDay {
  totalShares: number | null;
  fundSizeYuan: number | null;
  shareChange: number | null;
}

export interface NetSubscriptionTrendPoint extends GroupDay {
  concentration: NetSubscription["concentration"] | null;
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
  indexGroups: IndexGroup[];
  concentration: Partial<Record<keyof Periods | "netSubscriptionAmountYuan", Concentration | null>>;
  latest: (NetSubscriptionDay & {
    totalShares: number | null;
    fundSizeYuan: number | null;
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
