import type { AuditRevision, RevisionCounts, RevisionDay, RevisionPending } from "../api/dataAuditApi";

const states = {
  not_enabled: "常规复查未启用", not_due: "尚未到复查时间", not_run: "应查未运行", running: "复查进行中",
  complete: "常规复查已完成", incomplete: "复查未完成", unavailable: "复查结果无法核实",
};
const layers = {
  not_started: "未开始", prepared: "已准备", replaced: "已替换，待核实", verified: "已核实",
  changed: "已修正", unchanged: "未改动",
};
const files = {
  not_requested: "未修改文件", incomplete: "文件处理未完成", blocked: "文件修正受阻",
  verified: "文件已修正", unchanged: "文件未改动",
};
const sources = {
  not_requested: "未单独复验", unverified: "最新源值未核实", same: "与最新源值一致",
  different: "最新源值有差异", missing: "最新源值少返回",
};
const reasons: Record<string, string> = {
  calendar: "未能确认交易日历", prepare: "取源或准备失败", checks: "文件检查未通过",
  publish: "文件发布失败", recheck: "复验请求失败", verify_progress: "发布进度待核实",
  review: "待人工核实", interrupted: "执行中断", unmerged: "回执待合并",
  unavailable: "证据不足，无法核实", not_run: "应查未运行",
  value: "复权因子值有差异", missing_raw: "Raw 缺少记录", missing_silver: "Silver 缺少记录",
  missing_both: "两层均缺少记录", unknown_identity: "股票身份待核实", source_missing: "源端少返回",
  lifecycle_conflict: "上市或退市日期冲突", catch_up_scope_or_quota_unconfirmed: "补查范围或额度待确认",
};
const actions: Record<string, string> = {
  calendar: "核实交易日历", prepare: "重新取源核对", checks: "核实文件检查结果", publish: "接续文件发布",
  recheck: "补复验", review: "人工核实", verify_progress: "核实发布进度", deferred: "等待核准补查",
};
const missing = "未提供历史复查结果";
type Timestamp = (value: string | null) => string;

function amount(value: number | null, unit = "只") {
  return value === null ? "未知" : `${value}${unit}`;
}

function pendingLabel(report: AuditRevision & { version: 1 }) {
  if (report.pending.length) return "仍有待办";
  return ["unavailable", "incomplete", "not_run"].includes(report.status) ? "待办情况未核实" : "暂无待办";
}

export function RevisionSummary({ report }: { report?: AuditRevision }) {
  if (!report?.version) return <span className="dc-revision-summary">{report ? states.unavailable : missing}</span>;
  const { current, totals, status } = report;
  const unit = current.length > 1 ? " 个股票日期" : " 只";
  const manualOnly = current.length > 0 && current.every((row) => row.history?.every((event) => event.manual));
  return <span className="dc-revision-summary" data-pending={report.pending.length > 0}>
    历史复查 · {states[status]} · {pendingLabel(report)}
    {manualOnly ? <span>仅登记人工决定，未重新比较</span> :
      current.length > 0 && <span>差异 {amount(totals.different, unit)} · 自动修正 {amount(totals.corrected, unit)}</span>}
  </span>;
}

const metrics = [
  ["different", "差异"], ["corrected", "自动修正"], ["review", "待人工核实"],
  ["repair_failed", "修正失败"], ["recheck_pending", "未完成复验"],
] as const;

function Counts({ counts, total = false }: { counts: RevisionCounts; total?: boolean }) {
  return <dl className="dc-revision-counts" aria-label={total ? "股票日期数" : "股票数"}>
    {metrics.map(([key, label]) => <div key={key}><dt>{label}</dt>
      <dd className="num">{amount(counts[key], total ? "" : " 只")}</dd></div>)}
  </dl>;
}

function byNewest(a: RevisionDay | RevisionPending, b: RevisionDay | RevisionPending) {
  return (b.trade_date ?? "").localeCompare(a.trade_date ?? "") ||
    (b.planned_dates[0] ?? "").localeCompare(a.planned_dates[0] ?? "");
}

function DateTitle({ row }: { row: RevisionDay | RevisionPending }) {
  return <h5>{row.trade_date ? `原交易日 ${row.trade_date}` : "原交易日待确认"}
    {row.planned_dates.length > 0 && <span>计划日 {row.planned_dates.join("、")}</span>}
  </h5>;
}

function Current({ row, timestamp }: { row: RevisionDay; timestamp: Timestamp }) {
  const failure = row.reason && reasons[row.reason];
  return <article>
    <DateTitle row={row} />
    {row.history && <>
      <p>处理日 {row.processing_dates.join("、")} · 最后处理 {timestamp(row.last_processed_at)}</p>
      <div className="dc-revision-outcome">
        <strong>{files[row.file_status]}</strong><strong>{sources[row.latest_status]}</strong>
        <span>Raw {layers[row.raw]} · Silver {layers[row.silver]}</span>
      </div>
      {row.retained > 0 && <p>已核定保留 {amount(row.retained)}，未计入自动修正。</p>}
      {row.history.every((event) => event.manual) && <p>本次仅登记人工决定，未重新比较。</p>}
    </>}
    {failure && <p className="dc-revision-attention">{failure}</p>}
    <Counts counts={row} />
    {row.history && row.history.length > 1 && <ol>
      {row.history.map((event, i) => <li key={i}>
        {timestamp(event.processed_at)} · {event.manual ? "登记人工决定" : files[event.file_status]}
        {!event.manual && ` · ${sources[event.latest_status]}`}
        {event.failed_step && ` · ${reasons[event.failed_step]}`}{!event.confirmed && " · 待合并"}
      </li>)}
    </ol>}
  </article>;
}

function Pending({ row, timestamp }: { row: RevisionPending; timestamp: Timestamp }) {
  const categories = [
    ["待人工核实", row.review], ["修正失败", row.repair_failed], ["未完成复验", row.recheck_pending],
  ] as const;
  const details = categories.filter(([, count]) => count).map(([label, count]) => `${label} ${count} 只`);
  return <article>
    <DateTitle row={row} />
    <p>待处理 {amount(row.count)} · {row.reasons.map((code) => reasons[code]).join("、")}</p>
    {details.length > 0 && <p>{details.join(" · ")}</p>}
    {row.retained != null && row.retained > 0 && <p>已核定保留 {amount(row.retained)}</p>}
    <p>首次发现 {timestamp(row.first_seen)} · 最后处理 {timestamp(row.last_processed_at)}</p>
    <p className="dc-revision-attention">下一步 · {row.next_steps.map((step) => actions[step]).join("、")}</p>
  </article>;
}

export function RevisionDetails({ report, layer, timestamp, runStatus }: {
  report?: AuditRevision; layer: string; timestamp: Timestamp; runStatus: Record<string, string>;
}) {
  if (!report?.version) return <p>股票复权因子 · {layer} · {report ? states.unavailable : missing}</p>;
  const { current, pending, last_attempt: last } = report;
  return <section className="dc-revision" aria-label="股票复权因子历史复查">
    <h3>历史复查 · {layer}<span>{states[report.status]}</span></h3>
    <p>业务日 {report.business_date} · 观察时间 {timestamp(report.observed_at)}</p>
    {last && <p>最近尝试 {timestamp(last.at)} · {runStatus[last.status]}
      {last.failed_step && ` · ${reasons[last.failed_step]}`}</p>}
    <h4>本次核对</h4>
    {current.length > 1 && <>
      <p>多日合计按股票日期计数，同一只股票在同一天的两层只计一次。</p>
      <Counts counts={report.totals} total />
    </>}
    {!current.length && <p>{report.status === "unavailable" ? "本次核对无法核实" : "暂无本次核对记录"}</p>}
    {[...current].sort(byNewest).map((row, i) => <Current key={i} row={row} timestamp={timestamp} />)}
    <h4>仍待处理</h4>
    {!pending.length && <p>{pendingLabel(report)}</p>}
    {[...pending].sort(byNewest).map((row, i) => <Pending key={i} row={row} timestamp={timestamp} />)}
  </section>;
}
