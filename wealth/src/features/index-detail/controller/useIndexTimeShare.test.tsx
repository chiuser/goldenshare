import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { clearAuthSession, saveAuthSession } from "../../auth/model/authStorage";
import { IndexDetailRequestScheduler } from "../api/indexDetailRequestScheduler";
import { adaptIndexTimeShare } from "../api/indexTimeShareAdapter";
import { openingQuote, partialQuote } from "../testing/indexTimeShareFixture";
import { shouldPoll, useIndexTimeShare } from "./useIndexTimeShare";

const send = vi.fn<typeof fetch>();
const code = "000001.SH";
const start = () => renderHook(() => useIndexTimeShare(code, requests));
let requests: IndexDetailRequestScheduler;
const response = (data: unknown = openingQuote, status = 200) => new Response(JSON.stringify(data), { status });
const flush = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
function visibility(hidden: boolean) {
  vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
  act(() => { document.dispatchEvent(new Event("visibilitychange")); });
}
beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(openingQuote.as_of));
  requests = new IndexDetailRequestScheduler();
  vi.stubGlobal("fetch", send.mockReset().mockImplementation(async () => response()));
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// Mirror another tab writing the fields from TokenResponse. This tab's auth module
// has not run saveAuthSession("refresh") and receives a browser storage event.
const login = { username: "demo", token: "old", refresh_token: "old-refresh", is_admin: false };
function renewElsewhere() {
  localStorage.setItem("wealth.auth.access-token", "new");
  localStorage.setItem("wealth.auth.refresh-token", "new-refresh");
  act(() => { window.dispatchEvent(new StorageEvent("storage", { key: "wealth.auth.access-token" })); });
}

it("keeps the chart through a same-tab renewal and replays with the fresh token", async () => {
  saveAuthSession(login);
  send.mockResolvedValueOnce(response({}, 401))
    .mockResolvedValueOnce(response({ ...login, token: "renewed", refresh_token: "rotated" }));
  const { result } = start();
  await flush();
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  expect(new Headers(send.mock.calls[2][1]?.headers).get("Authorization")).toBe("Bearer renewed");
  await flush(5000);
  expect(send).toHaveBeenCalledTimes(4);
});

it("stops on a cross-tab login notification even if the account name did not change", async () => {
  saveAuthSession(login);
  const { result } = start();
  await flush();
  const other = new BroadcastChannel("wealth.auth.login-change");
  const delivered = new BroadcastChannel("wealth.auth.login-change");
  try {
    await act(async () => {
      const notification = new Promise<void>(resolve => { delivered.onmessage = () => resolve(); });
      other.postMessage(null);
      await notification;
    });
    await flush(10000);
    expect(result.current.snapshot).toBeNull();
    expect(result.current.notice).toBe("登录状态已变化");
    expect(send).toHaveBeenCalledOnce();
  } finally {
    delivered.close();
    other.close();
  }
});

it.each([true, false])("continues after a second tab renews credentials (existing login: %s)", async existing => {
  if (existing) localStorage.setItem("wealth.auth.username", login.username);
  else saveAuthSession(login);
  let finish!: (response: Response) => void;
  send.mockImplementationOnce(async () => response(partialQuote))
    .mockImplementationOnce(() => new Promise(r => { finish = r; }));
  const { result } = start();
  await flush(5000);
  renewElsewhere();
  finish(response({}, 401));
  await flush(4999);
  expect(result.current.snapshot?.lastMinute).toBe("09:32:00");
  expect(send).toHaveBeenCalledTimes(2);
  await flush(1);
  expect(send).toHaveBeenCalledTimes(3);
  expect(new Headers(send.mock.calls[2][1]?.headers).get("Authorization")).toBe("Bearer new");
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
});

it.each(["demo", "someone-else"])("discards the chart after a fresh login by %s", async username => {
  saveAuthSession(login);
  const { result } = start();
  await flush();
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  saveAuthSession({ ...login, username, token: "new-login" });
  act(() => { window.dispatchEvent(new StorageEvent("storage")); });
  await flush(10000);
  expect(result.current.snapshot).toBeNull();
  expect(send).toHaveBeenCalledOnce();
});

it.each([0, 2000])("restarts once across midnight with %i ms of previous response delay", async lag => {
  // §3.2, 121 morning slots and 120 afternoon slots. Closed without data still polls.
  const am = Array.from({ length: 121 }, (_, i) => 570 + i);
  const pm = Array.from({ length: 120 }, (_, i) => 781 + i);
  const missing = [...am, ...pm].map(m => [Math.floor(m / 60), m % 60, 0].map(n => String(n).padStart(2, "0")).join(":"));
  const closed = { ...openingQuote, as_of: "2026-12-24T23:59:54.500+08:00", session: "closed", coverage: "waiting",
    settlement: "unverified", expected_through: "15:00:00", points: [], last_minute: null, missing_times: missing,
    pre_close: null, volume_base_ready: false };
  const next = { ...openingQuote, trade_date: "2026-12-25", as_of: "2026-12-25T00:00:00.500+08:00",
    session: "pre_open", coverage: "empty", points: [], expected_through: null, last_minute: null,
    pre_close: null, volume_base_ready: false };
  vi.setSystemTime(new Date(closed.as_of));
  send.mockImplementationOnce(() => new Promise(r => setTimeout(() => r(response(closed)), lag)))
    .mockImplementationOnce(() => new Promise(r => setTimeout(() => r(response(next)), 1000)))
    .mockResolvedValue(response(next));
  const { result } = start();
  await flush(2500);
  expect(result.current.snapshot?.session).toBe("closed");
  await flush(12000);
  expect(result.current.snapshot).toMatchObject({ session: "pre_open", tradeDate: "2026-12-25" });
  expect(send).toHaveBeenCalledTimes(3);
});

it.each(["2026-12-23", "2026-12-25"])("rejects a different day %s away from midnight", async day => {
  const log = vi.spyOn(console, "error").mockImplementation(() => {});
  send.mockResolvedValueOnce(response({ ...openingQuote, trade_date: day, as_of: day + "T09:30:05+08:00" }));
  const { result } = start();
  await flush(10000);
  expect(result.current.notice).toBe("分时数据暂不可用");
  expect(log).toHaveBeenCalledWith("分时响应字段不符合合同", "as_of");
  expect(send).toHaveBeenCalledOnce();
});

it.each([4999, 5000, 5084])("checks elapsed time after reading the body at %i ms before timers run", async elapsed => {
  const clock = vi.spyOn(performance, "now").mockReturnValue(0);
  const incoming = response(partialQuote);
  vi.spyOn(incoming, "json").mockImplementation(async () => {
    const data = JSON.parse(await incoming.text());
    clock.mockReturnValue(elapsed);
    return data;
  });
  send.mockResolvedValueOnce(incoming);
  const { result } = start();
  await flush();
  if (elapsed < 5000) expect(result.current.snapshot?.lastMinute).toBe("09:32:00");
  else {
    expect(result.current.notice).toContain("超时");
    expect(result.current.snapshot).toBeNull();
    expect(send.mock.calls[0][1]?.signal?.aborted).toBe(true);
  }
  await flush(5000);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  expect(send).toHaveBeenCalledTimes(2);
});

it("does not dispatch an expired queued quote when its timer is late", async () => {
  const clock = vi.spyOn(performance, "now").mockReturnValue(0);
  let release!: () => void;
  const exclusive = requests.run("forecast", () => new Promise<void>(r => { release = r; }));
  await flush();
  const { result } = start();
  await flush();
  clock.mockReturnValue(5000);
  release();
  await exclusive;
  await flush();
  expect(send).not.toHaveBeenCalled();
  expect(result.current.notice).toContain("超时");
  await flush(5000);
  expect(send).toHaveBeenCalledOnce();
});

it("does not replay a quote after the deadline even if the shared refresh succeeds", async () => {
  saveAuthSession(login);
  const clock = vi.spyOn(performance, "now").mockReturnValue(0);
  send.mockResolvedValueOnce(response({}, 401)).mockImplementationOnce(async () => {
    clock.mockReturnValue(5001);
    return response({ ...login, token: "renewed", refresh_token: "renewed-refresh" });
  });
  const { result } = start();
  await flush();
  expect(send).toHaveBeenCalledTimes(2);
  expect(result.current.notice).toContain("超时");
  await flush(5000);
  expect(send).toHaveBeenCalledTimes(3);
  expect(new Headers(send.mock.calls[2][1]?.headers).get("Authorization")).toBe("Bearer renewed");
});

it.each(["REALTIME_FEED_UNAVAILABLE", "REALTIME_STATE_UNAVAILABLE", "unavailable"])(
  "recovers from first failure %s on the original cadence", async error => {
    send.mockResolvedValueOnce(response({ code: error }, 503));
    const { result } = start();
    await flush();
    expect(result.current.retryable).toBe(true);
    expect(result.current.snapshot).toBeNull();
    await flush(4999);
    expect(send).toHaveBeenCalledOnce();
    await flush(1);
    expect(send).toHaveBeenCalledTimes(2);
    expect(result.current.snapshot?.points[0].change).toBe("-0.2778");
    expect(send.mock.calls[0][0]).toBe("/api/v1/realtime/index-rt-min?ts_code=000001.SH");
    expect(new Headers(send.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer test-access-token");
  });

it("times out a stalled request and ignores late results, including after unmount", async () => {
  let late!: (r: Response) => void;
  send.mockImplementationOnce(() => new Promise(r => { late = r; }));
  const { result, unmount } = start();
  await flush(5000);
  expect(send.mock.calls[0][1]?.signal?.aborted).toBe(true);
  expect(send).toHaveBeenCalledTimes(2);
  late(response(partialQuote));
  await flush();
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  unmount();
  await flush(15000);
  expect(send).toHaveBeenCalledTimes(2);
});

it("counts queued time, cancels the expired entry, and never sends it later", async () => {
  let release!: () => void;
  const exclusive = requests.run("forecast", () => new Promise<void>(resolve => { release = resolve; }));
  await flush();
  const { result } = start();
  await flush(5000);
  expect(result.current.notice).toContain("超时");
  expect(send).not.toHaveBeenCalled();
  release();
  await exclusive;
  await flush();
  expect(send).toHaveBeenCalledOnce();
});

it("drops the live point on failure and hiding, never catches up, replaces with an authoritative empty state", async () => {
  send.mockResolvedValueOnce(response(partialQuote)).mockRejectedValueOnce(new TypeError("offline"));
  const { result } = start();
  await flush();
  expect(result.current.snapshot?.livePoint?.point).toBe("3580");
  await flush(5000);
  expect(result.current.notice).toBe("更新失败");
  expect(result.current.snapshot?.livePoint).toBeNull();
  expect(result.current.snapshot?.points).toHaveLength(2);
  visibility(true);
  await flush(60000);
  expect(send).toHaveBeenCalledTimes(2);
  send.mockRejectedValueOnce(new TypeError("offline")).mockResolvedValueOnce(response({
    ...openingQuote, coverage: "waiting", last_minute: null, missing_times: ["09:30:00"], points: [],
  }));
  visibility(false);
  await flush();
  expect(send).toHaveBeenCalledTimes(3);
  await flush(5000);
  expect(result.current.snapshot?.coverage).toBe("waiting");
  expect(result.current.snapshot?.points).toHaveLength(0);
});

it.each([400, 403, 404])("stops on HTTP %s, including removed codes", async status => {
  send.mockResolvedValueOnce(response()).mockResolvedValueOnce(response({ code: "INDEX_MINUTE_NOT_ENABLED" }, status));
  const { result } = start();
  await flush(20000);
  expect(result.current.snapshot).toBeNull();
  expect(send).toHaveBeenCalledTimes(2);
});

const faults = ["offline", "timeout", "503"] as const;
function failOnce(fault: typeof faults[number]) {
  if (fault === "offline") send.mockRejectedValueOnce(new TypeError("offline"));
  else if (fault === "503") send.mockResolvedValueOnce(response({ code: "REALTIME_STATE_UNAVAILABLE" }, 503));
  else send.mockImplementationOnce((_url, init) => new Promise((_resolve, reject) => {
    init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
  }));
}

it.each(faults)("recovers from %s on entry, visible resume and manual retry", async fault => {
  failOnce(fault);
  const { result } = start();
  await flush(5000);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  visibility(true);
  failOnce(fault);
  visibility(false);
  await flush(5000);
  expect(send).toHaveBeenCalledTimes(4);
  expect(result.current.notice).toBe("");
  send.mockResolvedValueOnce(response({}, 404));
  await flush(5000);
  expect(result.current.retryable).toBe(true);
  failOnce(fault);
  act(() => result.current.retry());
  await flush(5000);
  expect(send).toHaveBeenCalledTimes(7);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
});

it.each(faults)("resumes on Beijing open after %s", async fault => {
  vi.setSystemTime(new Date("2026-12-24T09:29:50+08:00"));
  send.mockResolvedValueOnce(response({ ...openingQuote, as_of: "2026-12-24T09:29:50+08:00",
    coverage: "empty", session: "pre_open", last_minute: null, expected_through: null, points: [] }));
  failOnce(fault);
  const { result } = start();
  await flush(9999);
  expect(send).toHaveBeenCalledOnce();
  await flush(5001);
  expect(send).toHaveBeenCalledTimes(3);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
});

it.each(faults)("discards the prior date, retries %s at midnight, then stops on a holiday", async fault => {
  vi.setSystemTime(new Date("2026-12-24T23:59:59+08:00"));
  const idle = { ...openingQuote, session:"non_trading_day", coverage:"empty", trade_date:null, last_minute:null,
    expected_through:null, points:[] };
  send.mockResolvedValueOnce(response({ ...idle, as_of:"2026-12-24T23:59:59+08:00" }));
  failOnce(fault);
  send.mockResolvedValueOnce(response({ ...idle, as_of:"2026-12-25T00:00:05+08:00" }));
  const { result } = start();
  await flush(1000);
  expect(result.current.snapshot).toBeNull();
  await flush(10000);
  expect(result.current.snapshot?.session).toBe("non_trading_day");
  expect(send).toHaveBeenCalledTimes(3);
});

it("never applies a delayed response to another login", async () => {
  let finish!: (r: Response) => void;
  send.mockImplementationOnce(() => new Promise(r => { finish = r; }));
  const { result } = start();
  await flush();
  clearAuthSession();
  finish(response());
  await flush(10000);
  expect(result.current.snapshot).toBeNull();
  expect(send).toHaveBeenCalledOnce();
});

it("uses the three independent closing conditions and pauses after lunch settlement", () => {
  const closed = { ...adaptIndexTimeShare(openingQuote, code), session: "closed" as const,
    settlement: "unverified" as const, volumeBaseReady: false };
  expect(shouldPoll(closed)).toBe(false);
  expect(shouldPoll({ ...closed, settlement: "verified" })).toBe(false);
  expect(shouldPoll({ ...closed, basePending: true, settlement: "verified" })).toBe(true);
  expect(shouldPoll({ ...closed, settlement: "pending" })).toBe(true);
  expect(shouldPoll({ ...closed, coverage: "partial" })).toBe(true);
  expect(shouldPoll({ ...closed, coverage: "waiting" })).toBe(true);
  expect(shouldPoll({ ...closed, session: "lunch", coverage: "partial" })).toBe(false);
  expect(shouldPoll({ ...closed, session: "lunch", settlement:"pending" })).toBe(true);
});

it.each(faults)("wakes at 13:00 after a settled lunch and retries %s", async fault => {
  // Session contract. Generate an independent 09:30 through 11:30 sequence in UTC.
  const points = Array.from({ length: 121 }, (_, i) => ({
    ...openingQuote.points[0], time: new Date(Date.UTC(2026, 11, 24, 9, 30 + i)).toISOString().slice(11, 19),
    volume_direction: i ? "FLAT" : "DOWN",
  }));
  const lunch = { ...openingQuote, as_of: "2026-12-24T12:59:50+08:00", session: "lunch", settlement: "verified",
    expected_through: "11:30:00", last_minute: "11:30:00", points };
  vi.setSystemTime(new Date(lunch.as_of));
  send.mockResolvedValueOnce(response(lunch));
  failOnce(fault);
  send.mockResolvedValueOnce(response({ ...lunch, session: "trading", settlement: "not_due", as_of: "2026-12-24T13:00:05+08:00" }));
  const { result } = start();
  await flush(9999);
  expect(send).toHaveBeenCalledOnce();
  await flush(1);
  expect(send).toHaveBeenCalledTimes(2);
  if (fault !== "timeout") expect(result.current.notice).toBe("更新失败");
  await flush(5000);
  expect(result.current.snapshot).toMatchObject({ session: "trading", lastMinute: "11:30:00" });
  expect(send).toHaveBeenCalledTimes(3);
});

it("replaces a gap at unchanged last minute and clears all points when the feed loses confirmation", async () => {
  const corrected = { ...partialQuote, missing_times: [], coverage: "complete", live_point: null,
    points: [openingQuote.points[0], { ...openingQuote.points[0], time: "09:31:00", volume_direction: "FLAT" },
      { ...partialQuote.points[1], volume_direction: "UP" }] };
  send.mockResolvedValueOnce(response(partialQuote)).mockResolvedValueOnce(response(corrected))
    .mockResolvedValueOnce(response({ code: "REALTIME_FEED_UNAVAILABLE" }, 503));
  const { result } = start();
  await flush(5000);
  expect(result.current.snapshot?.points.map(p => p.volumeDirection)).toEqual(["DOWN", "FLAT", "UP"]);
  expect(result.current.snapshot?.livePoint).toBeNull();
  await flush(5000);
  expect(result.current.snapshot).toBeNull();
  expect(result.current.notice).toBe("分时行情暂未就绪");
  await flush(5000);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
});

it("coalesces retries, aborts a hidden request and recovers on the first visible tick", async () => {
  send.mockResolvedValueOnce(response({}, 404)).mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValueOnce(response({}, 500));
  const { result } = start();
  await flush(10000);
  expect(send).toHaveBeenCalledOnce();
  expect(result.current.notice).toBe("分时数据暂不可用");
  act(() => { result.current.retry(); result.current.retry(); });
  await flush();
  expect(send).toHaveBeenCalledTimes(2);
  visibility(true);
  expect(send.mock.calls[1][1]?.signal?.aborted).toBe(true);
  visibility(false);
  await flush();
  expect(result.current.notice).toContain("重试");
  await flush(5000);
  expect(result.current.snapshot?.lastMinute).toBe("09:30:00");
  expect(send).toHaveBeenCalledTimes(4);
});
