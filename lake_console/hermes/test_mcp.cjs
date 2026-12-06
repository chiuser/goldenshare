const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { Client } = require("@modelcontextprotocol/sdk/client/index.js");
const { StdioClientTransport } = require("@modelcontextprotocol/sdk/client/stdio.js");

const dataTools = ["search_datasets", "describe_dataset", "query_dataset"];

async function withClient(commit, run, directory = __dirname) {
  const env = {};
  for (const name of ["NODE_PATH", "DG_HERMES_DG_PYTHON", "DG_HERMES_INDICATOR_PYTHON"]) {
    if (process.env[name]) env[name] = process.env[name];
  }
  if (directory !== __dirname) {
    env.DG_HERMES_DG_PYTHON ??= path.resolve(__dirname, "../orchestrator/.venv/bin/python");
    env.NODE_PATH = [path.join(__dirname, "node_modules"), env.NODE_PATH].filter(Boolean).join(path.delimiter);
  }
  if (commit) env.DG_HERMES_INDICATOR_COMMIT = commit;
  const client = new Client({ name: "dg-mcp-test", version: "1.0.0" });
  try {
    await client.connect(new StdioClientTransport({
      command: process.execPath, args: [path.join(directory, "server.cjs")], env,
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
    assert.match(description.structuredContent.note, /实测单位为手/);
    const turnover = (await call("describe_dataset", { dataset_id: "wealth_market_turnover" })).structuredContent;
    assert.match(turnover.note, /total_vol 单位为股/);
    assert.equal(turnover.assets[0].fields.find((field) => field.name === "freq").type, "SMALLINT");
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
    const boardRequest = { dataset_id: "dc_index", scope: { partition_key: "2099-01-01" }, fields: ["ts_code"], limit: 2 };
    const batch = { field: "ts_code", op: "in", value: ["BK0949.DC", "BK0981.DC"] };
    const read = await call("query_dataset", { ...boardRequest, filters: [batch] });
    assert.equal(read.structuredContent.status, "missing_partition");
    assert.equal((await call("query_dataset", {
      ...boardRequest, filters: [{ ...batch, value: [] }],
    })).isError, true);
    const conflict = await call("query_dataset", {
      ...boardRequest, filters: batch.value.map(value => ({ field: "ts_code", op: "eq", value })),
    });
    assert.equal(conflict.isError, true);
    assert.match(JSON.parse(conflict.content[0].text).error, /ts_code.*互斥.*op=in/);
  });
});

test("limit datasets can be opened independently over stdio", async () => {
  const directory = fs.mkdtempSync("/private/tmp/dg-hermes-limit-");
  try {
    for (const name of ["server.cjs", "package.json", "catalog.py", "data_tools.py"]) {
      fs.copyFileSync(path.join(__dirname, name), path.join(directory, name));
    }
    const catalog = fs.readFileSync(path.join(__dirname, "datasets.toml"), "utf8");
    const contracts = {
      stk_limit: { terms: ["每日涨跌停价格", "涨停价", "跌停价"], fields: { up_limit: "DECIMAL(18,4)", down_limit: "DECIMAL(18,4)" }, keys: ["trade_date", "ts_code"] },
      limit_list_d: { terms: ["每日涨跌停名单", "涨停名单", "跌停名单", "炸板", "连板"], fields: { limit: "VARCHAR" }, keys: ["trade_date", "ts_code", "limit"] },
    };

    for (const published of [[], ["stk_limit"], ["limit_list_d"], ["stk_limit", "limit_list_d"]]) {
      const configured = catalog.replace(
        /^(stk_limit|limit_list_d) = \{ (?:published = (?:true|false), )?/gm,
        (_, id) => `${id} = { published = ${published.includes(id)}, `,
      );
      fs.writeFileSync(path.join(directory, "datasets.toml"), configured);
      await withClient(null, async (client) => {
        const call = (name, args) => client.callTool({ name, arguments: args });
        for (const [id, contract] of Object.entries(contracts)) {
          const isPublished = published.includes(id);
          for (const query of [id, ...contract.terms]) {
            const search = await call("search_datasets", { query });
            assert.deepEqual(search.structuredContent.datasets.map((row) => row.dataset_id), isPublished ? [id] : []);
          }
          const detail = await call("describe_dataset", { dataset_id: id });
          if (isPublished) {
            const data = detail.structuredContent;
            assert.deepEqual(data.keys, contract.keys);
            assert.deepEqual(data.scope, ["partition_key (YYYY-MM-DD)"]);
            assert.equal(data.assets[0].asset, `silver_${id}`);
            for (const [field, type] of Object.entries({ trade_date: "DATE", ...contract.fields })) {
              assert.equal(data.assets[0].fields.find((item) => item.name === field).type, type);
            }
          } else {
            const read = await call("query_dataset", {
              dataset_id: id, scope: { partition_key: "2026-12-02" }, fields: ["trade_date"], limit: 1,
            });
            for (const result of [detail, read]) {
              assert.equal(result.isError, true);
              assert.equal(JSON.parse(result.content[0].text).error, `数据集未开放：${id}`);
            }
          }
        }
      }, directory);
    }
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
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
