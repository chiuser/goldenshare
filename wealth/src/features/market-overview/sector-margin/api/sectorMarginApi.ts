import { wealthFetch } from "../../../../shared/api/wealthApiClient";

export type SectorMarginCategory = "industry" | "concept";

interface BoardRank {
  rank: number;
  boardCode: string;
  boardName: string;
}

export interface FinancingRank extends BoardRank {
  amountYuan: number;
}

export interface LendingRank extends BoardRank {
  shares: number;
}

interface ConceptLeader {
  leadingStockCode: string;
  leadingStockName: string | null;
}

export interface SectorMarginResponse {
  status: "ready" | "delayed" | "empty";
  targetTradeDate: string | null;
  dataTradeDate: string | null;
  industry: {
    financingBuy: FinancingRank[];
    securitiesLendingSell: LendingRank[];
  };
  concept: {
    financingBuy: (FinancingRank & ConceptLeader)[];
    securitiesLendingSell: (LendingRank & ConceptLeader)[];
  };
  requestId: string | null;
}

export async function fetchSectorMargin(signal: AbortSignal): Promise<SectorMarginResponse> {
  const response = await wealthFetch("/api/v1/wealth/market/sector-margin", { method: "GET", signal });
  if (!response.ok) throw new Error(`Sector margin request failed (${response.status})`);
  return await response.json() as SectorMarginResponse;
}
