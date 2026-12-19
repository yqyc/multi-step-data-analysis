# 最小调用示例（示例，不是正式案例答案）

> 在公开 UCI Iris 数据上的**本地演示**，说明接口、调用顺序与产物形态；**不是任何正式案例的答案**。
> 输入与可复跑文件都在 `examples/iris_demo/`（全文本）：`input/iris.csv`（150 行：sepal_length, sepal_width, petal_length, petal_width, species）、`input/dictionary.md`（单位 cm；species 三种）、`input/case.json`（中文任务文本 + 一个 `dict` 形态的 `output_contract`，其中 `unknown_custom_field` 是故意造的不存在字段，用来演示"映射不到 → null + limits + warn"）。

## 1. 调用（与 SKILL.md 同一顺序）

```bash
date +%s > /app/work/start_time
python3 scripts/profile.py --input examples/iris_demo/input --out /app/work/profile.json
python3 scripts/make_plan.py --input examples/iris_demo/input --profile /app/work/profile.json --out /app/work/analysis_plan.json
# ↑ 生成 draft=true 的草稿（文本模式从中文任务推断 3 个问题）；对照 profile/字典核对后把 "draft" 改成 false
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input examples/iris_demo/input \
    --work /app/work --out /app/output --case examples/iris_demo/input/case.json --dry-run
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input examples/iris_demo/input \
    --work /app/work --out /app/output --case examples/iris_demo/input/case.json
python3 scripts/selfcheck.py --out /app/output --case examples/iris_demo/input/case.json --work /app/work
```

## 2. 草稿计划（`make_plan.py` 输出 → 人工/Agent 核对后设 `draft:false`；完整件见 `examples/iris_demo/work_analysis_plan.json`）

```json
{"alpha": 0.05, "draft": true, "generated_by": "make_plan.py",
 "notes": ["source: case.json[task] text", "draft 自动草稿：请对照 profile.json/数据字典核对列名、分组标签、方向与问题类型，确认后把 draft 改为 false 再 --dry-run"],
 "cleaning": {"drop_duplicates": false, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
 "questions": [
  {"id": "Q1", "type": "group_compare", "question": "三种鸢尾花的萼片长度 sepal_length 是否存在显著差异？", "outcome": "sepal_length", "group": "species"},
  {"id": "Q2", "type": "correlation", "question": "花瓣长度 petal_length 与花瓣宽度 petal_width 是否相关？", "x": "petal_length", "y": "petal_width"},
  {"id": "Q3", "type": "describe", "question": "四个形态指标（sepal_length, sepal_width, petal_length, petal_width）的描述统计。", "vars": ["sepal_length","sepal_width","petal_length","petal_width"]}
 ]}
```

## 3. 实际输出（本机真实运行；路径已脱敏，摘录见 `examples/iris_demo/expected_result_excerpt.json` 与 `expected_report_excerpt.md`）

```text
OK: 1 张表 | 字典文件 1 个 -> /app/work/profile.json
  - iris.csv: 150行 x 5列 | 重复行 3 | 有缺失列 []
      候选分组: ['species'] | 数值列: ['sepal_length', 'sepal_width', 'petal_length', 'petal_width']
PLAN_DRAFT: 3 个问题 -> /app/work/analysis_plan.json | source: case.json[task] text
DRY-RUN PASS: 3 个问题；输入文件 1 个
[ok] import: 1 张表 / 150 行 (1.2s)
[ok] align: 字段 5 个；改名 0；单位 4；字典覆盖 5/未说明 0 (0.0s)
[ok] clean: 清洗表 1 张 (1.2s)
[ok] analyze: 问题 3 个；status=success (3.0s)
[ok] visualize: 图 3 张 (2.6s)
[ok] report: report.md + report_numbers.json (0.2s)
PIPELINE success: import=complete align=complete clean=complete analyze=complete visualize=complete report=complete
 [warn] output_contract 字段为 null: unknown_custom_field（未自动映射到产物，见 contract_map.json；可手工在 result.json 补或确认该字段可空）
PASS: status=success | 3 个结果 | 六段 complete | 契约齐全 | 报告/图表/证据链 OK
```

**关键数字（脚本实际输出）**：
- **Q1** group_compare：150 行（3 条完全重复行按默认规则只记录不删）；Shapiro-Wilk 三组均不拒绝正态；Levene(center=median) p=0.005 → 方差不齐 → **Welch ANOVA**：F=138.9083，df=[2, 92.21]，p<1e-300，η²=0.6187（95% CI [0.5383, 0.6986]）；Holm 校正后三对两两显著
- **Q2** correlation：Shapiro 非正态 → **Spearman** ρ=0.936（95% CI [0.9125, 0.9501]），p=5.38e-69；敏感性（换 Pearson）结论一致
- **Q3** describe：sepal_length 均值 5.8433±0.8281、sepal_width 3.054±0.4336、petal_length 3.7587±1.7644、petal_width 1.1987±0.7632（n=150）
- 清洗：`missing_to_NA: 0`、`duplicates_kept: 3`、`outlier_iqr(flag): sepal_width: 4` → 150 → 150 行
- 图：`Q1_box.png`（箱线，why=组间比较看分布/中位数/IQR/离群点）、`Q2_scatter.png`（散点，why=看关系形态与线性/单调趋势）、`Q3_hist.png`（直方，why=看形态/偏态/多峰）
- 契约：9/10 自动映射（`cleaned_data / statistical_results / assumptions / figures / report / quality_checks / reproducibility / limitations / summary`）；`unknown_custom_field` → `null` 并写入 `limitations`
- 产物：`out/result.json`、`report.md`、`report_numbers.json`（8 条数字）、`figure_index.json`、`stats.json`、`query_results.json`、`clean/iris.csv`、`code/*.py`(12)、`evidence/*`(7)、`contract_map.json`、`manifest.json`、`quality_checks.json`、`figures/*.png`(3)

## 4. 有无对比（可选 4b，示例）

```bash
python3 scripts/gain_report.py baseline --input examples/iris_demo/input --plan /app/work/analysis_plan.json --out /app/work/baseline
python3 scripts/gain_report.py metrics --out /app/work/baseline --work /app/work/baseline -o /app/work/gain_baseline.json
python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/work/gain_skill.json
python3 scripts/gain_report.py compare /app/work/gain_baseline.json /app/work/gain_skill.json -o /app/output/gain.json --md /app/output/gain.md
```

本示例实测（基线＝`gain_report.py baseline` 脚本化朴素做法，**不是平台基础 Agent 实测**）：证据完整度 0.30→0.95、前提检验率 0→1.0、效应量&CI 率 0→1.0、清洗留痕 0→3 步、报告数字账本 0→8 条（可核率 1.0）、图覆盖 0→1.0、证据三件套 0→3、契约字段 0→9、人工补项 17→2、阶段耗时 7.61 s。
