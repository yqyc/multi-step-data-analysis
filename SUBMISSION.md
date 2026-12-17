# 提交说明（SUBMISSION）

## 好任务

**真实问题**：科研人员交给 Agent 的常是"一批原始表 + 一句需求"（这份实验记录缺失/重复怎么处理、几组间有没有差异、结果该画什么图、能不能给一份组会能用的说明）。
现有 Agent 的典型失败不在某一算，而在**链条断在中间**：不知道读到哪张表、换一份同结构数据就跑不动、过程不可复核只剩结论、失败后只能从头再来。
**为什么值得做**：只要有一处口径走偏，后面的数字和图整体失真——所以需要的是**每一步都落盘、可停可续、数字能回到原表**的流水线，而不是更聪明的"一次性回答"。

## 好作品

**怎么用**：把本 Skill 装给 Agent（入口 `SKILL.md`），/input 给出数据（CSV/TSV/SQLite/XLSX）与数据字典：
1. `profile.py` 概览（列类型/缺失含 -999 等哨兵/重复/候选分组列/字典文件）
2. 模型读字典与题面 → 写 `analysis_plan.json`（问题类型/列名/单位/清洗规则/α）
3. `run_pipeline.py --dry-run` 预检（列是否真存在、字段是否齐）→ `run_pipeline.py` 跑六段
4. `selfcheck.py` 六段 complete + 契约 + 报告回填 → PASS 才交付
5. 某段失败：看 `pipeline_state.json` 的 `reason` → 修 plan → `--resume`（只补跑非 complete/stale 段）

**六段产出**：`profile.json`/`field_map.json` → `field_alignment.json` → `clean/*.csv`+`clean_log.json` →
`result.json`+`stats.json` → `figures/*.png`+`figure_index.json` → `report.md`+`report_numbers.json`；
外加证据三件套 `pipeline_state.json` / `run_manifest.json`（sha256/版本/seed） / `run_ledger.jsonl`。

**适用**：2/k 组比较、配对比较、相关、分类关联、描述统计的多步骤交付；有数据文件与字典。
**不适用**（写 `limits`，不硬算）：回归/生存/混合模型等未实现方法；未声明填补；样本不足。

## 好效果

**相对"基础 Agent 直接分析"的硬约束**（不编造基准分；**未自带正式对照记录**——题面写明对照由平台生成，这里给的是设计层面的失败模式对照）：

| 失败模式 | 基础 Agent 常见表现 | 本 Skill 的机制 |
|---|---|---|
| 不知道该读哪张表/哪一列 | 猜列名 | `profile.py` 给出列/类型/缺失/候选分组列；`--dry-run` 先校验列存在 |
| 换一份同结构数据跑不动 | 写死脚本 | 通用 `plan`（outcome/group/x/y/a/b），列名来自 profile |
| 过程不可复核 | 只剩结论 | state / manifest（输入 sha256、版本、seed）/ ledger 三段审计 |
| 失败只能从头再来 | 从头/放弃 | 失败记 `failed+reason`，`--resume` 只补未完成段；plan/输入变了标 `stale` |
| 数字与图不对应 | 正文手写 | 报告数字从 `result.json` 回填；`report_numbers.json` 账本；图有 `figure_index`（chart+why） |
| 统计不规范 | 只有 p 值 | Shapiro/Levene 先验 → 选检验 → 效应量 → 95% CI → Holm → 敏感性 |
| 静默改数据 | 删了不说 | 缺失/去重/IQR/单位换算逐步记数；列少/高重复的表只报告不删 |
| 做不了时 | 硬编结论 | `status=partial` + `limits`；闸门拦"六段不全/契约缺/数值非法" |

**本地演示**（公开 Iris，见 `examples/minimal_example.md`）：六段全 complete、闸门 PASS；Q1 方差不齐→Welch ANOVA（F=135.27，df=[2,91.5]，η²=0.618 [0.539,0.704]）；Q2 Welch t（t=-10.34，p=7.64e-17，d=-2.07）；Q3 Spearman（ρ=0.938 [0.914,0.952]）；敏感性换家族检验结论一致；产物 4 图 + 报告 + 回填账本。
