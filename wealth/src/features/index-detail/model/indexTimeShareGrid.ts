// Elapsed trading minutes. The 13:00 reopening shares the 11:30 boundary.
export const minuteTimes = Array.from({ length: 241 }, (_, i) => {
  const minutes = i + (i <= 120 ? 570 : 660);
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:00`;
});
export const minuteSlots = new Map(minuteTimes.map((time, index) => [time, index]));

export function beijingDate(time: number): string {
  return new Date(time + 8 * 3600_000).toISOString().slice(0, 10);
}
