import { useEffect, useState } from "react";

import { DataCenterPage } from "../../pages/data-center/DataCenterPage";
import { AnnouncementsPage } from "../../pages/data-center/AnnouncementsPage";
import { DataAuditPage } from "../../pages/data-center/DataAuditPage";
import { DATA_AUDIT_PATH } from "../../features/data-center/api/dataAuditApi";
import { useAuth } from "../../features/auth/model/AuthProvider";
import { LoginPage } from "../../features/auth/ui/LoginPage";
import { MarketOverviewPage } from "../../pages/market-overview/MarketOverviewPage";
import { useIndexDebugModule } from "../../pages/index-detail/useIndexDebugModule";
import { IndexDetailPage, type IndexDetailPageProps } from "../../pages/index-detail/IndexDetailPage";
import { StockDetailPage } from "../../pages/stock-detail/StockDetailPage";
import { WatchlistPage } from "../../pages/watchlist/WatchlistPage";
import { TradingAssistantPage } from "../../pages/trading-assistant/TradingAssistantPage";
import { EtfActivityPage } from "../../pages/wealth-exploration/EtfActivityPage";
import { MarketMarginPage } from "../../pages/wealth-exploration/MarketMarginPage";
import { SectorAnalysisPage } from "../../pages/wealth-exploration/SectorAnalysisPage";
import { TurnoverInsightPage } from "../../pages/wealth-exploration/TurnoverInsightPage";
import { WealthExplorationLandingPage } from "../../pages/wealth-exploration/WealthExplorationLandingPage";
import { WeeklyReviewPage } from "../../pages/wealth-exploration/WeeklyReviewPage";
import {
  addWealthRouteListener,
  buildSectorAnalysisDailyInsightPath,
  buildLoginPath,
  DEFAULT_WEALTH_PATH,
  isLoginPath,
  isWatchlistPath,
  navigateWealth,
  readRedirectPath,
  readWealthLocation,
  resolveWealthExplorationRoute,
  type WealthLocation,
} from "./routerState";

export function WealthRouter() {
  const auth = useAuth();
  const [location, setLocation] = useState<WealthLocation>(() => readWealthLocation());
  const currentPath = `${location.pathname}${location.search}`;

  useEffect(() => {
    const syncLocation = () => setLocation(readWealthLocation());
    const unsubscribe = addWealthRouteListener(syncLocation);
    // The initial login redirect can run before this listener is attached.
    syncLocation();
    return unsubscribe;
  }, []);

  if (isLoginPath(location.pathname)) {
    return (
      <LoginPage
        redirectPath={readRedirectPath(location.search)}
        onAuthenticated={(path) => navigateWealth(path || DEFAULT_WEALTH_PATH, { replace: true })}
      />
    );
  }

  if (auth.status === "unauthenticated") {
    return <AuthRedirect redirectPath={currentPath} />;
  }

  if (location.pathname === "/wealth/data-center") return <DataCenterPage />;
  if (location.pathname === "/wealth/data-center/announcements") return <AnnouncementsPage search={location.search} />;
  if (location.pathname === DATA_AUDIT_PATH) return <DataAuditPage key={location.search} search={location.search} />;

  if (isWatchlistPath(location.pathname)) return <WatchlistPage search={location.search} />;
  if (location.pathname === "/wealth/market/trading-assistant") return <TradingAssistantPage />;

  const stockDetailTsCode = parseStockDetailTsCode(location.pathname);
  if (stockDetailTsCode) {
    const params = new URLSearchParams(location.search);
    return (
      <StockDetailPage
        tsCode={stockDetailTsCode}
        tradeDate={params.get("tradeDate") ?? undefined}
        debug={params.get("debug") === "1" ? 1 : undefined}
      />
    );
  }

  const indexDetailTsCode = parseIndexDetailTsCode(location.pathname);
  if (indexDetailTsCode) {
    const props = { search: location.search, tsCode: indexDetailTsCode };
    return import.meta.env.DEV && new URLSearchParams(location.search).get("debug") === "1"
      ? <IndexDetailDebugEntry {...props} /> : <IndexDetailPage {...props} />;
  }

  const explorationRoute = resolveWealthExplorationRoute(location.pathname);
  if (explorationRoute.kind === "landing") return <WealthExplorationLandingPage search={location.search} />;
  if (explorationRoute.kind === "turnover-insight") return <TurnoverInsightPage search={location.search} />;
  if (explorationRoute.kind === "etf-activity") return <EtfActivityPage />;
  if (explorationRoute.kind === "market-margin") return <MarketMarginPage search={location.search} />;
  if (explorationRoute.kind === "weekly-review") return <WeeklyReviewPage />;
  if (explorationRoute.kind === "sector-analysis-redirect") {
    return <ExplorationRedirect search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-momentum") {
    return <SectorAnalysisPage method="momentum-ranking" search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-daily-insight") {
    return <SectorAnalysisPage method="daily-insight" search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-dual-momentum") {
    return <SectorAnalysisPage method="dual-momentum" search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-relative-rotation") {
    return <SectorAnalysisPage method="relative-rotation" search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-member-breadth") {
    return <SectorAnalysisPage method="member-breadth" search={location.search} />;
  }
  if (explorationRoute.kind === "sector-analysis-price-volume") {
    return <SectorAnalysisPage method="price-volume" search={location.search} />;
  }

  return <MarketOverviewPage search={location.search} />;
}

function parseStockDetailTsCode(pathname: string): string | null {
  const match = pathname.match(/^(?:\/wealth)?\/market\/stock\/([^/]+)$/);
  if (!match?.[1]) return null;
  return decodeURIComponent(match[1]);
}

function IndexDetailDebugEntry(props: IndexDetailPageProps) {
  const state = useIndexDebugModule(true);
  if (state.module) return <state.module.IndexDetailDebugPage {...props} />;
  return <div className="index-debug-module-status" role="status">
    {state.phase === "error" ? <>{state.errorMessage} · <button type="button" onClick={state.retry}>重试</button></>
      : "核验工具加载中"}
  </div>;
}

function parseIndexDetailTsCode(pathname: string): string | null {
  const match = pathname.match(/^(?:\/wealth)?\/market\/index\/([^/]+)$/);
  if (!match?.[1]) return null;
  return decodeURIComponent(match[1]);
}

function AuthRedirect({ redirectPath }: { redirectPath: string }) {
  useEffect(() => {
    navigateWealth(buildLoginPath(redirectPath), { replace: true });
  }, [redirectPath]);
  return <LoginPage redirectPath={redirectPath} onAuthenticated={(path) => navigateWealth(path || DEFAULT_WEALTH_PATH)} />;
}

function ExplorationRedirect({ search }: { search: string }) {
  useEffect(() => {
    navigateWealth(buildSectorAnalysisDailyInsightPath(search), { replace: true });
  }, [search]);
  return null;
}
