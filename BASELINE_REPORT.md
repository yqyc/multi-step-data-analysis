# BASELINE_REPORT — 有无对比（本地可复现度量）

**协议**：同输入、同 `analysis_plan.json`、同度量脚本 `scripts/gain_report.py`；所有数字由脚本从磁盘产物计算（机读汇总：`evidence/gain_summary.json`）。
**基线是什么**：`scripts/gain_report.py baseline` —— 脚本化的"无 Skill 朴素做法"：直接读表（**不做列名规整**）、直接 t 检验 / ANOVA / Pearson / OLS 出 R²，无清洗留痕、无前提检验、无效应量/CI、无图表、无报告数字回填账本、无 `pipeline_state/run_manifest/run_ledger`、无 `output_contract` 映射；输出 `status=partial`。
**基线不是什么**：**不是平台基础 Agent 的实测结果**；平台会自行生成白板对照。本地结果只用于证明"加载本 Skill 后，产物在证据完整度/可核验性/自包含性上稳定高于无 Skill 朴素做法"，不冒充官方 A/B。

## 1. 度量定义（`gain_report.py metrics`）

| 指标 | 含义 | 方向 |
|---|---|---|
| `evidence_completeness` | 统计/回归问题 10 项证据（n/test/统计量/df/p/效应量/CI/解读/前提检验/敏感性或系数）的完整比例 | 越高越好 |
| `assumptions_tested_rate` | 有问题级前提检验（Shapiro/Levene/残差诊断）的比例 | 越高越好 |
| `effect_size_and_ci_rate` | 同时有效应量与 95% CI（含效应量自身 CI、差值 CI）的比例 | 越高越好 |
| `cleaning_steps_logged` / `cleaning_counted_rate` | 清洗步骤留痕数 / 其中带具体数量的比例 | 越高越好 |
| `report_numbers_count` / `report_numbers_rate` | 报告数字账本条数 / 能在 `report.md` 核到的比例 | 越高越好 |
| `figure_coverage` / `figure_why_rate` | 每问题配图覆盖率 / 图有 `why` 的比例 | 越高越好 |
| `evidence_files_present` | `pipeline_state` / `run_manifest` / `run_ledger` 存在数（0–3） | 3 |
| `contract_fields_filled` | `output_contract_fulfilled` 中 `filled=true` 的字段数 | 越全越好 |
| `human_fix_items` | 仍需人工补的证据项 + 缺的证据文件 + 未映射契约字段 + 缺 why 的图 | 越低越好 |
| `e2e_stage_elapsed_s` | 六段总耗时（秒，同机参考，不含模型请求） | 记录 |

## 2. 实测（4 个本地案例，基线 → 技能）

| 指标 | P1 Iris | P2 Wine | P3 Concrete+脏表+SQL | P4 Concrete `.xls` |
|---|---|---|---|---|
| `evidence_completeness` | 0.30 → 0.95 | 0.267 → 0.967 | 0.20 → 0.967 | 0.0 → 0.95 |
| `assumptions_tested_rate` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `effect_size_and_ci_rate` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `cleaning_steps_logged` | 0 → 3 | 0 → 6 | 0 → 20 | 0 → 4 |
| `cleaning_counted_rate` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `report_numbers_count` | 0 → 8 | 0 → 12 | 0 → 12 | 0 → 8 |
| `report_numbers_rate` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `figure_coverage` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `figure_why_rate` | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 | 0 → 1.0 |
| `evidence_files_present` | 0 → 3 | 0 → 3 | 0 → 3 | 0 → 3 |
| `contract_fields_filled` | 0 → 9 | 0 → 7 | 0 → 10 | 0 → 6 |
| `human_fix_items` | 17 → 2 | 25 → 1 | 11 → 2 | 3 → 1 |
| `e2e_stage_elapsed_s` | n/a → 7.61 | n/a → 7.47 | n/a → 7.97 | n/a → 9.58 |

**怎么读这张表（诚实边界）**：
- 基线每个问题最多只有 `n`、`p_value`（回归只有 R²）、一句解读 → 证据完整度天然 ≤0.3；`human_fix_items` 高是必然的。这是"无 Skill 朴素做法"的固有缺口，而不是对平台基础 Agent 的贬低。
- P4 的基线 `evidence_completeness=0.0`：原始 `.xls` 列名带尾随空格，朴素基线不做列名规整 → 回归/相关直接"缺列"；本 Skill 的 align/clean 改名后正常计算（R²=0.3314、ρ=0.596）。
- P1/P2/P4 技能列未到 1.0 只因为 `correlation` 无 `df`（Fisher z 近似），属诚实缺口（见 `DEFECT_LOG.md`）。
- 耗时只含脚本阶段（不含模型请求）；本 Skill 全部脚本零模型请求，模型只在"读题/核对计划"环节消耗预算，而 `make_plan.py` 把该环节压到最多一次核对。

## 3. 复现命令

```bash
python3 scripts/gain_report.py baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline
python3 scripts/gain_report.py metrics --out /app/work/baseline --work /app/work/baseline -o /app/work/gain_baseline.json
python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/work/gain_skill.json
python3 scripts/gain_report.py compare /app/work/gain_baseline.json /app/work/gain_skill.json -o /app/output/gain.json --md /app/output/gain.md
```

（`gain.md` 生成在 `/app/output/`，随交付一并保留；`evidence/gain_summary.json` 是 4 个本地案例的脱敏汇总，路径已替换为 `/app/output`、`/app/work`、`/input`。）
