import { fetchIndexNineTurnSeries } from "../../nine-turn/api/nineTurnApiClient";
import type { NineTurnSeriesLoader } from "../../nine-turn/controller/useNineTurnSeriesRegistry";
import { indexDetailRequests, type IndexDetailRequestScheduler } from "./indexDetailRequestScheduler";

export const loadIndexNineTurnSeries = makeIndexNineTurnLoader(indexDetailRequests);

export function makeIndexNineTurnLoader(requests: IndexDetailRequestScheduler): NineTurnSeriesLoader {
  return (request, options) => {
    if (request.subjectType !== "index") throw new Error("指数九转请求对象不符合产品合同。");
    const period = request.period === "day"
      ? { period: request.period, startDate: request.startDate }
      : { period: request.period };
    return requests.run("nineTurn", () => fetchIndexNineTurnSeries({
      endDate: request.endDate, limit: request.limit, tsCode: request.tsCode, ...period,
    }, options), options.signal);
  };
}
