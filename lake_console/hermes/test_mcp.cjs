const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { Client } = require("@modelcontextprotocol/sdk/client/index.js");
const { StdioClientTransport } = require("@modelcontextprotocol/sdk/client/stdio.js");

const dataTools = ["search_datasets", "describe_dataset", "query_dataset"];

async function withClient(commit, run) {
  const env = {};
  for (const name of ["NODE_PATH", "DG_HERMES_DG_PYTHON", "DG_HERMES_INDICATOR_PYTHON"]) {
    if (process.env[name]) env[name] = process.env[name];
  }
  if (commit) env.DG_HERMES_INDICATOR_COMMIT = commit;
  const client = new Client({ name: "dg-mcp-test", version: "1.0.0" });
  try {
    await client.connect(new StdioClientTransport({
      command: process.execPath, args: [path.join(__dirname, "server.cjs")], env,
    }));
    await run(client);
  } finally {
    await client.close();
  }
}

test("read-only data tools and validation over stdio", async () => {
  await withClient(null, async (client) => {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((tool) => tool.name), dataTools);
    assert.ok(tools.every((tool) => tool.annotations.readOnlyHint && !tool.annotations.destructiveHint));
    const query = tools.find((tool) => tool.name === "query_dataset").inputSchema;
    assert.equal(query.additionalProperties, false);
    assert.equal(Object.hasOwn(query.properties, "offset"), false);
    const call = (name, args) => client.callTool({ name, arguments: args });
    const search = await call("search_datasets", { query: "行业上涨家数" });
    assert.deepEqual(
      new Set(search.structuredContent.datasets.map((row) => row.dataset_id)),
      new Set(["dc_index", "dc_daily"]),
    );
    const description = await call("describe_dataset", { dataset_id: "dc_daily" });
    assert.deepEqual(description.structuredContent.keys, ["trade_date", "ts_code", "category"]);
    const detail = (await call("describe_dataset", { dataset_id: "sz_daily_info" })).structuredContent;
    assert.deepEqual(detail.keys, ["trade_date", "ts_code"]);
    assert.deepEqual(detail.scope, ["partition_key (YYYY-MM-DD)"]);
    assert.equal(detail.assets[0].fields.find((field) => field.name === "trade_date").type, "VARCHAR");
    assert.equal(detail.assets[0].fields.find((field) => field.name === "amount").description, "成交金额，元");
    const doc = fs.readFileSync(path.join(__dirname, "skills", "biz_dg_market_data", detail.document), "utf8");
    assert.match(doc, /\| `trade_date` \| `VARCHAR` \|/);
    const args = { dataset_id: "stock_daily_qfq", scope: {}, fields: ["close"], limit: 1 };
    assert.equal((await call("query_dataset", args)).isError, true);
    assert.equal((await call("query_dataset", { ...args, dataset_id: "daily", sql: "SELECT 1" })).isError, true);
    assert.equal((await call("query_dataset", {
      ...args, dataset_id: "daily", scope: { partition_key: "2026-12-03" }, offset: 0,
    })).isError, true);
  });
});

const commit = process.env.DG_HERMES_INDICATOR_COMMIT;
test("pinned indicator runtime and minute support over stdio", { skip: !commit }, async () => {
  await withClient(commit, async (client) => {
    const { tools } = await client.listTools();
    assert.deepEqual(tools.map((tool) => tool.name), [
      ...dataTools, "list_indicators", "describe_indicator", "calculate_indicators",
    ]);
    const call = (name, args) => client.callTool({ name, arguments: args });
    const detail = await call("describe_indicator", { calculation_id: "nineturn" });
    const result = detail.structuredContent;
    assert.equal(result.source_commit, commit);
    assert.ok(result.package_version);
    assert.ok(result.algorithm_version);
    assert.ok(result.combinations.some((row) => row.security_type === "index" && row.period === "5m"));
    assert.ok(!result.combinations.some((row) => row.security_type === "index" && row.period === "1m"));
    const args = {
      security_type: "index", ts_code: "000001.SH", period: "1m", adjustment: "none",
      end: "2026-12-01T15:00:00+08:00", latest_rows: 1,
      calculations: [{ calculation_id: "nineturn", parameters: {} }],
    };
    assert.equal((await call("calculate_indicators", args)).isError, true);
    assert.equal((await call("calculate_indicators", { ...args, end: "2026-12-01T15:00:00" })).isError, true);
  });
});
