export const MAJOR_ETF_RANGES = [
  { value: "1m", label: "1 个月", start: "oneMonthStartDate", cumulative: "oneMonthCumulativeNetSubscriptionAmountYuan", showYear: false },
  { value: "3m", label: "3 个月", start: "threeMonthStartDate", cumulative: "threeMonthCumulativeNetSubscriptionAmountYuan", showYear: false },
  { value: "6m", label: "6 个月", start: "sixMonthStartDate", cumulative: "sixMonthCumulativeNetSubscriptionAmountYuan", showYear: true },
  { value: "1y", label: "1 年", start: "oneYearStartDate", cumulative: "oneYearCumulativeNetSubscriptionAmountYuan", showYear: true },
] as const;

export type MajorEtfRange = (typeof MAJOR_ETF_RANGES)[number];
