import { isMarketMarginEnabled } from "../../market-margin/model/marketMargin";
import type { ShortcutItem } from "../../../shared/ui/shortcut-bar/shortcutBarTypes";

export type ExplorationShortcutKey = "turnover-insight" | "sector-analysis" | "etf-activity" | "market-margin" | "weekly-review";

export const EXPLORATION_TURNOVER_PATH = "/wealth/exploration/turnover-insight";
export const EXPLORATION_ETF_ACTIVITY_PATH = "/wealth/exploration/etf-activity";
export const EXPLORATION_MARKET_MARGIN_PATH = "/wealth/exploration/market-margin";
export const EXPLORATION_WEEKLY_REVIEW_PATH = "/wealth/exploration/weekly-review";
export const EXPLORATION_SECTOR_DAILY_INSIGHT_PATH = "/wealth/exploration/sector-analysis/daily-insight";
export const EXPLORATION_SECTOR_MOMENTUM_PATH = "/wealth/exploration/sector-analysis/momentum-ranking";
export const EXPLORATION_SECTOR_DUAL_MOMENTUM_PATH = "/wealth/exploration/sector-analysis/dual-momentum";
export const EXPLORATION_SECTOR_RELATIVE_ROTATION_PATH = "/wealth/exploration/sector-analysis/relative-rotation";

const explorationShortcutItems: readonly ShortcutItem[] = [
  {
    key: "turnover-insight",
    path: EXPLORATION_TURNOVER_PATH,
    title: "成交额洞察",
    description: "查看全市场成交额、日内节奏与历史对比。",
  },
  {
    key: "sector-analysis",
    path: EXPLORATION_SECTOR_DAILY_INSIGHT_PATH,
    title: "板块分析",
    description: "查看每日行业事实、强弱变化与独立分析。",
  },
];

function isLocalDgBuild(): boolean {
  const mode = import.meta.env.MODE;
  return mode === "local-dg" || (mode === "development" && import.meta.env.DEV);
}

export const isEtfActivityEnabled = isLocalDgBuild;
export const isWeeklyReviewEnabled = isLocalDgBuild;

export function getExplorationShortcutItems(): readonly ShortcutItem[] {
  const shortcuts = [...explorationShortcutItems];
  if (isEtfActivityEnabled()) shortcuts.push({
    key: "etf-activity",
    path: EXPLORATION_ETF_ACTIVITY_PATH,
    title: "ETF 动态",
    description: "查看 ETF 成交额趋势与每日排行。",
  });
  if (isMarketMarginEnabled()) shortcuts.push({
    key: "market-margin",
    path: EXPLORATION_MARKET_MARGIN_PATH,
    title: "两融走势",
    description: "查看沪深两融日度与历史变化。",
  });
  if (isWeeklyReviewEnabled()) shortcuts.push({
    key: "weekly-review",
    path: EXPLORATION_WEEKLY_REVIEW_PATH,
    title: "每周复盘",
    description: "查看主要指数周涨跌与当周日线。",
  });
  return shortcuts;
}
