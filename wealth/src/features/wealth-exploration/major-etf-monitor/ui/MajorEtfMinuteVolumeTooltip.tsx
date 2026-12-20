import { type RefObject, useLayoutEffect, useRef } from "react";

import { formatTurnover } from "../../etf-activity/model/etfActivityFormatters";
import type { EtfMinuteVolumePoint } from "../api/majorEtfMinuteVolumeApi";

interface Props {
  plot: RefObject<HTMLDivElement | null>;
  anchorX: number;
  anchorY: number;
  series: number;
  date: string;
  time: string;
  point: EtfMinuteVolumePoint | undefined;
  names: ReadonlyMap<string, string | null>;
}

export function MajorEtfMinuteVolumeTooltip({ plot, anchorX, anchorY, series, date, time, point, names }: Props) {
  const popup = useRef<HTMLDivElement>(null);
  const scrollbox = useRef<HTMLDivElement>(null);
  const details = point?.details;
  const hasDetails = point?.detailKind === "single" || point?.detailKind === "contribution";

  useLayoutEffect(() => {
    const chart = plot.current;
    const node = popup.current;
    const content = scrollbox.current;
    if (!chart || !node || !content) return;
    content.scrollTop = 0;

    const position = () => {
      const bounds = chart.getBoundingClientRect();
      const inset = 8;
      const gap = 14;
      const leftEdge = Math.max(0, inset - bounds.left);
      const rightEdge = Math.min(bounds.width, window.innerWidth - bounds.left - inset);
      const topEdge = Math.max(0, inset - bounds.top);
      const bottomEdge = Math.min(bounds.height, window.innerHeight - bounds.top - inset);
      node.style.maxWidth = `${Math.max(0, rightEdge - leftEdge)}px`;
      content.style.maxHeight = `${Math.max(0, bottomEdge - topEdge)}px`;
      const popupWidth = node.offsetWidth;
      const openRight = anchorX + gap + popupWidth <= rightEdge;
      const wantedX = openRight ? anchorX + gap : anchorX - popupWidth - gap;
      node.style.left = `${Math.max(leftEdge, Math.min(rightEdge - popupWidth, wantedX))}px`;
      node.style.top = `${Math.max(topEdge, Math.min(bottomEdge - node.offsetHeight, anchorY - 30))}px`;
      node.dataset.side = openRight ? "right" : "left";
    };

    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => {
      window.removeEventListener("resize", position);
      window.removeEventListener("scroll", position, true);
    };
  }, [plot, anchorX, anchorY, date, time]);

  return (
    <div ref={popup} className="etf-minute-tooltip" data-series={series}>
      <div ref={scrollbox} className="etf-minute-tooltip-scroll" role="status">
        <div className="etf-minute-tooltip-heading">
          <span className="etf-minute-dot" aria-hidden="true" />
          <time className="num" dateTime={`${date}T${time}:00+08:00`}>{date} {time}</time>
          <span className="etf-minute-time-zone">北京时间</span>
        </div>
        <dl className="etf-minute-readouts">
          <div><dt>放量倍数</dt><dd className="etf-minute-multiple"><span className="num">{point?.multiple?.toFixed(2) ?? "—"}</span> <small>倍</small></dd></div>
          <div><dt>{names.size} 只合计成交额</dt><dd><span className="num">{formatTurnover(point?.amountYuan ?? null)}</span> <small>亿元</small></dd></div>
        </dl>
        {hasDetails && !!details?.length && (
          <div className="etf-minute-details">
            <div className="etf-minute-details-heading">
              <strong>{point.detailKind === "single" ? "主要放量 ETF" : "主要成交额贡献"}</strong>
              <span>成交额（亿元）</span>
            </div>
            <table aria-label={point.detailKind === "single" ? "主要放量 ETF" : "主要成交额贡献"}>
              <colgroup><col /><col /><col /></colgroup>
              <thead className="etf-minute-visually-hidden">
                <tr><th scope="col">ETF 代码</th><th scope="col">ETF 名称</th><th scope="col">成交额（亿元）</th></tr>
              </thead>
              <tbody>
                {details.map(({ tsCode, amountYuan, rollingOnly }) => (
                  <tr key={tsCode}>
                    <td className="num">{tsCode}</td>
                    <td>{names.get(tsCode) ?? "—"}
                      {rollingOnly && <span className="etf-minute-rolling">近 3 分钟放量</span>}
                    </td>
                    <td className="num">{formatTurnover(amountYuan)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {point?.detailKind === "none" && <p className="etf-minute-no-details">本分钟未见明显放量</p>}
      </div>
    </div>
  );
}
