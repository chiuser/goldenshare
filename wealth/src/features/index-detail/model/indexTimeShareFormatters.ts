import type { IndexTimeShareSnapshot } from "../api/indexTimeShareAdapter";

// Shift the decimal point as text. In particular, never divide a rounded lot count again.
export function formatMinute(value: string | null, signed = false, scale = 0) {
  if (value === null) return "—";
  const [raw, exponent] = value.replace(/^[-+]/, "").toLowerCase().split("e");
  const [whole, fraction = ""] = raw.split(".");
  const digits = whole + fraction;
  const pos = whole.length + Number(exponent ?? 0) + 2 - scale;
  const amount = pos < 0 ? 0n : BigInt(digits.padEnd(pos, "0").slice(0, pos) || "0")
    + ((digits[pos] ?? "0") >= "5" ? 1n : 0n);
  const prefix = !amount ? "" : value.startsWith("-") ? "-" : signed ? "+" : "";
  return `${prefix}${amount / 100n}.${String(amount % 100n).padStart(2, "0")}`;
}

// Tick steps are whole hundredths. Divide before rounding, so 0.075% is displayed as 0.08%.
export function formatAxisPercent(offset: number, close: number, precision: number) {
  const [raw, exp] = close.toExponential().split("e");
  const digitsOnly = raw.replace(".", "");
  const scale = precision + digitsOnly.length - 1 - Number(exp);
  const denominator = BigInt(digitsOnly) * 10n ** BigInt(Math.max(-scale, 0));
  const numerator = BigInt(Math.round(Math.abs(offset) * 100)) * 10n ** BigInt(Math.max(scale, 0));
  const rounded = (2n * numerator + denominator) / (2n * denominator);
  const digits = String(rounded).padStart(precision + 1, "0");
  const prefix = !rounded ? "" : offset < 0 ? "-" : "+";
  return prefix + digits.slice(0, -precision) + "." + digits.slice(-precision) + "%";
}

export function minuteStatus(s: IndexTimeShareSnapshot) {
  const messages: string[] = [];
  if (s.coverage === "waiting") messages.push("等待当日分钟数据");
  if (s.coverage === "partial" && s.lastMinute) {
    const last = s.lastMinute;
    const tail = s.missingTimes.filter(time => time > last);
    const count = s.missingTimes.length - tail.length;
    if (count) messages.push(`已到数据中缺 ${count} 个分钟`);
    if (tail.length) messages.push("等待 " + tail[0].slice(0, 5)
      + (tail.length > 1 ? "–" + tail.at(-1)!.slice(0, 5) : ""));
  }
  if (s.settlement === "pending") messages.push("分钟数据核对中");
  if (s.settlement === "unverified") messages.push(s.session === "lunch" ? "上午数据未核对" : "收盘数据未核对");
  if (s.basePending) messages.push("等待基准数据");
  return messages.join(" · ");
}

export const sessionLabels = {
  pre_open: "今日尚未开盘", trading: "交易中", lunch: "午间休市", closed: "已收盘", non_trading_day: "今日休市",
};
