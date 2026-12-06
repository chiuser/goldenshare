const { execFile, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { McpServer } = require("@modelcontextprotocol/sdk/server/mcp.js");
const { StdioServerTransport } = require("@modelcontextprotocol/sdk/server/stdio.js");
const { z } = require("zod");
const packageInfo = require("./package.json");

const timeout = 300_000; // Default Hermes MCP tool deadline in milliseconds.
const server = new McpServer({ name: packageInfo.name, version: packageInfo.version });
const dgPython = process.env.DG_HERMES_DG_PYTHON ||
  path.join(__dirname, "../orchestrator/.venv/bin/python");
const dataWorker = path.join(__dirname, "data_tools.py");
const workers = new Set();
process.once("exit", () => {
  for (const child of workers) child.kill();
});
process.once("SIGTERM", () => process.exit(0));
process.once("SIGINT", () => process.exit(0));

function runWorker(executable, script, tool, args, signal) {
  return new Promise((resolve, reject) => {
    const child = execFile(executable, ["-B", ...script], { signal, timeout }, (error, stdout) => {
      workers.delete(child);
      if (error) {
        const reason = error.code === "ERR_CHILD_PROCESS_STDIO_MAXBUFFER"
          ? "工具结果超出输出容量，缩小字段或返回行数后重试"
          : "DG 工具执行失败或已取消";
        reject(new Error(reason));
        return;
      }
      try {
        resolve(JSON.parse(stdout));
      } catch (error) {
        reject(new Error("DG 工具返回格式无效", { cause: error }));
      }
    });
    workers.add(child);
    child.stdin.on("error", reject);
    child.stdin.end(JSON.stringify({ tool, arguments: args }));
  });
}

function registerTool(name, description, inputSchema, executable = dgPython, script = [dataWorker]) {
  server.registerTool(name, {
    description,
    inputSchema,
    annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
  }, async (args, { signal }) => {
    try {
      const result = await runWorker(executable, script, name, args, signal);
      const content = [{ type: "text", text: JSON.stringify(result) }];
      if (result.error) return { isError: true, content };
      return { content, structuredContent: result };
    } catch (error) {
      return { isError: true, content: [{ type: "text", text: error.message }] };
    }
  });
}

const fields = z.array(z.string().min(1));
const positiveInt = z.number().int().positive();
const datasetId = z.string().regex(/^[a-z0-9_]+$/);
const filterValue = z.union([z.string(), z.boolean(), z.number()]);
const filter = z.discriminatedUnion("op", [
  z.strictObject({
    field: z.string(),
    op: z.enum(["eq", "lt", "lte", "gt", "gte", "is_null"]),
    value: filterValue.optional(),
  }),
  z.strictObject({
    field: z.string(),
    op: z.literal("in"),
    value: z.array(filterValue).min(1).describe("匹配列表中的任一值，例如多个 ts_code"),
  }),
]);
const aggregation = z.strictObject({
  op: z.enum(["count", "sum", "avg", "min", "max"]),
  field: z.string().optional(),
});
const scope = z.strictObject({
  partition_key: z.string().optional().describe("日期 YYYY-MM-DD；指数权重使用 YYYY-MM。周月线输入目标期内的日期。"),
  index_code: z.string().optional().describe("指数权重文件的指数代码"),
  snapshot_id: z.string().optional().describe("ETF 基础资料已发布的快照 ID"),
  frequency: positiveInt.optional().describe("分钟频率，以分钟计"),
});
const order = z.strictObject({ field: z.string(), descending: z.boolean().optional() });

registerTool("search_datasets", "用中文关键词、数据集名称或精确 ID 查 DG 数据集，返回匹配原因", z.strictObject({
  query: z.string().min(1),
  category: z.string().optional(),
}));
registerTool("describe_dataset", "读取公开 DG 数据集的字段、日期、来源、筛选条件与文档", z.strictObject({
  dataset_id: datasetId,
}));
registerTool("query_dataset", "只读指定 DG 数据集的一个业务分区或有界快照，支持字段投影、筛选、排序与聚合", z.strictObject({
  dataset_id: datasetId,
  scope,
  fields,
  filters: z.array(filter).optional().describe("各条件同时成立。同一字段匹配多个值时，传一项 op=in，value 为列表。"),
  aggregations: z.array(aggregation).optional(),
  order_by: z.array(order).optional(),
  limit: positiveInt,
}));

function committedIndicatorSource(commit) {
  if (!/^[0-9a-f]{40}$/.test(commit)) {
    throw new Error("DG_HERMES_INDICATOR_COMMIT 必须是完整的 Git 提交 ID");
  }
  const repository = path.resolve(__dirname, "../..");
  const source = fs.mkdtempSync("/private/tmp/dg-hermes-indicators.");
  process.once("exit", () => fs.rmSync(source, { recursive: true, force: true }));
  const archive = path.join(source, "source.tar");
  execFileSync("git", ["-C", repository, "rev-parse", "--verify", commit + "^{commit}"], { stdio: "ignore" });
  execFileSync("git", ["-C", repository, "archive", "--output=" + archive, commit, "src", "packages/technical_indicators"]);
  execFileSync("tar", ["-xf", archive, "-C", source]);
  fs.unlinkSync(archive);
  return source;
}

const indicatorCommit = process.env.DG_HERMES_INDICATOR_COMMIT;
if (indicatorCommit) {
  const source = committedIndicatorSource(indicatorCommit);
  const indicatorPython = process.env.DG_HERMES_INDICATOR_PYTHON ||
    path.resolve(__dirname, "../../.venv/bin/python");
  const indicatorWorker = ["-I", path.join(__dirname, "indicator_tools.py"), source, indicatorCommit];
  const securityType = z.enum(["stock", "index"]);
  const tsCode = z.string().regex(/^[0-9]{6}\.(SH|SZ|BJ)$/);
  const instrument = z.strictObject({ security_type: securityType, ts_code: tsCode });
  const calculationId = z.string().min(1);
  const indicatorTool = (name, description, schema) =>
    registerTool(name, description, z.strictObject(schema), indicatorPython, indicatorWorker);

  indicatorTool("list_indicators", "列出公开算子和本机支持的标的类型、周期、复权组合", {
    instrument: instrument.optional(),
  });
  indicatorTool("describe_indicator", "查看算子参数与默认值、输出字段、单位、预热及实际可用组合", {
    calculation_id: calculationId,
    instrument: instrument.optional(),
  });
  indicatorTool("calculate_indicators", "用 DG 已读取到的 K 线按需计算一组技术指标，返回实际行情截止点", {
    security_type: securityType,
    ts_code: tsCode,
    period: z.enum(["1m", "5m", "15m", "30m", "60m", "90m", "120m", "day", "week", "month"]),
    adjustment: z.enum(["none", "qfq", "hfq"]),
    end: z.iso.datetime({ offset: true }).describe("带时区的 ISO 8601 截止时间"),
    latest_rows: positiveInt.optional().describe("返回的最近 K 线根数；股票前复权月线省略"),
    calculations: z.array(z.strictObject({
      calculation_id: calculationId,
      parameters: z.record(z.string(), z.union([z.string(), z.number(), z.boolean(), z.null()])),
    })).min(1),
  });
}

server.connect(new StdioServerTransport()).catch((error) => {
  process.stderr.write(error.message + "\n");
  process.exitCode = 1;
});
