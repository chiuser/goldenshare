interface MajorIndexSparklineProps {
  closes: readonly number[];
  colorClass: string;
}

export function MajorIndexSparkline({ closes, colorClass }: MajorIndexSparklineProps) {
  const low = Math.min(...closes);
  const range = Math.max(...closes) - low;
  const points = closes.map((close, index) => {
    const x = 2 + (96 * index) / (closes.length - 1);
    const y = range === 0 ? 7 : 12.85 - (11.7 * (close - low)) / range;
    return `${x.toFixed(2)},${y.toFixed(2)}`;
  }).join(" ");

  return (
    <svg className={`index-intraday-line num ${colorClass}`} viewBox="0 0 100 14" preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.15" strokeLinecap="round"
        strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
