# DESIGN — 多步骤数据分析 Skill（v5.0）

## 目标
把"一批原始表 + 一句科研需求"做成一条**可复算、可定位失败、可恢复**的分析链：导入/对齐 → 清洗 → 统计/回归/SQL → 图 → 报告 → 契约映射。任何汇总数字都能回到计算与数据行；原始数据问题与分析步骤造成的变化分开记录。

## 设计原则
1. **一条命令默认跑通**：`scripts/run_all.py` 负责 profile → plan → dry-run → pipeline → selfcheck，并在任何一环失败时仍写出结构完整的 `result.json`（`status=partial/failed` + `limits`）。
2. **计划与执行分离**：`analysis_plan.json` 是唯一分析意图来源（7 种 `question.type`），可被人或 Agent 修改；脚本确定性地执行，运行时不调模型。
3. **有痕**：每一步写 state/manifest/ledger；清洗每一步记录影响行数与列；改数据不静默（哨兵/类型不符/去重/异常/缺失处理）。
4. **诚实失败**：列不存在→dry-run 拦截；SQL 写操作/多语句/缺表/缺库→该问题失败并写 limits；分组不足→`limited`；整体 `partial` 不放行闸门。
5. **交付自包含**：`out/` 内含 `result.json`、`report.md`、`figures/`、`clean/`、`evidence/`、`code/`、`quality_checks.json`、`contract_map.json`、`manifest.json`。
6. **不预置答案**：包内示例为代码生成的合成玩具数据，不含任何评测案例数据或答案。

## 六段流水线
| 段 | 实现 | 输入 | 输出 |
|---|---|---|---|
| import | `profile.py` | `/input` 数据/字典 | `work/profile.json`、`work/field_map.json` |
| align | `run_pipeline.py` 内置 | profile + 字典 | `work/field_alignment.json`（列名规整、字典单位、覆盖） |
| clean | `clean.py` | plan + 原始表 | `work/clean/*.csv`、`work/clean_log.json`、`changes[]` |
| analyze | `analyze.py` | plan + clean 表 + `/input` 数据库 | `out/result.json`、`stats.json`、`query_results.json` |
| visualize | `viz.py` | result + clean 表 | `out/figures/*.png`、`figure_index.json`（chart+why） |
| report | `report.py` | 以上产物 | `out/report.md`、`report_numbers.json` |
| finalize | `contract_map.finalize`（自动） | 全部 | 拷贝 `clean/code/evidence`；契约字段映射；`contract_map.json`、`manifest.json` |

状态机：`pipeline_state.json` 每段 `complete/failed/skipped/stale`；`--resume` 只补未完成段；输入/plan 哈希变化触发 `stale` 重跑；`dry-run` 预检 plan 字段与列名、SQL 需要数据库存在。

## 统计规格
- 分组比较：Shapiro-Wilk（按组，小样本跳过并标注）+ Levene(center=median) → 2 组：Student t / Welch t / Mann-Whitney；k 组：ANOVA / Welch ANOVA / Kruskal-Wallis；效应量（Cohen d / Hedges g / η² / ε²）+ 95%CI；两两事后（Holm）；敏感性（换相反家族检验）。
- 相关：Pearson（Fisher z CI）/ Spearman（bootstrap CI）+ 敏感性。
- 配对：配对 t / Wilcoxon + 差值 CI + 效应量。
- 分类关联：卡方 + Cramér's V；2×2 附 Fisher；期望频数 <5 提示。
- 回归：OLS；R²/调整 R²/F(df1,df2)/p、系数 b/SE/t/p/95%CI/标准化 β、VIF（≥2 预测变量）、Durbin-Watson、残差 Shapiro、RMSE/MAE、敏感性（仅显著预测变量重拟合）；秩不足/共线/样本不足 → `limited`。
- SQL：`sqlite3` 只读 URI；只允许单条 SELECT/WITH/PRAGMA/EXPLAIN；拒绝写关键词与多语句；结果前 100 行入 `query_results`，完整 CSV 写 `query_results/<QID>.csv`。

## 清洗语义（默认保守）
- 列名：首尾空白去掉、连续双空格合一，应用到清洗表并记 `rename_columns`。
- 缺失码：空/NA/null/NaN/- 等字符串与 `-999/-9999/-99999` 数值哨兵 → NA。
- 类型不符：非数值列中 ≥80% 可解析为数字且混有不可解析 token → 转数值，不可解析项记 NA，并在此后识别数值哨兵。
- 重复：默认 `duplicates_kept` 只记录；只有计划显式 `drop_duplicates:true` 或 `dedupe_subset` 才删除；列数≤3 或重复占比>30% 即使 true 仍只记录。
- 缺失：`missing_action` 默认 `keep`，可 `drop_rows/impute_median/impute_mean`。
- 异常值：IQR 默认只标记（flag），可 `remove`/`clip` 并记行数。
- 单位换算：字典/计划声明时执行并记录。

## 契约映射
`output_contract` 可为 dict / list[str] / list[dict]（`name|key|field`）。`contract_map.resolve` 按字段名关键词（清洗/统计/回归/查询/效应量/CI/前提/解释/图/报告/代码/质量/限制/字典/字段/流水线/可复现/输入快照/时间/产物/变化/摘要/描述/表格）匹配真实产物，找不到才 `null` 并写 `limits`。`output_contract_fulfilled[name] = {required, filled, source}`。

## 入口与容错（v3 新增）
- `run_all.py`：自动生成/复用计划；dry-run 不通过时移除坏问题并记录 `removed_questions`；pipeline 失败/无结果且预算允许时用 profile 保守计划（describe + 基础分组比较）重试；无 `result.json` 时写出 `failed` 兜底结构；`run_summary` 写入各步 rc/耗时。
- `db_schema.py`：写 `sql_query` 前查看 SQLite 表/列/样例。
- `make_plan.py`：支持结构化问题列表（含 `sql` 字段）或任意嵌套文本 + `task.md`；显式列名优先于中文别名；回归按 "from" 拆分因变量/预测变量；无问题文本时从列名生成默认草稿。

## 可核验性（v4）
- 行级：清洗表带 `_row_id`（原始 1-based 行号）；结果 `data_source` 记录表、交付清洗表相对路径与 `row_ids_sample`。
- 独立复核 `audit.py`：不读报告自述，从清洗表重算 describe/group/correlation/OLS 并与 `result.json` 容差比对；检查报告 claims、SQL CSV 行数、清洗行数守恒、图/证据/字典/复跑脚本；输出 `verification.json`+`audit_report.md`，摘要写回 `result.json.verification`。
- 对账与声明：`cleaning_audit.json`/`cleaning_impact.csv`、`report_claims.json`、`data_dictionary.json`、`figure_captions.md`、`reproduce.sh`。

## 已知边界
不覆盖生存分析、混合模型、时间序列、机器学习建模、非线性回归、多重插补、加权抽样。图不含多面板排版；中文字体缺失不影响数字与报告。`gain_report.py` 的对比基线是脚本化朴素做法（仅作诊断），不是官方基础 Agent 对照。
