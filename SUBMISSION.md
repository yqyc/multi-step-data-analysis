# 提交说明（SUBMISSION）— multi-step-data-analysis v2.0

## 好任务

**真实问题**：科研人员交给 Agent 的常是"一批原始表 + 一句需求"——这份实验记录缺失/重复/类型不一致怎么处理、几组间有没有差异、几个变量怎么回归、数据库里按产线聚合一下、结果该画什么图、能不能给一份组会能用的说明，并且**每一步能被别人复算**。
现有 Agent 的典型失败不在某个公式，而在**链条断在中间**：不知道读到哪张表/哪一列；换一份同结构数据就跑不动；清洗掉了多少行、按什么规则筛的说不清；统计只有 p 值没有效应量与前提检验；报告数字与结果对不上；失败了只能从头再来；题目要求的输出字段一大半是空的或随手编的。

**为什么值得做**：只要一处口径走偏（列名对不上、哨兵 -999 当数值、重复值误删、类型不符静默丢行、回归只报 R² 不报系数 CI、SQL 报错被跳过），后面的数字、图和报告整体失真。所以需要的是**每一步都落盘、可停可续、数字能回到原表、契约字段落到真实产物**的流水线，而不是更聪明的"一次性回答"。

## 好作品

**怎么用**（入口 `SKILL.md`；全部脚本零模型请求、确定性、不联网）：

1. `profile.py --input /input --out /app/work/profile.json` — 概览全部表（CSV/TSV/XLSX/XLS/SQLite 全部工作表；GBK/UTF-8 回退）：列类型、缺失（含 -999 等哨兵）、重复、候选分组列、字典文件
2. `make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json` — 零请求草拟计划（读 `case.json` 结构化问题 / 任务文本 / 短 `task.md` / profile 默认），草稿带 `draft:true`；Agent 对照 profile 与字典核对列名、分组、方向与类型后改 `draft:false`
3. `run_pipeline.py ... --dry-run` — 预检（plan 合法、字段齐、规范列名存在、SQL 有库）；FAIL 就改到 PASS
4. `run_pipeline.py ...` — 六段：`import → align → clean → analyze → visualize → report`，末尾 `finalize` 复制 `clean/ code/ evidence/` 并把 `output_contract` 每个字段映射到真实产物
5. `selfcheck.py --out /app/output --case /input/case.json --work /app/work` — 闸门：六段 complete、`result.status=success`、契约字段非空、统计量/效应量/CI 合法、图有 why、报告数字与 result 同源才算 PASS
6. 失败/受限：看 `work/pipeline_state.json` 的 `status/reason` 或 `result.json` 的 `limits`/`results[].error` → 改 plan → `--resume`（只补跑非 complete 或 `stale` 的段；输入/plan 变了会标 `stale` 并重跑）
7. 可选 4b：`gain_report.py baseline/metrics/compare` 做有无对比度量

**七种问题类型**：`group_compare`（两组/k 组，Shapiro+Levene→Student t/Welch t/Mann-Whitney/ANOVA/Welch ANOVA/Kruskal-Wallis + 效应量 + 95%CI + Holm + 敏感性）、`paired_compare`、`correlation`（Pearson+Fisher z CI / Spearman+bootstrap CI）、`categorical_assoc`（卡方+Cramér's V）、`describe`、**`regression`**（OLS 一元/多元：F、R²/调整 R²、系数 b/SE/t/p/95%CI/标准化 β、VIF、Durbin-Watson、残差 Shapiro、RMSE/MAE、仅显著变量重拟合敏感性）、**`sql_query`**（SQLite 只读单条 SELECT/WITH/PRAGMA/EXPLAIN，拒绝多语句与写操作，结果写 CSV + result + 报告 3b 节）。

**产物自包含**（`/app/output`）：`result.json`（契约字段 + results + cleaning + changes + limitations + 证据/耗时/流水线）、`report.md`（数字全部回填）、`report_numbers.json`（回填账本）、`stats.json`、`figure_index.json`、`figures/*.png`、`clean/*.csv`、`code/*.py`、`evidence/*`、`query_results/*.csv`、`contract_map.json`（每个契约字段来源）、`manifest.json`、`quality_checks.json`；`/app/work` 存 `pipeline_state.json / run_manifest.json（sha256、版本、seed）/ run_ledger.jsonl / profile.json / field_map.json / field_alignment.json / clean_log.json / analysis_plan.json`。

**适用**：有数据文件（CSV/TSV/XLSX/XLS/SQLite）与（可选）数据字典、需要从原始表推进到可复核报告的多步骤分析。
**不适用**（写 `limits`，不硬算）：生存分析、混合模型、时间序列、机器学习建模、多重插补、加权/复杂抽样、非线性回归、跨表实体对齐（跨表用 SQL）；清洗默认不删重复、不填补缺失，要删/填补必须在 plan 显式声明。

**诚实失败与边界**：列不存在 / 分组不足 2 组 / 样本不足 / 零方差 / 秩不足 / SQL 语法或表不存在 / 找不到数据库 → 该问题 `failed|limited` + `error`，流水线仍交付已有产物但 `status=partial`、退出码 1、闸门 FAIL；映射不到的契约字段置 `null` 并写 `limits`，绝不编造字段值；`uncertainty`/`limitations` 如实记录。

## 好效果（全部为本地复现实测，非官方分数）

> **对照说明（重要）**：下表的"基线"是 `scripts/gain_report.py baseline` 生成的**脚本化朴素做法**（直接读表、直接 t/ANOVA/Pearson/OLS；无列名规整、无清洗留痕、无前提检验、无效应量/CI、无图、无回填、无证据三件套、无契约映射）。**它不是平台基础 Agent 的实测结果**；平台会自行生成白板对照。本地复现环境：Python 3.13.14 / pandas 3.1.2 / numpy 2.5.5 / scipy 1.18.1，seed 20261215，单次全链 7.5–9.6 秒（不含模型请求，因为本 Skill 脚本本身零模型请求）。

本地 4 个案例（详情与逐题数字见 `evidence/gain_summary.json`、`VERIFICATION.md`）：

| 案例 | 输入特点 | 问题 | 闸门 | 关键实测 |
|---|---|---|---|---|
| Iris（公开 UCI，150 行） | 干净 CSV + 字典 + 中文任务文本（`make_plan` 从文本推断 3 个问题） | 组间、相关、描述 | PASS（1 个预期 warn：1 个故意造的不存在契约字段） | Welch ANOVA F=138.91, df=[2, 92.21], p<1e-300, η²=0.6187 [0.5383, 0.6986]；Spearman ρ=0.936 [0.9125, 0.9501]；3 图 |
| Wine（公开 UCI，178+181 行） | 干净表 + 含哨兵/备注的脏表 + 字典 + `list[str]` 契约 | 组间、多元回归、相关 | PASS | ANOVA F=135.08, p=3.32e-36, η²=0.6069；OLS R²=0.6212/adj 0.6168, F(2,175)=143.47, p=1.30e-37（flavanoids b=0.5124, p=5.8e-13；total_phenols b=0.087, p=0.409；VIF 3.96；DW 1.09）；Spearman ρ=0.6354 [0.5301, 0.7091] |
| Concrete + 脏表 + SQLite（1030 + 65 行等 6 表） | `.xls→csv`、混合类型列（-999/“bad”/缺失/重复）、空表、GBK 表、SQLite 两表、`list[dict]` 契约（含 1 个不可映射字段） | 组间、回归、2 条 SQL、相关、描述 | PASS（1 个预期 warn） | 清洗：缺失→NA 1 + 转换后哨兵 2 + 非数字 token 1、重复 5 行只记录不删；Kruskal-Wallis p=6.49e-07, ε²=0.4568；OLS n=1030 R²=0.4519, F(3,1026)=281.93（cement 0.0697/water -0.2843/age 0.1042 均显著，VIF≤1.10）；SQL 聚合 2 行、JOIN 4 行；Pearson r=-0.9891, p=0.0109；6 图 |
| Concrete 原始 `.xls`（1030 行） | 列名带尾随/双空格与单位符号，无预清洗；中文任务文本（`make_plan` 推断回归/描述/相关） | 多元回归（cement+age）、描述、相关 | PASS | 对齐改名 3 列并实际应用；OLS R²=0.3314, F(2,1027)=254.51, p=1.68e-90；Spearman ρ=0.596 [0.5543, 0.6338]；**同输入朴素基线因列名带空格直接"缺列"失败** |

**度量对照（技能列基线→技能，摘自 `evidence/gain_summary.json`）**：

| 指标 | Iris | Wine | Concrete+SQL | Concrete.xls |
|---|---|---|---|---|
| 证据完整度 | 0.30 → 0.95 | 0.267 → 0.967 | 0.20 → 0.967 | 0.0 → 0.95 |
| 前提检验率 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| 效应量+95%CI 率 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| 清洗留痕步数 / 带数量比例 | 0 → 3 / 0→1.0 | 0 → 6 / 0→1.0 | 0 → 20 / 0→1.0 | 0 → 4 / 0→1.0 |
| 报告数字账本 / 可核率 | 0 → 8 / 0→1.0 | 0 → 12 / 0→1.0 | 0 → 12 / 0→1.0 | 0 → 8 / 0→1.0 |
| 图覆盖率 / 图有 why 比例 | 0→1.0 / 0→1.0 | 0→1.0 / 0→1.0 | 0→1.0 / 0→1.0 | 0→1.0 / 0→1.0 |
| 证据三件套存在数 | 0 → 3 | 0 → 3 | 0 → 3 | 0 → 3 |
| 契约字段填充数 | 0 → 9 | 0 → 7 | 0 → 10 | 0 → 6 |
| 仍需人工补项数 | 17 → 2 | 25 → 1 | 11 → 2 | 3 → 1 |

**版本演进（诚实记录）**：v1（六段流水线，仅 5 种问题类型、无契约映射、无回归/SQL）官方评分为 66.6667（满分 100，当期中位约 71–72）。v2.0 针对"契约字段未落到产物、缺回归与 SQL 能力、计划靠模型手写费请求、清洗默认删重复且漏类型不符/哨兵、增益无对照、产物未自包含"逐项改造；本地验证矩阵（正例 4 + 负例/边界 12 项，见 `VERIFICATION.md`）全部符合预期。**官方分数以平台评测为准，此处不声称任何平台分数。**
