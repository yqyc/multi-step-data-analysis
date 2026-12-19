---
name: multi-step-data-analysis
description: "多步骤数据分析编排 Skill：六段流水线 import→align→clean→analyze→visualize→report。读数据字典与 CSV/TSV/XLSX/SQLite → 字段规整与单位 → 有痕清洗（缺失/异常/重复）→ 假设检验驱动的统计、回归与 SQL 只读查询（效应量+95%CI+Holm+敏感性）→ 选型作图 → 报告数字回填 → output_contract 字段自动映射到真实产物。每步写状态/证据（pipeline_state / run_manifest / run_ledger），可 dry-run、可 --resume 续跑。触发词：多步骤分析、数据分析报告、流水线、清洗、统计、回归、SQL 查询、画图、可复现。"
---

# 多步骤数据分析编排（import → align → clean → analyze → visualize → report）

## When to Use
/input 给了若干表格或 SQLite 表 + 数据字典 + 一个或几个科研问题（组间差异 / 配对 / 相关 / 分类关联 / 回归 / 描述统计 / 数据库查询），要把**从原始表到可交回的报告**整条链一次做完、每一步可复核时。

不适用：没有数据文件；只要求口头结论不要产物；本 Skill 未覆盖的方法（生存分析、混合模型、时间序列、多分类/机器学习建模）——在 `limits` 写明，不硬算。

## 流程（每步：命令 → 产物 → 退出条件）

| # | 做什么 | 命令 | 产物 | 退出条件 |
|---|---|---|---|---|
| 0 | 记时间 | `date +%s > /app/work/start_time` | — | 文件在 |
| 1 | 概览 | `python3 scripts/profile.py --input /input --out /app/work/profile.json` | `profile.json`（列/类型/缺失/候选分组列/字典） | 打印 `OK:`；先读 task.md、case.json、字典 |
| 1b | 写计划 | `python3 scripts/make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json` 生成**草稿**，再读草稿与 profile 核对/修改（问题类型、列名、outcome/group/x/y/xs/sql）；改完把 `"draft": true` 改为 `false` | `analysis_plan.json` | 每个问题字段齐全且列名真实存在（也可完全手写，格式见 `templates/analysis_plan.md`） |
| 2 | 预检 | `python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json --dry-run` | 终端 `DRY-RUN PASS` | PASS（否则按报错改 plan：列名/type/缺字段） |
| 3 | 六段流水线 | `python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json` | `work/pipeline_state.json`、`run_manifest.json`、`run_ledger.jsonl`、`clean_log.json`；`out/result.json`（+ 契约字段映射）、`stats.json`、`report.md`、`report_numbers.json`、`figure_index.json`、`figures/*.png`、`clean/*.csv`、`code/*.py`、`evidence/*`、`query_results*`、`contract_map.json` | 输出 `PIPELINE success`（六段全 complete 且每个问题成功）。退出码 1 + `PIPELINE partial`：已有产物仍会交付，但看 `result.json` 的 `limits`/`results[].error` 修 plan 后 `--resume`；partial 不能过闸门，不算交付完成 |
| 4 | 闸门 | `python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work` | `out/quality_checks.json` | 终端 `PASS` 才可交付 |
| 4b |（可选）增益度量 | `python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/output/gain.json` | `gain.json` | 写出证据完整度/前提检验率/清洗留痕/报告回填/图表理由/契约填充/人工修补项/耗时 |
| 5 | 排错续跑 | 看 `work/pipeline_state.json` 的 `stages.<名>.status/reason` → 修 plan → `run_pipeline.py ... --resume`（只补跑未完成/stale 的段；`--only <stage>` 单段调试） | — | 回第 3 步 |
| 6 | 时间不够 | `python3 scripts/tick.py --budget 900 --ratio 0.8` 退出 1 时停：保证 `out/result.json + report.md + figures` 已存在（`status=partial` + 写清 `limits`/`uncertainty`） | — | 交已有产物（`run_pipeline` 在 partial 时也会把 clean/evidence/code 拷进 out） |

## 六段与产物

| 段 | 脚本 | 读 | 写 |
|---|---|---|---|
| import | `profile.py` | `/input` 数据文件 + 字典 | `work/profile.json`、`work/field_map.json` |
| align | （编排器内） | profile + 字典 | `work/field_alignment.json`（字段名规整、字典单位、字典覆盖） |
| clean | `clean.py` | plan + input | `work/clean/*.csv`、`work/clean_log.json`（每步影响数量） |
| analyze | `analyze.py` | plan + clean + `/input`（SQL） | `out/result.json`、`stats.json`、`query_results.json`（SQL 查询 + CSV） |
| visualize | `viz.py` | result + clean | `out/figures/*.png`、`figure_index.json`（图型 + 理由） |
| report | `report.py` | 以上全部 | `out/report.md`、`report_numbers.json`（数字回填账本） |
| finalize | `run_pipeline.py`（自动，末尾） | 全部 | 复制 `out/clean/`、`out/code/`、`out/evidence/`；按 `output_contract` 映射字段并写 `out/contract_map.json`、`out/manifest.json` |

## 问题类型（`templates/analysis_plan.md` 有完整示例）

| type | 关键字段 | 产出 |
|---|---|---|
| `group_compare` | `outcome`, `group`, `groups?`, `unit?` | 各组描述 + 正态性/Levene → Student t / Welch t / Mann-Whitney / ANOVA / Welch ANOVA / Kruskal-Wallis + 效应量 + 95%CI + 两两 Holm + 敏感性 |
| `paired_compare` | `columns: [c1, c2]` | 配对 t / Wilcoxon + 差值 CI + 效应量 |
| `correlation` | `x`, `y` | Pearson（Fisher z CI）/ Spearman（bootstrap CI）+ 敏感性 |
| `categorical_assoc` | `a`, `b` | 卡方 + Cramér's V + 期望频数<5 提示（2×2 附 Fisher） |
| `describe` | `vars?` | n / 均值 / SD / 中位 / IQR / 极值 / 偏态 |
| `regression` | `y`, `xs`（或 `x`） | OLS 一元/多元：R²、调整 R²、F(df1,df2)、系数 b/SE/t/p/95%CI/标准化 β、VIF、Durbin-Watson、残差 Shapiro、RMSE/MAE、敏感性（仅显著变量重拟合） |
| `sql_query` | `sql`, `database?` | 只读单条 SELECT/WITH/PRAGMA/EXPLAIN（拒绝写操作/多语句）：列、行数、前 100 行预览、完整 CSV（`out/query_results/<QID>.csv`），写入 `result.query_results` 与报告 3b 节 |

## 硬规则（脚本强制，别绕过）
1. 每段都落盘 state/manifest/ledger；失败标 `failed` + `reason`，下游标 `skipped`（从未跑过）或 `stale`（旧产物不可信）——**不许假装跑完**。问题级失败（如 SQL 报错）会让 `result.status=partial`、流水线退出码 1、闸门 FAIL。
2. 输入文件或 plan 的 sha256 变了 → `--resume` 会把受影响段标 `stale` 并重跑（`input_changed` / `plan_changed`）。
3. 统计规范：Shapiro-Wilk + Levene 先验 → 选检验 → 效应量 + 95% CI → 事后 Holm → 敏感性（换相反家族检验）；回归必须报 R²/F/系数 CI/残差诊断，共线或秩不足→`limited` 而不是硬报。
4. 报告里的数字只来自 `result.json`（`report_numbers.json` 是回填账本）；不手写数字；`selfcheck` 逐条检查统计/回归的 p 能在 report.md 找到。
5. 不静默改数据：缺失码（含 -999/-9999 数值哨兵）→NA、类型不符列（文本里 ≥80% 可解析为数字且混有非数字 token）→数值并把非数字项记 NA、去重、异常值（IQR 默认只标记）、单位换算都进 `cleaning` 日志与 `changes`。**默认只记录不删重复**（`drop_duplicates:true` 或 `dedupe_subset` 才删；列数≤3 或重复占比>30% 即使 true 也只记录）。缺失处理 `missing_action`（`keep`/`drop_rows`/`impute_median`/`impute_mean`）默认 `keep`。
6. `output_contract`：finalize 自动把每个字段映射到真实产物（清洗表 / 统计结果 / 回归 / 查询 / 图表 / 报告 / 代码 / 质量检查 / 证据 / 限制……），`out/contract_map.json` 记录来源；映射不到才置 `null` 并写 `limits`。不要手写假字段。
7. SQL 只读：`sql_query` 返回 error 时按报错改 SQL 再 `--resume`；不要绕过只读限制。
8. 没做/做不到 → 写 `limits`（`status=partial`），不编造；大部分字段已有默认（可用 `make_plan.py` 草稿），精修胜过从零手写。
9. 闸门 `selfcheck` 只放行 `result.status=success`；`partial`/`failed` 即使六段跑完也 FAIL——必须修 plan 重跑（或把确实做不到的问题从 plan 移出并在报告/limits 注明原因）。

## Common Rationalizations（别这么想）

| 说法 | 现实 |
|---|---|
| "数据看着干净，不用跑 profile" | 不跑就不知道列名/类型/缺失码/候选分组列；plan 写错 → dry-run 直接 FAIL |
| "跳过 make_plan，凭 task 直接手写 plan" | make_plan 已把 case.json 的问题与真实列名对齐，省 token 也少错；草稿生成后仍要核对后再把 `draft` 改 false |
| "回归不做了，写 limits 算了" | 本题固定案例涉及 Concrete 等回归型数据；`regression` 已支持 OLS（含系数 CI/VIF/残差诊断） |
| "SQL 随便查，跑不通就跳" | `sql_query` 只读单条；写操作会被拒；查询错误会让闸门 FAIL，改 SQL 后 --resume |
| "p<0.05 就够了" | 必须带 n、效应量、95% CI、前提检验；回归还要 R²/系数 CI/残差诊断 |
| "某段失败，我手动补个数字" | 手写数字=编造；看 `reason` 改 plan 后 `--resume` |
| "重复值肯定要删" | 真实科研表里完全重复的行常是真实重复观测（如 UCI Concrete 有 25 行）；clean 默认只记录不删，确认是录入重复才在 plan 设 `drop_duplicates:true` 或 `dedupe_subset` |
| "契约字段先随便填个字符串" | `selfcheck` 检查契约字段是否有真实产物映射（`contract_map.json`）；空字段会 warn 并写 limits |

## Red Flags
- 没跑 `--dry-run` 就跑全链
- `pipeline_state` 有 `failed`/`skipped` 却声称成功
- `report.md` 的数字与 `result.json` 对不上（回填检查 FAIL）
- 图没有 `figure_index.json` 里的 `why`
- 忽略 Shapiro/Levene 直接报 t / ANOVA；回归没报残差诊断或共线
- 声称 `contract` 字段满足却没有 `out/contract_map.json` 映射记录

## Verification（交付前 30 秒）
1. `python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work` → `PASS`
2. `work/pipeline_state.json` 六段 `complete`；`run_manifest.json` 有各段 `input_files` sha256；`run_ledger.jsonl` ≥6 行
3. `result.json`：`output_contract_fulfilled` 每项 `filled=true`（或 warning 有说明）；`cleaned_data`/`figures`/`report_path`/`code_files`/`evidence_files` 在；`query_results` 与 `results[].type=sql_query` 对应
4. `report.md`：每问有 分组/前提/检验/统计量/df/p/效应量/CI/解读，回归有系数表，SQL 有查询与结果预览；数字可在 `result.json` 里逐项找到
5. `out/quality_checks.json` 为 `passed=true`；`figure_index.json` 每张图有 `chart` 与 `why`
