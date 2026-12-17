# analysis_plan.json 格式（给模型填；04 多步骤用同一份）

写到 `/app/work/analysis_plan.json`。**列名必须来自 `profile.json` 的真实列名**（04 里 `run_pipeline.py --dry-run` 会先校验列是否存在）。

## 顶层

| 字段 | 说明 |
|---|---|
| `alpha` | 显著性水平，默认 0.05 |
| `cleaning` | 清洗规则（可省，见下） |
| `questions[]` | 要回答的问题列表；每个 `id` 唯一（Q1、Q2…） |

## questions 的五种类型

### 1) `group_compare` — 组间比较（两组或 k 组，独立样本）
```json
{"id": "Q1", "type": "group_compare", "question": "三种鸢尾花的萼片长度是否不同？",
 "outcome": "sepal_length", "group": "species", "unit": "cm",
 "groups": ["setosa","versicolor","virginica"]}
```
- `groups` 可省（默认全部水平）；只比较其中两组就写两组。可照 profile 的 `top_values` 原文写；写简称也容错（`setosa` → `Iris-setosa`）。
- 输出：各组描述 + 正态性/Levene → 自动选 Student t / Welch t / Mann-Whitney / ANOVA / Welch ANOVA / Kruskal-Wallis；带效应量、95% CI、两两 Holm 校正。

### 2) `paired_compare` — 配对比较
```json
{"id": "Q2", "type": "paired_compare", "question": "处理前后是否不同？", "columns": ["before","after"]}
```

### 3) `correlation` — 两数值变量相关
```json
{"id": "Q3", "type": "correlation", "question": "水泥含量与抗压强度是否相关？", "x": "cement", "y": "strength"}
```
正态 → Pearson + Fisher z CI；否则 Spearman + bootstrap CI。

### 4) `categorical_assoc` — 两个分类变量关联
```json
{"id": "Q4", "type": "categorical_assoc", "question": "性别与疗效是否相关？", "a": "sex", "b": "outcome"}
```
卡方 + Cramér's V；期望频数<5 会提示。

### 5) `describe` — 纯描述统计
```json
{"id": "Q5", "type": "describe", "question": "各指标概况", "vars": ["sepal_length","sepal_width"]}
```
`vars` 可省（默认全部数值列）。

## cleaning（都可省；默认值如下）

```json
{"missing_codes_str": ["", "NA", "N/A", "null", "?", "-"],
 "missing_codes_num": [-999, -9999],
 "drop_duplicates": true,
 "dedupe_subset": null,
 "outlier": {"method": "iqr", "k": 1.5, "action": "flag"},
 "unit_conversions": {"weight": {"from": "mg/L", "to": "ug/mL", "factor": 1000}}}
```
- `outlier.action`: `flag`（只标，默认）/ `remove`（显式删除）/ `none`。
- `missing_action`: `keep`（默认：保留 NaN，分析时成对剔除）/ `drop_rows`（删任一字段缺失的行）/ `impute_median` / `impute_mean`（数值列填补，可选 `impute_columns`）；无论哪种都会记进 cleaning 日志。
- 默认**不填补**缺失值；若案例要求填补或删行，必须在 plan 里写明并在 `limits` 说明。

## 完整示例（Iris）

```json
{
  "alpha": 0.05,
  "cleaning": {"drop_duplicates": true, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
  "questions": [
    {"id": "Q1", "type": "group_compare", "question": "三种鸢尾花萼片长度是否不同",
     "outcome": "sepal_length", "group": "species", "unit": "cm"},
    {"id": "Q2", "type": "group_compare", "question": "山鸢尾(setosa)与变色鸢尾(versicolor)的萼片长度差异",
     "outcome": "sepal_length", "group": "species", "groups": ["setosa", "versicolor"], "unit": "cm"},
    {"id": "Q3", "type": "correlation", "question": "花瓣长度与花瓣宽度是否相关",
     "x": "petal_length", "y": "petal_width"},
    {"id": "Q4", "type": "describe", "question": "四个形态指标的描述统计",
     "vars": ["sepal_length", "sepal_width", "petal_length", "petal_width"]}
  ]
}
```
