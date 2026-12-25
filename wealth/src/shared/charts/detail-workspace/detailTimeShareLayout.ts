export type Tone = "up" | "down" | "flat" | "blue" | "muted";
export interface PlotValue {
  value: number;
  label: string;
  tone: Tone;
}
export interface TimeShareRow {
  price: PlotValue;
  change: string;
  percent: string;
  direction: Tone;
  volume: PlotValue | null;
  ratio: PlotValue | null;
}
export interface Tick extends PlotValue { right?: string }
export type Axes = [Tick[], Tick[], Tick[]];
export interface TimeShareModel {
  name: string;
  date: string;
  session: string;
  status: string;
  times: string[];
  rows: (TimeShareRow | undefined)[];
  close: string;
  last: number;
  expected: number;
  live: { slot: number; price: number; label: string } | null;
  axes: (heights: number[]) => Axes;
}

export function timeShareLayout(model: TimeShareModel, width: number, height: number) {
  // Design height 1036 = 215 for titles, gaps and time labels + 821 for plots.
  const spacing = Math.min(1, height / 1036);
  const header = [34, 28, 28];
  const plot = height - 90 - 82 * spacing - 43;
  const heights = [442, 197, 182].map(h => plot * h / 821);
  const axes = model.axes(heights);
  const titles = [0, header[0] + 43 * spacing + heights[0], 0];
  titles[2] = titles[1] + header[1] + 31 * spacing + heights[1];
  const top = titles.map((y, i) => y + header[i] + [21, 11, 8][i] * spacing);
  const panels = axes.map((ticks, i) => {
    const bottom = top[i] + heights[i];
    const min = ticks[0]?.value ?? 0;
    const max = ticks.at(-1)?.value ?? 1;
    return { top: top[i], bottom, title: titles[i], ticks,
      y: (v: number) => bottom - (v - min) * heights[i] / (max - min) };
  });
  // Measure the longest formatted label once. All three panels use the same margins.
  const context = typeof CanvasRenderingContext2D === "undefined" ? null : document.createElement("canvas").getContext("2d");
  if (context) context.font = "12px monospace";
  const space = (label: string) => Math.ceil(context?.measureText(label).width ?? label.length * 8) + 18;
  const left = Math.max(75, ...axes.flat().map(t => space(t.label)));
  const right = width - Math.max(70, ...axes.flat().map(t => space(t.right ?? t.label)));
  const step = (right - left) / (model.times.length - 1);
  return { panels, left, right, step, width, height, x: (slot: number) => left + slot * step };
}
export type TimeShareLayout = ReturnType<typeof timeShareLayout>;
