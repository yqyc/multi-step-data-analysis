# multi-step-data-analysis — 多步骤数据分析编排 Skill

六段流水线：**import → align → clean → analyze → visualize → report**。
读数据字典与 CSV/SQLite → 字段规整与单位 → 有痕清洗 → 假设检验驱动的统计（效应量 + 95% CI + Holm + 敏感性）
→ 选型作图 → 报告数字回填。每一步落盘状态与证据，支持 `--dry-run` 预检与 `--resume` 续跑。

## 目录

```
SKILL.md                 给 Agent 的流程（含 When to Use / 五步表 / Common Rationalizations / Red Flags / Verification）
scripts/
  profile.py             第 1 段：数据概览（类型、缺失含哨兵、重复、候选分组/数值列、字典文件）
  clean.py               第 3 段：缺失码→NA、去重启发式、异常值(仅标记)、单位换算；逐步留痕
  analyze.py             第 4 段：Shapiro/Levene → 选检验 → 效应量 → 95% CI → Holm → 敏感性 → result/stats
  viz.py                 第 5 段：按问题类型作图（箱线/散点/直方/条形/配对箱线）+ figure_index（图型+理由）
  report.py              第 6 段：report.md + report_numbers.json（数字回填账本）
  run_pipeline.py        编排器：六段顺序、state/manifest/ledger、--dry-run / --resume / --only / --force
  selfcheck.py           闸门：六段 complete、契约字段、p/效应量/CI 合法、报告/图/证据链齐
  tick.py                时间闸（900s 预算，80% 打印 TIME_UP）
  common.py              读表（CSV/TSV/SQLite/XLSX）、哈希、字典发现
templates/               analysis_plan.md（plan 格式）、result_schema.md（result 字段）
examples/minimal_example.md   最小调用示例（Iris 本地演示，标明示例）
DESIGN.md / SUBMISSION.md
```

## 依赖
Python ≥ 3.10；`pandas`、`numpy`、`scipy` 必需；`matplotlib` 出图（缺则跳过并记入 limits）；`xlrd` 仅读 .xls 时需要。
平台环境声明了 `scientific-python` 与 `SQLite` 资源。无网络、无 API key；bootstrap 固定 `seed=20261215`。

## 快速开始（/app/work 下）
```bash
date +%s > /app/work/start_time
python3 scripts/profile.py --input /input --out /app/work/profile.json
# 写 /app/work/analysis_plan.json（见 templates/analysis_plan.md）
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input \
    --work /app/work --out /app/output --case /input/case.json --dry-run
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input \
    --work /app/work --out /app/output --case /input/case.json
python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
```

## 产物
- `out/result.json`：契约字段 + results（n/检验/统计量/df/p/效应量/CI/解读/敏感性）+ assumptions
  + cleaning + reproducibility + pipeline（六段状态）+ figures/figure_index
- `out/report.md`：数据与对齐 / 清洗 / 统计与假设 / 图表 / 结论摘要 / 限制 / 复现
- `out/report_numbers.json`：报告数字 → result.json 字段的账本
- `out/stats.json`、`out/figure_index.json`、`out/figures/*.png`
- `work/pipeline_state.json`、`run_manifest.json`、`run_ledger.jsonl`、`profile.json`、`field_map.json`、`field_alignment.json`、`clean_log.json`、`clean/*.csv`

## 适用与限制
适用：组间比较（2/k 组）、配对比较、两变量相关、分类关联、描述统计的多步骤交付。
不适用（写 `limits`，不硬算）：回归/生存/混合模型等未实现方法；未声明填补；样本不足；缺数据。
