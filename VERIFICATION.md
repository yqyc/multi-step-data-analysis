# VERIFICATION — 本地验证记录（v5.0）

> 验证均在隔离目录进行，不依赖平台隐藏案例；示例与夹具为合成或公开数据的本地副本，包内只保留合成玩具数据（`examples/toy`）。本文件记录"怎么验、验出什么行为"，不提供任何评测答案。

## 1. 合成玩具示例（包内，可复跑）
输入：`examples/toy/input/`（`toy.csv` 24 行：`sample_id,group,x_value,y_value,note`，其中 1 个 `-999` 哨兵；`case.json` 含 3 问与 `output_contract`；`data_dictionary.md`）。

```bash
python3 scripts/run_all.py --input examples/toy/input --work /tmp/toyw --out /tmp/toyo --case examples/toy/input/case.json
```
实测（依赖已装）：`RUN_ALL success | results=3 | selfcheck=PASS`，约 20 秒；产物：
- 问题 Q1（group_compare）：Student t 检验 p≈0.3655，Cohen's d=-0.3772（95%CI [-1.2314, 0.4769]）；清洗把 1 个 -999 → NA（缺失日志可见）；
- Q2（correlation）：Pearson r=0.9372（95%CI [0.8556, 0.9734]），p≈4.5e-11；
- Q3（regression）：OLS 一元，R²=0.8784、调整 R²=0.8726，系数 CI/残差诊断齐全；
- `out/artifacts` 31 项、3 张图（每图有 `chart` 与 `why`）；`output_contract` 4/4 填充；`result.status=success`；`quality_checks.passed=true`。

## 2. `run_all.py` 入口与容错（本地夹具）
| 场景 | 预期 | 实测 |
|---|---|---|
| 正常表格 + 结构化问题 | 一条命令 success | 通过（多组本地夹具，均 `selfcheck PASS`） |
| 已有 `work/analysis_plan.json`（自定义） | 优先使用、不覆盖 | 通过 |
| `make_plan` 失败/空计划 | 用 profile 保守计划兜底 | 通过 |
| dry-run 报某问题列不存在 | 移除该问题并记 `removed_questions`，其余继续 | 通过（移除后 `success`） |
| pipeline 失败且无结果 | 保守计划重试一次；仍失败写 `failed` 兜底 `result.json` | 通过 |
| SQL 写操作/多语法错 | 该问题 `failed`、整体 `partial`、退出码 1、`selfcheck FAIL`；产物仍写出 | 通过（不静默通过） |
| 单组样本 | 该问题 `limited` → `partial`，limits 写明 | 通过 |
| 空表 / GBK 编码 / 混合类型列 / `.xls` 原始列名 | 空表如实失败或跳过；GBK 正常读；混合列转数值并识别哨兵；列名规整后再分析 | 通过 |
| 原始 `.db` 只读查询 | 写操作/多语句/缺表/缺库均被拒并记错误；聚合/连接查询正常出结果与 CSV | 通过 |

## 3. 失败与恢复
- 某段失败后 `pipeline_state.json` 该段 `failed` + reason，下游 `skipped`（从未跑过）或 `stale`（旧产物不可信）；
- 修改计划后重跑：plan 哈希变化触发 `stale`，受影响段重跑；
- `selfcheck` 只放行 `status=success`；`partial/failed` 即使六段都执行也判 FAIL 并在 `quality_checks.json` 写出 failures/warnings。

## 4. 文档与包合规
- 提交包仅 UTF-8 文本（`.md/.py/.json/.csv/.txt`），无二进制、无符号链接；文件数与体积在平台限制内；
- 包内不含任何 API key、账号、私密路径；
- 示例数据为代码生成合成数据，非评测案例，也不含预先写好的答案。

## 5. 模拟 Harness 独立上下文运行（本地）
用一个全新上下文的执行 Agent 扮演官方 Harness（只允许读本 Skill 的 `SKILL.md`/模板与一个输入目录，受限步数），输入为：`case.json`（纯 `task` 文本，含三条要求：分组差异 / 多元回归 / SQL 查询 `results.db`）+ `concrete.csv` + `dirty_mixed.csv` + `results.db`。

第一轮模拟暴露 4 个问题并已修复：① 多表时自动计划跨表选错列（Q1 outcome 取到另一表的列）→ `make_plan` 改为按文本中的文件名/列名（含中文别名）给表打分、选定表后只用该表列；② 文本里的 SQL 问句被跳过 → 新增 `sql_draft` 启发式：扫 SQLite 库表结构、识别分组列与聚合意图（平均/合计/计数等）自动生成单条只读 SELECT 草稿；③ dry-run 只对全部列取并集校验、不按 question.table → 改为按表校验并在报错中写表名/多表提示；④ 文档未写 `table` 字段与 `qid` 输出键 → 已补进 `templates/analysis_plan.md` 与 `SKILL.md`。

修复后复测（同输入，仅 `run_all.py` 一条命令，零人工改计划）：
- `result.json.status=success`，3 个问题全成功：Q1 `group_compare`（Kruskal-Wallis，n=61，p=6.49e-07）、Q2 `regression`（OLS 多元，n=1030，R²=0.4519，p=1.93e-133）、Q3 `sql_query`（`SELECT line, AVG(yield_pct), SUM(defect_count), AVG(defect_count) FROM batches GROUP BY line`，返回 L1 88.2/9/4.5、L2 92.1/3/1.5）；
- `quality_checks.passed=true`（0 failures / 0 warnings）；`output_contract` 7/7 填充；`out/` 含 `report.md`、`figures/`、`clean/`、`code/`、`evidence/`、`query_results/`、`contract_map.json`、`manifest.json`。
说明：模拟器只验证"Agent 能否按 SKILL 跑通"，不等同于平台官方模型/评测结果。

## 6. v4 可核验性增量（同一批夹具）
- 行级溯源：清洗表新增 `_row_id`（原始 1-based 行号）；每个统计/描述结果带 `data_source`（表名、`clean/<表>.csv` 相对路径、行数、`row_ids_sample`）。
- 独立复核 `audit.py`：对 toy / 本地 4 夹具 / 模拟 Harness 输入均输出 `verification.json`（PASS；16 项 pass、0 fail；含故意不可映射自定义字段的夹具各 1 warn），并复算通过：describe 均值/n、group 各组 n/mean/SD、Pearson/Spearman、OLS 系数/R²、SQL CSV 行数、清洗行数守恒、报告 claims 回查。
- 交付增量：`cleaning_audit.json`、`cleaning_impact.csv`、`data_dictionary.json`、`report_claims.json`、`verification.json`、`audit_report.md`、`figure_captions.md`、`reproduce.sh`、每图 PNG+SVG；`run_all.py` 末尾自动跑 `audit` 并在汇总行显示 `audit=PASS`。
- 同行借鉴来源（公开仓库，2026-12-19 检索 `agent-6aefb2fd`）：Ficere/multistep-data-analysis-skill（claims/validation）、ferrage110034/rowledger-scientific-analysis（行级证据/PNG+SVG）、Nirene215/buct-p2-04-multistep-data-analysis（lineage/checks）、pujinhuang28-glitch/bohrium-p2-d4-scidata-pipeline（独立 audit）、mekiann/bohrium-p2-multistep-analysis（metric row_ids/result schema）。只借鉴结构，不含对方内容或数据。

## 7. v5 修复验证（回归）
- 重复检测：c1_iris 报告/日志恢复「发现 3 行重复但未删」；c3 Concrete 恢复 25 行重复记录（`duplicates_kept`）；`_row_id` 不再影响去重/异常值/描述统计默认变量。
- 无表头：原始 `iris.data`（.data，150×5 无表头）与 `wine.data`（178×14 无表头）均可自动读入并产出计划：Iris 自动得到 2 个 group_compare + correlation + describe 共 4 问；Wine 得到 3 个 group_compare + correlation + 回归（`regression of Y on X` 正确解析 y=alcohol）。
- 契约：同义词/中文/驼峰/JSON-Schema 形契约夹具 null 字段从 4/7 个降为 0；值转为相对路径（`clean/iris.csv`、`report.md`、`figures/Q1_box.png` 等）。
- SQL 边界：纯 SQL、多数据库、空库、只读权限、中文聚合/前 N 查询均 `RUN_ALL success + selfcheck PASS + audit PASS`；中文销售库 Q1/Q2/Q4 自动 SQL 语义正确。
- 全夹具回归：toy / c1–c4 / 模拟 Harness 输入均 `RUN_ALL success | selfcheck PASS | audit PASS`。

## 7. 复现命令
```bash
# 玩具示例（见上）
# 单独复跑段级入口：
python3 scripts/profile.py --input <input> --out <work>/profile.json
python3 scripts/make_plan.py --input <input> --profile <work>/profile.json --out <work>/analysis_plan.json --force
python3 scripts/run_pipeline.py --plan <work>/analysis_plan.json --input <input> --work <work> --out <out> --case <input>/case.json --dry-run
python3 scripts/run_pipeline.py --plan <work>/analysis_plan.json --input <input> --work <work> --out <out> --case <input>/case.json
python3 scripts/selfcheck.py --out <out> --case <input>/case.json --work <work>
python3 scripts/db_schema.py --input <input> --out <work>/db_schema.json
```
