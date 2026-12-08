import { useId } from "react";

interface MajorIndexSparklineProps {
  closes: readonly number[];
  preClose: number | null;
  colorClass: string;
}

const WIDTH = 100;
const HEIGHT = 14;
const LEFT = 2;
const RIGHT = WIDTH - LEFT;

export function MajorIndexSparkline({ closes, preClose, colorClass }: MajorIndexSparklineProps) {
  const gradientId = useId();
  const low = Math.min(preClose ?? Infinity, ...closes);
  const range = Math.max(preClose ?? -Infinity, ...closes) - low;
  const yForPrice = (price: number) => range === 0 ? HEIGHT / 2 : 12.85 - (11.7 * (price - low)) / range;
  const preCloseY = preClose === null ? null : yForPrice(preClose).toFixed(2);
  const points = closes.map((close, index) => {
    const x = LEFT + ((RIGHT - LEFT) * index) / (closes.length - 1);
    return `${x.toFixed(2)},${yForPrice(close).toFixed(2)}`;
  }).join(" ");

  return (
    <svg className={`index-intraday-line num ${colorClass}`} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={gradientId} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="0" y2={HEIGHT}>
          <stop offset="0" stopColor="currentColor" stopOpacity="0.3" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={`${points} ${RIGHT},${HEIGHT} ${LEFT},${HEIGHT}`} fill={`url(#${gradientId})`} />
      {preCloseY !== null ? (
        <line x1={LEFT} x2={RIGHT} y1={preCloseY} y2={preCloseY} stroke="currentColor"
          strokeOpacity="0.65" strokeWidth="0.8" strokeDasharray="2 2" vectorEffect="non-scaling-stroke" />
      ) : null}
      <polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.15" strokeLinecap="round"
        strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
