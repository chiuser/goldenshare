import type { IndexDetailKlineResponseDto, IndexDetailPageInitResponseDto } from "../api/indexDetailApiTypes";

type DailyKlineResponse = Extract<IndexDetailKlineResponseDto, { period: "day" }>;

export function makePageInit(tsCode = "000001.SH"): IndexDetailPageInitResponseDto {
  return {
    pageContext: { market: "CN_A", tradeDate: "2026-07-31", prevTradeDate: "2026-07-30", isTradingDay: true, sessionStatus: "CLOSED", timezone: "Asia/Shanghai", generatedAt: "2026-07-31T16:00:00+08:00", source: "explicit" },
    asOfTradeDate: "2026-07-31",
    index: { tsCode, name: tsCode === "000001.SH" ? "上证指数" : "深证成指", market: "CN_A", category: "综合指数", publisher: "交易所", tags: ["主要指数"] },
    quote: { tradeDate: "2026-07-31", point: 3940.04, change: 39.69, changePct: 1.02, direction: "UP", open: 3943.82, high: 3967.59, low: 3938.63, preClose: 3900.35, vol: 542_000_000, volDisplay: "5.42万", amount: 117_000_000 },
    dailyBasic: { tradeDate: "2026-07-31", pe: 17.45, peTtm: 18.12, pb: 1.56, turnoverRate: 1.14, floatMv: 6_194_000_000_000, totalMv: 6_951_000_000_000 },
    constituentBreadth: { tradeDate: "2026-07-31", weightTradeDate: "2026-07-31", upCount: 1711, flatCount: 48, downCount: 593, totalConstituentCount: 2352, matchedCount: 2352, missingCount: 0, dataStatus: readyStatus() },
    chartDefaults: { defaultPeriod: "day", availablePeriods: ["day"], availableMainOverlays: tsCode === "000001.SH" ? ["MA", "BOLL", "TREND_CHANNEL"] : ["MA", "BOLL"], availableIndicatorTabs: ["VOL", "amount", "MA", "MACD", "KDJ", "BOLL"] },
    capabilities: { supportsTimeShare: false, supportsWeeklyMonthly: false, supportsMinute: false, minuteFrequencies: [], supportsTrendChannel: tsCode === "000001.SH", supportsNineTurn: true, nineTurnPeriods: ["day"], supportsTechnicalConclusion: false, supportsTradePlanEntry: true },
    dataStatus: readyStatus(), debugInfo: null,
  };
}

export function makeKline(tsCode = "000001.SH"): DailyKlineResponse {
  const pageInit = makePageInit(tsCode);
  return {
    pageContext: pageInit.pageContext, indexRef: { tsCode, name: pageInit.index.name }, period: "day",
    bars: ["2026-07-30", "2026-07-31"].map((tradeDate, index) => ({
      tradeDate, open: 3900 + index * 20, high: 3960 + index * 5, low: 3880 + index * 10, close: 3930 + index * 10, preClose: 3890 + index * 10, change: 40, changePct: 1.02, amplitude: 1.42, vol: 500_000_000, volDisplay: "5.00万", amount: 110_000_000,
      factors: { ma: { ma5: 3900, ma10: 3890, ma20: 3880, ma30: 3870, ma60: 3860, ma90: 3850, ma250: 3800 }, boll: { upper: 4000, middle: 3900, lower: 3800 }, macd: { dif: 1, dea: .5, macd: 1 }, kdj: { k: 60, d: 55, j: 70 }, ...(tsCode === "000001.SH" ? { trendChannel: { shortUpper: 3951 + index, shortLower: 3881 + index, longUpper: 3971 + index, longLower: 3861 + index } } : {}) },
    })),
    meta: { count: 2, limit: 300, startDate: null, endDate: "2026-07-31", nextEndDate: null }, dataStatus: readyStatus(), debugInfo: null,
    nineTurnMarkers: [], nineTurnDataStatus: { status: "READY", code: null, message: null,
      expectedEndDate: "2026-07-31", observedEndDate: "2026-07-31" },
  };
}

// The detail page requests 500 bars for every index.
export function makeOrdinaryKline(tsCode = "000001.SH"): DailyKlineResponse {
  const response = makeKline(tsCode);
  return { ...response, meta: { ...response.meta, limit: 500 } };
}

function readyStatus() { return { status: "READY" as const, expectedTradeDate: "2026-07-31", observedTradeDate: "2026-07-31" }; }
