import { afterEach, expect, it, vi } from "vitest";
import { readAuthSession } from "../../auth/model/authStorage";
import { openingQuote } from "../testing/indexTimeShareFixture";
import { fetchIndexTimeShare } from "./indexTimeShareApi";

const expired = () => new Response("", { status: 401 });
const refreshed = { token: "renewed", refresh_token: "new-refresh", username: "demo", is_admin: false };
afterEach(() => { vi.unstubAllGlobals(); });

it.each([200, 401])("replays only the same quote and stops on the final HTTP %i", async status => {
  const send = vi.fn<typeof fetch>().mockResolvedValueOnce(expired()).mockResolvedValueOnce(Response.json(refreshed))
    .mockResolvedValueOnce(status === 200 ? Response.json(openingQuote) : expired());
  vi.stubGlobal("fetch", send);
  const signal = new AbortController().signal;
  const result = fetchIndexTimeShare("000001.SH", { signal });
  if (status === 200) await expect(result).resolves.toMatchObject({ lastMinute: "09:30:00" });
  else {
    await expect(result).rejects.toMatchObject({ status: 401 });
    expect(readAuthSession()).toBeNull();
  }
  const path = "/api/v1/realtime/index-rt-min?ts_code=000001.SH";
  expect(send.mock.calls.map(([url]) => url)).toEqual([path, "/api/v1/auth/refresh", path]);
  expect(send.mock.calls[2][1]).toMatchObject({ signal, cache: "no-store" });
  expect(new Headers(send.mock.calls[2][1]?.headers).get("Authorization")).toBe("Bearer renewed");
});

it("withdraws just the cancelled waiter from a shared refresh", async () => {
  let finish!: (r: Response) => void;
  const send = vi.fn<typeof fetch>().mockResolvedValueOnce(expired()).mockResolvedValueOnce(expired())
    .mockImplementationOnce(() => new Promise(r => { finish = r; })).mockResolvedValueOnce(Response.json(openingQuote));
  vi.stubGlobal("fetch", send);
  const first = new AbortController();
  const a = fetchIndexTimeShare("399001.SZ", first);
  const b = fetchIndexTimeShare("000001.SH", new AbortController());
  await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(3));
  first.abort();
  await expect(a).rejects.toMatchObject({ status: 401 });
  expect(send.mock.calls[2][1]?.signal?.aborted).toBe(false);
  finish(Response.json(refreshed));
  await expect(b).resolves.toMatchObject({ tsCode: "000001.SH" });
  expect(send).toHaveBeenCalledTimes(4);
});
