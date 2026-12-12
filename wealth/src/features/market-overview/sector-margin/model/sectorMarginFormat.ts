const valueFormat = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatSectorMarginValue(value: number, unit: "亿元" | "万股"): string {
  const displayValue = valueFormat.format(value / (unit === "亿元" ? 100_000_000 : 10_000));
  return displayValue === "0.00" ? "<0.01" : displayValue;
}
