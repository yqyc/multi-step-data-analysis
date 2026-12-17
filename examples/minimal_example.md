# 最小调用示例（示例，不是正式案例答案）

> 在公开 UCI Iris 数据上的**本地演示**，说明接口与产物形态；不是任何正式案例的答案。
> 数字来自本 Skill 脚本的真实运行（seed 20261215）。

## 输入
`/input/iris.csv`（150 行：sepal_length, sepal_width, petal_length, petal_width, species）
`/input/dictionary.md`（单位 cm；species ∈ {Iris-setosa, Iris-versicolor, Iris-virginica}）

`/app/work/analysis_plan.json`：
```json
{"alpha": 0.05, "cleaning": {"drop_duplicates": true, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
 "questions": [
  {"id": "Q1", "type": "group_compare", "question": "三种鸢尾花萼片长度是否不同",
   "outcome": "sepal_length", "group": "species", "unit": "cm"},
  {"id": "Q2", "type": "group_compare", "question": "setosa 与 versicolor 萼片长度差异",
   "outcome": "sepal_length", "group": "species", "groups": ["Iris-setosa", "Iris-versicolor"], "unit": "cm"},
  {"id": "Q3", "type": "correlation", "question": "花瓣长度与花瓣宽度是否相关",
   "x": "petal_length", "y": "petal_width"},
  {"id": "Q4", "type": "describe", "question": "四个形态指标描述统计",
   "vars": ["sepal_length", "sepal_width", "petal_length", "petal_width"]}
 ]}
```

## 调用（三步）
```bash
date +%s > /app/work/start_time
python3 scripts/profile.py --input /input --out /app/work/profile.json
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input \
    --work /app/work --out /app/output --case /input/case.json --dry-run
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input \
    --work /app/work --out /app/output --case /input/case.json
python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
```

## 输出摘录（示意）
```text
DRY-RUN PASS: 4 个问题；输入文件 1 个
[ok] import: 1 张表 / 150 行
[ok] align: 字段 5 个；改名 0；单位 4
[ok] clean: 清洗表 1 张            （150 → 147 行；去重 3；缺失 0；异常仅标记 sepal_width:4）
[ok] analyze: 问题 4 个；status=success
[ok] visualize: 图 4 张
[ok] report: report.md + report_numbers.json
PIPELINE success: import=complete align=complete clean=complete analyze=complete visualize=complete report=complete
PASS: status=success | 4 个结果 | 六段 complete | 契约齐全 | 报告/图表/证据链 OK
```

结果（脚本实际输出）：
- Q1：Levene p=0.0051 方差不齐 → **Welch ANOVA**，F=135.27，df=[2, 91.5]，p<1e-300，eta²=0.618（95% CI [0.539, 0.704]）；Holm 后三对均显著
- Q2：**Welch t**，t=-10.34，df=87.65，p=7.64e-17，Cohen's d=-2.074（CI [-2.565, -1.583]），差值 CI [-1.104, -0.748]
- Q3：**Spearman** rho=0.938（CI [0.914, 0.952]），p=1.37e-68
- 敏感性：Q1 换 Kruskal p=2.9e-21；Q2 换 Mann-Whitney p=2.0e-13；Q3 换 Pearson p=1.5e-83 —— 结论均一致
- 产物：`result.json`（含 pipeline 六段状态）、`report.md`（数字回填）、`report_numbers.json`、`figure_index.json`、`figures/Q1_box.png` 等 4 张
