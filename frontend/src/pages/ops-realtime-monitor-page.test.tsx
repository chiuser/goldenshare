import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { appTheme } from "../app/theme";
import type {
  OpsRealtimeEtfRtDailyHealthResponse,
  OpsRealtimeIndexHealthResponse,
  OpsRealtimeStockRtDailyHealthResponse,
  OpsRealtimeStockRtMinHealthItem,
  OpsRealtimeStockRtMinHealthResponse,
} from "../shared/api/realtime-types";
import { OpsRealtimeMonitorPage } from "./ops-realtime-monitor-page";

const { apiRequest } = vi.hoisted(() => ({
  apiRequest: vi.fn(),
}));

vi.mock("../shared/api/client", () => ({
  apiRequest,
}));

const indexHealth: OpsRealtimeIndexHealthResponse = {
  enabled: true, collection_status: "open", collector_id: "collector-a", thread_running: true,
  activity_at: "2026-12-14T14:04:40+08:00", universe_version: "1.0.0", applied_version: 2,
  scheduled_at: "2026-12-14T14:04:39+08:00", claimed: true, attempt: "sent",
  request_at: "2026-12-14T14:04:39+08:00", response_at: "2026-12-14T14:04:40+08:00",
  request_ms: 1000, last_write_at: "2026-12-14T14:04:40+08:00", last_error: null,
  last_failure: "rate_limited", last_failure_at: "2026-12-14T14:03:40+08:00",
  skipped_slots: 0, unknown_attempts: 0, calls_last_minute: 20, max_calls_per_minute: 50,
  target_count: 10, fetched_rows: 9, valid_count: 9, updated_count: 7, invalid_rows: 0, unexpected_rows: 0,
  readable_count: 10, missing_codes: ["899050.BJ"], abnormal_codes: [], unknown_codes: [],
  items: ["000001.SH", "399001.SZ", "399006.SZ", "000688.SH", "000300.SH", "000905.SH",
          "000852.SH", "899050.BJ", "000510.SH", "000016.SH"].map((ts_code) => ({
    ts_code, trade_time: ts_code === "899050.BJ" ? "2026-12-14 14:04:12" : "2026-12-14 14:04:38",
    stale: ts_code === "899050.BJ",
  })),
  page_polling_enabled: true, recommended_poll_interval_seconds: 60,
};

const dailyHealth: OpsRealtimeStockRtDailyHealthResponse = {
  feed_key: "tushare_stock_rt_k",
  display_name: "股票实时日线",
  status: "ok",
  enabled: true,
  redis_connected: true,
  collector_running: true,
  collector_id: "collector-a",
  last_request_at: "2026-06-01T10:00:00+08:00",
  last_success_at: "2026-06-01T10:00:01+08:00",
  last_error_at: null,
  last_error_message: null,
  current_batch_id: "daily-batch-1",
  current_batch_age_seconds: 3,
  current_batch_received_at: "2026-06-01T10:00:01+08:00",
  current_batch_published_at: "2026-06-01T10:00:02+08:00",
  snapshot_count: 5300,
  source_row_count: 5300,
  source_elapsed_ms: 120,
  write_elapsed_ms: 30,
  request_count_last_minute: 5,
  max_calls_per_minute: 20,
  poll_interval_seconds: 6,
  is_trading_day: true,
  collection_sessions: ["09:30-11:30", "13:00-15:00"],
  collection_status: "open",
  stale_after_seconds: 20,
  snapshot_ttl_seconds: 259200,
  keep_recent_batches: 3,
  batch_stream_maxlen: 200,
  delta_stream_maxlen: 1000,
  last_batch_event_id: "1-0",
  last_delta_event_id: "2-0",
  delta_count_last_batch: 12,
  page_polling_enabled: true,
  recommended_poll_interval_seconds: 60,
};

function minuteItem(freq: string, overrides: Partial<OpsRealtimeStockRtMinHealthItem> = {}): OpsRealtimeStockRtMinHealthItem {
  return {
    freq,
    feed_key: `tushare_stock_rt_min_${freq.toLowerCase()}`,
    status: "ok",
    enabled: true,
    redis_connected: true,
    collector_running: true,
    collector_id: `collector-${freq}`,
    last_request_at: "2026-06-01T10:00:00+08:00",
    last_success_at: "2026-06-01T10:00:01+08:00",
    last_error_at: null,
    last_error_message: null,
    current_batch_id: `batch-${freq}`,
    current_batch_age_seconds: 5,
    current_batch_received_at: "2026-06-01T10:00:01+08:00",
    current_batch_published_at: "2026-06-01T10:00:02+08:00",
    snapshot_count: 4800,
    source_row_count: 4810,
    source_elapsed_ms: 180,
    write_elapsed_ms: 40,
    request_count_last_minute: 1,
    max_calls_per_minute: 20,
    poll_interval_seconds: 60,
    is_trading_day: true,
    collection_sessions: ["09:30-11:30", "13:00-15:00"],
    collection_status: "open",
    stale_after_seconds: 90,
    snapshot_ttl_seconds: 259200,
    keep_recent_batches: 3,
    batch_stream_maxlen: 200,
    delta_stream_maxlen: 1000,
    last_batch_event_id: `batch-${freq}-event`,
    last_delta_event_id: `delta-${freq}-event`,
    delta_count_last_batch: 8,
    invalid_count: 0,
    invalid_reason_counts: {},
    ...overrides,
  };
}

const minuteHealth: OpsRealtimeStockRtMinHealthResponse = {
  display_name: "股票实时分钟",
  status: "degraded",
  enabled: true,
  configured_freqs: ["1MIN", "5MIN", "15MIN", "30MIN", "60MIN"],
  supported_freqs: ["1MIN", "5MIN", "15MIN", "30MIN", "60MIN"],
  page_polling_enabled: true,
  recommended_poll_interval_seconds: 60,
  items: [
    minuteItem("1MIN", {
      invalid_count: 3,
      invalid_reason_counts: { freq_mismatch: 2, missing_time: 1 },
    }),
    minuteItem("5MIN", { status: "stale", current_batch_age_seconds: 120 }),
    minuteItem("15MIN", { status: "unavailable", last_error_message: "Redis unavailable" }),
    minuteItem("30MIN", { status: "degraded", last_error_message: "provider degraded" }),
    minuteItem("60MIN", {
      status: "disabled",
      enabled: false,
      collection_status: "disabled",
      collector_running: false,
      current_batch_id: null,
    }),
  ],
};

const etfHealth: OpsRealtimeEtfRtDailyHealthResponse = {
  feed_key: "tushare_etf_rt_k",
  display_name: "ETF 实时日线",
  status: "ok",
  enabled: true,
  redis_connected: true,
  collector_running: true,
  collector_id: "collector-etf",
  last_request_at: "2026-06-18T10:15:00+08:00",
  last_success_at: "2026-06-18T10:15:01+08:00",
  last_error_at: null,
  last_error_message: null,
  current_batch_id: "etf-batch-1",
  current_batch_age_seconds: 4,
  current_batch_received_at: "2026-06-18T10:15:01+08:00",
  current_batch_published_at: "2026-06-18T10:15:02+08:00",
  source_snapshot_count: 3309,
  eligible_etf_count: 1395,
  eligible_snapshot_count: 1320,
  snapshot_count: 3309,
  source_row_count: 3309,
  source_elapsed_ms: 240,
  write_elapsed_ms: 35,
  request_count_last_minute: 2,
  max_calls_per_minute: 10,
  poll_interval_seconds: 60,
  is_trading_day: true,
  collection_sessions: ["09:30-11:30", "13:00-15:00"],
  collection_status: "open",
  stale_after_seconds: 180,
  snapshot_ttl_seconds: 259200,
  keep_recent_batches: 3,
  batch_stream_maxlen: 5000,
  delta_stream_maxlen: 200000,
  last_batch_event_id: "etf-batch-event",
  last_delta_event_id: "etf-delta-event",
  delta_count_last_batch: 88,
  invalid_count: 2,
  invalid_reason_counts: { missing_ts_code: 2 },
  segment_counts: { SH: 1727, SZ: 1582 },
  page_polling_enabled: true,
  recommended_poll_interval_seconds: 60,
};

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  render(
    <MantineProvider theme={appTheme}>
      <QueryClientProvider client={queryClient}>
        <OpsRealtimeMonitorPage />
      </QueryClientProvider>
    </MantineProvider>,
  );
}

describe("实时流监控页", () => {
  beforeEach(() => {
    apiRequest.mockReset();
    apiRequest.mockImplementation(async (path: string) => {
      if (path === "/api/v1/ops/realtime/stock-rt-daily/health") return dailyHealth;
      if (path === "/api/v1/ops/realtime/stock-rt-min/health") return minuteHealth;
      if (path === "/api/v1/ops/realtime/etf-rt-daily/health") return etfHealth;
      if (path === "/api/v1/ops/realtime/index-rt-daily/health") return indexHealth;
      if (path === "/api/v1/ops/realtime/index-rt-min/health") return {
        enabled: true, thread_running: true, collection_status: "closed", codes: ["399006.SZ", "000001.SH"],
        startup_version: 3, startup_error: "instance_unconfirmed", startup_at: "2026-12-24T15:02:00+08:00",
        published_version: 3, loaded_version: 2, applied_version: 2, calls_last_minute: { rt_idx_min_daily: 1 },
        activity_at: "2026-12-24T15:01:00+08:00", activity_age_seconds: 72, last_request_at: null,
        last_slot: null, last_success_at: null, skipped_slots: 1, unknown_attempts: 1,
        unknown_by_api: { rt_idx_min_daily: 1 },
        indices: { "000001.SH": { count: 241, expected: 241, recovery_attempts: 1, last_result: "cache_complete",
          send_status: "not_sent", last_sent: "2026-12-24T15:00:40+08:00" }, "399006.SZ": { count: 239, expected: 241, last_minute: "14:59:00",
          missing_times: ["14:58:00", "15:00:00"], lag_seconds: 120, recovery_attempts: 1,
          recovery_reason: "gap", last_result: "publish_unknown", base: { dates: ["2026-12-23"], volumes: {} } } },
        recommended_poll_interval_seconds: 60,
      };
      throw new Error(`unexpected api path: ${path}`);
    });
  });

  it("展示指数分钟实际应用版本、单只缺口及盘后恢复次数", async () => {
    renderPage();
    expect(await screen.findByText("指数实时分钟")).toBeInTheDocument();
    expect(screen.getByText(/3 \/ 2 \/ 2/)).toBeInTheDocument();
    expect(screen.getByText(/缺少 2 个点，最早 14:58:00/)).toBeInTheDocument();
    expect(screen.getByText("14:58:00、15:00:00")).toBeInTheDocument();
    expect(screen.getByText(/盘后恢复 1 次（分钟缺失）/)).toBeInTheDocument();
    expect(screen.getByText(/最近发送.*发布结果未知/)).toBeInTheDocument();
    expect(screen.getByText(/加载版本 3.*无法确认当前采集进程/)).toBeInTheDocument();
    expect(screen.getByText(/本次检查 未发送 · 缓存已齐/)).toBeInTheDocument();
    expect(screen.queryByText(/已发送 · 缓存已齐/)).not.toBeInTheDocument();
    expect(screen.getByText(/距今 72 秒/)).toBeInTheDocument();
    expect(screen.getByText(/上次上报运行中/)).toBeInTheDocument();
    expect(screen.getByText(/发送未确认 1 次（最新 0 \/ 当日 1）/)).toBeInTheDocument();
    expect(screen.getByText(/缺少成交量 2026-12-23/)).toBeInTheDocument();
  });

  it("按指数区分今日可读数、当次漏回与延迟", async () => {
    renderPage();
    expect(await screen.findByText("指数实时日线")).toBeInTheDocument();
    expect(screen.getByText("10 / 10")).toBeInTheDocument();
    expect(screen.getByText("9 / 9 / 7")).toBeInTheDocument();
    expect(screen.getByText(/本轮未取得有效行情.*899050.BJ/)).toBeInTheDocument();
    expect(screen.getByText("已延迟")).toBeInTheDocument();
    expect(screen.getByText(/最近失败.*请求被限速/)).toBeInTheDocument();
    expect(screen.queryByText("指数采集异常")).not.toBeInTheDocument();
    expect(screen.getByText("2026-12-14 14:04:12")).toBeInTheDocument();
  });

  it("指数监控异常不影响原有区块", async () => {
    apiRequest.mockImplementation(async (path: string) => {
      if (path.includes("/index-rt-daily/") || path.includes("/index-rt-min/")) throw new Error("offline");
      if (path.includes("/stock-rt-min/")) return minuteHealth;
      return path.includes("/etf-rt-daily/") ? etfHealth : dailyHealth;
    });
    renderPage();
    expect(await screen.findByText("读取指数实时日线监控失败")).toBeInTheDocument();
    expect(await screen.findByText("读取指数实时分钟监控失败")).toBeInTheDocument();
    expect(screen.getByText("ETF 实时日线")).toBeInTheDocument();
  });

  it("展示股票实时日线、股票实时分钟和 ETF 实时日线", async () => {
    renderPage();

    expect(await screen.findByText("股票实时日线")).toBeInTheDocument();
    expect(await screen.findByText("股票实时分钟")).toBeInTheDocument();
    expect(await screen.findByText("ETF 实时日线")).toBeInTheDocument();
    for (const freq of ["1MIN", "5MIN", "15MIN", "30MIN", "60MIN"]) {
      expect(await screen.findByText(`${freq} 分钟`)).toBeInTheDocument();
    }
    expect(await screen.findByText("1MIN 存在无效行")).toBeInTheDocument();
    expect(await screen.findByText(/freq_mismatch 2 条/)).toBeInTheDocument();
    expect(await screen.findByText("5MIN 刷新滞后")).toBeInTheDocument();
    expect(await screen.findByText("15MIN 暂不可用")).toBeInTheDocument();
    expect(await screen.findByText("provider degraded")).toBeInTheDocument();
    expect(await screen.findByText("ETF 实时日线存在无效行")).toBeInTheDocument();
    expect(await screen.findByText(/SH 1,727 行/)).toBeInTheDocument();
    expect(await screen.findByText("可请求 ETF 覆盖")).toBeInTheDocument();
    expect(await screen.findByText("1,320 / 1,395")).toBeInTheDocument();
    expect(screen.queryByText("活跃池命中")).not.toBeInTheDocument();
    expect((await screen.findAllByText("已停用")).length).toBeGreaterThan(0);
  });

  it("分钟监控读取失败时不影响日线区块展示", async () => {
    apiRequest.mockImplementation(async (path: string) => {
      if (path === "/api/v1/ops/realtime/stock-rt-daily/health") return dailyHealth;
      if (path === "/api/v1/ops/realtime/stock-rt-min/health") throw new Error("minute health failed");
      if (path === "/api/v1/ops/realtime/etf-rt-daily/health") return etfHealth;
      throw new Error(`unexpected api path: ${path}`);
    });

    renderPage();

    expect(await screen.findByText("股票实时日线")).toBeInTheDocument();
    expect(await screen.findByText("读取股票实时分钟监控失败")).toBeInTheDocument();
    expect(await screen.findByText("minute health failed")).toBeInTheDocument();
  });

  it("ETF 监控读取失败时不影响股票日线和分钟区块展示", async () => {
    apiRequest.mockImplementation(async (path: string) => {
      if (path === "/api/v1/ops/realtime/stock-rt-daily/health") return dailyHealth;
      if (path === "/api/v1/ops/realtime/stock-rt-min/health") return minuteHealth;
      if (path === "/api/v1/ops/realtime/etf-rt-daily/health") throw new Error("etf health failed");
      throw new Error(`unexpected api path: ${path}`);
    });

    renderPage();

    expect(await screen.findByText("股票实时日线")).toBeInTheDocument();
    expect(await screen.findByText("股票实时分钟")).toBeInTheDocument();
    expect(await screen.findByText("读取 ETF 实时日线监控失败")).toBeInTheDocument();
    expect(await screen.findByText("etf health failed")).toBeInTheDocument();
  });

  it("只调用 Ops health API，不调用业务快照 API，也不给分钟 health 拼 freq", async () => {
    renderPage();

    await screen.findByText("股票实时分钟");
    await waitFor(() => {
      const paths = apiRequest.mock.calls.map(([path]) => String(path));
      expect(paths).toContain("/api/v1/ops/realtime/stock-rt-daily/health");
      expect(paths).toContain("/api/v1/ops/realtime/stock-rt-min/health");
      expect(paths).toContain("/api/v1/ops/realtime/etf-rt-daily/health");
      expect(paths).toContain("/api/v1/ops/realtime/index-rt-daily/health");
      expect(paths).toContain("/api/v1/ops/realtime/index-rt-min/health");
      expect(paths.some((path) => path.startsWith("/api/v1/realtime/"))).toBe(false);
      expect(paths.some((path) => path.startsWith("/api/v1/realtime/stock-rt-min"))).toBe(false);
      expect(paths.some((path) => path.includes("/stock-rt-min/health?freq="))).toBe(false);
    });
  });
});
