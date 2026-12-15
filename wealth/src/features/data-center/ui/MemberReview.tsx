import type { MemberReview, MemberSummary } from "../api/dataAuditApi";

const states = { waiting: "等待复查", incomplete: "复查未完成", review: "待核实", checked: "已复查" };
const outcomes = {
  changed: "名单有差异", both_empty: "两侧均为空，涨跌家数均为零",
  unresolved: "名单相同，仍有疑点", same: "名单相同", failed: "核对失败",
};
const causes = {
  empty: "成分为空", too_few: "成分数少于涨跌家数", missing_leader: "缺少领涨股",
  shrunk: "成分减少且扣除平盘后数量不足",
};
const changes = { added: "源站多出", removed: "源站缺少", renamed: "名称不同" };

export function MemberReviewSummary({ report }: { report: MemberSummary }) {
  const c = report.counts;
  return <span className="dc-revision-summary" data-pending={report.status !== "checked"}>
    成分复查 · {states[report.status]}
    <span>{c && c.requests ? `疑似 ${c.suspected} 个 · 已核对 ${c.compared}/${c.planned} 个` :
      c && report.status !== "checked" ? `未回源 · ${report.reason}` : report.reason}</span>
  </span>;
}

export function MemberReviewDetails({ report, timestamp }: {
  report: MemberReview; timestamp: (value: string | null) => string;
}) {
  const { counts: c, control, boards, samples } = report;
  const names = new Map(boards?.map((b) => [b.code, b.reasons.length ? b.name : `对照板块 ${b.name}`]));
  return <section className="dc-revision" aria-label="东方财富板块成分复查">
    <h3>成分复查 · {states[report.status]}<span>{report.business_date} · 前一交易日 {report.previous_trade_date ?? "未确定"}</span></h3>
    <p>{report.reason}</p>
    <p className="dc-secondary">观察 {timestamp(report.observed_at)} · 完成 {timestamp(report.checked_at)}</p>
    {c && <>
      <dl className="dc-revision-counts">
        <div><dt>疑似缺项</dt><dd>{c.suspected} 个板块</dd></div>
        <div><dt>已核对 / 计划</dt><dd>{c.compared} / {c.planned}</dd></div>
        <div><dt>名单有差异</dt><dd>{c.changed} 个</dd></div>
        <div><dt>相同仍有疑点</dt><dd>{c.unresolved} 个</dd></div>
        <div><dt>失败 / 未开始</dt><dd>{c.failed} / {c.unstarted}</dd></div>
      </dl>
      <p>{c.requests ? `实际请求 ${c.requests} 次，其中重试 ${c.retries} 次` : "未回源"} · 仅作复查，未修改正式成分</p>
      {c.planned > c.suspected && <p>计划另含一个对照板块，核对及差异数量均包含对照。</p>}
      {c.excess > 0 && <p>本地涨跌家数超过板块列表的有 {c.excess} 个板块。样例 {samples?.excess.join("、")}</p>}
      {c.unstarted > 0 && <p>未开始的板块样例 {samples?.unstarted.join("、")}</p>}
    </>}
    {control && <>
      <h4>昨日涨停_含一字 · 前一交易日封板对照</h4>
      {!control.available && <p>当日板块列表没有该板块，无法对照。</p>}
      {(["local", "source"] as const).map((key) => {
        const result = control[key];
        return result && <p key={key}>{key === "local" ? "本地" : "源站"}名单中未确认封板 {result.not_confirmed} 只，已封板但不在名单 {result.absent} 只</p>;
      })}
    </>}
    {samples && samples.differences.length > 0 && <>
      <h4>成分差异共 {report.difference_count} 条，展示 {samples.differences.length} 条</h4>
      <ol>{samples.differences.map((s) => <li key={s.code + s.stock}>
        {names.get(s.code)} · {s.stock} · {changes[s.change]} {s.local_name}
        {s.change === "renamed" && " → "}{s.source_name}
      </li>)}</ol>
    </>}
    {boards && boards.length > 0 && <details className="dc-member-boards">
      <summary>逐板块核对结果（{boards.length}）</summary>
      {boards.map((b) => <article key={b.code}>
        <h5>{b.name} · {b.code}<span>{b.category} · {outcomes[b.status]}</span></h5>
        <p>{b.reasons.length ? b.reasons.map((reason) => causes[reason]).join("、") : "额外对照板块"}</p>
        <p>本地 {b.local_count} 只 · 列表涨跌合计 {b.reported ?? "—"} 家 · 源站 {b.source_count ?? "—"} 只</p>
        {b.status === "failed" ? <p>{b.reason}</p> :
          <p>源站多出 {b.added} 只 · 缺少 {b.removed} 只 · 名称不同 {b.renamed} 只</p>}
      </article>)}
    </details>}
  </section>;
}
