import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  dataAuditApi, DC_CLASSIFICATION_RAW, DC_CLASSIFICATION_SILVER, type AuditBoardReview,
  type AuditBoardRun, type AuditDay, type AuditDetail, type AuditRow, type RevisionReport,
} from "../../features/data-center/api/dataAuditApi";
import { clientPolicy } from "../../features/data-center/api/clientPolicy";
import { DataCenterApiError } from "../../features/data-center/api/dataCenterApi";
import { DataAuditPage } from "./DataAuditPage";

vi.mock("./DataCenterShell", () => ({ DataCenterShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));

const DAY = "2026-11-20";
const RUN = "de893284-eabf-48db-a3d2-17f5ba637a8b";
const checked = "2026-11-21T00:12:00+08:00";
const reason = { code: "check_passed", message: "现有生产 Check 通过" };

function row(name: string, status: AuditRow["completeness"]["status"], update: AuditRow["update"]["status"]): AuditRow {
  return {
    dataset_name: name, layer: "raw",
    scope: { asset_key: name, business_date: DAY, partition_key: DAY, as_of_date: DAY, frequency: "日更", coverage_scope: "dataset" },
    update: { status: update, expected_date: DAY, deadline_at: null, published_at: checked, reason },
    completeness: { status, reason, checked_at: checked, components: [] },
  };
}

const ready: AuditDay = {
  state: "ready", business_date: DAY, summary_run_id: RUN, observed_at: checked, generated_at: checked,
  summary: { complete: 1, gap: 1, pending: 1, not_applicable: 0 },
  rows: [
    row("上交所交易日历", "complete", "updated"),
    row("ETF 日线行情", "gap", "updated"),
    row("股票日线九转", "pending", "overdue"),
  ],
};

const stockRows = ["raw_tushare_adj_factor", "silver_adj_factor"].map((key, i) => {
  const asset = row(key, "complete", "updated");
  return { ...asset, dataset_name: "复权因子", layer: i === 0 ? "raw" : "silver" };
});

// LLD §23.6. A single stock was corrected in both files and the separate recheck failed.
const counts = { different: 1, corrected: 1, review: 0, repair_failed: 0, recheck_pending: 1 };
const outcome = { raw: "changed", silver: "changed", file_status: "verified",
  latest_status: "unverified", failed_step: "recheck" } as const;
const checkedDay = { trade_date: "2026-11-18", planned_dates: ["2026-11-19"] };
const processed = "2026-11-20T10:00:00+08:00";
const revision: RevisionReport = {
  version: 1, business_date: DAY, observed_at: checked, status: "incomplete", totals: counts,
  last_attempt: { processing_date: DAY, planned_date: "2026-11-19", status: "FAILURE",
    at: processed, failed_step: "recheck" },
  current: [{ ...checkedDay, ...counts, ...outcome, last_processed_at: processed, reason: "recheck",
    retained: 0, processing_dates: [DAY], history: [{ ...outcome, processing_date: DAY, processed_at: processed,
      planned_dates: checkedDay.planned_dates, manual: false, confirmed: true }] }],
  pending: [{ ...checkedDay, first_seen: processed, last_processed_at: processed, count: 1,
    reasons: ["value"], next_steps: ["recheck"] }],
};

function stockDetail(index: number, report?: AuditDetail["adj_factor_revision"]): AuditDetail {
  const asset = stockRows[index];
  return { ...asset, adj_factor_revision: report, version: { target_version: null, inputs: [], rule_version: "v1" },
    completeness: { ...asset.completeness, expected_count: null, actual_count: null, missing_count: null,
      extra_count: null, evidence: [], samples: [], exceptions: [] } };
}

const stockDay: AuditDay = { ...ready, adj_factor_revision: revision, rows: stockRows,
  summary: { complete: 2, gap: 0, pending: 0, not_applicable: 0 } };

describe("local data audit", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(checked));
    vi.spyOn(HTMLDialogElement.prototype, "showModal").mockImplementation(function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("shows membership findings only on Silver and keeps the selected report for details", async () => {
    // §24.1. One suspect and the extra control. Only the control has a name change.
    const silver = { ...row("silver_dc_member", "complete", "updated"), layer: "silver", dataset_name: "东方财富板块成分" };
    const raw = row("raw_tushare_dc_member", "complete", "updated");
    const section = { business_date: DAY, previous_trade_date: "2026-11-19", observed_at: checked,
      checked_at: checked, status: "review" as const, reason: "成分差异或板块统计仍待核实",
      counts: { suspected: 1, planned: 2, compared: 2, failed: 0, unstarted: 0, changed: 1,
        unresolved: 0, excess: 0, requests: 2, retries: 0 } };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...stockDay, rows: [raw, silver], dc_member_review: section });
    const detail = vi.spyOn(dataAuditApi, "detail").mockResolvedValue({
      ...stockDetail(1), scope: silver.scope, dataset_name: silver.dataset_name,
      dc_member_review: { ...section, control: { available: true, local: { not_confirmed: 1, absent: 0 } },
        difference_count: 1,
        boards: [
          { code: "BK1050.DC", name: "昨日涨停_含一字", category: "概念板块", status: "changed", reasons: [],
            local_count: 1, reported: 1, source_count: 1, added: 0, removed: 0, renamed: 1, reason: null },
          { code: "BK0001.DC", name: "空板块", category: "行业板块", status: "both_empty", reasons: ["empty"],
            local_count: 0, reported: 0, source_count: 0, added: 0, removed: 0, renamed: 0, reason: null },
        ],
        samples: { excess: [], unstarted: [], differences: [{ code: "BK1050.DC", stock: "000001.SZ",
          change: "renamed", local_name: "原名", source_name: "新名" }] },
      },
    });
    render(<DataAuditPage />);
    const table = within(await screen.findByRole("table"));
    expect(table.getAllByText("成分复查 · 待核实")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "已确认齐备 2" })).toBeInTheDocument();
    fireEvent.click(table.getByRole("button", { name: "查看东方财富板块成分" }));
    const panel = within(await screen.findByRole("region", { name: "东方财富板块成分复查" }));
    expect(panel.getByText(/对照板块 昨日涨停_含一字.*名称不同 原名 → 新名/)).toBeInTheDocument();
    expect(panel.getByText(/本地名单中未确认封板 1 只/)).toBeInTheDocument();
    fireEvent.click(panel.getByText(/逐板块核对结果/));
    expect(panel.getByText(/两侧均为空/)).toBeVisible();
    expect(detail).toHaveBeenCalledWith(DAY, "silver_dc_member", RUN, expect.any(AbortSignal));
  });

  it.each(["waiting", "checked", "incomplete"] as const)("keeps %s separate from delivery", async (status) => {
    const label = { waiting: "等待复查", checked: "已复查", incomplete: "复查未完成" }[status];
    const reason = status === "checked" ? "本地未发现疑点，未回源" : "未取得结果";
    const counts = status === "checked" ? { suspected: 0, planned: 0, compared: 0, failed: 0, unstarted: 0,
      changed: 0, unresolved: 0, excess: 0, requests: 0, retries: 0 } : null;
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [row("silver_dc_member", "complete", "updated")],
      dc_member_review: { business_date: DAY, previous_trade_date: "2026-11-19", status, reason,
        observed_at: checked, checked_at: null, counts } });
    render(<DataAuditPage />);
    expect(await screen.findByText(`成分复查 · ${label}`)).toBeInTheDocument();
    expect(screen.getByText(reason)).toBeInTheDocument();
  });

  it("keeps historical revision counts off the daily metrics and shows each layer on the pinned version", async () => {
    const day = vi.spyOn(dataAuditApi, "day").mockResolvedValue(stockDay);
    const detail = vi.spyOn(dataAuditApi, "detail")
      .mockResolvedValueOnce(stockDetail(0, revision)).mockResolvedValueOnce(stockDetail(1, revision));
    render(<DataAuditPage />);
    const table = within(await screen.findByRole("table"));
    expect(table.getAllByRole("row")).toHaveLength(3);
    expect(table.getAllByText("差异 1 只 · 自动修正 1 只")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "待人工确认 0" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "已确认齐备 2" })).toBeInTheDocument();
    for (const [i, layer] of ["Raw", "Silver"].entries()) {
      fireEvent.click(table.getAllByRole("button", { name: "查看复权因子" })[i]);
      const panel = within(await screen.findByRole("region", { name: "股票复权因子历史复查" }));
      expect(panel.getByText(`历史复查 · ${layer}`)).toBeInTheDocument();
      expect(panel.getByText("本次核对")).toBeInTheDocument();
      expect(panel.getByText("文件已修正")).toBeInTheDocument();
      expect(panel.getByText("最新源值未核实")).toBeInTheDocument();
      expect(panel.getByText("Raw 已修正 · Silver 已修正")).toBeInTheDocument();
      expect(panel.getByText("仍待处理")).toBeInTheDocument();
      expect(panel.getByText("下一步 · 补复验")).toBeInTheDocument();
      expect(panel.getAllByText("原交易日 2026-11-18")).toHaveLength(2);
      expect(detail).toHaveBeenLastCalledWith(DAY, stockRows[i].scope.asset_key, RUN, expect.any(AbortSignal));
      fireEvent.click(screen.getByRole("button", { name: "关闭" }));
    }
    expect(day).toHaveBeenCalledTimes(1);
    expect(detail).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole("button", { name: "待人工确认 0" }));
    expect(screen.getByText("没有符合筛选条件的数据集")).toBeInTheDocument();
  });

  it("reports a retained stock without presenting a manual decision as a new comparison", async () => {
    // Isolated DG manual retention result, test_missing_stock_manual_retention_and_replay.
    const totals = { ...counts, different: null, corrected: 0, recheck_pending: 0 };
    const manual = { raw: "not_started", silver: "not_started", file_status: "not_requested",
      latest_status: "not_requested", failed_step: null } as const;
    const report: RevisionReport = {
      ...revision, status: "not_enabled", pending: [], totals,
      last_attempt: { processing_date: DAY, planned_date: "2026-11-19", status: "SUCCESS", failed_step: null, at: processed },
      current: [{ ...checkedDay, ...manual, ...totals, processing_dates: [DAY], last_processed_at: processed,
        retained: 1, reason: null, history: [{ ...manual, processing_date: DAY, processed_at: processed,
          planned_dates: checkedDay.planned_dates, manual: true, confirmed: true }] }],
    };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...stockDay, adj_factor_revision: report });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue(stockDetail(0, report));
    render(<DataAuditPage />);
    expect(await screen.findAllByText("仅登记人工决定，未重新比较")).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "查看复权因子" })[0]);
    const panel = within(await screen.findByRole("region", { name: "股票复权因子历史复查" }));
    expect(panel.getByText("已核定保留 1只，未计入自动修正。")).toBeInTheDocument();
    expect(panel.getByLabelText("股票数")).toHaveTextContent("自动修正0 只");
    expect(panel.queryByText("与最新源值一致")).toBeNull();
  });

  it("keeps previously retained stocks separate from the outstanding stocks on a later day", async () => {
    // Same split as the DG ten-stock retention case. No new comparison on this reporting day.
    const report: RevisionReport = { ...revision, status: "not_enabled", current: [], last_attempt: null,
      totals: { different: null, corrected: null, review: null, repair_failed: null, recheck_pending: null },
      pending: [{ ...checkedDay, count: 5, retained: 5, review: 5, repair_failed: 0, recheck_pending: 0,
        reasons: ["source_missing"], next_steps: ["review"], first_seen: "2026-11-19T10:00:00+08:00",
        last_processed_at: "2026-11-19T13:00:00+08:00" }],
    };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...stockDay, adj_factor_revision: report });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue(stockDetail(1, report));
    render(<DataAuditPage />);
    fireEvent.click((await screen.findAllByRole("button", { name: "查看复权因子" }))[1]);
    const panel = within(await screen.findByRole("region", { name: "股票复权因子历史复查" }));
    expect(panel.getByText("暂无本次核对记录")).toBeInTheDocument();
    expect(panel.getByText("待处理 5只 · 源端少返回")).toBeInTheDocument();
    expect(panel.getByText("已核定保留 5只")).toBeInTheDocument();
    expect(panel.getByText("待人工核实 5 只")).toBeInTheDocument();
    expect(panel.getByText("下一步 · 人工核实")).toBeInTheDocument();
    expect(panel.queryByText(/待处理 10/)).toBeNull();
  });

  it("distinguishes an old report from unavailable evidence and never attaches it to ETF factors", async () => {
    const old = { ...stockDay, adj_factor_revision: undefined, rows: [...stockRows, row("silver_etf_adj_factor", "complete", "updated")] };
    vi.spyOn(dataAuditApi, "day").mockResolvedValueOnce(old)
      .mockResolvedValueOnce({ ...old, adj_factor_revision: { status: "unavailable" } });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValueOnce(stockDetail(0));
    render(<DataAuditPage />);
    expect(await screen.findAllByText("未提供历史复查结果")).toHaveLength(2);
    fireEvent.click(screen.getAllByRole("button", { name: "查看复权因子" })[0]);
    expect(await screen.findByText("股票复权因子 · Raw · 未提供历史复查结果")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "关闭" }));
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    expect(await screen.findAllByText("复查结果无法核实")).toHaveLength(2);
    expect(screen.queryByText(/差异 0/)).toBeNull();
  });

  it("shows the planned date of a missed check without inferring that no issues remain", async () => {
    const unknown = { different: null, corrected: null, review: null, repair_failed: null, recheck_pending: null };
    const report: RevisionReport = { ...revision, status: "not_run", last_attempt: null, pending: [], totals: unknown,
      current: [{ ...unknown, trade_date: null, planned_dates: [DAY], failed_step: "not_run", reason: "not_run" }] };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...stockDay, adj_factor_revision: report });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue(stockDetail(0, report));
    render(<DataAuditPage />);
    fireEvent.click((await screen.findAllByRole("button", { name: "查看复权因子" }))[0]);
    const panel = within(await screen.findByRole("region", { name: "股票复权因子历史复查" }));
    expect(panel.getByRole("heading", { level: 3 })).toHaveTextContent("应查未运行");
    expect(panel.getByText(`计划日 ${DAY}`)).toBeInTheDocument();
    expect(panel.getByText("待办情况未核实")).toBeInTheDocument();
    expect(panel.queryByText("暂无待办")).toBeNull();
  });

  it("orders target days, preserves unknown counts and lists an unconfirmed target by plan date", async () => {
    const unknown = { different: null, corrected: null, review: null, repair_failed: null, recheck_pending: null };
    const report = { ...revision, totals: unknown, current: [
      { ...unknown, trade_date: null, planned_dates: [DAY], failed_step: "calendar", reason: "calendar" },
      { ...revision.current[0], trade_date: "2026-11-03" }, revision.current[0],
    ] };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...stockDay, adj_factor_revision: report });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue(stockDetail(0, report));
    render(<DataAuditPage search={`?date=${DAY}&view=asset&asset_key=raw_tushare_adj_factor`} />);
    const panel = within(await screen.findByRole("region", { name: "股票复权因子历史复查" }));
    expect(panel.getAllByRole("heading", { level: 5 }).slice(0, 3).map((h) => h.firstChild?.textContent))
      .toEqual(["原交易日 2026-11-18", "原交易日 2026-11-03", "原交易日待确认"]);
    expect(panel.getByText(`计划日 ${DAY}`)).toBeInTheDocument();
    expect(panel.getByText("未能确认交易日历")).toBeInTheDocument();
    expect(panel.getByLabelText("股票日期数")).toHaveTextContent("差异未知");
  });

  it("discards a late detail after a same-day version change and after switching dates", async () => {
    let resolveOld!: (value: AuditDetail) => void;
    vi.spyOn(dataAuditApi, "day").mockResolvedValueOnce(stockDay)
      .mockResolvedValueOnce({ ...stockDay, summary_run_id: "new-run", adj_factor_revision: undefined })
      .mockResolvedValueOnce({ ...ready, business_date: "2026-11-19" });
    const detail = vi.spyOn(dataAuditApi, "detail")
      .mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve; }))
      .mockResolvedValueOnce(stockDetail(1));
    render(<DataAuditPage />);
    fireEvent.click((await screen.findAllByRole("button", { name: "查看复权因子" }))[0]);
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    await screen.findAllByText("未提供历史复查结果");
    fireEvent.click(screen.getAllByRole("button", { name: "查看复权因子" })[1]);
    expect(await screen.findByText("股票复权因子 · Silver · 未提供历史复查结果")).toBeInTheDocument();
    await act(async () => resolveOld(stockDetail(0, revision)));
    expect(detail.mock.calls[0][3].aborted).toBe(true);
    expect(detail.mock.calls[1][2]).toBe("new-run");
    expect(screen.queryByText("文件已修正")).toBeNull();
    fireEvent.change(screen.getByLabelText("业务日期"), { target: { value: "2026-11-19" } });
    await screen.findByText("ETF 日线行情");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("filters independently, resets the update filter from the summary, and pins details", async () => {
    vi.spyOn(dataAuditApi, "day").mockResolvedValue(ready);
    const detail = vi.spyOn(dataAuditApi, "detail").mockResolvedValue({
      ...ready.rows[1],
      version: { target_version: "article-version", inputs: [], rule_version: "test-rule" },
      completeness: {
        ...ready.rows[1].completeness, expected_count: 23, actual_count: 22,
        missing_count: 1, extra_count: 0, evidence: [], samples: [], exceptions: [],
      },
    });
    render(<DataAuditPage />);
    const table = await screen.findByRole("table");
    fireEvent.change(screen.getByLabelText("更新状态"), { target: { value: "overdue" } });
    expect(within(table).queryByText("ETF 日线行情")).toBeNull();
    fireEvent.change(screen.getByLabelText("齐备状态"), { target: { value: "gap" } });
    expect(screen.getByText("没有符合筛选条件的数据集")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "已确认缺口 1" }));
    expect(screen.getByLabelText("更新状态")).toHaveValue("");
    expect(screen.getByLabelText("业务日期")).toHaveValue(DAY);
    expect(screen.getByText("ETF 日线行情")).toBeInTheDocument();
    expect(screen.queryByText("股票日线九转")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "查看ETF 日线行情" }));
    expect(await screen.findByText("article-version")).toBeInTheDocument();
    expect(detail).toHaveBeenCalledWith(DAY, "ETF 日线行情", RUN, expect.any(AbortSignal));
    expect(screen.queryByRole("button", { name: "独立审计" })).toBeNull();
  });

  it("opens a linked asset on the report's version and returns to the same business day", async () => {
    const day = vi.spyOn(dataAuditApi, "day").mockResolvedValue(ready);
    const detail = vi.spyOn(dataAuditApi, "detail").mockResolvedValue({
      ...ready.rows[1], version: { target_version: "linked-version", inputs: [], rule_version: "test-rule" },
      completeness: { ...ready.rows[1].completeness, expected_count: 23, actual_count: 22,
        missing_count: 1, extra_count: 0, evidence: [], samples: [], exceptions: [] },
    });
    render(<DataAuditPage search={`?date=${DAY}&view=asset&asset_key=${encodeURIComponent("ETF 日线行情")}`} />);
    expect(await screen.findByText("linked-version")).toBeInTheDocument();
    expect(day).toHaveBeenCalledWith(DAY, expect.any(AbortSignal));
    expect(detail).toHaveBeenCalledWith(DAY, "ETF 日线行情", RUN, expect.any(AbortSignal));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "关闭" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByLabelText("业务日期")).toHaveValue(DAY);
  });

  it.each(["resolved", "partial"] as const)("keeps the original mapping evidence when %s", async (status) => {
    // Daily audit LLD §31. Exercise a two-code subset of the 18 December snapshot.
    const closed = status === "resolved";
    const codes = ["BK1683.DC", "BK1771.DC"];
    const resolved = closed ? codes : codes.slice(0, 1);
    const historical = "当日有 2 个代码未分类";
    const message = closed ? "已全部解决" : "仍待分类 BK1771.DC";
    const mapping = row("silver_dc_concept_classification", "pending", "not_required");
    mapping.dataset_name = "概念板块分类映射";
    mapping.completeness.reason = { code: "manual_review", message: historical };
    mapping.mapping_follow_up = {
      status, message, resolved_codes: resolved, remaining_codes: closed ? [] : codes.slice(1),
      releases: [{ version: "eastmoney_dc_concept_classification.cn_a.v3", published_at: checked,
        checked_at: checked, run_id: RUN, publication_id: 9101681, check_id: 2156072, codes: resolved }],
    };
    const read = vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [...ready.rows, mapping],
      summary: { complete: 1, gap: 1, pending: 2, not_applicable: 0 } });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue({ ...stockDetail(1), ...mapping,
      completeness: { ...stockDetail(1).completeness, ...mapping.completeness, expected_count: 2,
        actual_count: 0, missing_count: 2, extra_count: 0, samples: codes.map((ts_code) => ({ ts_code })) } });
    render(<DataAuditPage search={`?date=${DAY}&view=issues`} />);
    const table = within(await screen.findByRole("table"));
    expect(screen.getByRole("button", { name: "已确认齐备 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "待系统核验 1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: closed ? "待人工确认 0" : "待人工确认 1" })).toBeInTheDocument();
    if (closed) {
      expect(table.queryByText(mapping.dataset_name)).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: "后续已解决 1" }));
      expect(table.queryByText("ETF 日线行情")).toBeNull();
    }
    expect(table.getByText(message)).toBeInTheDocument();
    fireEvent.click(table.getByRole("button", { name: "查看概念板块分类映射" }));
    const dialog = within(await screen.findByRole("dialog"));
    const current = closed ? "后续已解决" : "待人工确认";
    expect(await dialog.findByText(`${current} · ${historical}`)).toBeInTheDocument();
    if (closed) expect(dialog.queryByText(/待人工确认/)).toBeNull();
    expect(dialog.getByText(message)).toBeInTheDocument();
    expect(dialog.getByText("应有 / 实际").nextElementSibling).toHaveTextContent("2 / 0");
    expect(dialog.getByText("缺少 / 多出").nextElementSibling).toHaveTextContent("2 / 0");
    expect(dialog.getByText(/差异样本.*BK1683.DC.*BK1771.DC/)).toBeInTheDocument();
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("does not carry the resolved filter to a date with no follow-up", async () => {
    const mapping = row("silver_dc_concept_classification", "pending", "not_required");
    mapping.completeness.reason = { code: "manual_review", message: "当日待确认" };
    const manual = row("其他待确认项", "pending", "updated");
    manual.completeness.reason = mapping.completeness.reason;
    const follow = { status: "resolved" as const, message: "已全部解决", resolved_codes: ["BK1683.DC"],
      remaining_codes: [], releases: [] };
    vi.spyOn(dataAuditApi, "day").mockResolvedValueOnce({ ...ready,
      rows: [{ ...mapping, mapping_follow_up: follow }, manual],
      summary: { complete: 0, gap: 0, pending: 2, not_applicable: 0 },
    }).mockResolvedValue({ ...ready, business_date: "2026-11-19" });
    render(<DataAuditPage />);
    expect(await screen.findByRole("button", { name: "待人工确认 1" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "后续已解决 1" }));
    expect(screen.queryByText("其他待确认项")).toBeNull();
    fireEvent.change(screen.getByLabelText("业务日期"), { target: { value: "2026-11-19" } });
    expect(await screen.findByText("ETF 日线行情")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /后续已解决/ })).toBeNull();
  });

  it("opens only current operational issues and permits returning to the full report", async () => {
    const waiting = row("股票分钟前复权", "pending", "updated");
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [...ready.rows, waiting] });
    render(<DataAuditPage search={`?date=${DAY}&view=issues`} />);
    const table = within(await screen.findByRole("table"));
    expect(table.getByText("ETF 日线行情")).toBeInTheDocument();
    expect(table.getByText("股票日线九转")).toBeInTheDocument();
    expect(table.queryByText("上交所交易日历")).toBeNull();
    expect(table.queryByText("股票分钟前复权")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "查看完整日报" }));
    expect(table.getByText("上交所交易日历")).toBeInTheDocument();
  });

  it("opens the Raw board confirmation for a linked manual-review issue", async () => {
    const manual = boardRow(DC_CLASSIFICATION_RAW, "raw");
    manual.completeness.components[0].reason = { code: "manual_review", message: "名单有增减" };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [manual], can_operate: true });
    const board = vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    render(<DataAuditPage search={`?date=${DAY}&view=asset&asset_key=${DC_CLASSIFICATION_RAW}`} />);
    expect(await screen.findByRole("dialog", { name: "东方财富概念板块名单核查" })).toBeInTheDocument();
    await waitFor(() => expect(board).toHaveBeenCalledWith(DAY, DC_CLASSIFICATION_RAW, expect.any(AbortSignal)));
  });

  it("keeps the business date and distinguishes a queued run from an unreadable report", async () => {
    const day = vi.spyOn(dataAuditApi, "day");
    const run = vi.spyOn(dataAuditApi, "summaryRun").mockResolvedValueOnce({
      business_date: DAY, state: "not_generated", summary_run_id: null, generated_at: null,
      latest_run: { run_id: RUN, status: "QUEUED", started_at: null, finished_at: null },
    }).mockResolvedValueOnce({
      business_date: DAY, state: "unavailable", latest_run: null, summary_run_id: null, generated_at: null,
    });
    render(<DataAuditPage search={`?date=${DAY}&view=run`} />);
    expect(await screen.findByText("最近运行 · 排队中")).toBeInTheDocument();
    expect(run).toHaveBeenCalledWith(DAY, expect.any(AbortSignal));
    expect(day).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    expect(await screen.findByText("暂时无法核实该日日报。")).toBeInTheDocument();
    expect(screen.getByLabelText("业务日期")).toHaveValue(DAY);
  });

  it("explains an inapplicable asset and rejects an impossible date", async () => {
    const day = vi.spyOn(dataAuditApi, "day").mockResolvedValue(ready);
    const detail = vi.spyOn(dataAuditApi, "detail");
    const { unmount } = render(<DataAuditPage search={`?date=${DAY}&view=asset&asset_key=retired`} />);
    expect(await screen.findByText("所选日没有该数据集的适用条目。")).toBeInTheDocument();
    expect(detail).not.toHaveBeenCalled();
    unmount();
    render(<DataAuditPage search="?date=2026-11-31&view=run" />);
    expect(await screen.findByText("通知链接参数无效，已打开默认审计视图。")).toBeInTheDocument();
    expect(day).toHaveBeenLastCalledWith(DAY, expect.any(AbortSignal));
  });

  it("retains same-day results while offline and discards stale responses after a date change", async () => {
    const offline = { ...ready, state: "unavailable" as const, summary_run_id: null, rows: [] };
    let finishOld!: (value: AuditDay) => void;
    const oldRequest = new Promise<AuditDay>((resolve) => { finishOld = resolve; });
    const api = vi.spyOn(dataAuditApi, "day").mockResolvedValueOnce(ready)
      .mockResolvedValueOnce(offline).mockReturnValueOnce(oldRequest)
      .mockResolvedValueOnce({ ...offline, business_date: "2026-11-19", state: "not_generated" });
    render(<DataAuditPage />);
    await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("当前显示");
    expect(screen.getByRole("table")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    const oldSignal = api.mock.calls[2][1];
    fireEvent.change(screen.getByLabelText("业务日期"), { target: { value: "2026-11-19" } });
    expect(oldSignal.aborted).toBe(true);
    expect(await screen.findByText("所选日尚未生成每日总结")).toBeInTheDocument();
    await act(async () => finishOld(ready));
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("counts only explicit manual reviews and keeps waiting for production separate", async () => {
    const system = row("股票分钟前复权", "pending", "updated");
    system.completeness.reason = { code: "upstream_pending", message: "等待股票分钟线 Check" };
    const manual = boardRow(DC_CLASSIFICATION_RAW, "raw");
    manual.completeness.components[0].reason = { code: "manual_review", message: "名单有增减" };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({
      ...ready,
      summary: { complete: 1, gap: 0, pending: 2, not_applicable: 0 },
      rows: [ready.rows[0], system, manual],
    });
    render(<DataAuditPage />);
    const table = await screen.findByRole("table");
    fireEvent.click(screen.getByRole("button", { name: "待人工确认 1" }));
    expect(screen.getByLabelText("齐备状态")).toHaveValue("pending");
    expect(within(table).getByText("东方财富概念板块")).toBeInTheDocument();
    expect(within(table).queryByText("股票分钟前复权")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "待系统核验 1" }));
    expect(screen.getByLabelText("齐备状态")).toHaveValue("system_pending");
    expect(within(table).getByText("股票分钟前复权")).toBeInTheDocument();
    expect(within(table).getByText("已更新")).toBeInTheDocument();
    expect(within(table).getByText("等待股票分钟线 Check")).toBeInTheDocument();
    expect(within(table).queryByText("东方财富板块分类")).toBeNull();
  });

  it("shows the same coverage check once and retains separate records and input versions", async () => {
    const fund = row("ETF 日线 Silver", "pending", "updated");
    const check = { type: "check", run_id: RUN, record_id: 2156635, check_name: "基金覆盖检查" };
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [fund] });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue({
      ...fund,
      version: { target_version: "silver", rule_version: "v1",
        inputs: ["first", "second"].map((target_version) => ({
          asset_key: "基金全日停牌事实", target_version, scope: fund.scope,
        })) },
      completeness: { ...fund.completeness, expected_count: 2136, actual_count: 2079,
        missing_count: 0, extra_count: 0, samples: [], exceptions: [],
        evidence: [check, { ...check }, { ...check, record_id: 2156636, check_name: "一致性检查" },
          { type: "materialization", record_id: 2156635, run_id: RUN }] },
    });
    render(<DataAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "查看ETF 日线 Silver" }));
    expect(await screen.findByRole("link", { name: "一致性检查" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "基金覆盖检查" })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "DG 产出记录" })).toBeInTheDocument();
    expect(screen.getAllByText(/基金全日停牌事实 · /)).toHaveLength(2);
  });

  it("shows the DG independent audit evidence in the existing result detail", async () => {
    const minute = row("通用指数 1 分钟 Raw", "complete", "updated");
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({ ...ready, rows: [minute] });
    vi.spyOn(dataAuditApi, "detail").mockResolvedValue({
      ...minute,
      version: { target_version: "minute-version", inputs: [], rule_version: "index_mins_time_keys_v1" },
      completeness: {
        ...minute.completeness, expected_count: 241, actual_count: 241, missing_count: 0, extra_count: 0,
        evidence: [{ type: "independent_audit", run_id: RUN, record_id: 10 }],
        samples: [], exceptions: [],
      },
    });
    render(<DataAuditPage />);
    fireEvent.click(await screen.findByRole("button", { name: "查看通用指数 1 分钟 Raw" }));
    expect(await screen.findByRole("link", { name: "DG 独立审计记录" })).toHaveAttribute(
      "href", `http://127.0.0.1:3000/runs/${RUN}`,
    );
    expect(screen.queryByRole("button", { name: "独立审计" })).toBeNull();
  });
});

const rawClassification = boardRow(DC_CLASSIFICATION_RAW, "raw");
const silverClassification = boardRow(DC_CLASSIFICATION_SILVER, "silver");
const reference = { business_date: "2026-11-19", version: "standard-reference", boards: [
  { category: "概念板块", code: "BK001.DC", name: "减少示例" },
  { category: "行业板块", code: "BK003.DC", name: "行业示例" },
] };
const candidate = { category: "概念板块", code: "BK002.DC", name: "新增示例" };
const review: AuditBoardReview = {
  business_date: DAY, review_version: "review-01", raw_run_id: RUN, state: "pending", reason: "manual_review",
  can_confirm: true, reference, current: [candidate, reference.boards[1]], added: [candidate],
  removed: [reference.boards[0]], standard: null, recheck: null,
};

function boardRow(key: string, layer: string): AuditRow {
  const base = row("东方财富板块分类", "pending", "updated");
  return { ...base, layer, scope: { ...base.scope, asset_key: key }, completeness: {
    ...base.completeness, components: [{ name: "东方财富概念板块", status: "pending", reason }],
  } };
}

async function openBoard(layer: "Raw" | "Silver" = "Raw") {
  await screen.findByRole("table");
  const button = screen.getAllByRole("button", { name: "查看东方财富概念板块" })[layer === "Raw" ? 0 : 1];
  fireEvent.click(button);
  return screen.findByRole("dialog", { name: "东方财富概念板块名单核查" });
}

describe("东方财富概念板块名单核查", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(checked));
    vi.spyOn(dataAuditApi, "day").mockResolvedValue({
      ...ready, can_operate: true, rows: [rawClassification, silverClassification],
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("loads the selected Silver board standard and exposes read-only reference and differences", async () => {
    const read = vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue({ ...review, can_confirm: false });
    render(<DataAuditPage />);
    const dialog = within(await openBoard("Silver"));
    expect(await dialog.findByText("新增示例")).toBeInTheDocument();
    expect(read).toHaveBeenCalledWith(DAY, DC_CLASSIFICATION_SILVER, expect.any(AbortSignal));
    expect(dialog.queryByRole("button", { name: "核查 Tushare" })).not.toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: "确认并生成标准集" })).not.toBeInTheDocument();
    fireEvent.click(dialog.getByRole("button", { name: "查看参照标准集" }));
    expect(dialog.getByRole("heading", { name: "参照标准集 · 2026-11-19" })).toBeInTheDocument();
    expect(dialog.getByText("减少示例")).toBeInTheDocument();
    expect(dialog.queryByText("行业示例")).not.toBeInTheDocument();
  });

  it("shows industry and region changes for confirmation when the concept list is unchanged", async () => {
    const industry = reference.boards[1];
    const region = { category: "地域板块", code: "BK004.DC", name: "地域示例" };
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue({
      ...review, current: [reference.boards[0], region], added: [region], removed: [industry],
    });
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    expect(await dialog.findByRole("row", { name: "地域板块 BK004.DC 地域示例 新增" })).toBeInTheDocument();
    expect(dialog.getByRole("row", { name: "行业板块 BK003.DC 行业示例 减少" })).toBeInTheDocument();
    expect(dialog.getByText("无概念板块增减")).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: "核查 Tushare" })).toBeDisabled();
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeEnabled();
  });

  it("hides write actions without admin permission and shows a missing reference distinctly", async () => {
    vi.mocked(dataAuditApi.day).mockResolvedValue({ ...ready, can_operate: false, rows: [rawClassification] });
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue({
      ...review, review_version: null, state: "reference_missing", can_confirm: false, reference: null,
    });
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    expect(await dialog.findByText("参照标准集缺失")).toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: "核查 Tushare" })).not.toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: "确认并生成标准集" })).not.toBeInTheDocument();
  });

  it("locks all exit and action paths and blocks confirm when the source proves a gap", async () => {
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    let finish!: (run: AuditBoardRun) => void;
    const submit = vi.spyOn(dataAuditApi, "boardRecheck").mockImplementation(() =>
      new Promise<AuditBoardRun>((resolve) => { finish = resolve; }));
    const confirm = vi.spyOn(dataAuditApi, "boardConfirm");
    render(<DataAuditPage />);
    const modal = await openBoard();
    const dialog = within(modal);
    fireEvent.click(await dialog.findByRole("button", { name: "核查 Tushare" }));
    expect(dialog.getByRole("status")).toHaveTextContent("正在核查 Tushare");
    expect(dialog.getByRole("status")).toHaveTextContent("2 个板块");
    for (const name of ["核查 Tushare", "查看参照标准集", "确认并生成标准集", "取消", "关闭"]) {
      const button = dialog.getByRole("button", { name });
      expect(button).toBeDisabled();
      fireEvent.click(button);
    }
    const cancel = new Event("cancel", { cancelable: true });
    fireEvent(modal, cancel);
    fireEvent.click(modal, { clientX: -1, clientY: -1 });
    expect(cancel.defaultPrevented).toBe(true);
    expect(modal).toHaveAttribute("open");
    expect(submit).toHaveBeenCalledExactlyOnceWith(DAY, "review-01", undefined, expect.any(AbortSignal));
    await act(async () => finish({ run_id: RUN, status: "SUCCESS", result: {
      business_date: DAY, review_version: "review-01", has_confirmed_gap: true, results: [{
        code: "BK001.DC", confirmed_gap: true, classification: { status: "success" }, member: { status: "not_returned" },
      }],
    } }));
    expect(dialog.getByText("已确认缺口")).toBeInTheDocument();
    expect(dialog.getByText("源端有，本地缺少")).toBeInTheDocument();
    expect(dialog.getByText("本次成分为空")).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.click(dialog.getByRole("button", { name: "关闭" }));
    expect(modal).not.toBeInTheDocument();
  });

  it("preserves differences and passes only the previous recheck run to the failed-item retry", async () => {
    const prior: AuditBoardReview["recheck"] = {
      business_date: DAY, review_version: "review-01", run_id: RUN, has_confirmed_gap: false, results: [{
        code: "BK001.DC", classification: { status: "not_returned" }, member: { status: "failed", message: "成分请求失败" },
      }],
    };
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue({ ...review, recheck: prior });
    const submit = vi.spyOn(dataAuditApi, "boardRecheck").mockRejectedValue(new DataCenterApiError(503, "", "暂时无法提交本机 DG 核查"));
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    expect(await dialog.findByText("源端本次未返回")).toBeInTheDocument();
    expect(dialog.getByText("成分请求失败")).toBeInTheDocument();
    fireEvent.click(dialog.getByRole("button", { name: "重试失败项" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent("暂时无法提交本机 DG 核查");
    expect(dialog.getByText("减少示例")).toBeInTheDocument();
    expect(dialog.getByRole("button", { name: "关闭" })).toBeEnabled();
    expect(submit).toHaveBeenCalledExactlyOnceWith(DAY, "review-01", RUN, expect.any(AbortSignal));
  });

  it("unlocks at the server deadline and reads the same run again without resubmitting", async () => {
    const deadline = new Date(Date.now() + 1000).toISOString();
    const read = vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    const submit = vi.spyOn(dataAuditApi, "boardRecheck").mockResolvedValue({ run_id: RUN, status: "QUEUED", deadline });
    const run = vi.spyOn(dataAuditApi, "boardRun")
      .mockResolvedValueOnce({ run_id: RUN, status: "FAILURE", error: { code: "board_run_failed", message: "核查未完成" } });
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    const button = await dialog.findByRole("button", { name: "核查 Tushare" });
    vi.useRealTimers();
    vi.useFakeTimers();
    vi.setSystemTime(new Date(checked));
    await act(async () => fireEvent.click(button));
    await act(async () => vi.advanceTimersByTimeAsync(1000));
    expect(dialog.getByRole("alert")).toHaveTextContent("已到截止时间");
    expect(dialog.getByRole("button", { name: "关闭" })).toBeEnabled();
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();
    await act(async () => fireEvent.click(dialog.getByRole("button", { name: "重新读取任务状态" })));
    expect(dialog.getByRole("alert")).toHaveTextContent("核查未完成");
    expect(submit).toHaveBeenCalledTimes(1);
    expect(run).toHaveBeenCalledExactlyOnceWith(RUN, expect.any(AbortSignal));
    expect(read).toHaveBeenCalledTimes(2);
  });

  it.each(["terminal", "deadline"])("keeps the dialog locked after a status GET 503 until %s", async (end) => {
    const pollMs = clientPolicy.defaultPollSeconds * 1000;
    const retryMs = clientPolicy.readRetrySeconds * 1000;
    const deadlineMs = pollMs + retryMs + (end === "terminal" ? pollMs * 2 : pollMs / 2);
    const deadline = new Date(Date.now() + deadlineMs).toISOString();
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    const submit = vi.spyOn(dataAuditApi, "boardRecheck").mockResolvedValue({ run_id: RUN, status: "QUEUED", deadline });
    const run = vi.spyOn(dataAuditApi, "boardRun")
      .mockRejectedValueOnce(new DataCenterApiError(503, "board_dg_unavailable", "暂时无法读取任务状态"))
      .mockResolvedValueOnce({ run_id: RUN, status: "STARTED", deadline: new Date(Date.now() + deadlineMs + pollMs).toISOString() })
      .mockResolvedValueOnce({ run_id: RUN, status: "SUCCESS" });
    render(<DataAuditPage />);
    const modal = await openBoard();
    const dialog = within(modal);
    const recheck = await dialog.findByRole("button", { name: "核查 Tushare" });
    vi.useRealTimers();
    vi.useFakeTimers();
    vi.setSystemTime(new Date(checked));
    await act(async () => fireEvent.click(recheck));
    await act(async () => vi.advanceTimersByTimeAsync(pollMs));
    expect(run).toHaveBeenCalledTimes(1);
    expect(dialog.getByRole("status")).toHaveTextContent("正在核查 Tushare");
    expect(recheck).toBeDisabled();
    expect(dialog.getByRole("button", { name: "关闭" })).toBeDisabled();
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();
    fireEvent(modal, new Event("cancel", { cancelable: true }));
    fireEvent.click(modal, { clientX: -1, clientY: -1 });
    expect(modal).toHaveAttribute("open");
    await act(async () => vi.advanceTimersByTimeAsync(retryMs));
    expect(run).toHaveBeenCalledTimes(2);
    expect(dialog.getByRole("button", { name: "关闭" })).toBeDisabled();

    await act(async () => vi.advanceTimersByTimeAsync(end === "terminal" ? pollMs : pollMs / 2));
    expect(dialog.getByRole("button", { name: "关闭" })).toBeEnabled();
    if (end === "deadline") {
      expect(dialog.getByRole("alert")).toHaveTextContent("已到截止时间");
      expect(run).toHaveBeenCalledTimes(2);
    } else {
      expect(dialog.queryByRole("alert")).not.toBeInTheDocument();
      expect(run).toHaveBeenCalledTimes(3);
    }
    expect(submit).toHaveBeenCalledTimes(1);
    expect(run.mock.calls.every(([runId]) => runId === RUN)).toBe(true);
  });

  it("keeps an accepted recheck locked through the actual status request timeout and a network failure", async () => {
    const pollMs = clientPolicy.defaultPollSeconds * 1000;
    const requestMs = clientPolicy.requestSeconds * 1000;
    const retryMs = clientPolicy.readRetrySeconds * 1000;
    const deadline = new Date(Date.now() + pollMs * 2 + requestMs + retryMs * 2).toISOString();
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    const submit = vi.spyOn(dataAuditApi, "boardRecheck").mockResolvedValue({ run_id: RUN, status: "QUEUED", deadline });
    const fetch = vi.spyOn(globalThis, "fetch")
      .mockImplementationOnce((_input, init) => new Promise<Response>((_, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
      }))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(Response.json({ run_id: RUN, status: "SUCCESS" }));
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    const recheck = await dialog.findByRole("button", { name: "核查 Tushare" });
    vi.useRealTimers();
    vi.useFakeTimers();
    vi.setSystemTime(new Date(checked));
    await act(async () => fireEvent.click(recheck));

    await act(async () => vi.advanceTimersByTimeAsync(pollMs + requestMs));
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
    expect(dialog.getByRole("button", { name: "关闭" })).toBeDisabled();
    await act(async () => vi.advanceTimersByTimeAsync(retryMs));
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(dialog.getByRole("status")).toHaveTextContent("正在核查 Tushare");
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();

    await act(async () => vi.advanceTimersByTimeAsync(retryMs));
    expect(dialog.getByRole("button", { name: "关闭" })).toBeEnabled();
    expect(dialog.queryByRole("alert")).not.toBeInTheDocument();
    expect(submit).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls.map(([url]) => url)).toEqual(
      Array(3).fill(`/api/v1/wealth/data-center/data-audit/runs/${RUN}`),
    );
  });

  it("unlocks a confirmation without a deadline after a status GET 503", async () => {
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValue(review);
    const submit = vi.spyOn(dataAuditApi, "boardConfirm").mockResolvedValue({ run_id: RUN, status: "QUEUED" });
    const run = vi.spyOn(dataAuditApi, "boardRun")
      .mockRejectedValue(new DataCenterApiError(503, "board_dg_unavailable", "暂时无法读取任务状态"));
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    const confirm = await dialog.findByRole("button", { name: "确认并生成标准集" });
    vi.useRealTimers();
    vi.useFakeTimers();
    vi.setSystemTime(new Date(checked));
    await act(async () => fireEvent.click(confirm));
    await act(async () => vi.advanceTimersByTimeAsync(clientPolicy.defaultPollSeconds * 1000));
    expect(dialog.getByRole("alert")).toHaveTextContent("暂时无法读取任务状态");
    expect(dialog.getByRole("button", { name: "关闭" })).toBeEnabled();
    expect(dialog.getByRole("button", { name: "重新读取任务状态" })).toBeEnabled();
    await act(async () => vi.advanceTimersByTimeAsync(clientPolicy.readRetrySeconds * 1000));
    expect(submit).toHaveBeenCalledTimes(1);
    expect(run).toHaveBeenCalledExactlyOnceWith(RUN, expect.any(AbortSignal));
  });

  it("requires a new review after a stale version is rejected", async () => {
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValueOnce(review)
      .mockResolvedValueOnce({ ...review, review_version: "review-02", can_confirm: false });
    const confirm = vi.spyOn(dataAuditApi, "boardConfirm")
      .mockRejectedValue(new DataCenterApiError(409, "board_review_stale", "名单核查版本已变"));
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    fireEvent.click(await dialog.findByRole("button", { name: "确认并生成标准集" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent("名单核查版本已变");
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();
    fireEvent.click(dialog.getByRole("button", { name: "重新读取" }));
    await waitFor(() => expect(dialog.getByRole("button", { name: "核查 Tushare" })).toBeEnabled());
    expect(dialog.getByRole("button", { name: "确认并生成标准集" })).toBeDisabled();
    expect(confirm).toHaveBeenCalledExactlyOnceWith(DAY, "review-01", expect.any(AbortSignal));
  });

  it("reads the saved standard after async confirm and refreshes only the selected day's summary", async () => {
    const standard = { business_date: DAY, version: "standard-today", boards: [candidate] };
    vi.spyOn(dataAuditApi, "boardStandard").mockResolvedValueOnce(review)
      .mockResolvedValueOnce({ ...review, state: "ready", standard, can_confirm: false });
    const submit = vi.spyOn(dataAuditApi, "boardConfirm").mockResolvedValue({ run_id: RUN, status: "QUEUED" });
    const run = vi.spyOn(dataAuditApi, "boardRun").mockResolvedValue({ run_id: RUN, status: "SUCCESS", result: standard });
    render(<DataAuditPage />);
    const dialog = within(await openBoard());
    fireEvent.click(await dialog.findByRole("button", { name: "确认并生成标准集" }));
    expect(dialog.getByRole("status")).toHaveTextContent("正在生成标准集");
    fireEvent.click(await dialog.findByRole("button", { name: "查看当日标准集" }, { timeout: 4000 }));
    expect(dialog.getByText("版本 standard-today")).toBeInTheDocument();
    expect(submit).toHaveBeenCalledExactlyOnceWith(DAY, "review-01", expect.any(AbortSignal));
    expect(run).toHaveBeenCalledExactlyOnceWith(RUN, expect.any(AbortSignal));
    await waitFor(() => expect(dataAuditApi.day).toHaveBeenCalledTimes(2));
    expect(vi.mocked(dataAuditApi.day).mock.calls.map(([day]) => day)).toEqual([DAY, DAY]);
  });
});
