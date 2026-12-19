# analysis_plan.json 格式（给模型填；04 多步骤用同一份）

> 快速起手：`python3 scripts/make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json` 生成草稿（`draft: true`），对照 profile/数据字典核对并修改后设 `draft: false`。

写到 `/app/work/analysis_plan.json`。**列名必须来自 `profile.json` 的真实列名**（04 里 `run_pipeline.py --dry-run` 会先校验列是否存在）。

## 顶层

| 字段 | 说明 |
|---|---|
| `alpha` | 显著性水平，默认 0.05 |
| `cleaning` | 清洗规则（可省，见下） |
| `questions[]` | 要回答的问题列表；每个 `id` 唯一（Q1、Q2…） |

## questions 的七种类型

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

## 完整示例（Iris）

```json
{
  "alpha": 0.05,
  "cleaning": {"outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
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

### 6) `regression` — 线性回归（OLS 一元/多元）
```json
{"id": "Q5", "type": "regression", "question": "水泥含量与养护龄期如何影响抗压强度？",
 "y": "strength", "xs": ["cement", "age"]}
```
- `y` 因变量；`xs`（或 `x`）预测变量列名数组。输出 R²、调整 R²、F(df1,df2) 与 p、每个系数的 b/SE/t/p/95% CI/标准化 β、VIF（多变量）、Durbin-Watson、残差 Shapiro-Wilk、RMSE/MAE、敏感性（仅保留显著变量重拟合）。
- 样本数 < k+3 或设计矩阵共线/秩不足 → `limited`（不硬报），写进 limits。
- 一元回归也写出拟合图；多元回归画预测值 vs 实测值。

### 7) `sql_query` — SQLite 只读查询
```json
{"id": "Q6", "type": "sql_query", "question": "每个产地的最高品质评分是多少？",
 "sql": "SELECT origin, MAX(quality_score) AS max_score FROM wines GROUP BY origin ORDER BY max_score DESC",
 "database": "wine.sqlite"}
```
- 只允许单条 `SELECT`/`WITH`/`PRAGMA`/`EXPLAIN`（写操作/多语句会被拒绝）。
- `database` 可省：input 只有一个 `.sqlite/.db` 时自动选；多个时必须指定文件名。
- 结果：`out/query_results/<QID>.csv`（完整，前 5000 行）、`result.query_results[]`（列/前 100 行/行数/SQL/数据库）、`report.md` 3b 节；有数值列时自动出柱状图。
- 多表 JOIN / 聚合先用 SQL 得到表，再按需用 `correlation`/`regression` 等对清洗表做统计（清洗表不含 JOIN 结果；需要时把 SQL 当作独立问题记录）。

## cleaning（都可省；要改在 plan.cleaning 写）

```json
{"missing_codes_str": ["", "NA", "N/A", "na", "null", "NULL", "None", "NaN", "-", "?", "missing"],
 "missing_codes_num": [-999, -9999, -99999],
 "missing_action": "keep",
 "drop_duplicates": false,
 "dedupe_subset": null,
 "outlier": {"method": "iqr", "k": 1.5, "action": "flag"},
 "unit_conversions": {"weight": {"from": "mg/L", "to": "ug/mL", "factor": 1000}}}
```
- 缺失码 → NA：每列命中数写入 `clean_log.json` 的 `missing_to_NA`。**类型不符列**（文本列里 ≥80% 可解析为数字且混有非数字 token）自动按数值列处理：数值哨兵（如 -999）与无法解析的 token 都记 NA 并留痕（`coerce_to_numeric`）。
- `missing_action`: `keep`（默认，缺失保留为 NaN，分析成对剔除）/ `drop_rows` / `impute_median` / `impute_mean`（`impute_columns` 可选）。默认**不填补**；案例要求填补/删行时必须写明并在 `limits` 说明。
- `drop_duplicates`: 默认 `false` —— 只记录重复行数（`duplicates_kept`），**不删**。确认是录入重复才设 `true`（列数≤3 或重复占比>30% 时即使 true 也只记录）或直接给 `dedupe_subset: ["id"]`。
- `outlier.action`: `flag`（默认只标）/ `remove`（显式删，记删行数）/ `none`。
- 所有清洗动作都会写入 `clean_log.json` 与 `result.json` 的 `cleaning` / `changes`，不静默改数据。

## 输出契约（output_contract）

`case.json` 的 `output_contract` 可以是 dict / list[str] / list[dict]。不需要手写：`run_pipeline.py` 末尾 `finalize` 会按字段名把每个契约字段映射到真实产物（`cleaned_data`、`results`、`regression_results`、`query_results`、`figures`、`report_path`、`code_files`、`quality_checks`、`limitations`、`field_map`、`pipeline`、`reproducibility`、`input_snapshot`、`timing`、`artifacts` 等；别名按关键词解析，见 `scripts/contract_map.py`），写 `out/contract_map.json` 记录来源；映射不到的字段置 `null` 并写 `limits`。
