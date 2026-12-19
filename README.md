# multi-step-data-analysis（v5.0）

一个可被 Agent 直接调用的**多步骤科研数据分析 Skill**：读 `/input` 的表格 + 数据字典/任务说明，写 `/app/output` 的清洗表、统计/回归/只读 SQL 查询、图表、带数字回填的报告和可复算证据链。全部脚本只依赖 Python 与 `pandas / numpy / scipy / matplotlib / openpyxl / xlrd`（+ 标准库 `sqlite3`），**运行阶段零模型请求**。

## 一条命令

```bash
python3 <skill目录>/scripts/run_all.py \
  --input /input --work /app/work --out /app/output --case /input/case.json
```
（平台安装路径为 `/skills/weekly-skill`，即 `/skills/weekly-skill/scripts/run_all.py`。）

`run_all.py` 串起完整链路并带自修复与兜底：
`profile`（概览/字典）→ `make_plan`（零模型草稿）→ `dry-run`（不通过自动移除坏问题）→ `run_pipeline`（六段：import→align→clean→analyze→visualize→report + finalize）→ `selfcheck`（闸门）→ `audit`（独立复算/复核）。结束时保证产出 `out/result.json` 与 `out/report.md`。

## 目录

| 路径 | 作用 |
|---|---|
| `SKILL.md` | Agent 入口说明：何时用、调用、微调、排错、验证 |
| `scripts/run_all.py` | 单命令总入口（推荐） |
| `scripts/profile.py` | 读输入：列/类型/缺失/候选分组/字典/输入哈希 |
| `scripts/make_plan.py` | 从 `case.json`/`task.md` + 真实列名起草 `analysis_plan.json` |
| `scripts/db_schema.py` | 列出 SQLite 库/表/列/样例行（写 `sql_query` 前先看） |
| `scripts/clean.py` | 有痕清洗：列名规整、缺失码/哨兵→NA、类型不符转数值、去重、异常值标记/处理、缺失处理 |
| `scripts/analyze.py` | 7 类分析：`group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe` / `regression`(OLS) / `sql_query`(只读) |
| `scripts/viz.py` | 按结果选型出图 + `figure_index.json`（图型与理由） |
| `scripts/report.py` | 生成 `report.md` 与 `report_numbers.json`（数字回填账本） |
| `scripts/contract_map.py` | `output_contract` 字段→真实产物自动映射（`contract_map.json`） |
| `scripts/run_pipeline.py` | 六段编排：state / manifest / ledger / dry-run / resume / stale 检测 |
| `scripts/selfcheck.py` | 质量闸门：状态、结果字段、CI、图表、报告数字回查、契约 |
| `scripts/audit.py` | 独立复核：从清洗表重算均值/组均值/Pearson/OLS、核对报告数字与 SQL 行数、清洗行数守恒、交付完整性；写 `verification.json`/`audit_report.md` |
| `scripts/gain_report.py` | 可选诊断：同输入"朴素做法 vs 本 Skill"指标对比（自写基线，非官方对照） |
| `scripts/tick.py` | 时间预算提醒 |
| `templates/analysis_plan.md` | 计划格式与 7 类问题示例 |
| `templates/result_schema.md` | `result.json` 字段说明 |
| `examples/toy/` | 合成玩具数据（24 行，含 1 个 -999 哨兵），**不是任何评测案例** |
| `examples/minimal_example.md` | 最小调用与示意输出（标明示例） |
| `VERIFICATION.md` / `CHANGELOG.md` / `DEFECT_LOG.md` | 验证记录、版本记录、缺陷与修复 |
| `DESIGN.md` / `SUBMISSION.md` / `README.md` / `LICENSE.md` | 设计、提交说明、总览、许可 |

## 输入 → 输出

- 输入：`/input` 下任意 `.csv/.tsv/.xlsx/.xls` 与 `.sqlite/.db`，可选数据字典（`.md/.txt/.json`）与 `case.json`（`questions`/`task`/`prompt` 等文本或结构化问题 + `output_contract`）。
- 输出（`/app/output`）：
  - `result.json`：`case_id`、`status`（`success/partial/failed`）、`results[]`（每问 type/question/统计量/p/效应量/95%CI/前提/解读/error）、`limits/limitations`、`uncertainty`、`cleaning`、`changes`、`artifacts`、契约字段及 `output_contract_fulfilled` 映射；
  - `report.md`、`report_numbers.json`、`figures/*.png`、`figure_index.json`、`stats.json`、`query_results.json`、`query_results/*.csv`（若有 SQL）；
  - `clean/*.csv`（含 `_row_id` 原始行号列）、`evidence/`（`pipeline_state.json`、`run_manifest.json`、`run_ledger.jsonl`、`clean_log.json`、`profile.json`、`field_map.json`、`field_alignment.json`、`cleaning_audit.json`、`cleaning_impact.csv`）、`code/*.py`、`quality_checks.json`、`verification.json`、`audit_report.md`、`report_claims.json`、`data_dictionary.json`、`cleaning_audit.json`/`cleaning_impact.csv`、`figure_captions.md`、`reproduce.sh`、`contract_map.json`、`manifest.json`、`run_summary`（在 `result.json` 内）。`results[]` 带 `data_source`（表名、交付相对路径、`row_ids_sample`）。
- 工作目录 `/app/work`：`profile.json`、`analysis_plan.json`、中间表与状态文件。

## 适用与边界
- 适用：表格/SQLite 的清洗、分组比较、配对比较、相关、分类关联、描述统计、OLS 回归、只读 SQL 查询、出图与报告。
- 边界：不做生存分析、混合模型、时间序列、机器学习建模；缺失的反事实不编造。做不到的写 `limits` 并降级 `partial/failed`。

## 环境与安装
- Python ≥ 3.9；`pip install pandas numpy scipy matplotlib openpyxl xlrd`（平台已预装 scientific-python 与 SQLite）。
- 无网络依赖；不写入任何账号/密钥；示例数据为代码生成合成数据（见 `LICENSE.md`）。
