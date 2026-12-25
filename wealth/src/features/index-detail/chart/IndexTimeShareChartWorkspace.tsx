import { useMemo } from "react";
import { DetailTimeSharePlot } from "../../../shared/charts/detail-workspace/DetailTimeSharePlot";
import type { IndexDetailRequestScheduler } from "../api/indexDetailRequestScheduler";
import { useIndexTimeShare } from "../controller/useIndexTimeShare";
import { buildIndexTimeShareModel } from "../model/indexTimeShareModel";
import { minuteStatus, sessionLabels } from "../model/indexTimeShareFormatters";

interface Props {
  tsCode: string;
  name: string;
  requests?: IndexDetailRequestScheduler;
}

export function IndexTimeShareChartWorkspace({ tsCode, name, requests }: Props) {
  const { snapshot, notice, retry, retryable } = useIndexTimeShare(tsCode, requests);
  const model = useMemo(() => snapshot?.points.length ? buildIndexTimeShareModel(snapshot, name) : null, [snapshot, name]);
  return <section aria-label="指数分时图表区" className="ts-workspace">
    {model ? <DetailTimeSharePlot model={model} notice={notice} retry={retryable ? retry : undefined} /> :
      <div role="status" className="ts-empty">
        {snapshot ? [snapshot.asOf.slice(0, 10), sessionLabels[snapshot.session], minuteStatus(snapshot)].filter(Boolean).join(" · ")
          : notice}
        {retryable && <button type="button" onClick={retry}>重试</button>}
      </div>}
  </section>;
}
