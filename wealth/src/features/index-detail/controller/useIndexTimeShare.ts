import { useEffect, useRef, useState } from "react";
import { getAuthEpoch, onLoginChange, readLoginIdentity } from "../../auth/model/authStorage";
import { IndexDetailApiError } from "../api/indexDetailApiClient";
import { indexDetailRequests } from "../api/indexDetailRequestScheduler";
import { type IndexTimeShareSnapshot, TimeShareContractError } from "../api/indexTimeShareAdapter";
import { fetchIndexTimeShare } from "../api/indexTimeShareApi";
import { beijingDate } from "../model/indexTimeShareGrid";

const PERIOD = 5_000;
const DAY = 86_400_000;
type Snapshot = IndexTimeShareSnapshot;
interface State {
  snapshot: Snapshot | null;
  notice: string;
  retryable: boolean;
}
const initial: State = { snapshot: null, notice: "正在加载分时行情", retryable: false };

export function shouldPoll(snapshot: Snapshot) {
  switch (snapshot.session) {
    case "trading": return true;
    case "lunch": return snapshot.settlement === "pending";
    case "closed": return snapshot.settlement === "pending" || snapshot.basePending
      || snapshot.coverage === "waiting" || snapshot.coverage === "partial";
    default: return false;
  }
}

function failure(error: unknown) {
  if (error instanceof TimeShareContractError) {
    console.error("分时响应字段不符合合同", error.message);
    return { notice: "分时数据暂不可用", stop: true, retryable: true };
  }
  if (error instanceof IndexDetailApiError) {
    if (error.status === 401 || error.status === 403)
      return { notice: error.status === 401 ? "登录已失效" : "暂无查看权限", stop: true };
    if (error.status === 400) return { notice: "分时请求参数有误", stop: true };
    if (error.status === 404 && error.code === "INDEX_MINUTE_NOT_ENABLED")
      return { notice: "该指数尚未启用分时", stop: true };
    if (error.status < 500) return { notice: "分时数据暂不可用", stop: true, retryable: true };
    if (error.code === "REALTIME_FEED_UNAVAILABLE") return { notice: "分时行情暂未就绪" };
    if (error.code === "REALTIME_STATE_UNAVAILABLE") return { notice: "分时行情暂不可用", keep: true };
  }
  return { notice: error instanceof DOMException && error.name === "TimeoutError"
    ? "分时请求超时，正在重试" : "分时更新失败，正在重试", keep: true };
}

export function useIndexTimeShare(tsCode: string, requests = indexDetailRequests) {
  const [state, setState] = useState(initial);
  const retry = useRef<() => void>(() => {});
  useEffect(() => {
    let current: Snapshot | null = null;
    let active: AbortController | undefined;
    let tick: number | undefined;
    let boundary: number | undefined;
    let timeout: number | undefined;
    let stopped = false;
    let disposed = false;
    let serverTime = Date.now();
    let received = performance.now();
    let epoch = getAuthEpoch();
    const unsubscribe = onLoginChange(endLogin);
    const login = unsubscribe && readLoginIdentity();
    const now = () => serverTime + (performance.now() - received);

    function cancelRequest() {
      window.clearTimeout(timeout);
      active?.abort();
      active = undefined;
    }

    function cancel() {
      cancelRequest();
      window.clearTimeout(tick);
      window.clearTimeout(boundary);
    }

    function endLogin() {
      stopped = true;
      cancel();
      current = null;
      setState({ snapshot: null, notice: "登录状态已变化", retryable: false });
    }

    function sameUser() {
      const latest = getAuthEpoch();
      if (login ? login === readLoginIdentity() : epoch === latest) {
        // A different tab renewed this login. Retire its old request, keeping the chart and clock.
        if (epoch !== latest) cancelRequest();
        epoch = latest;
        return true;
      }
      endLogin();
      return false;
    }

    function newDay(stamp: number) {
      cancel();
      current = null;
      serverTime = stamp;
      received = performance.now();
      setState(initial);
      start();
    }

    function wakeAtBoundary() {
      window.clearTimeout(boundary);
      const stamp = now();
      const date = beijingDate(stamp);
      const midnight = Date.parse(date + "T00:00:00+08:00") + DAY;
      const times = current?.session === "non_trading_day" ? [] :
        ["09:30", "13:00"].map(t => Date.parse(`${date}T${t}:00+08:00`));
      const next = times.find(t => t > stamp) ?? midnight;
      boundary = window.setTimeout(() => {
        if (next === midnight) newDay(now());
        else start();
      }, Math.ceil(next - stamp));
    }

    function failed(error: unknown) {
      const reason = failure(error);
      if (reason.stop) {
        stopped = true;
        cancel();
      }
      current = reason.keep && current?.tradeDate === beijingDate(now()) && current.points.length
        ? { ...current, livePoint: null } : null;
      setState({ snapshot: current, notice: current ? "更新失败" : reason.notice,
        retryable: reason.retryable ?? !reason.stop });
    }

    function start() {
      if (disposed || stopped || document.hidden || !sameUser()) return;
      wakeAtBoundary();
      if (active) return;
      window.clearTimeout(tick);
      const controller = new AbortController();
      active = controller;
      const valid = () => !disposed && !document.hidden && sameUser() && active === controller;
      const issued = now();
      const issuedDay = beijingDate(issued);
      const wallDayAtStart = beijingDate(Date.now());
      const deadline = performance.now() + PERIOD;
      const timeoutError = () => new DOMException("分时请求超时", "TimeoutError");
      function checkDeadline() {
        if (!valid()) throw new DOMException("请求已撤销", "AbortError");
        if (performance.now() >= deadline) throw timeoutError();
      }
      function expire() {
        const error = timeoutError();
        active = undefined;
        controller.abort(error);
        failed(error);
      }
      // Register timeout before the next tick. A stalled first request must not disarm the clock.
      timeout = window.setTimeout(() => {
        if (valid()) expire();
      }, PERIOD);
      tick = window.setTimeout(start, PERIOD);
      void requests.run("chart", () => fetchIndexTimeShare(tsCode, controller, checkDeadline), controller.signal).then(next => {
        checkDeadline();
        const responseDay = next.asOf.slice(0, 10);
        const wall = Date.now();
        const today = beijingDate(wall);
        // Server time at receipt trails by the transfer delay. A reply can beat the midnight timer.
        if (today === beijingDate(issued + DAY) && (wallDayAtStart === issuedDay || responseDay === today)) {
          newDay(wall);
          return;
        }
        if (responseDay !== issuedDay) throw new TimeShareContractError("as_of");
        serverTime = Date.parse(next.asOf);
        received = performance.now();
        current = next;
        setState({ snapshot: current, notice: "", retryable: false });
        if (!shouldPoll(next)) window.clearTimeout(tick);
        wakeAtBoundary();
      }).catch(error => {
        if (!valid()) return;
        if (performance.now() >= deadline) expire();
        else failed(error);
      }).finally(() => {
        if (active === controller) {
          window.clearTimeout(timeout);
          active = undefined;
        }
      });
    }

    function visibility() {
      if (!sameUser()) return;
      cancel();
      if (document.hidden) {
        if (current) {
          current = { ...current, livePoint: null };
          setState(s => ({ ...s, snapshot: current }));
        }
        return;
      }
      serverTime = Date.now();
      received = performance.now();
      if (current && current.asOf.slice(0, 10) !== beijingDate(serverTime)) {
        current = null;
        setState(initial);
      }
      start();
    }

    retry.current = () => { stopped = false; start(); };
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("storage", sameUser);
    setState(initial);
    start();
    return () => {
      disposed = true;
      cancel();
      unsubscribe?.();
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("storage", sameUser);
    };
  }, [tsCode, requests]);
  return { ...state, retry: () => retry.current() };
}
