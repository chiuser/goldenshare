# Hermes 的 DG 数据工具

[数据 Skill](skills/biz_dg_market_data/SKILL.md) · [数据集索引](skills/biz_dg_market_data/references/数据集索引.md) · [设计和审计记录](../docs/design/dg-hermes-data-tools-plan-v1.md)

`skills/` 是 Hermes 的外部 Skill 目录。MCP 由 `server.cjs` 启动，使用本目录 `package.json` 声明的 Node 依赖和现有 DG Python 环境。这两个安装入口都可以由单独的 Hermes Profile 配置。

| 启动项 | 作用 |
| --- | --- |
| `DG_HERMES_DG_PYTHON` | 覆盖 DG 的 Python 路径。默认用 `../orchestrator/.venv/bin/python`，需已有 DG 工程和 DuckDB。 |
| `DG_HERMES_INDICATOR_COMMIT` | 一个完整的已提交 Git ID。设置后提供三个指标工具，内核与读数适配器均从该提交导出。省略时仅提供三个数据工具。 |
| `DG_HERMES_INDICATOR_PYTHON` | 覆盖指标计算用的 Python 路径。默认用仓库根 `.venv/bin/python`，需已有对应算子提交要求的 Python 依赖。 |

每次修改此处的 Skill、MCP 或数据目录后，必须在本机通过下列契约测试，再提交或发布。更新生成文档时，先用 DG 项目的 Python 运行 `render_dataset_docs.py`，再用 `--check` 对照目录和文档。测试在仓库根运行，使用现有依赖，不调用大模型。

```sh
lake_console/orchestrator/.venv/bin/python -B lake_console/hermes/render_dataset_docs.py --check
lake_console/orchestrator/.venv/bin/python -B -m pytest -q -p no:cacheprovider lake_console/hermes/test_data_tools.py
node --test lake_console/hermes/test_mcp.cjs
```

用已提交 Git ID 设置 `DG_HERMES_INDICATOR_COMMIT` 时，协议回归也覆盖算子发现和请求校验。

Hermes Profile 实际安装、启动和整条中文研究问题的验收在方案第四阶段。
