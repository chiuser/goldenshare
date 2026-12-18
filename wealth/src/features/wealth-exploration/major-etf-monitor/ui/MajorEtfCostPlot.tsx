import { formatTurnover, yuanToYi } from "../../etf-activity/model/etfActivityFormatters";
import { costPrice, type CostRow } from "../model/majorEtfCost";

const LEFT = 48;
const WIDTH = 590;
const HEIGHT = 132;
const TOP = 32;
const BASE = 230;

function costNote(row: CostRow, filtered: boolean) {
  if (row.minutes === null) return "数据不完整，暂无可用样本";
  if (!row.minutes) return filtered ? "净增加日无爆量分钟" : "选区内无爆量分钟";
  if (row.minutes === 1) return "仅 1 个爆量分钟，暂不显示区间";
  return (row.missing ? "可用日合计 " : "选区合计 ") + formatTurnover(row.amount) + " 亿元";
}

export function MajorEtfCostPlot({ row, filter }: { row: CostRow; filter: string }) {
  const { days, average, lower, upper } = row;
  const prices = [...days.flatMap(day => [day.price, day.closePrice]), average, lower, upper]
    .filter(value => value !== null);
  const min = Math.min(...prices);
  const max = Math.max(...prices);
  const gap = Math.max((max - min) * 0.1, 0.002);
  const low = Math.floor((min - gap) * 1000) / 1000;
  const high = Math.ceil((max + gap) * 1000) / 1000;
  const peak = Math.max(...days.map(day => day.amount ?? 0));
  const last = days.length - 1;
  const x = (index: number) => LEFT + WIDTH * (last ? index / last : 0.5);
  const y = (price: number) => TOP + HEIGHT * (high - price) / (high - low);
  const closeLine = days.map(({ closePrice }, i) => closePrice === null ? ""
    : (days[i - 1]?.closePrice == null ? "M" : "L") + x(i) + "," + y(closePrice)).join(" ");
  const barWidth = Math.min(last < 6 ? 22 : 11, WIDTH / days.length * 0.8);
  const tickCount = Math.min(7, days.length);
  const ticks = new Set(Array.from({ length: tickCount }, (_, i) => Math.round(last * i / Math.max(1, tickCount - 1))));
  return (
    <div className="etf-cost-plot">
      <div className="etf-cost-legend">
        <span>收盘价</span><span>当日放量均价</span><span>集中区间 P10–P90</span><span>估算均价</span>
        <span>{filter === "increase" ? "仅份额净增加日" : "全部爆量分钟"}</span>
      </div>
      <svg viewBox="0 0 654 250" preserveAspectRatio="none" role="img" aria-label="收盘价、当日放量均价、集中区间和放量成交额">
        {prices.length > 0 ? [0, 1, 2, 3, 4].map(i => {
          const price = low + i * (high - low) / 4;
          return <g key={i}>
            <line x1={LEFT} x2={LEFT + WIDTH} y1={y(price)} y2={y(price)} />
            <text x={LEFT - 7} y={y(price) + 3} textAnchor="end">{costPrice(price)}</text>
          </g>;
        }) : <text x="327" y="100" textAnchor="middle">暂无可用的价格数据</text>}
        {lower !== null && upper !== null && <rect className="etf-cost-band" x={LEFT} y={y(upper)}
          width={WIDTH} height={Math.max(1, y(lower) - y(upper))} />}
        {average !== null && <line className="etf-cost-mean" x1={LEFT} x2={LEFT + WIDTH} y1={y(average)} y2={y(average)} />}
        <path d={closeLine} />
        <line className="etf-cost-zero" x1={LEFT} x2={LEFT + WIDTH} y1={BASE} y2={BASE} />
        {peak > 0 && <text x={LEFT - 16} y={BASE - 31} textAnchor="end">{yuanToYi(peak).toFixed(peak >= 1e9 ? 1 : 2)}</text>}
        <text x={LEFT - 16} y={BASE} textAnchor="end">0</text>
        {days.map(({ tradeDate, closePrice, amount, price, bursts }, i) => {
          const h = amount ? Math.max(1.5, 34 * amount / peak) : 0;
          const isolated = days[i - 1]?.closePrice == null && days[i + 1]?.closePrice == null;
          return (
            <g key={tradeDate}>
              {closePrice !== null && (i === last || isolated) && <circle cx={x(i)} cy={y(closePrice)} r="3.5" />}
              {price !== null && <circle className="etf-cost-dot" cx={x(i)} cy={y(price)} r={Math.min(3.5, Math.max(1.8, WIDTH / days.length / 2))}>
                <title>{tradeDate} · {bursts?.length} 个放量分钟 · {costPrice(price)} 元</title>
              </circle>}
              {h > 0 && <rect x={x(i) - barWidth / 2} y={BASE - h} width={barWidth} height={h} rx="1.5">
                <title>{tradeDate} · {formatTurnover(amount)} 亿元</title>
              </rect>}
              {ticks.has(i) && <text x={x(i)} y="244" textAnchor="middle">{last > 109 ? tradeDate.slice(2, 7) : tradeDate.slice(5)}</text>}
            </g>
          );
        })}
      </svg>
      <div className="etf-cost-volume">
        <span>放量成交额（亿元）</span><span>{row.missing > 0 && "缺 " + row.missing + " 天 · "}{costNote(row, filter === "increase")}</span>
      </div>
    </div>
  );
}
