# analysis_plan.json 格式

> 起手：`python3 scripts/run_all.py ...` 会自动跑 `profile.py` + `make_plan.py` 生成草稿并执行。需要改分析意图时，编辑 `/app/work/analysis_plan.json` 后重跑同一条命令即可。
> 列名必须是 `work/profile.json` 的真实列名（`run_pipeline.py --dry-run` 会校验列是否存在）。示例用合成玩具列名（`group / x_value / y_value`），实际换成你的列名。

## 顶层
| 字段 | 说明 |
|---|---|
| `alpha` | 显著性水平，默认 0.05 |
| `cleaning` | 清洗规则（可省，见下） |
| `questions[]` | 要回答的问题列表；每个 `id` 唯一（Q1、Q2…）。问题可带 `table` 指定用哪张表（单表可省；多表时建议写，如 `"concrete.csv"` 或 SQLite 的 `"x.db::表名"`）；输出 `result.json.results[]` 里主键字段名是 `qid` |

## questions 的七种类型

### 1) `group_compare` — 组间比较（2 组或 k 组独立样本）
```json
{"id": "Q1", "type": "group_compare", "question": "不同 group 的 y_value 是否有差异？",
 "outcome": "y_value", "group": "group", "unit": "示例单位"}
```
- `groups` 可省（默认全部水平）；只比较其中两组就写两组。
- 输出：各组描述 + 正态性/Levene → Student t / Welch t / Mann-Whitney / ANOVA / Welch ANOVA / Kruskal-Wallis + 效应量 + 95%CI + 两两 Holm + 敏感性。

### 2) `paired_compare` — 配对比较
```json
{"id": "Q2", "type": "paired_compare", "question": "处理前后是否不同？", "columns": ["before","after"]}
```

### 3) `correlation` — 两数值变量相关
```json
{"id": "Q3", "type": "correlation", "question": "x_value 与 y_value 是否相关？", "x": "x_value", "y": "y_value"}
```
正态 → Pearson + Fisher z CI；否则 Spearman + bootstrap CI。

### 4) `categorical_assoc` — 两个分类变量关联
```json
{"id": "Q4", "type": "categorical_assoc", "question": "group 与 note 是否有关联？", "a": "group", "b": "note"}
```
卡方 + Cramér's V；2×2 附 Fisher；期望频数<5 提示。

### 5) `describe` — 描述统计
```json
{"id": "Q5", "type": "describe", "question": "各数值指标概况", "vars": ["x_value","y_value"]}
```
`vars` 可省（默认全部数值列）。

### 6) `regression` — 线性回归（OLS 一元/多元）
```json
{"id": "Q6", "type": "regression", "question": "x_value 与 group 如何影响 y_value？",
 "y": "y_value", "xs": ["x_value"]}
```
- `xs`（或 `x`）预测变量列名数组。输出 R²、调整 R²、F(df1,df2) 与 p、每个系数的 b/SE/t/p/95% CI/标准化 β、VIF（多变量）、Durbin-Watson、残差 Shapiro-Wilk、RMSE/MAE、敏感性（仅显著变量重拟合）。
- 样本不足/设计矩阵共线/秩不足 → `limited`，写 limits。
- 一元回归画拟合图；多元回归画预测值 vs 实测值。

### 7) `sql_query` — SQLite 只读查询
```json
{"id": "Q7", "type": "sql_query", "question": "各分组的平均 y 是多少？",
 "sql": "SELECT group_name, COUNT(*) AS n, AVG(y_value) AS mean_y FROM data_table GROUP BY group_name ORDER BY group_name",
 "database": "example.db"}
```
- 先跑 `scripts/db_schema.py --input /input --out /app/work/db_schema.json` 看真实库表/列。
- 只允许单条 `SELECT`/`WITH`/`PRAGMA`/`EXPLAIN`（写操作/多语句会被拒）。
- `database` 可省：input 只有一个 `.sqlite/.db` 时自动选；多个时必须写文件名或相对路径。
- 结果：`out/query_results/<QID>.csv`（前 5000 行）、`result.query_results[]`（列/前 100 行/行数/SQL/数据库）、`report.md` 3b 节；有数值列时自动出柱状图。

## cleaning（都可省；要改就在 plan.cleaning 写）
```json
{"missing_codes_str": ["", "NA", "N/A", "na", "null", "NULL", "None", "NaN", "-", "?", "missing"],
 "missing_codes_num": [-999, -9999, -99999],
 "missing_action": "keep",
 "drop_duplicates": false,
 "dedupe_subset": null,
 "outlier": {"method": "iqr", "k": 1.5, "action": "flag"},
 "unit_conversions": {"weight": {"from": "mg/L", "to": "ug/mL", "factor": 1000}}}
```
- 缺失码 → NA：每列命中数写入 `clean_log.json` 的 `missing_to_NA`。**类型不符列**（文本列里 ≥80% 可解析为数字且混有非数字 token）自动按数值处理：数值哨兵与无法解析的 token 都记 NA 并留痕（`coerce_to_numeric`）。
- `missing_action`: `keep`（默认）/ `drop_rows` / `impute_median` / `impute_mean`（`impute_columns` 可选）。默认不填补。
- `drop_duplicates`: 默认 `false`（只记录 `duplicates_kept`，不删）；确认是录入重复才设 `true`（列数≤3 或重复占比>30% 时即使 true 也只记录）或给 `dedupe_subset: ["id"]`。
- `outlier.action`: `flag`（默认只标）/ `remove` / `none`，均记影响行数。
- 所有清洗动作写入 `clean_log.json` 与 `result.json.cleaning/changes`。

## 输出契约（output_contract）
`case.json` 的 `output_contract` 可为 dict / list[str] / list[dict]。`finalize` 按字段名把每个契约字段映射到真实产物（清洗表、统计结果、回归、查询、图表、报告、代码、质量检查、限制、字段字典、流水线、可复现、输入快照、时间、产物清单等；关键词解析见 `scripts/contract_map.py`），写 `out/contract_map.json`；映射不到才 `null` 并写 `limits`。
