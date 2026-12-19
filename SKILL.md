---
name: multi-step-data-analysis
description: "多步骤科研数据分析 Skill：一条命令从 /input 的 CSV/TSV/XLSX/XLS/SQLite + 数据字典/任务说明跑到 /app/output 的清洗表、统计/回归/只读 SQL 查询、图表、报告与可复算证据（state/manifest/ledger）。自动做字段规整、缺失/哨兵/类型清洗、前提检验、效应量+95%CI、Holm 校正、敏感性分析，并把 case.json 的 output_contract 字段映射到真实产物。触发：多步骤数据分析、科研数据清洗统计、生成分析报告、回归、SQL 查询、图表、可复现结果。"
---

# 多步骤数据分析（import → align → clean → analyze → visualize → report）

## When to Use
`/input` 下有表格（`.csv/.tsv/.xlsx/.xls`）或 SQLite（`.sqlite/.db`）+ 任务说明（`task.md` / `case.json`）+ 可选数据字典，需要把原始表变成**可复核的分析结果**：清洗留痕、分组比较/相关/回归/描述/卡方/配对/只读 SQL 查询、图表、带数字来源的报告、质量闸门。

不适用（写进 `limits`，不要硬算）：没有数据文件；只要求口头结论不落盘；生存分析、混合模型、时间序列、机器学习建模等未覆盖方法。

## Harness 运行手册（先读 30 秒，再动手）
1. **先读题**：`/input/case.json` 的 `case_id`（逐字复制，不猜）、`output_contract`、`/input/task.md`、数据字典；列出题面**逐条要求**（几个问题、哪张表/哪些列、是否要 SQL、清洗规则如去重/异常/填补）。
2. **先跑一条命令**（见下），它自动生成 `work/analysis_plan.json` 草稿并执行全部阶段。
3. **对照检查**：打开 `work/analysis_plan.json` 与 `out/result.json.results[]`，确认题面每个要求都有对应问题且列名/类型正确；题面提到 SQL/数据库时先跑 `scripts/db_schema.py` 看 schema，再把 `sql_query` 问题补进 `analysis_plan.json`（只读单条 SELECT），重跑同一条命令。
4. **看状态**：`out/result.json.status`、`out/limits`、`out/quality_checks.json`、`out/verification.json`。`partial` 就按 `results[].error/limits` 改 plan 再重跑（或 `run_pipeline.py --resume`）；不要把 `failed`/`limited` 当成功。
5. **交付名固定**：`/app/output/result.json`（必须叫这个名字）、`report.md`、`figures/`、`clean/`、`evidence/`；不要改 `scripts/` 里的方法，不要联网，不要写账号/密钥，不要把预制答案写进输出；做不到的写进 `limits`。
6. 预算：64 次模型请求 / 900 秒 / 每次响应 16384 token；时间紧就先保住 `result.json + report.md + figures` 的已有产物。

## 最快且推荐：一条命令
```bash
python3 /skills/weekly-skill/scripts/run_all.py \
  --input /input --work /app/work --out /app/output --case /input/case.json
```
它会依次：`profile`（读表/字典+结构化字段字典）→ `make_plan`（零模型请求从题面+真实列名起草计划）→ `dry-run`（不过则自动移除坏问题）→ `run_pipeline`（六段+finalize）→ `selfcheck`（闸门）→ `audit`（独立复核：从清洗表重算均值/组均值/Pearson/OLS、核对报告数字、清洗行数守恒）。无论成功/部分成功，只要输入可读，结束时**一定存在**：
- `/app/output/result.json`（`case_id`、`status`、`results[]` 含行号溯源 `data_source`、`verification`、`limits/limitations`、`uncertainty`、契约字段、`artifacts`、`run_summary`）
- `/app/output/report.md`、`figures/*.png|svg`、`figure_index.json`、`figure_captions.md`、`report_claims.json`、`data_dictionary.json`、`cleaning_audit.json`、`cleaning_impact.csv`、`verification.json`、`audit_report.md`、`reproduce.sh`、`quality_checks.json`、`contract_map.json`、`evidence/`、`clean/*.csv`（含 `_row_id` 原始行号）、`code/*.py`

退出码 0 表示 `result.json` 已产出；看 `result.json.status`（`success` / `partial` / `failed`）判断质量，不要只看退出码。

## 何时需要再动一下（按题面微调）
1. **题面更细 / 需要改计划**：先看 `/app/work/analysis_plan.json` 与 `profile.json`（列名、类型、缺失、候选分组列）。编辑计划后重跑同一条 `run_all.py` 命令即可；已有 `work/analysis_plan.json` 会被优先采用。
   计划格式见 `templates/analysis_plan.md`（7 种 `type`：`group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe` / `regression` / `sql_query`）。多表时问题可写 `table` 指定表（如 `"concrete.csv"` 或 `"results.db::batches"`）；`result.json.results[]` 里问题编号字段名是 `qid`。
2. **题面提到数据库 / SQL / 表连接**：先看 schema 再写 SQL——
   ```bash
   python3 /skills/weekly-skill/scripts/db_schema.py --input /input --out /app/work/db_schema.json
   ```
   按输出把问题追加进 `analysis_plan.json.questions`，`type: "sql_query"`，`sql` 只写**单条** `SELECT` / `WITH` / `PRAGMA` / `EXPLAIN`（写操作/多语句会被拒），可选 `database` 指定库文件（默认自动找唯一的 `.sqlite/.db`）。再重跑 `run_all.py`。
3. **需要看失败细节**：`work/pipeline_state.json` 每段 `status/reason`；`out/result.json` 的 `limits` 与 `results[].error`；修 plan 后重跑 `run_all.py`（或 `run_pipeline.py ... --resume` 只补未完成段）。
4. **时间紧 / 想先保底**：`run_all.py` 先写已有产物；`scripts/tick.py --budget 900 --ratio 0.8` 可用于提醒。

## 输出契约
`result.json` 顶层按 `case.json` 的 `output_contract` 逐字段填真实内容（清洗表 / 统计 / 回归 / SQL 查询 / 效应量 / 区间 / 前提 / 解释 / 摘要 / 图 / 图索引 / 报告 / 代码 / 质量检查 / 限制 / 不确定性 / 清洗日志 / 字段字典 / 字段对齐 / 流水线 / 可复现 / 输入快照 / 产物清单）。映射记录在 `contract_map.json`，文件名无关（按语义关键词解析）；真没有对应产物才置 `null` 并在 `limits` 写明。不要手填假字段。

## 硬规则（脚本强制）
1. 每段写 `pipeline_state.json` / `run_manifest.json`（输入与脚本 sha256、版本）/ `run_ledger.jsonl`；失败标 `failed` + reason，下游标 `skipped`/`stale`；**不许假装跑完**。
2. 输入或计划变了，`--resume` 会把受影响段标 `stale` 并重跑。
3. 统计：Shapiro-Wilk + Levene 先验 → 选检验（t/Welch/Mann-Whitney/ANOVA/Welch ANOVA/Kruskal-Wallis 等）→ 效应量 + 95% CI → 两两 Holm → 敏感性（换相反家族检验）。回归：OLS 的 R²/调整 R²/F(df1,df2)/系数 b/SE/t/p/95%CI/标准化 β/VIF/Durbin-Watson/残差 Shapiro/RMSE/MAE/敏感性。
4. 报告数字只来自 `result.json`；`report_numbers.json` 是回填账本，`selfcheck` 检查 p 值可在 `report.md` 找到。
5. 不静默改数据：缺失码（含 -999 等数值哨兵）→NA、类型不符列强制数值化并记 NA、去重、异常值（IQR 默认只标记）、单位换算都写进 `cleaning` 与 `changes`。**默认只记录不删重复**（只有计划显式 `drop_duplicates:true` / `dedupe_subset` 才删；列数≤3 或重复占比>30% 时仍只记录）；`missing_action` 默认 `keep`。
6. SQL 只读：`sqlite3` 只读 URI 打开；拒绝写语句与多语句；报错进 `results[].error` 与 `limits`，不绕过限制。
7. 做不到 / 数据不支持 → 写 `limits` 与 `status=partial/failed`，不编造；`selfcheck` 只放行 `status=success`（抽样对照见 `out/quality_checks.json`）。

## 排错速查
| 现象 | 处理 |
|---|---|
| `dry-run` 报 `列不存在` | 看 `profile.json` 的真实列名（已做首尾空白规整），改 plan 或删该问题 |
| `PIPELINE partial`，某问题 `failed` | 看 `results[]` 该问题 `error`/`status`（常见：SQL 写操作/语法错/缺表；分组列只有 1 类 → `limited`） |
| 缺库/缺表/权限/空表 | 对应问题/阶段如实 `failed` 或 `limited`，其余问题照常交付，`limits` 写明 |
| 重复/缺失/哨兵处理想改 | 改 plan 的 `cleaning`（`drop_duplicates`, `dedupe_subset`, `missing_action`, `outlier`）后重跑 |
| `selfcheck FAIL` | 逐条看输出：契约 null、p 值未回填、图无 `why`、状态非 success 等，按提示修后重跑 |
| 中文/GBK 编码列 | 读取自动尝试 utf-8 / utf-8-sig / gbk；清洗会记录编码与列名规整 |

## Red Flags
- 只看退出码 0 不看 `result.json.status` / `quality_checks.json`
- `pipeline_state` 有 `failed`/`skipped` 还声称 success
- `report.md` 数字与 `result.json` 不一致
- 图没有 `figure_index.json` 里的 `chart` 与 `why`
- 回归没报残差诊断/共线，或 SQL 绕过只读限制

## Verification（交付前 30 秒）
```bash
python3 /skills/weekly-skill/scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
python3 /skills/weekly-skill/scripts/audit.py --out /app/output --work /app/work --case /input/case.json
```
`selfcheck PASS` + `audit PASS`（或仅 warn）+ `result.json.status == "success"`；`work/pipeline_state.json` 六段 complete；`run_ledger.jsonl` ≥6 行；`result.json.output_contract_fulfilled` 每项 filled（或 limits 有说明）；`report.md` 每问有检验/统计量/df/p/效应量/CI/解读；`verification.json`/`audit_report.md` 记录独立复算结果；`report_claims.json` 里每个数字在报告可找到且指回 `results[qid]`。
