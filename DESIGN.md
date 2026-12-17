# DESIGN — 04 多步骤数据分析编排：为什么这样设计

## 1. 这道题在看什么
评分表主线：**五段（导入/清洗/分析/可视化/报告）是否真的在同一环境里串通**、
数值与口径是否算对且与执行一致、证据链能否重跑到结论、失败能否定位/恢复、
以及"加载 Skill vs 基础 Agent"的增益。
因此这题的重点不是再多算一个统计量（02 已经做过），而是**把整条链做成可审计的流水线**：
每段有输入/输出/状态/依据；任何一步出问题能停在该段、说明原因、从该段续跑。

## 2. 六段 + 三种证据文件

| 段 | 读 | 写 | 作用 |
|---|---|---|---|
| import | /input | `profile.json` + `field_map.json` | 先看清列/类型/缺失/重复/候选分组列/字典 |
| align | profile + 字典 | `field_alignment.json` | 字段名规整（strip）+ 从字典抽单位 |
| clean | plan + input | `clean/*.csv` + `clean_log.json` | 每步影响数量可查（缺失码、去重、IQR 标记、单位换算） |
| analyze | plan + clean | `result.json` + `stats.json` | Shapiro/Levene 先验→选检验→效应量→95%CI→Holm→敏感性 |
| visualize | result + clean | `figures/*.png` + `figure_index.json` | 图型 + 理由（箱线/散点/直方/条形/配对箱线） |
| report | 全部 | `report.md` + `report_numbers.json` | 正文数字从 result.json 回填，不手写 |

**证据三件套**（对应"可复核"）：
- `pipeline_state.json`：每段 `status`（complete/failed/skipped/**stale**）+ `reason` + `summary` + `duration_s`
- `run_manifest.json`：每段 `script` / `inputs` sha256 / `plan_sha256` / `versions` / `outputs` / `seed`
- `run_ledger.jsonl`：每段一行（时间/阶段/状态/原因）——按时间顺序的审计轨

## 3. 状态机（借 Snakemake 的语义，用轻量脚本实现）
- `--dry-run`：先预检（plan 合法、问题字段齐、列存在、输入文件在）→ PASS 才执行
- `--resume`：只补跑非 complete 的阶段；若输入文件或 plan 的 sha256 变了，把受影响段标 `stale`
  （`input_changed` / `plan_changed`）并重跑；下游继承
- 某段失败：记 `failed` + `reason`（stderr 末 200 字），下游标 `skipped`，退出码 1；
  修 plan 后 `--resume` 从该段继续——**失败可定位、可恢复、不从头再来**
- `--only STAGE`：单段调试；`--force`：强制重跑

## 4. 统计规范（同 02，脚本强制）
Shapiro-Wilk（每组）+ Levene → 两组：Student t（齐）/ Welch t（不齐）/ Mann-Whitney（非正态）；
多组：ANOVA / Welch ANOVA / Kruskal-Wallis；事后两两 + Holm；效应量（Cohen d/Hedges g/rank-biserial r/
eta²/omega²/ε²/Cramér's V）+ 家族阈值；95% CI（均值差解析；效应量与相关系数 bootstrap，seed 固定）；
每条结论附 `sensitivity`（换相反家族检验后 p 与结论是否一致）。
清洗：缺失码→NA 记数量；去重有启发式（列≤3 或重复占比>30% 只报告不删）；异常 IQR 仅标记；单位换算需显式声明。

## 5. 参考过的开源做法（只借结构/清单，不抄代码）
- **addyosmani/agent-skills**（MIT）：SKILL.md 骨架 = When to Use / 流程表 / Common Rationalizations / Red Flags / Verification；"脚本优先于内联代码"
- **Technion-Kishony-lab/data-to-paper**（MIT）：每个数字可回链到生成它的代码/步骤（我们的 `report_numbers.json` + `run_manifest.json`）
- **Ten Simple Rules for Reproducible Computational Research**（CC BY）：记录版本、seed、中间产物、分层输出
- **SAMPL 统计报告清单**：必须写 n、效应量、95%CI、精确 p、前提检验、多重比较校正、缺失/离群处理
- **Snakemake**（MIT）：`--dry-run` / incomplete / `--rerun-incomplete` / summary 状态列的语义（仅借概念，不引入依赖）
- **W3C PROV**：entity / activity / agent 的最小字段（path+sha256+rows / step+script+params / versions）落进 manifest

## 6. 已知边界（诚实声明）
- 方法是"选定问题类型 + 自动统计"：不覆盖回归、生存、混合模型；遇到写 limits
- 图表是单图型对单问题（箱线/散点/直方/条形/配对箱线），不做多面板排版
- 依赖 scientific-python（pandas/numpy/scipy）；缺库时该段会 failed，并在 state.reason 写明
- 报告数字与 result.json 同源，但若模型手改 report.md，selfcheck 的 p 回填检查会 warning 提示
