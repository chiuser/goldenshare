import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { StockDetailPageInitResponseDto, StockMoneyFlowDto } from "../api/stockDetailApiTypes";
import { useStockMoneyFlow } from "../controller/useStockMoneyFlow";
import { deferred } from "../../watchlist/test/watchlistFixtures";
import { StockMoneyFlowPanel } from "./StockMoneyFlowPanel";

// Rounded percentages from the verified 000001.SZ example in the stock detail plan.
const sample: StockMoneyFlowDto = {
  tsCode: "000001.SZ", tradeDate: "2026-12-17", status: "READY", netAmount: 3587.98, direction: "UP",
  rows: [
    { size: "elg", buyAmount: 38230.41, sellAmount: 30649.07, netAmount: 7581.34, direction: "UP", barPercent: 100, sharePercent: 21.13 },
    { size: "lg", buyAmount: 45348.28, sellAmount: 50357.18, netAmount: -5008.9, direction: "DOWN", barPercent: 66.07, sharePercent: 29.36 },
    { size: "md", buyAmount: 46353.75, sellAmount: 46870.11, netAmount: -516.36, direction: "DOWN", barPercent: 6.81, sharePercent: 28.60 },
    { size: "sm", buyAmount: 33056.65, sellAmount: 35112.72, netAmount: -2056.07, direction: "DOWN", barPercent: 27.12, sharePercent: 20.91 },
  ],
};

function panel(data: StockMoneyFlowDto) {
  return <StockMoneyFlowPanel flow={{ state: "ready", data }} tradeDate={data.tradeDate} />;
}

it("renders the source net, server geometry and the exact amount of each side on hover and focus", () => {
  const { container } = render(panel(sample));
  expect(screen.getByLabelText("个股资金统计")).toHaveAttribute("data-source", "real");
  expect(screen.getByText("2026-12-17 · 单位：万元")).toBeInTheDocument();
  expect(screen.getByText("+3587.98")).toHaveClass("up");
  expect(screen.getByText("+7581.34")).toHaveClass("up");
  expect(screen.getByText("-5008.90")).toHaveClass("down");
  const slices = screen.getByRole("img", { name: "各档买卖金额构成" }).querySelectorAll("circle");
  expect(Array.from(slices, s => s.getAttribute("stroke-dasharray"))).toEqual(["21.13 100", "29.36 100", "28.6 100", "20.91 100"]);
  expect(slices[1]).toHaveAttribute("stroke-dashoffset", "-21.13");
  expect(container.querySelectorAll(".stock-flow-track i")[1]).toHaveStyle({ width: "66.07%" });
  fireEvent.mouseEnter(screen.getByText("特大单"));
  expect(screen.getByText("买入 38230.41")).toBeInTheDocument();
  expect(screen.getByText("卖出 30649.07")).toBeInTheDocument();
  expect(screen.getByText("占比 21.13%")).toBeInTheDocument();
  fireEvent.mouseLeave(screen.getByText("特大单"));
  fireEvent.focus(screen.getByText("中单").parentElement!);
  expect(screen.getByText("占比 28.60%")).toBeInTheDocument();
});

it("does not draw incomplete shares, or replace zero and unknown amounts with each other", () => {
  const data: StockMoneyFlowDto = {
    ...sample, status: "PARTIAL", direction: "FLAT", netAmount: 0,
    rows: sample.rows.map(row => row.size === "sm"
      ? { ...row, buyAmount: null, direction: "UNKNOWN", netAmount: null, barPercent: null, sharePercent: null }
      : { ...row, sharePercent: null }),
  };
  const { container } = render(panel(data));
  expect(screen.getByText("部分数据缺失")).toBeInTheDocument();
  expect(screen.getByText("0.00")).toHaveClass("flat");
  expect(screen.getByText("--")).toHaveClass("secondary");
  expect(screen.getByText("无占比")).toBeInTheDocument();
  expect(screen.queryByRole("img")).toBeNull();
  expect(container.querySelectorAll(".stock-flow-track i")).toHaveLength(3);
  fireEvent.focus(screen.getByText("小单").parentElement!);
  expect(screen.getByText("买入 --")).toBeInTheDocument();
  expect(screen.getByText("卖出 35112.72")).toBeInTheDocument();
});

it("cancels at five seconds and rejects a late response without retrying", async () => {
  const init = { stock: { tsCode: sample.tsCode }, pageContext: { tradeDate: sample.tradeDate } } as StockDetailPageInitResponseDto;
  const pending = deferred<Response>();
  const request = vi.fn((_url: string, _options: RequestInit) => pending.promise);
  function TestPanel() {
    return <StockMoneyFlowPanel flow={useStockMoneyFlow(init)} tradeDate={sample.tradeDate} />;
  }
  vi.useFakeTimers();
  vi.stubGlobal("fetch", request);
  try {
    render(<TestPanel />);
    act(() => vi.advanceTimersByTime(4999));
    expect(screen.getByText("资金数据加载中")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(1));
    expect(request.mock.calls[0][1].signal?.aborted).toBe(true);
    await act(async () => pending.resolve(Response.json(sample)));
    expect(screen.getByText("资金数据加载超时")).toBeInTheDocument();
    expect(request).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});
