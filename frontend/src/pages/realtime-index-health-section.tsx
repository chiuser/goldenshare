import { Badge, Grid, Group, Loader, Table, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";

import { apiRequest } from "../shared/api/client";
import type { OpsRealtimeIndexHealthResponse } from "../shared/api/realtime-types";
import { formatDateTimeLabel } from "../shared/date-format";
import { AlertBar } from "../shared/ui/alert-bar";
import { OpsTable, OpsTableCell, OpsTableHeaderCell } from "../shared/ui/ops-table";
import { SectionCard } from "../shared/ui/section-card";
import { StatCard } from "../shared/ui/stat-card";

const statusLabels: Record<string, string> = {
  open: "采集时段", idle: "非采集时段", market_closed: "非交易日", disabled: "已停用",
};
const errorLabels: Record<string, string> = {
  calendar_missing: "缺少交易日历", universe_unavailable: "首页指数名单不可用",
  write_unconfirmed: "部分写入未确认", rate_limited: "请求被限速", not_claimed: "未取得采集权",
  "rt_idx_k.source_deadline_exceeded": "源请求超时", "rt_idx_k.slot_missed": "错过请求时刻",
  "rt_idx_k.source_payload_invalid": "源响应格式异常", source_connection_failed: "源连接失败",
};

export function RealtimeIndexHealthSection() {
  const query = useQuery({
    queryKey: ["ops", "realtime", "index-rt-daily", "health"],
    queryFn: () => apiRequest<OpsRealtimeIndexHealthResponse>("/api/v1/ops/realtime/index-rt-daily/health"),
    refetchInterval: ({ state: { data } }) =>
      data?.page_polling_enabled ? data.recommended_poll_interval_seconds * 1000 : false,
  });
  const data = query.data;
  if (query.isLoading) return <Loader size="sm" aria-label="正在读取指数采集状态" />;
  if (query.error || !data) {
    return <AlertBar tone="error" title="读取指数实时日线监控失败">请检查采集服务和 Redis 连接。</AlertBar>;
  }
  const thread = data.thread_running === null ? "未知" : data.thread_running ? "运行中" : "未运行";
  return (
    <SectionCard
      title="指数实时日线"
      description="每个指数保留当日最新一条。某次没有返回的指数仍可能有较早的行情。"
      action={
        <Group gap="xs">
          <Badge variant="light">{statusLabels[data.collection_status] ?? "状态未知"}</Badge>
          <Text size="sm" c="dimmed">{data.page_polling_enabled ? "自动刷新" : "暂停刷新"}</Text>
        </Group>
      }
    >
      {data.last_error && (
        <AlertBar tone="warning" title="指数采集异常">
          {errorLabels[data.last_error] ?? "请检查采集日志"}（{data.last_error}）
        </AlertBar>
      )}
      <Grid>
        <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
          <StatCard label="采集线程" value={thread} hint={`应用版本 ${data.applied_version ?? "—"} · 名单 ${data.universe_version ?? "—"}`} hintDisplay="inline" />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
          <StatCard label="今日可读指数" value={`${data.readable_count} / ${data.target_count}`} hint={`最近写入 ${formatDateTimeLabel(data.last_write_at)}`} hintDisplay="inline" />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
          <StatCard label="本轮返回 / 有效 / 更新" value={`${data.fetched_rows ?? "—"} / ${data.valid_count ?? "—"} / ${data.updated_count ?? "—"}`} hint={`累计跳过 ${data.skipped_slots ?? "—"} 次`} hintDisplay="inline" />
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 6, xl: 3 }}>
          <StatCard label="最近一分钟请求 / 上限" value={`${data.calls_last_minute ?? "—"} / ${data.max_calls_per_minute}`} hint={`累计未确认出站 ${data.unknown_attempts ?? "—"} 次`} hintDisplay="inline" />
        </Grid.Col>
      </Grid>
      <Text size="sm" c="dimmed">
        采集进程 {data.collector_id ?? "—"} · 最近活动与统计时间 {formatDateTimeLabel(data.activity_at)}
      </Text>
      <Text size="sm">
        计划 {formatDateTimeLabel(data.scheduled_at)} · 请求 {formatDateTimeLabel(data.request_at)} · 返回 {formatDateTimeLabel(data.response_at)} · 耗时 {data.request_ms === null ? "—" : `${data.request_ms.toFixed(0)} ms`}
      </Text>
      {data.last_failure && (
        <Text size="sm" c="dimmed">
          最近失败 {formatDateTimeLabel(data.last_failure_at)} · {errorLabels[data.last_failure] ?? data.last_failure}
        </Text>
      )}
      {data.missing_codes.length > 0 && <Text size="sm">本轮未取得有效行情　{data.missing_codes.join("、")}</Text>}
      {data.abnormal_codes.length > 0 && <Text size="sm">数据异常　{data.abnormal_codes.join("、")}</Text>}
      {data.unknown_codes.length > 0 && <Text size="sm">写入未确认　{data.unknown_codes.join("、")}</Text>}
      {!data.readable_count && <AlertBar tone="neutral" title="今日暂无可读指数行情" />}
      {data.items.length > 0 && (
        <OpsTable>
          <Table.Thead>
            <Table.Tr>
              <OpsTableHeaderCell align="left">指数代码</OpsTableHeaderCell>
              <OpsTableHeaderCell>源行情时间（上海）</OpsTableHeaderCell>
              <OpsTableHeaderCell>行情延迟</OpsTableHeaderCell>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.items.map((item) => (
              <Table.Tr key={item.ts_code}>
                <OpsTableCell align="left">{item.ts_code}</OpsTableCell>
                <OpsTableCell>{item.trade_time ?? "—"}</OpsTableCell>
                <OpsTableCell>{item.stale === null ? "—" : item.stale ? "已延迟" : "未延迟"}</OpsTableCell>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </OpsTable>
      )}
    </SectionCard>
  );
}
