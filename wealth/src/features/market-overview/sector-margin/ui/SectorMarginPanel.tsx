import { useState, type MouseEvent } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { RangeSwitch } from "../../../../shared/ui/RangeSwitch";
import { SkeletonBlock } from "../../../../shared/ui/SkeletonBlock";
import type { FinancingRank, LendingRank, SectorMarginCategory, SectorMarginResponse } from "../api/sectorMarginApi";
import { formatSectorMarginValue } from "../model/sectorMarginFormat";
import { useSectorMargin } from "../model/useSectorMargin";
import "./sector-margin.css";

const categories = [{ value: "industry", label: "行业" }, { value: "concept", label: "概念" }];

type Rank = FinancingRank | LendingRank
  | SectorMarginResponse["concept"]["financingBuy"][number]
  | SectorMarginResponse["concept"]["securitiesLendingSell"][number];

interface StockNavigation {
  stockDetailHref: (code: string) => string;
  onStockSelect: (code: string) => void;
}

function Ranking({
  metric, category, rows, stockDetailHref, onStockSelect,
}: StockNavigation & {
  metric: "financingBuy" | "securitiesLendingSell";
  category: SectorMarginCategory;
  rows: readonly Rank[];
}) {
  const isFinancing = metric === "financingBuy";
  const isConcept = category === "concept";
  const title = isFinancing ? "融资买入额" : "融券卖出量";
  const unit = isFinancing ? "亿元" : "万股";
  const leaderLabel = isFinancing ? "买入第一" : "卖出第一";

  function openStock(event: MouseEvent<HTMLAnchorElement>, stockCode: string) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.defaultPrevented) {
      return;
    }
    event.preventDefault();
    onStockSelect(stockCode);
  }

  return (
    <div className={`sector-margin-list sector-margin-list--${category}`}>
      <h3>{title}</h3>
      <div className="sector-margin-table" role="table" aria-label={title}>
        <div className="sector-margin-head" role="rowgroup">
          <div className="sector-margin-row" role="row">
            <span className="sector-margin-rank" role="columnheader">名次</span>
            <span className="sector-margin-name" role="columnheader">
              {isConcept ? "概念" : "板块"}
              {isConcept && <span className="sector-margin-narrow-label"> / {leaderLabel}</span>}
            </span>
            {isConcept && <span className="sector-margin-leader-label" role="columnheader">{leaderLabel}</span>}
            <span className="sector-margin-value" role="columnheader">{unit}</span>
          </div>
        </div>
        {rows.length > 0 ? (
          <div className="sector-margin-scroll" role="rowgroup" tabIndex={0}>
            {rows.map((row) => (
              <div className="sector-margin-row" role="row" key={row.boardCode}>
                <span className="sector-margin-rank num" role="cell">{row.rank}</span>
                <span className="sector-margin-name" role="cell">{row.boardName}</span>
                {"leadingStockCode" in row && (
                  <span className="sector-margin-leader" role="cell" aria-label={row.leadingStockName ?? leaderLabel}>
                    {row.leadingStockName === null ? "—" : (
                      <a href={stockDetailHref(row.leadingStockCode)} onClick={(event) => openStock(event, row.leadingStockCode)}>
                        {row.leadingStockName}
                      </a>
                    )}
                  </span>
                )}
                <span className={`sector-margin-value sector-margin-value--${metric} num`} role="cell">
                  {formatSectorMarginValue("amountYuan" in row ? row.amountYuan : row.shares, unit)}
                </span>
              </div>
            ))}
          </div>
        ) : <div className="sector-margin-message" role="row"><span role="cell">当日无上榜板块</span></div>}
      </div>
    </div>
  );
}

export function SectorMarginPanel(navigation: StockNavigation) {
  const { state, retry } = useSectorMargin();
  const [category, setCategory] = useState<SectorMarginCategory>("industry");
  const { data } = state;
  const date = data?.dataTradeDate;
  const rankings = data?.status === "ready" || data?.status === "delayed" ? data[category] : null;

  return (
    <div className="sector-margin-slot">
      <Panel title="板块两融榜" className="sector-margin-panel" meta={date && (
        <span className="sector-margin-date">数据日期 <time className="num" dateTime={date}>{date}</time></span>
      )}>
        {state.status === "loading" && <div role="status" aria-label="正在读取板块两融数据"><SkeletonBlock /></div>}
        {(state.status === "error" || state.status === "timeout") && (
          <div className="sector-margin-message" role="alert">
            板块两融榜加载失败 <button className="tab-btn" type="button" onClick={retry}>重试</button>
          </div>
        )}
        {data?.status === "empty" && <div className="sector-margin-message" role="status">暂无板块两融数据</div>}
        {rankings && (
          <>
            <div className="sector-margin-toolbar">
              <RangeSwitch
                value={category} options={categories} ariaLabel="板块两融榜分类"
                onChange={(value) => setCategory(value as SectorMarginCategory)}
              />
              {data?.status === "delayed" && <span className="sector-margin-delayed" role="status">上一交易日数据待更新</span>}
            </div>
            <div className="sector-margin-lists" key={category}>
              <Ranking metric="financingBuy" category={category} rows={rankings.financingBuy} {...navigation} />
              <Ranking metric="securitiesLendingSell" category={category} rows={rankings.securitiesLendingSell} {...navigation} />
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
