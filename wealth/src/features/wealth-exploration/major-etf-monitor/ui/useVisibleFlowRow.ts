import { useLayoutEffect, useRef } from "react";

// A date change can move the same ETF to another rank. Only scroll the table, never the page.
export function useVisibleFlowRow(selected: string | null, position: number) {
  const viewport = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (position < 0) return;
    const box = viewport.current!;
    const table = box.querySelector("table")!;
    const row = table.tBodies[0].rows[position].getBoundingClientRect();
    const bounds = box.getBoundingClientRect();
    const top = bounds.top + table.tHead!.offsetHeight;
    const bottom = bounds.bottom - (table.tFoot?.offsetHeight ?? 0);
    if (row.top < top) box.scrollTop -= Math.ceil(top - row.top);
    else if (row.bottom > bottom) box.scrollTop += Math.ceil(row.bottom - bottom);
  }, [selected, position]);
  return viewport;
}
