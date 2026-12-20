import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import type { EtfMinuteVolumeInstrument } from "../api/majorEtfMinuteVolumeApi";
import { useMajorEtfMinuteVolume } from "../model/useMajorEtfMinuteVolume";
import { MajorEtfMinuteVolumePlot } from "./MajorEtfMinuteVolumePlot";
import "./major-etf-minute-volume.css";

function Watchlist({ instruments, count }: { instruments: EtfMinuteVolumeInstrument[]; count?: number }) {
  const [open, setOpen] = useState(false);
  const groups = count ? ` · ${count} 个指数` : "";
  return (
    <div className="etf-minute-watch" onPointerEnter={() => setOpen(true)} onPointerLeave={() => setOpen(false)}
      onBlur={() => setOpen(false)} onKeyDown={event => { if (event.key === "Escape") setOpen(false); }}>
      <button type="button" onFocus={() => setOpen(true)} onClick={() => setOpen(true)}
        aria-expanded={open} aria-label="查看监测名单">
        {instruments.length} 只 ETF{groups} <span aria-hidden="true">⌄</span>
      </button>
      {open && <div className="etf-minute-list" role="tooltip">
        <div><strong>监测名单</strong><span>{instruments.length} 只 ETF{groups}</span></div>
        <ul>{instruments.map(item => <li key={item.tsCode}>
          <span className="num">{item.tsCode.split(".")[0]}</span><span title={item.name ?? undefined}>{item.name ?? "—"}</span>
        </li>)}</ul>
      </div>}
    </div>
  );
}

interface Props {
  reviewDate?: string | null;
  indexCount?: number;
}

export function MajorEtfMinuteVolumePanel({ reviewDate = null, indexCount }: Props) {
  // A different date discards the previous request, hover and legend before the next paint.
  return <MinuteWindow key={reviewDate} reviewDate={reviewDate} indexCount={indexCount} />;
}

function MinuteWindow({ reviewDate = null, indexCount }: Props) {
  const { state, retry } = useMajorEtfMinuteVolume(reviewDate);
  const [chosenDate, setChosenDate] = useState<string | null>(null);
  const { data } = state;
  const selectedDate = chosenDate ?? data?.targetTradeDate ?? null;
  const failed = state.status === "error" || state.status === "timeout";

  return (
    <Panel title="主要ETF成交额异动监测" className="etf-minute-volume-panel" meta={
      <div className="etf-minute-heading">
        {!!data?.instruments.length && <Watchlist instruments={data.instruments} count={indexCount} />}
        <p>{reviewDate ? `复盘至 ${reviewDate} · 5 个交易日` : <>
          盘后 · 最近 5 个交易日{data?.targetTradeDate && <time dateTime={data.targetTradeDate}> · 截至 {data.targetTradeDate}</time>}
        </>}</p>
        {!!data?.days.length && (
          <div className="etf-minute-legend" role="group" aria-label="选择交易日">
            {data.days.map((day, index) => (
              <button key={day.tradeDate} type="button" data-series={index}
                aria-label={day.status === "ready" ? day.tradeDate : `${day.tradeDate} 待齐`}
                aria-pressed={day.tradeDate === selectedDate} onClick={() => setChosenDate(day.tradeDate)}>
                <span className="etf-minute-swatch" aria-hidden="true" />
                <time className="num" dateTime={day.tradeDate}>{day.tradeDate.slice(5)}</time>
                {day.status !== "ready" && <span className="etf-minute-pending">待齐</span>}
              </button>
            ))}
          </div>
        )}
      </div>
    }>
      {data?.status === "ready" ? (
        <MajorEtfMinuteVolumePlot key={chosenDate} days={data.days} instruments={data.instruments}
          selectedDate={selectedDate} />
      ) : (
        <div className="etf-state" role={failed ? "alert" : "status"}>
          {failed ? "成交额异动监测暂不可读取" : state.status === "loading"
            ? "正在读取盘后分钟数据…" : "暂无可用的盘后分钟数据"}
          {failed && <button type="button" className="tab-btn" onClick={retry}>重试</button>}
        </div>
      )}
    </Panel>
  );
}
