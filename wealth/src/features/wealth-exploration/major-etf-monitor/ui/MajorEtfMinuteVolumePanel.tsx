import { useState } from "react";

import { Panel } from "../../../../shared/ui/Panel";
import { useMajorEtfMinuteVolume } from "../model/useMajorEtfMinuteVolume";
import { MajorEtfMinuteVolumePlot } from "./MajorEtfMinuteVolumePlot";
import "./major-etf-minute-volume.css";

export function MajorEtfMinuteVolumePanel() {
  const { state, retry } = useMajorEtfMinuteVolume();
  const [chosenDate, setChosenDate] = useState<string | null>(null);
  const { data } = state;
  const selectedDate = chosenDate ?? data?.targetTradeDate ?? null;
  const failed = state.status === "error" || state.status === "timeout";

  return (
    <Panel title="主要ETF成交额异动监测" className="etf-minute-volume-panel">
      <div className="etf-minute-heading">
        <p>最近 5 个交易日{data && ` · ${data.instruments.length} 只 ETF 合计`}</p>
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
      {data?.status === "ready" ? (
        <MajorEtfMinuteVolumePlot key={chosenDate} days={data.days} instruments={data.instruments}
          selectedDate={selectedDate} emphasizeDate={chosenDate} />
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
