// Run against the approved same-origin site with that site's isolated Playwright storage state.
// No request interception or data replacement. Never print credentials or raw responses.
import assert from "node:assert/strict";
import { parseArgs } from "node:util";
import { pathToFileURL } from "node:url";

const { values: args } = parseArgs({ options: {
  "base-url": { type: "string" }, "ts-code": { type: "string", default: "000001.SH" },
  output: { type: "string" }, width: { type: "string", default: "1600" }, height: { type: "string", default: "1200" },
} });
const origin = new URL(args["base-url"]).origin;
const code = args["ts-code"];
const state = process.env.WEALTH_STORAGE_STATE;
assert(state, "请用 WEALTH_STORAGE_STATE 指定目标环境已登录的隔离会话文件");
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE
  ? pathToFileURL(process.env.PLAYWRIGHT_MODULE).href : "../../frontend/node_modules/playwright/index.mjs");
const browser = await chromium.launch({ headless: true, channel: "chromium",
  ignoreDefaultArgs: ["--disable-back-forward-cache"] });
const viewport = { width: Number(args.width), height: Number(args.height) };
const context = await browser.newContext({ viewport, storageState: state });
const page = await context.newPage();
const errors = [], requests = [];
const path = "/api/v1/realtime/index-rt-min";
const button = name => page.getByRole("button", { name, exact: true });
const minute = url => new URL(url).pathname === path;
const next = () => page.waitForResponse(r => minute(r.url()) && r.status() !== 401);
page.on("pageerror", e => errors.push(e.name));
page.on("console", e => { if (e.type() === "error") errors.push("console error"); });
page.on("request", r => { if (minute(r.url())) requests.push(r.url()); });
page.on("response", r => {
  if (new URL(r.url()).pathname.startsWith("/api/") && r.status() >= 400) {
    errors.push([new URL(r.url()).pathname, r.status()]);
  }
});

// Compare source decimals exactly, independently of the page formatter.
function aligned(values) {
  const parts = values.map(value => {
    assert.equal(typeof value, "string");
    const [raw, exp] = value.toLowerCase().split("e");
    const [whole, fraction = ""] = raw.split(".");
    return [BigInt(whole + fraction), fraction.length - Number(exp ?? 0)];
  });
  const scale = Math.max(...parts.map(([, n]) => n));
  return parts.map(([n, precision]) => n * 10n ** BigInt(scale - precision));
}

function check(data) {
  assert.equal(data.ts_code, code);
  assert.equal(data.freq, "1MIN");
  assert.equal(typeof data.base_pending, "boolean");
  assert.equal(typeof data.volume_base_ready, "boolean");
  assert.equal(data.last_minute, data.points.at(-1)?.time ?? null);
  assert(data.points.length + data.missing_times.length <= 241);
  assert(["waiting","partial","complete","empty"].includes(data.coverage));
  assert(["pending","unverified","verified","not_due"].includes(data.settlement));
  assert(["pre_open","trading","lunch","closed","non_trading_day"].includes(data.session));
  assert.equal(data.trade_date, data.session === "non_trading_day" ? null : data.as_of.slice(0, 10));
  if (data.live_point) assert.deepEqual(Object.keys(data.live_point).sort(), ["point","time"]);
  const expected = [];
  for (const [first, last] of [[570,690], [781,900]]) {
    for (let i = first; i <= last; i++) {
      const time = new Date(i * 60000).toISOString().slice(11, 19);
      if (data.expected_through && time <= data.expected_through) expected.push(time);
    }
  }
  const points = new Map(data.points.map(p => [p.time, p]));
  assert.deepEqual(data.points.map(p => p.time), expected.filter(t => points.has(t)));
  assert.deepEqual(data.missing_times, expected.filter(t => !points.has(t)));
  for (const p of data.points) {
    assert.deepEqual(Object.keys(p).sort(), ["amount","change","change_pct","point","time","vol","volume_direction","volume_ratio"]);
    assert([null,"UP","DOWN","FLAT"].includes(p.volume_direction));
    for (const v of [p.change,p.change_pct,p.vol,p.volume_ratio,p.amount]) {
      assert(v === null || (typeof v === "string" && v && Number.isFinite(Number(v))));
    }
    if (Number(data.pre_close)) {
      const [point, close, change] = aligned([p.point, data.pre_close, p.change]);
      assert.equal(change, point - close);
    } else assert.equal(p.change, null);
    const i = expected.indexOf(p.time);
    const prior = i ? points.get(expected[i - 1])?.point : Number(data.pre_close) ? data.pre_close : null;
    if (p.vol === null || !prior) assert.equal(p.volume_direction, null);
    else {
      const [now, previous] = aligned([p.point, prior]);
      assert.equal(p.volume_direction, now > previous ? "UP" : now < previous ? "DOWN" : "FLAT");
    }
  }
}

function value(v, sign = false, div = 1) {
  if (v === null) return "—";
  const text = (Number(v) / div).toLocaleString("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2,
    useGrouping: false, signDisplay: sign ? "exceptZero" : "auto" });
  return text === "-0.00" ? "0.00" : text;
}

try {
  await page.goto(`${origin}/wealth/market/index/${encodeURIComponent(code)}`);
  await page.locator(".index-detail-chart-region .detail-chart-workspace").waitFor();
  const rail = page.getByLabel("指数右侧信息栏");
  const railContent = await rail.innerText();
  assert.equal(requests.length, 0);
  assert(await button("分时").isEnabled(), "分时未开放");
  const direct = await page.evaluate(async url => {
    const r = await fetch(url, { headers: { Authorization: "Bearer " + localStorage.getItem("wealth.auth.access-token") } });
    if (!r.ok || r.headers.get("Cache-Control") !== "no-store") throw Error("独立登录查询失败 " + r.status);
    return r.json();
  }, `${path}?ts_code=${code}`);
  check(direct);
  await button("分时").evaluate(el => el.addEventListener("click", () => performance.mark("time-share-enter"), { once: true }));
  const started = Date.now();
  const [res] = await Promise.all([next(), button("分时").click()]);
  assert.equal(res.status(), 200);
  assert.equal(res.url(), `${origin}${path}?ts_code=${code}`);
  assert.equal(res.headers()["cache-control"], "no-store");
  const data = await res.json();
  check(data);
  assert(data.points.length, "当前没有正式分钟，图形验收待执行");
  const plot = page.locator(".ts-plot");
  await plot.waitFor();
  const visibleMs = Date.now() - started;
  const timing = await page.evaluate(url => {
    const entry = performance.getEntriesByName(url, "resource").at(-1);
    const enter = performance.getEntriesByName("time-share-enter").at(-1).startTime;
    return { beforeFetchMs: entry.startTime - enter, fetchMs: entry.responseEnd - entry.startTime,
      afterResponseMs: performance.now() - entry.responseEnd, encodedBytes: entry.encodedBodySize,
      transferBytes: entry.transferSize };
  }, res.url());
  assert.equal(await page.locator(".index-detail-chart-region .detail-chart-workspace").count(), 0);
  assert.equal(await plot.locator('[data-series="volume"]').count(), data.points.filter(p => p.vol !== null).length);
  assert.equal(await plot.locator('[data-series="live"]').count(), data.live_point ? 1 : 0);
  const colors = await plot.locator('[data-series="volume"]').evaluateAll(bars => bars.map(b => b.dataset.tone));
  assert.deepEqual(colors, data.points.filter(p => p.vol !== null).map(p => p.volume_direction?.toLowerCase() ?? "flat"));
  assert.equal(await plot.locator('[data-series="ratio"]').count() > 0, data.points.some(p => p.volume_ratio !== null));
  assert.equal(await plot.locator(".ts-legend").count(), 3);
  for (const label of ["09:30", "11:30", "15:00"]) assert(await plot.getByText(label, { exact: true }).isVisible());
  const main = await plot.locator(".ts-main").innerText();
  assert(main.includes(data.trade_date) && main.includes(data.last_minute) && main.includes(value(data.points.at(-1).point)));
  assert(await plot.locator(".ts-main").evaluate(el => el.scrollWidth <= el.clientWidth));
  const bounds = await plot.boundingBox();
  const [left, right] = await plot.evaluate(el => {
    const xs = [...el.querySelectorAll("line.ts-grid")].filter(l => l.getAttribute("x1") === l.getAttribute("x2"))
      .map(l => Number(l.getAttribute("x1")));
    return [Math.min(...xs), Math.max(...xs)];
  });
  const points = data.points;
  const picked = new Set([points[0], points[Math.floor(points.length / 2)],
    ...points.filter(p => ["11:30:00", "13:01:00"].includes(p.time)), points.at(-1)]);
  for (const p of picked) {
    const [hour, min] = p.time.split(":").map(Number);
    const slot = hour * 60 + min - (hour < 12 ? 570 : 660);
    const x = bounds.x + left + (right - left) * slot / 240;
    for (const fraction of [.22, .64, .86]) {
      await page.mouse.move(Math.round(x), bounds.y + bounds.height * fraction);
      const tip = page.getByRole("tooltip");
      await tip.waitFor();
      assert.equal(await tip.locator("strong").innerText(), p.time.slice(0, 5));
      assert.deepEqual(await tip.locator("dd").allTextContents(), [value(p.point), value(p.change, true),
        p.change_pct === null ? "—" : value(p.change_pct, true) + "%",
        p.vol === null ? "—" : value(p.vol, false, 1e6) + " 万手", value(p.volume_ratio)]);
      const rect = await tip.boundingBox();
      assert(rect.x >= bounds.x && rect.x + rect.width <= bounds.x + bounds.width);
    }
  }
  assert.equal(await rail.innerText(), railContent);
  if (args.output) await page.screenshot({ path: args.output });
  await page.mouse.move(0, 0);
  await page.getByRole("tooltip").waitFor({ state: "detached" });
  if (data.session === "trading") {
    const follow = await next();
    check(await follow.json());
    // A restored document really becomes hidden and visible. Freezing a focused
    // Playwright target alone does not guarantee either transition.
    await page.evaluate(() => {
      const record = () => {
        performance.mark("time-share-" + document.visibilityState);
        if (!document.hidden) document.removeEventListener("visibilitychange", record);
      };
      document.addEventListener("visibilitychange", record);
      window.addEventListener("pageshow", event => {
        if (event.persisted) performance.mark("time-share-restored");
      }, { once: true });
    });
    await page.goto("about:blank");
    const [resume] = await Promise.all([next(), page.goBack({ waitUntil: "commit" })]);
    check(await resume.json());
    await plot.waitFor();
    assert(await page.evaluate(() => performance.getEntriesByName("time-share-restored").length === 1),
      "浏览器未恢复原文档，不能将重新加载算作恢复");
    const transitions = await page.evaluate(() => performance.getEntriesByType("mark")
      .map(e => e.name).filter(n => ["time-share-hidden", "time-share-visible"].includes(n)));
    assert.deepEqual(transitions, ["time-share-hidden", "time-share-visible"]);
  }
  await button("日K").click();
  await page.locator(".index-detail-chart-region .detail-chart-workspace").waitFor();
  const [again] = await Promise.all([next(), button("分时").click()]);
  check(await again.json());
  await plot.waitFor();
  assert.equal(await rail.innerText(), railContent);
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ code, viewport, date: data.trade_date, asOf: data.as_of, status: data.session,
    last: data.last_minute, count: points.length, coverage: data.coverage, settlement: data.settlement,
    basePending: data.base_pending, inspected: [...picked].map(p => p.time), requests: requests.length,
    bodyBytes: (await res.body()).length, visibleMs, timing, errors }));
} finally {
  await browser.close();
}
