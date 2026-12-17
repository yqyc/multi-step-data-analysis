---
name: multi-step-data-analysis
description: "多步骤数据分析编排 Skill：六段流水线 import→align→clean→analyze→visualize→report。读数据字典与 CSV/SQLite → 字段规整与单位 → 有痕清洗（缺失/异常/重复）→ 假设检验驱动的统计分析（效应量+95%CI+Holm+敏感性）→ 选型作图 → 报告数字回填。每一步写状态/证据（pipeline_state / run_manifest / run_ledger），可 dry-run、可 --resume 续跑。触发词：多步骤分析、数据分析报告、流水线、清洗、统计、画图、可复现。"
---

# 多步骤数据分析编排（import → align → clean → analyze → visualize → report）

## When to Use
/input 给了若干表格或 SQLite 表 + 数据字典 + 一个或几个科研问题（组间差异 / 相关 / 分类关联 / 描述统计），要把**从原始表到可交回的报告**整条链一次做完、每一步可复核时。

不适用：没有数据文件；只要求口头结论不要产物；需要本 Skill 未覆盖的方法（回归/生存/混合模型）——遇到就在 `limits` 里写明，不硬算。

## 五步流程（每步：命令 → 产物 → 退出条件）

| # | 做什么 | 命令 | 产物 | 退出条件 |
|---|---|---|---|---|
| 0 | 记时间 | `date +%s > /app/work/start_time` | — | 文件在 |
| 1 | 概览 + 写 plan | `python3 scripts/profile.py --input /input --out /app/work/profile.json`；照 `templates/analysis_plan.md` 写 `/app/work/analysis_plan.json` | `profile.json`、`analysis_plan.json` | 每张表列名、候选分组列、缺失/重复看清 |
| 2 | 预检 | `python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --dry-run` | 终端 `DRY-RUN PASS` | PASS（否则按报错改 plan 列名/类型） |
| 3 | 六段流水线 | `python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json` | `work/pipeline_state.json`、`run_manifest.json`、`run_ledger.jsonl`；`out/result.json`、`stats.json`、`report.md`、`report_numbers.json`、`figure_index.json`、`figures/*.png` | 输出 `PIPELINE success` |
| 4 | 闸门 | `python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work` | 终端 `PASS` | PASS 才可交付 |
| 5 | 排错续跑 | 看 `work/pipeline_state.json` 的 `stages.<名>.status/reason` → 修 plan → `run_pipeline.py ... --resume`（只补跑未完成/stale 的段） | — | 回到第 3 步 |

时间闸：每次模型调用前 `python3 scripts/tick.py --budget 900 --ratio 0.8`，exit 1（TIME_UP）就停止模型调用，直接第 4 步。

## 六段与产物

| 段 | 脚本 | 读 | 写 |
|---|---|---|---|
| import | `profile.py` | `/input` 数据文件 + 字典 | `work/profile.json`、`work/field_map.json` |
| align | （编排器内） | profile + 字典 | `work/field_alignment.json`（字段名规整、字典单位） |
| clean | `clean.py` | plan + input | `work/clean/*.csv`、`work/clean_log.json`（每步影响数量） |
| analyze | `analyze.py` | plan + clean | `out/result.json`、`stats.json`（前提检验、效应量、CI、Holm、敏感性） |
| visualize | `viz.py` | result + clean | `out/figures/*.png`、`figure_index.json`（图型 + 理由） |
| report | `report.py` | 以上全部 | `out/report.md`、`report_numbers.json`（数字回填账本） |

## 硬规则（脚本强制，别绕过）
1. 每段都落盘 state/manifest/ledger；失败标 `failed` + `reason`，下游标 `skipped`——**不许假装跑完**。
2. 输入文件或 plan 的 sha256 变了 → `--resume` 会把受影响段标 `stale` 并重跑（`input_changed` / `plan_changed`）。
3. 统计规范：Shapiro-Wilk + Levene 先验 → 两组选 Student t / Welch t / Mann-Whitney，多组选 ANOVA / Welch ANOVA / Kruskal → 效应量 + 95% CI → 事后 Holm → 敏感性（换相反家族检验）。
4. 报告里的数字只来自 `result.json`（`report_numbers.json` 是回填账本）；不手写数字。
5. 不静默改数据：缺失码→NA、去重、异常值（IQR 默认只标记）、单位换算都进 `cleaning` 日志；列数≤3 或重复占比>30% 的表**只报告不删**（疑似真实重复观测，要删写 `dedupe_subset`）。缺失处理动作（`cleaning.missing_action`：`keep`/`drop_rows`/`impute_median`/`impute_mean`）默认 `keep`，要删/填补必须在 plan 里显式声明并记数。
6. 没做/做不到 → 写 `limits`（`status=partial`），不编造；没有的字段补 `null` 并在 `limits` 说明。

## Common Rationalizations（别这么想）

| 说法 | 现实 |
|---|---|
| "数据看着干净，不用跑 profile" | 不跑就不知道列名/类型/缺失码/候选分组列；plan 写错 → dry-run 直接 FAIL |
| "跑通一次，看 report.md 就行" | 先看 `pipeline_state` 是否六段 `complete`、`selfcheck` 是否 PASS；否则可能拿到半截/上一版 |
| "某段失败，我手动补个数字" | 手写数字=编造；看 `reason` 改 plan 后 `--resume` |
| "重复值肯定要删" | 列少/高重复可能是真实重复观测；clean 默认只报告，要删写 `dedupe_subset` |
| "p<0.05 就够了" | 必须带 n、效应量、95% CI、前提检验；还要看 `sensitivity` 是否一致 |

## Red Flags
- 没跑 `--dry-run` 就跑全链
- `pipeline_state` 有 `failed`/`skipped` 却声称成功
- `report.md` 的数字与 `result.json` 对不上
- 图没有 `figure_index.json` 里的 `why`
- 忽略 Shapiro/Levene 直接报 t / ANOVA

## Verification（交付前 30 秒）
1. `python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work` → `PASS`
2. `work/pipeline_state.json` 六段 `complete`；`run_manifest.json` 有各段 `input_files` sha256；`run_ledger.jsonl` ≥6 行
3. `report.md`：每问有 分组/前提/检验/统计量/df/p/效应量/CI/解读；数字可在 `result.json` 里逐项找到
4. `figure_index.json`：每张图有 `chart` 与 `why`
