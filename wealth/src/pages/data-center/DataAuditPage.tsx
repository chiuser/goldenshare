import { Fragment, useEffect, useRef, useState } from "react";
import {
  completenessLabels, dataAuditApi, DC_CLASSIFICATION_RAW, DC_CLASSIFICATION_SILVER, STOCK_ADJ_FACTOR, updateLabels,
  DC_CONCEPT_MAPPING, DC_MEMBER_SILVER, type AuditDay, type AuditDetail, type AuditRevision, type AuditRow, type AuditSummaryRun,
  type MemberSummary, type UpdateStatus,
} from "../../features/data-center/api/dataAuditApi";
import { clientPolicy } from "../../features/data-center/api/clientPolicy";
import { errorMessage } from "../../features/data-center/api/dataCenterApi";
import { BoardAuditDialog } from "../../features/data-center/ui/BoardAuditDialog";
import { RevisionDetails, RevisionSummary } from "../../features/data-center/ui/AdjFactorRevision";
import { MemberReviewDetails, MemberReviewSummary } from "../../features/data-center/ui/MemberReview";
import { Button, Empty, Field, Notice, Pagination, Panel } from "../../features/data-center/ui/primitives";
import { DataCenterShell } from "./DataCenterShell";
import "./data-audit-page.css";

const displayLabels = {
  ...completenessLabels,
  pending: "待人工确认",
  system_pending: "待系统核验",
  resolved: "后续已解决",
};
type DisplayStatus = keyof typeof displayLabels;
const completenessStates = Object.keys(displayLabels) as DisplayStatus[];
const updateStates = Object.keys(updateLabels) as UpdateStatus[];
const PAGE_SIZE = clientPolicy.resultLimit;
const layers: Record<string, string> = { raw: "Raw", silver: "Silver", gold: "Gold", serving: "Serving" };
const timestampFormat = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

function timestamp(value: string | null) {
  return value ? timestampFormat.format(new Date(value)) : "—";
}

function previousShanghaiDay() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" })
    .format(new Date(Date.now() - 24 * 60 * 60 * 1000));
}

function displayStatus(
  value: Pick<AuditRow["completeness"], "status" | "reason"> & Partial<Pick<AuditRow["completeness"], "components">>,
): DisplayStatus {
  if (value.status !== "pending") return value.status;
  if (value.reason.code === "manual_review" || value.components?.some(
    (component) => component.status === "pending" && component.reason.code === "manual_review",
  )) return "pending";
  return "system_pending";
}

function rowStatus(row: AuditRow): DisplayStatus {
  const status = displayStatus(row.completeness);
  return row.scope.asset_key === DC_CONCEPT_MAPPING && status === "pending" &&
    row.mapping_follow_up?.status === "resolved" ? "resolved" : status;
}

function readAuditLink(search: string) {
  const query = new URLSearchParams(search);
  const day = query.get("date");
  const view = query.get("view") ?? "day";
  const asset = query.get("asset_key");
  const dateValue = day ? new Date(`${day}T00:00:00.000Z`) : null;
  const validDay = day && /^\d{4}-\d{2}-\d{2}$/.test(day) && !day.startsWith("0000-") && dateValue &&
    Number.isFinite(dateValue.valueOf()) && dateValue.toISOString().slice(0, 10) === day;
  if (validDay && ["day", "asset", "issues", "run"].includes(view) && (view !== "asset" || asset)) {
    return { day, view, asset, invalid: false };
  }
  return { day: previousShanghaiDay(), view: "day", asset: null, invalid: [...query.keys()].some(
    (key) => ["date", "view", "asset_key"].includes(key),
  ) };
}

const runStatusLabels: Record<string, string> = {
  NOT_STARTED: "排队中", QUEUED: "排队中", STARTING: "启动中", STARTED: "运行中",
  SUCCESS: "运行成功", FAILURE: "运行失败", CANCELED: "已取消", CANCELING: "取消中",
  MANAGED: "外部管理中", SUSPENDED: "已暂停",
};

function SummaryRun({ day, refresh }: { day: string; refresh: number }) {
  const [result, setResult] = useState<AuditSummaryRun>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    const controller = new AbortController();
    dataAuditApi.summaryRun(day, controller.signal).then((value) => {
      if (!controller.signal.aborted) {
        setResult(value);
        setError(undefined);
      }
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => controller.abort();
  }, [day, refresh]);

  return <Panel title="审计运行">
    {error ? <Notice>{error}</Notice> : !result ? <Empty title="正在读取审计运行…" /> : <>
      {result.state === "unavailable" && <Notice>暂时无法核实该日日报。</Notice>}
      {result.state === "not_generated" && <Notice>所选日尚未生成每日总结。</Notice>}
      {result.state === "ready" && <p>日报生成时间 {timestamp(result.generated_at)}</p>}
      {result.latest_run ? <div>
        <p>最近运行 · {runStatusLabels[result.latest_run.status] ?? result.latest_run.status}</p>
        <p>开始 {timestamp(result.latest_run.started_at)} · 结束 {timestamp(result.latest_run.finished_at)}</p>
        <p>运行编号 {result.latest_run.run_id}</p>
      </div> : <p>{result.state === "unavailable" ? "最近运行暂不可读" : "暂无最近运行记录"}</p>}
    </>}
  </Panel>;
}

export function DataAuditPage({ search = "" }: { search?: string }) {
  const [link] = useState(() => readAuditLink(search));
  const [day, setDay] = useState(link.day);
  const [view, setView] = useState(link.view);
  const [observed, setObserved] = useState<AuditDay>();
  const [requestId, setRequestId] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>();
  const [completeness, setCompleteness] = useState<DisplayStatus | "">("");
  const [update, setUpdate] = useState<UpdateStatus | "">("");
  const [page, setPage] = useState(0);
  const [selection, setSelection] = useState<{ row: AuditRow; run: string; board?: boolean }>();
  const table = useRef<HTMLDivElement>(null);
  const detailHeading = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (view === "run") return;
    const controller = new AbortController();
    setLoading(true);
    setError(undefined);
    dataAuditApi.day(day, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.state === "unavailable") setError("本机 DG 暂不可用");
      else setObserved(result);
      setLoading(false);
    }).catch((failure: unknown) => {
      if (controller.signal.aborted) return;
      setError(errorMessage(failure));
      setLoading(false);
    });
    return () => controller.abort();
  }, [day, requestId, view === "run"]);

  const result = observed?.business_date === day ? observed : undefined;
  const linkedRow = view === "asset" && result?.summary_run_id
    ? result.rows.find((row) => row.scope.asset_key === link.asset &&
      (row.update.status !== "not_required" || row.completeness.status !== "not_applicable")) : undefined;
  const activeSelection = selection ?? (linkedRow && result?.summary_run_id ? {
    row: linkedRow,
    run: result.summary_run_id,
    board: linkedRow.scope.asset_key === DC_CLASSIFICATION_RAW && displayStatus(linkedRow.completeness) === "pending",
  } : undefined);
  const manualCount = result?.rows.filter((row) => rowStatus(row) === "pending").length ?? 0;
  const resolved = result?.rows.filter((row) => rowStatus(row) === "resolved").length ?? 0;
  const states = completenessStates.filter((status) => status !== "resolved" || resolved > 0 || completeness === "resolved");
  const counts = result?.summary && {
    ...result.summary,
    pending: manualCount,
    system_pending: result.summary.pending - manualCount - resolved,
    resolved,
  };
  const issuesOnly = view === "issues";
  const matched = (result?.rows ?? []).filter((row) => {
    const status = rowStatus(row);
    return (!issuesOnly || row.update.status === "overdue" || status === "gap" || status === "pending") &&
      (!update || row.update.status === update) && (!completeness || status === completeness);
  });
  const pageCount = Math.max(1, Math.ceil(matched.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount - 1);

  function goToPage(next: number) {
    setPage(next);
    if (table.current) table.current.scrollTop = 0;
  }

  function openDetails(row: AuditRow, board = false) {
    if (result?.summary_run_id) setSelection({
      row, run: result.summary_run_id, board,
    });
  }

  function closeDetails() {
    setSelection(undefined);
    if (view === "asset") setView("day");
  }

  return <DataCenterShell audit>
    <header className="dc-title dc-audit-title">
      <div><h1>数据审计</h1><p>查看本机 DG 数据集的每日更新和齐备状态</p></div>
      <Field label="业务日期"><input type="date" value={day} onChange={(event) => {
        if (!event.target.value) return;
        setDay(event.target.value);
        if (completeness === "resolved") setCompleteness("");
        setObserved(undefined);
        setSelection(undefined);
        if (view === "asset") setView("day");
        setLoading(true);
        setError(undefined);
        goToPage(0);
      }} /></Field>
      <Button onClick={() => {
        if (activeSelection && STOCK_ADJ_FACTOR.includes(activeSelection.row.scope.asset_key)) closeDetails();
        setRequestId((id) => id + 1);
      }} disabled={view !== "run" && loading}>刷新</Button>
    </header>
    {link.invalid && <Notice>通知链接参数无效，已打开默认审计视图。</Notice>}
    {view === "run" ? <SummaryRun key={day} day={day} refresh={requestId} /> : <>
    {error && <Notice>{error}{result?.generated_at && `，当前显示 ${timestamp(result.generated_at)} 生成的结果。 `}</Notice>}
    {loading && !result && <Empty title="正在读取每日总结…" />}
    {!loading && !error && result?.state === "not_generated" && <Empty title="所选日尚未生成每日总结" />}
    {result?.state === "ready" && result.summary && <>
      <Panel title="每日总结" action={<span className="dc-secondary">生成时间 {timestamp(result.generated_at)}</span>}>
        <div className="dc-audit-metrics">
          {states.map((status) => <button type="button" key={status} className={`dc-audit-metric ${status}`}
            aria-label={`${displayLabels[status]} ${counts?.[status]}`}
            aria-pressed={completeness === status} onClick={() => {
              if (status === "resolved") setView("day");
              setCompleteness(status); setUpdate(""); goToPage(0);
              detailHeading.current?.scrollIntoView?.({ block: "nearest" });
            }}>
            <span>{displayLabels[status]}</span><strong className="num">{counts?.[status]}</strong>
          </button>)}
        </div>
      </Panel>
      <div ref={detailHeading}>
      {view === "asset" && !linkedRow && <Notice>所选日没有该数据集的适用条目。</Notice>}
      <Panel title={issuesOnly ? "当日异常" : "数据集明细"} action={<div className="dc-actions dc-audit-filters">
        {issuesOnly && <Button onClick={() => {
          setView("day"); setUpdate(""); setCompleteness(""); goToPage(0);
        }}>查看完整日报</Button>}
        <select aria-label="更新状态" value={update} onChange={(event) => {
          setUpdate(event.target.value as UpdateStatus | ""); goToPage(0);
        }}><option value="">全部更新状态</option>{updateStates.map((status) =>
          <option key={status} value={status}>{updateLabels[status]}</option>)}</select>
        <select aria-label="齐备状态" value={completeness} onChange={(event) => {
          if (event.target.value === "resolved") setView("day");
          setCompleteness(event.target.value as DisplayStatus | ""); goToPage(0);
        }}><option value="">全部齐备状态</option>{states.map((status) =>
          <option key={status} value={status}>{displayLabels[status]}</option>)}</select>
      </div>}>
        {matched.length ? <div ref={table} className="dc-table-scroll dc-audit-table">
          <table className="dc-table">
            <colgroup>{[23, 6, 6, 9, 9, 12, 9, 9, 13, 5].map((width, index) =>
              <col key={index} style={{ width: `${width}%` }} />)}</colgroup>
            <thead><tr>{["数据集", "层", "频度", "适用截至", "更新状态", "齐备状态", "产出时间", "核验时间", "依据 / 原因", "查看"].map((label) =>
              <th key={label} scope="col">{label}</th>)}</tr></thead>
            <tbody>{matched.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE).map((row) =>
              <Fragment key={row.scope.asset_key}>
                <AuditTableRow row={row} revision={result.adj_factor_revision} member={result.dc_member_review}
                  onOpen={() => openDetails(row)} />
                {row.completeness.components.filter((component) =>
                  component.name === "东方财富概念板块" && (!completeness || displayStatus(component) === completeness)).map((component) =>
                  <AuditTableRow key={component.name} row={row} component={component}
                    onOpen={() => openDetails(row, [DC_CLASSIFICATION_RAW, DC_CLASSIFICATION_SILVER].includes(row.scope.asset_key))} />)}
              </Fragment>)}</tbody>
          </table>
        </div> : <Empty title={issuesOnly && !update && !completeness ? "当前没有待处理项" : "没有符合筛选条件的数据集"} />}
        <Pagination previous={currentPage > 0} next={currentPage + 1 < pageCount}
          onPrevious={() => goToPage(currentPage - 1)} onNext={() => goToPage(currentPage + 1)}>
          {matched.length} 个数据集 · 第 {currentPage + 1} / {pageCount} 页
        </Pagination>
      </Panel>
      </div>
    </>}
    {activeSelection?.board ? <BoardAuditDialog day={day} row={activeSelection.row} canOperate={result?.can_operate === true && !error}
      onClose={closeDetails} onConfirmed={() => setRequestId((id) => id + 1)} />
      : activeSelection && activeSelection.run === result?.summary_run_id && <Details
        key={`${day}:${activeSelection.run}:${activeSelection.row.scope.asset_key}`}
        day={day} assetKey={activeSelection.row.scope.asset_key} name={activeSelection.row.dataset_name} run={activeSelection.run}
        onClose={closeDetails} onBoardStandard={activeSelection.row.scope.asset_key === DC_CLASSIFICATION_SILVER
          ? () => setSelection({ ...activeSelection, board: true }) : undefined} />}
    </>}
  </DataCenterShell>;
}

function AuditTableRow({ row, component, revision, member, onOpen }: {
  member?: MemberSummary;
  row: AuditRow; component?: AuditRow["completeness"]["components"][number]; revision?: AuditRevision; onOpen: () => void;
}) {
  const status = component ?? row.completeness;
  const name = component?.name ?? row.dataset_name;
  const regular = !component && status.status === "complete" && row.scope.coverage_scope === "regular_session";
  const label = component ? displayStatus(component) : rowStatus(row);
  return <tr>
    <td>{name}{!component && STOCK_ADJ_FACTOR.includes(row.scope.asset_key) &&
      <RevisionSummary report={revision} />}
      {!component && row.scope.asset_key === DC_MEMBER_SILVER && member && <MemberReviewSummary report={member} />}</td>
    <td>{layers[row.layer] ?? row.layer}</td><td>{row.scope.frequency ?? "—"}</td>
    <td className="dc-audit-time">{row.scope.as_of_date ?? "—"}</td>
    <td><span className={`dc-audit-status ${row.update.status}`}>{updateLabels[row.update.status]}</span></td>
    <td><span className={`dc-audit-status ${label}`}>{displayLabels[label]}{regular && "（常规时段）"}</span></td>
    <td className="dc-audit-time">{timestamp(row.update.published_at)}</td>
    <td className="dc-audit-time">{timestamp(row.completeness.checked_at)}</td>
    <td className="dc-secondary">{status.reason.message}
      {!component && row.mapping_follow_up && <div className="dc-mapping-progress">{row.mapping_follow_up.message}</div>}
    </td>
    <td><button className="dc-link" type="button" onClick={onOpen} aria-label={`查看${name}`}>查看</button></td>
  </tr>;
}

function Details({ day, assetKey, name, run, onClose, onBoardStandard }: {
  day: string; assetKey: string; name: string; run: string; onClose: () => void; onBoardStandard?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<AuditDetail>();
  const [error, setError] = useState<string>();
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    const controller = new AbortController();
    dataAuditApi.detail(day, assetKey, run, controller.signal).then((value) => {
      if (controller.signal.aborted) return;
      // Earlier reports included the same coverage check with and without its asset name.
      const seen = new Set<number>();
      const evidence = value.completeness.evidence.filter((item) => {
        if (item.type !== "check") return true;
        if (seen.has(item.record_id)) return false;
        seen.add(item.record_id);
        return true;
      });
      setDetail({ ...value, completeness: { ...value.completeness, evidence } });
    }).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    });
    return () => controller.abort();
  }, [day, assetKey, run]);

  return <dialog className="dc-dialog dc-audit-dialog" ref={dialog} aria-labelledby="dc-audit-detail-title" onClose={onClose}>
    <div className="dc-actions"><h2 id="dc-audit-detail-title">{name}</h2><Button onClick={onClose}>关闭</Button></div>
    {error ? <Notice>{error}</Notice> : !detail ? <Empty title="正在读取审计详情…" /> : <>
      {STOCK_ADJ_FACTOR.includes(assetKey) && <RevisionDetails report={detail.adj_factor_revision}
        layer={layers[detail.layer]} timestamp={timestamp} runStatus={runStatusLabels} />}
      {assetKey === DC_MEMBER_SILVER && detail.dc_member_review &&
        <MemberReviewDetails report={detail.dc_member_review} timestamp={timestamp} />}
      <dl className="dc-audit-detail">
        <dt>更新状态</dt><dd>{updateLabels[detail.update.status]} · {detail.update.reason.message}</dd>
        <dt>齐备状态</dt><dd>{displayLabels[rowStatus(detail)]} · {detail.completeness.reason.message}</dd>
        {detail.mapping_follow_up && <><dt>后续处理</dt><dd>{detail.mapping_follow_up.message}
          {detail.mapping_follow_up.releases.map((release) => <div key={release.check_id}>
            <a className="dc-link" href={`http://127.0.0.1:3000/runs/${encodeURIComponent(release.run_id)}`}
              target="_blank" rel="noreferrer">{release.version.split(".").pop()} · {timestamp(release.checked_at)} 检查通过</a>
            <div>已分类 {release.codes.join("、")}</div>
          </div>)}
        </dd></>}
        <dt>适用截至</dt><dd>{detail.scope.as_of_date ?? "—"}</dd>
        <dt>频度 / 分区</dt><dd>{detail.scope.frequency ?? "未记录"} / {detail.scope.partition_key ?? "未记录"}</dd>
        <dt>核验范围</dt><dd>{detail.scope.coverage_scope === "regular_session" ? "常规交易时段" : detail.scope.coverage_scope === "listed_sh_sz_etf" ? "当天上市的沪深 ETF" : "该数据集适用范围"}</dd>
        <dt>产出时间 / 核验时间</dt><dd>{timestamp(detail.update.published_at)} / {timestamp(detail.completeness.checked_at)}</dd>
        <dt>应有 / 实际</dt><dd>{detail.completeness.expected_count ?? "—"} / {detail.completeness.actual_count ?? "—"}</dd>
        <dt>缺少 / 多出</dt><dd>{detail.completeness.missing_count ?? "—"} / {detail.completeness.extra_count ?? "—"}</dd>
        <dt>产出版本</dt><dd>{detail.version.target_version ?? "—"}</dd>
        <dt>规则版本</dt><dd>{detail.version.rule_version}</dd>
        {detail.version.inputs.length > 0 && <><dt>输入版本</dt><dd>{detail.version.inputs.map((input) =>
          <div key={JSON.stringify([input.asset_key, input.target_version, input.scope])}>
            {input.asset_key} · {input.target_version}
          </div>)}</dd></>}
      </dl>
      {detail.completeness.components.map((component) => <p key={component.name}>
        {component.name} · {displayLabels[displayStatus(component)]} · {component.reason.message}
      </p>)}
      {detail.completeness.evidence.length > 0 && <ul className="dc-audit-evidence">{detail.completeness.evidence.map((item) =>
        <li key={`${item.type}-${item.record_id}`}><a href={`http://127.0.0.1:3000/runs/${encodeURIComponent(item.run_id)}`} target="_blank" rel="noreferrer">
          {item.check_name ?? (item.type === "independent_audit" ? "DG 独立审计记录" : "DG 产出记录")}{item.passed === undefined ? "" : item.passed ? " · 通过" : " · 未通过"}
        </a>{item.message && <span> · {item.message}</span>}</li>)}</ul>}
      {detail.completeness.samples.length > 0 && <p>差异样本 {JSON.stringify(detail.completeness.samples)}</p>}
      {detail.completeness.exceptions.length > 0 && <p>已采用例外 {JSON.stringify(detail.completeness.exceptions)}</p>}
      {onBoardStandard && <Button onClick={onBoardStandard}>查看板块标准集</Button>}
    </>}
  </dialog>;
}
