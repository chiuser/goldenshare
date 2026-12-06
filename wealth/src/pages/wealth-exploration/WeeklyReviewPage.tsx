import { buildIndexDetailPath, navigateWealth } from "../../app/routes/routerState";
import { WeeklyIndexTrendPanel } from "../../features/wealth-exploration/weekly-review/ui/WeeklyIndexTrendPanel";
import { WealthExplorationShell } from "./layout/WealthExplorationShell";
import "./wealth-exploration-page.css";

export function WeeklyReviewPage() {
  return (
    <WealthExplorationShell activeShortcutKey="weekly-review" currentPageLabel="每周复盘" showMarketContext={false}>
      {() => <WeeklyIndexTrendPanel onIndexSelect={(code) => navigateWealth(buildIndexDetailPath(code))} />}
    </WealthExplorationShell>
  );
}
