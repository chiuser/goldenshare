import { StrictMode } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MajorIndexViewItem } from "../../major-indices/api/marketMajorIndicesAdapter";
import { MajorIndexPanel } from "./MajorIndexPanel";

const previousDay = "2026-12-04";
const tradeDate = "2026-12-07";
const majorIndexLabels = [
  ["000001.SH", "上证指数"], ["399001.SZ", "深证成指"], ["399006.SZ", "创业板指"],
  ["000688.SH", "科创50"], ["000300.SH", "沪深300"], ["000905.SH", "中证500"],
  ["000852.SH", "中证1000"], ["899050.BJ", "北证50"], ["000510.SH", "中证A500"], ["000016.SH", "上证50"],
];
const indices: MajorIndexViewItem[] = majorIndexLabels.map(([code, name], index) => ({
  code, name, point: 3000, change: 0, pct: 0, direction: index === 0 ? "UP" : index === 1 ? "DOWN" : "FLAT",
}));
const rising = Array.from({ length: 48 }, (_, i) => 3000 + i);
const falling = [...rising].reverse();
const flat = Array<number>(48).fill(3000);

function seriesResponse(day: string, closes: number[], references: Record<string, number> = {}) {
  return Response.json({
    tradeDate: day,
    rows: indices.filter((index) => index.code !== "899050.BJ").map((index, i) => ({
      tsCode: index.code,
      closes: i < 2 ? closes : flat,
      preClose: references[index.code] ?? null,
    })),
  });
}

function points(classContainer: ParentNode) {
  return classContainer.querySelector(".index-intraday-line polyline")?.getAttribute("points")?.split(" ");
}

describe("MajorIndexPanel intraday charts", () => {
  beforeEach(() => vi.stubEnv("MODE", "local-dg"));
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("adds nine correctly ordered sparklines and preserves the ten card buttons", async () => {
    const fetchMock = vi.fn(async (_input: URL) => seriesResponse(tradeDate, rising));
    const select = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const view = render(<StrictMode><MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={select}
    /></StrictMode>);

    expect(screen.getAllByRole("button")).toHaveLength(10);
    expect(view.container.querySelectorAll(".index-intraday-line")).toHaveLength(0);
    await waitFor(() => expect(view.container.querySelectorAll(".index-intraday-line")).toHaveLength(9));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toMatch(/major-indices\/intraday\?tradeDate=2026-12-07$/);

    const shanghai = screen.getByRole("button", { name: /上证指数/ });
    const shenzhen = screen.getByRole("button", { name: /深证成指/ });
    const beijing = screen.getByRole("button", { name: /北证50/ });
    const entrepreneurship = screen.getByRole("button", { name: /创业板指/ });
    expect(points(shanghai)).toHaveLength(48);
    expect(points(shanghai)?.[0]).toBe("2.00,12.85");
    expect(points(shanghai)?.at(-1)).toBe("98.00,1.15");
    expect(points(entrepreneurship)?.every((value) => value.endsWith(",7.00"))).toBe(true);
    const gradients = Array.from(view.container.querySelectorAll(".index-intraday-line linearGradient"));
    expect(gradients).toHaveLength(9);
    expect(new Set(gradients.map((gradient) => gradient.id)).size).toBe(9);
    const gradient = shanghai.querySelector("linearGradient")!;
    const fill = shanghai.querySelector("polygon");
    expect(fill).toHaveAttribute("points", `${points(shanghai)?.join(" ")} 98,14 2,14`);
    expect(fill).toHaveAttribute("fill", `url(#${gradient.id})`);
    expect(gradient.firstElementChild).toHaveAttribute("stop-color", "currentColor");
    expect(gradient.lastElementChild).toHaveAttribute("stop-opacity", "0");
    expect(shanghai.querySelector("svg line")).toBeNull();
    expect(beijing.querySelector("svg")).toBeNull();
    expect(shanghai.querySelector(".index-card-content > .index-intraday-line.up")).toHaveAttribute("aria-hidden", "true");
    expect(shenzhen.querySelector(".index-intraday-line.down polyline")).toHaveAttribute("stroke", "currentColor");
    expect(entrepreneurship.querySelector(".index-intraday-line.flat")).toBeInTheDocument();
    fireEvent.click(shanghai.querySelector(".index-intraday-line")!);
    expect(select).toHaveBeenCalledWith("000001.SH");
  });

  it("places the dashed prior close on the same price scale as the five-minute points", async () => {
    const fetchMock = vi.fn(async () => seriesResponse(tradeDate, rising, {
      "000001.SH": 2990,
      "399001.SZ": 3060,
      "399006.SZ": 3000,
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={vi.fn()}
    />);
    await waitFor(() => expect(container.querySelectorAll(".index-intraday-line line")).toHaveLength(3));
    const [below, above, flatReference] = container.querySelectorAll(".index-intraday-line line");
    expect(below).toHaveAttribute("y1", "12.85");
    expect(above).toHaveAttribute("y1", "1.15");
    expect(flatReference).toHaveAttribute("y1", "7.00");
    for (const reference of [below, above, flatReference]) {
      expect(reference).toHaveAttribute("y2", reference.getAttribute("y1"));
      expect(reference).toHaveAttribute("stroke-dasharray", "2 2");
      expect(reference).toHaveAttribute("stroke", "currentColor");
    }
    const shanghai = screen.getByRole("button", { name: /上证指数/ });
    const shenzhen = screen.getByRole("button", { name: /深证成指/ });
    expect(points(shanghai)?.[0]).toBe("2.00,10.80");
    expect(points(shenzhen)?.at(-1)).toBe("98.00,3.69");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("aborts an old date and discards a late response after the switch", async () => {
    let resolveOld!: (response: Response) => void;
    const oldResponse = new Promise<Response>((resolve) => { resolveOld = resolve; });
    const fetchMock = vi.fn((input: URL, _options: RequestInit) => (
      input.searchParams.get("tradeDate") === previousDay ? oldResponse : Promise.resolve(seriesResponse(tradeDate, falling))
    ));
    vi.stubGlobal("fetch", fetchMock);
    const onIndexSelect = vi.fn();
    const { rerender, container } = render(<MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={previousDay} onIndexSelect={onIndexSelect}
    />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const firstSignal = fetchMock.mock.calls[0][1].signal;
    rerender(<MajorIndexPanel viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={onIndexSelect} />);
    expect(firstSignal?.aborted).toBe(true);

    await waitFor(() => expect(points(container)?.[0]).toBe("2.00,1.15"));
    await act(async () => { resolveOld(seriesResponse(previousDay, rising)); });
    expect(points(container)?.[0]).toBe("2.00,1.15");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["missing data", () => Response.json({ tradeDate, rows: [] })],
    ["a mismatched response date", () => seriesResponse(previousDay, rising)],
    ["a server error", () => new Response(null, { status: 500 })],
  ])("keeps the card ready with %s", async (_scenario, reply) => {
    const fetchMock = vi.fn(async () => reply());
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={vi.fn()}
    />);
    await act(async () => {});
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getAllByRole("button")).toHaveLength(10);
    expect(points(container)).toBeUndefined();
  });

  it("times out the chart without retrying or replacing the cards", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn((_input: URL, options: RequestInit) => new Promise<Response>((_, reject) => {
      options.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")), { once: true });
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={vi.fn()}
    />);
    await act(async () => { await vi.advanceTimersByTimeAsync(4999); });
    const signal = fetchMock.mock.calls[0][1].signal;
    expect(signal?.aborted).toBe(false);
    await act(async () => { await vi.advanceTimersByTimeAsync(5001); });
    expect(signal?.aborted).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.getAllByRole("button")).toHaveLength(10);
    expect(points(container)).toBeUndefined();
  });

  it("does not request data in the production build or before a snapshot date is available", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("MODE", "production");
    const sel = vi.fn();
    const { rerender } = render(<MajorIndexPanel
      viewState="ready" indices={indices} intradayTradeDate={tradeDate} onIndexSelect={sel}
    />);
    await act(async () => {});
    expect(fetchMock).not.toHaveBeenCalled();
    vi.stubEnv("MODE", "local-dg");
    rerender(<MajorIndexPanel viewState="ready" indices={indices} onIndexSelect={sel} />);
    await act(async () => {});
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
