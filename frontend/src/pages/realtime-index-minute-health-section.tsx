import { Badge, Grid, Loader, Stack, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";

import { apiRequest } from "../shared/api/client";
import type { OpsIndexMinuteHealth } from "../shared/api/realtime-types";
import { formatDateTimeLabel } from "../shared/date-format";
import { AlertBar } from "../shared/ui/alert-bar";
import { SectionCard } from "../shared/ui/section-card";
import { StatCard } from "../shared/ui/stat-card";

const sessions: Record<string, string> = {
  trading: "交易中", lunch: "午休", closed: "已收盘", non_trading_day: "休市", pre_open: "盘前",
  calendar_unknown: "日历未确认", disabled: "已关闭", unavailable: "不可用", failed: "采集失败",
};

const recoveryReasons: Record<string, string> = { cache_missing: "缓存丢失", gap: "分钟缺失", conflict: "数据冲突" };
const results: Record<string, string> = {
  received: "已收到", conflict: "数据冲突", missing: "未返回该指数", empty: "返回为空",
  quota_reserved: "为未发送的指数保留额度", cache_complete: "缓存已齐", publish_unknown: "发布结果未知",
  sent: "已发送", not_sent: "未发送", cache_checked: "仅检查缓存", active_not_confirmed: "实际名单未确认",
  slot_missed: "已错过发送时刻", send_unknown: "发送结果未知", startup_failed: "启动失败",
  instance_unconfirmed: "无法确认当前采集进程", configuration_conflict: "配置冲突",
  write_not_confirmed: "写入未确认", rate_limited: "请求被限速",
};

export function RealtimeIndexMinuteHealthSection() {
  const query = useQuery({
    queryKey: ["ops", "realtime", "index-rt-min", "health"],
    queryFn: () => apiRequest<OpsIndexMinuteHealth>("/api/v1/ops/realtime/index-rt-min/health"),
    refetchInterval: ({ state: { data } }) => data ? data.recommended_poll_interval_seconds * 1000 : false,
  });
  const data = query.data;
  if (query.isLoading) return <Loader size="sm" aria-label="正在读取指数分钟采集状态" />;
  if (query.error || !data) {
    return <AlertBar tone="error" title="读取指数实时分钟监控失败">请检查采集服务和 Redis 连接。</AlertBar>;
  }
  const version = [data.published_version, data.loaded_version, data.applied_version].map(v => v ?? "—").join(" / ");
  const thread = data.thread_running === null ? "无法确认" : data.thread_running ? "上次上报运行中" : "未运行";
  const calls = data.calls_last_minute;
  return (
    <SectionCard title="指数实时分钟" description="各指数只显示本交易日的检查结果。收盘核对后，仅缺失或冲突的指数需要恢复。"
      action={<Badge variant="light">{sessions[data.collection_status] ?? "状态待确认"}</Badge>}>
      <Text size="sm">发布 / 加载 / 应用版本　{version}　·　名单 {data.universe_version ?? "—"}　·　最近活动 {formatDateTimeLabel(data.activity_at)}
        {data.activity_age_seconds != null && `（距今 ${Math.floor(data.activity_age_seconds)} 秒）`}</Text>
      {data.applied_version == null && <AlertBar tone="warning" title="分钟配置尚未确认" />}
      {data.startup_error && (
        <AlertBar tone="warning" title="指数分钟启动未确认">
          {formatDateTimeLabel(data.startup_at)}　加载版本 {data.startup_version ?? "—"}　{results[data.startup_error] ?? data.startup_error}
        </AlertBar>
      )}
      {((data.last_error && data.last_error !== data.startup_error) || data.base_error) && <AlertBar tone="warning" title="指数分钟采集异常">{results[data.last_error ?? ""] ?? data.last_error ?? data.base_error}</AlertBar>}
      {data.enabled && <>
        <Grid>
          <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
            <StatCard label="分钟线程" value={thread} hint={`最近成功 ${formatDateTimeLabel(data.last_success_at)}`} hintDisplay="inline" />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
            <StatCard label="近一分钟最新 / 当日请求" value={`${calls.rt_idx_min ?? "—"} / ${calls.rt_idx_min_daily ?? "—"}`}
              hint={`跳过 ${data.skipped_slots} 次 · 发送未确认 ${data.unknown_attempts} 次（最新 ${data.unknown_by_api?.rt_idx_min ?? 0} / 当日 ${data.unknown_by_api?.rt_idx_min_daily ?? 0}）`} hintDisplay="inline" />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
            <StatCard label="最近一轮耗时" value={data.cycle_ms == null ? "—" : `${data.cycle_ms.toFixed(0)} ms`}
              hint={`最近响应 ${data.response_bytes ?? "—"} 字节`} hintDisplay="inline" />
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
            <StatCard label="生效指数" value={String(data.codes.length)} hint={data.codes.join("、")} hintDisplay="inline" />
          </Grid.Col>
        </Grid>
        <Text size="sm" c="dimmed">最近调度 {formatDateTimeLabel(data.last_slot)}　·　{data.last_api ?? "—"} 计划 {formatDateTimeLabel(data.last_request_slot)}　·　最近发送 {formatDateTimeLabel(data.last_request_at)}</Text>
        {data.last_failure && <Text size="sm">最近失败 {formatDateTimeLabel(data.last_failure_at)}　{data.last_failure}</Text>}
        {data.codes.map(code => {
          const item = data.indices[code];
          const missing = item?.missing_times ?? [];
          const missingVolume = item?.base?.dates?.filter(day => item.base?.volumes?.[day] == null) ?? [];
          return (
            <Stack key={code} gap="xs">
              <Text fw={600}>{code}　截至 {item?.last_minute ?? "—"}　已收 {item?.count ?? "—"} / {item?.expected ?? "—"}</Text>
              {missing.length > 0 && <Text size="sm">缺少 {missing.length} 个点，最早 {missing[0]}，已等待 {item.lag_seconds} 个交易秒</Text>}
              {missing.length > 1 && <details><summary>全部缺失时间</summary><Text size="sm">{missing.join("、")}</Text></details>}
              {!!item?.conflicts?.length && <Text size="sm">冲突时间 {item.conflicts.join("、")}</Text>}
              <Text size="sm">午间 {item?.verified?.lunch ? "已核齐" : "未核齐"}　·　收盘 {item?.verified?.closed ? "已核齐" : "未核齐"}　·　昨收 {item?.base?.pre_close ?? "—"}　·　五日成交量 {item?.base?.volume_sum == null ? "待补" : Number(item.base.volume_sum) === 0 ? "合计为零，无法计算量比" : "已齐"}</Text>
              {!!missingVolume.length && <Text size="sm">缺少成交量 {missingVolume.join("、")}</Text>}
              <Text size="sm" c="dimmed">最近检查 {formatDateTimeLabel(item?.checked_at ?? null)}　·　最近计划 {formatDateTimeLabel(item?.last_attempt ?? null)}</Text>
              <Text size="sm" c="dimmed">最近放行 {formatDateTimeLabel(item?.last_release ?? null)}　·　最近发送 {formatDateTimeLabel(item?.last_sent ?? null)}　·　本次检查 {item?.send_status && `${results[item.send_status]} · `}{item?.last_result ? results[item.last_result] ?? item.last_result : "尚未检查"}</Text>
              <Text size="sm" c="dimmed">最近接收 {formatDateTimeLabel(item?.last_received ?? item?.received_at ?? null)}　·　最近发布 {formatDateTimeLabel(item?.last_published ?? null)}</Text>
              <Text size="sm" c="dimmed">盘后恢复 {item?.recovery_attempts ?? 0} 次{item?.recovery_reason && `（${recoveryReasons[item.recovery_reason]}）`}　·　下次检查 {formatDateTimeLabel(item?.next_check ?? null)}</Text>
            </Stack>
          );
        })}
      </>}
    </SectionCard>
  );
}
