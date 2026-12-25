import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { DetailTimeSharePlot } from "./DetailTimeSharePlot";
import { timeShareLayout, type TimeShareModel } from "./detailTimeShareLayout";

const row = {
  price: { value: 99, label: "99.00", tone: "blue" },
  percent: "-1.00%", change: "-1.00", direction: "down",
  volume: { value: 0, label: "0.00 万手", tone: "flat" },
  ratio: { value: 1, label: "1.00", tone: "blue" },
} as const;
const ticks = [0, 50, 100, 150, 200].map(value => ({ label: String(value), value, tone: "flat" as const }));
const model: TimeShareModel = {
  name: "示例", date: "2026-12-24", session: "交易中", status: "", close: "100.00",
  times: ["09:30:00","09:31:00","09:32:00","09:33:00"], last: 2, expected: 2, rows: [row, undefined, row],
  live: { slot: 2.1, price: 99, label: "99.00  09:32:06" }, axes: () => [ticks, ticks, ticks],
};

it("uses supplied ticks, breaks both lines across holes and keeps the three cursors in sync", () => {
  const { container, rerender } = render(<DetailTimeSharePlot model={model} notice="" />);
  const plot = container.querySelector(".ts-plot")!;
  expect(container.querySelectorAll('[data-series="price"]')).toHaveLength(2);
  expect(container.querySelectorAll('[data-series="ratio"]')).toHaveLength(2);
  expect(container.querySelectorAll('[data-series="volume"]')).toHaveLength(2);
  expect(screen.getAllByText("150")).toHaveLength(6);
  expect(container.querySelector('[data-series="live"]')).toBeInTheDocument();
  for (const y of [200, 600, 950]) {
    fireEvent.mouseMove(plot, { clientX: 75, clientY: y });
    expect(screen.getByRole("tooltip")).toHaveTextContent("09:30");
    expect(screen.getByRole("tooltip")).toHaveTextContent("0.00 万手");
    expect(container.querySelectorAll(".ts-cursor circle")).toHaveLength(3);
  }
  fireEvent.mouseMove(plot, { clientX: 424, clientY: 800 });
  expect(screen.getByRole("tooltip")).toHaveTextContent("09:31此分钟暂无数据");
  rerender(<DetailTimeSharePlot model={{ ...model, live: null, rows: [row, row, row] }} notice="" />);
  expect(screen.getByRole("tooltip")).toHaveTextContent("09:31点位99.00");
  expect(container.querySelector('[data-series="live"]')).not.toBeInTheDocument();
  fireEvent.mouseMove(plot, { clientX: 1121, clientY: 200 });
  expect(screen.queryByRole("tooltip")).toBeNull();
  fireEvent.mouseMove(plot, { clientX: 75, clientY: 200 });
  fireEvent.mouseLeave(plot);
  expect(screen.queryByRole("tooltip")).toBeNull();
});

it("keeps panel heights and a shared horizontal axis on resize, expands margins for long labels", () => {
  const l = timeShareLayout(model, 1191, 1036);
  expect(l.panels.map(p => [p.top, p.bottom])).toEqual([[55,497],[558,755],[811,993]]);
  const long = [{ ...ticks[0], label: "123456789.99", right: "+12345.67890%" }, ticks[4]];
  const resized = timeShareLayout({ ...model, axes: () => [long, ticks, ticks] }, 800, 560);
  expect(resized.height - resized.panels[2].bottom).toBeCloseTo(43);
  expect(resized.left).toBeGreaterThan(l.left);
  expect(resized.right).toBeLessThan(800 - 70);
  expect(resized.x(3)).toBe(resized.right);
});
