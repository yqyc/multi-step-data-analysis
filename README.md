# multi-step-data-analysis — 多步骤数据分析编排 Skill（v2.0）

**一条从原始表到可交回报告的可审计流水线**：`import → align → clean → analyze → visualize → report`（末尾 `finalize` 汇总交付 + `output_contract` 字段自动映射）。

- 读 CSV / TSV / XLSX / XLS / SQLite（全部工作表；GBK/UTF-8 编码自动回退）与数据字典 → 字段规整（去首尾空格、双空格合一，实际应用到清洗表）并抽取字典单位
- 有痕清洗：缺失码（含 `-999/-9999` 数值哨兵）→NA、**类型不符列**（文本里 ≥80% 可解析为数字且混有非数字 token）→数值并记 NA、重复行**默认只记录不删**、IQR 异常值只标记、单位换算；每步影响数量写入 `clean_log.json` 与 `result.changes`
- 假设检验驱动的统计：`group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe` / **`regression`（OLS 一元/多元）** / **`sql_query`（SQLite 只读查询）**
- 选型作图（箱线/散点/直方/分类条形/配对箱线/回归拟合图/SQL 结果条形）+ 每图 `why`
- 报告数字从 `result.json` 回填（`report_numbers.json` 账本），**零手写数字**
- `output_contract`（dict / list[str] / list[dict]）每个字段自动映射到真实产物并写 `out/contract_map.json`；映射不到才 `null` + `limits`
- 证据三件套：`pipeline_state.json` / `run_manifest.json`（输入与脚本 sha256、版本、seed）/ `run_ledger.jsonl`；`--dry-run` 预检、`--resume` 续跑、`--only` 单段、`stale` 检测（输入或 plan 变了）
- `make_plan.py` 从 `case.json`（结构化问题 / 任务文本 / 短 task.md）与真实 `profile.json` **零模型请求**草拟 `analysis_plan.json`（草稿带 `draft:true`，核对后改 `false`）
- `gain_report.py baseline/metrics/compare` 做可复现的「无 Skill 朴素基线 vs 本 Skill」度量

**零模型请求**：全部脚本本地确定性执行（seed=20261215），不联网、不需要 API key。仅依赖 `scientific-python`（pandas / numpy / scipy）与 `matplotlib`（缺则跳过绘图并记 limits）；读 `.xls` 需要 `xlrd`（或 pandas 支持的 Excel 引擎）；SQL 用标准库 `sqlite3`。

## 目录

```
SKILL.md                 给 Agent 的流程（When to Use / 步骤表 / 七种问题类型 / 硬规则 / Common Rationalizations / Red Flags / Verification）
scripts/
  profile.py             段1 import：数据概览（每表行列/类型/缺失含哨兵/重复/候选分组列/字典文件）
  make_plan.py           段1b：自动草稿 analysis_plan.json（结构化问题/任务文本/短 task.md/默认问题集）
  run_pipeline.py        编排器：六段顺序 + dry-run 预检 + resume/stale + only/force + 计时 + finalize（产物复制 + 契约映射）
  clean.py               段3 clean：缺失码/哨兵→NA、类型不符列转数值、去重（默认只记录）、IQR 标记、单位换算，逐步留痕
  analyze.py             段4 analyze：七类问题；前提检验→选检验→效应量→95%CI→Holm→敏感性；OLS；只读 SQL
  viz.py                 段5 visualize：按问题类型出图 + figure_index（chart + why）
  report.py              段6 report：report.md + report_numbers.json（数字回填账本）
  contract_map.py        契约字段映射 + 产物索引 + finalize（复制 clean/code/evidence，写 contract_map.json / manifest.json）
  selfcheck.py           交付闸门：六段 complete、契约字段、p/效应量/CI 合法、报告回填一致、图有 why
  gain_report.py         有无对比：baseline / metrics / compare
  tick.py                时间闸（900s 预算，80% 打印 TIME_UP）
  common.py              读表（CSV/TSV/XLSX/XLS/SQLite）、JSON、sha256、字典发现、列名规整
templates/
  analysis_plan.md       plan 格式与七种问题类型、清洗默认值、契约说明
  result_schema.md       result.json 字段（含 v2 追加字段）
examples/
  minimal_example.md     最小调用示例（Iris 公开数据，标明示例、非正式案例答案）
  iris_demo/             可直接复跑的最小输入 + 修正后的 plan + 脱敏产物摘录（全文本）
evidence/gain_summary.json   四个本地复现案例的实测摘要 + 基线对照（脱敏）
BASELINE_REPORT.md / INNOVATION.md / VERIFICATION.md / DEFECT_LOG.md / RUBRIC_MAP.md / CHANGELOG.md
README.md / DESIGN.md / SUBMISSION.md / LICENSE.md
```

## 快速开始（/app/work 下）

```bash
date +%s > /app/work/start_time
# 1) 概览（先读 task.md / case.json / 数据字典）
python3 scripts/profile.py --input /input --out /app/work/profile.json
# 1b) 草拟计划（零请求）→ 对照 profile/字典核对与修改 → 把 "draft": true 改成 false
python3 scripts/make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json
# 2) 预检（列是否存在、字段是否齐、SQL 是否有库）
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json --dry-run
# 3) 跑六段（末尾自动 finalize）
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json
# 4) 闸门：PASS 才交付；partial/failed 看 result.json limits → 改 plan → --resume
python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
# 4b)（可选）有无对比度量
python3 scripts/gain_report.py baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline
python3 scripts/gain_report.py metrics --out /app/work/baseline --work /app/work/baseline -o /app/work/gain_baseline.json
python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/work/gain_skill.json
python3 scripts/gain_report.py compare /app/work/gain_baseline.json /app/work/gain_skill.json -o /app/output/gain.json --md /app/output/gain.md
```

退出码约定：`profile.py` 读不到数据 → 2；`--dry-run` FAIL → 1；`run_pipeline` 非 success → 1；`selfcheck` FAIL → 1。

## 产物（/app/output）

| 文件 | 内容 |
|---|---|
| `result.json` | 契约字段 + `results[]`（每问 n/检验/统计量/df/p/效应量/CI/前提/敏感性/解读）+ `assumptions` / `effect_sizes` / `confidence_intervals` / `cleaning` / `changes` / `limitations` / `uncertainty` / `query_results` + v2 字段（`cleaned_data`/`cleaned_tables`/`report_path`/`statistics_path`/`code_files`/`evidence_files`/`input_snapshot`/`timing`/`pipeline`/`quality_checks`/`artifacts`/`output_contract_fulfilled`） |
| `report.md` | 数据与对齐 / 清洗留痕 / 统计与假设 / 回归 / 3b SQL 查询 / 图表选型 / 结论摘要 / 限制 / 复现 |
| `report_numbers.json` | 报告数字 → result.json 字段的账本 |
| `stats.json`、`figure_index.json`、`figures/*.png` | 结果汇总 / 图及其 `chart`+`why` / PNG |
| `clean/*.csv`、`code/*.py`、`evidence/*` | 清洗表 / 本次运行的脚本 / 证据三件套 + clean_log/profile/field_map/field_alignment |
| `query_results/<QID>.csv`、`query_results.json` | SQL 完整结果与汇总 |
| `contract_map.json`、`manifest.json`、`quality_checks.json` | 契约字段映射来源 / 交付文件清单 / 自检结论 |

证据源文件在 `/app/work`：`pipeline_state.json`、`run_manifest.json`、`run_ledger.jsonl`、`profile.json`、`field_map.json`、`field_alignment.json`、`clean_log.json`、`clean/*.csv`、`analysis_plan.json`。

## 适用与限制（诚实声明）

- **适用**：组间比较（2/k 组）、配对比较、两变量相关、分类关联、描述统计、OLS 一元/多元线性回归、SQLite 单条只读 SQL 查询（SELECT/WITH/PRAGMA/EXPLAIN）的多步骤交付；有数据文件与（可选）数据字典。
- **不适用 / 未实现**（写 `limits`，不硬算）：生存分析、混合模型、时间序列、机器学习建模、多重插补、加权/复杂抽样、非线性回归、跨表主键实体对齐（字段对齐只做列名规整与字典单位；跨表 JOIN 通过 SQL 查询完成并如实记录）。
- 清洗默认**只记录不删重复、不填补缺失**；要删/填补必须在 plan 显式声明，并写明理由。
- 统计前提检验只覆盖 Shapiro-Wilk（正态）、Levene(center=median)（方差齐）、回归残差 Shapiro 与 VIF/Durbin-Watson；不替代专业统计师对研究设计的判断。
- 图是单问题单图（或回归单图），不做多面板排版；中文字体依赖系统字体，找不到时文字可能显示为方框（不影响数字与报告）。
- 缺 `matplotlib` 时 `visualize` 段失败并在 `pipeline_state.json` 的 `reason` 写明（`--resume` 装好后只补这一段）；不会静默跳过。
