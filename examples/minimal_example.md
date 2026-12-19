# 最小调用示例（合成玩具数据，非评测案例）

> 输入全部在 `examples/toy/input/`（合成数据，`toy.csv` 24 行 + `data_dictionary.md` + `case.json`）。
> 下面的输出为**示意输出**（本机实际运行该合成示例的摘录，已省略路径与部分字段）。

## 1. 一条命令
```bash
python3 /skills/weekly-skill/scripts/run_all.py \
  --input examples/toy/input --work /tmp/toyw --out /tmp/toyo --case examples/toy/input/case.json
```
终端摘要（示意）：
```
[ok] profile (3.9s) rc=0 | 字典: data_dictionary.md (.md)
[ok] make_plan (0.2s) rc=0 | Q3 [regression] y=y_value xs=['x_value'] | 用 x_value 和 group 预测 y_value 的线性回归
[ok] dry-run#1 (0.2s) rc=0 | DRY-RUN PASS: 3 个问题；输入文件 1 个
[ok] pipeline (15.6s) rc=0 | PIPELINE success: import=complete align=complete clean=complete analyze=complete visualize=complete report=complete
[ok] selfcheck (0.2s) rc=0 | PASS: status=success | 3 个结果 | 六段 complete | 契约齐全 | 报告/图表/证据链 OK
RUN_ALL success | results=3 | selfcheck=PASS | audit=PASS | elapsed=20.1s
```

## 2. 生成的计划（`/tmp/toyw/analysis_plan.json` 摘要，自动后已确认）
```json
{
 "alpha": 0.05, "draft": false, "generated_by": "make_plan.py",
 "cleaning": {"drop_duplicates": false, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
 "questions": [
  {"id": "Q1", "type": "group_compare", "outcome": "y_value", "group": "group"},
  {"id": "Q2", "type": "correlation", "x": "x_value", "y": "y_value"},
  {"id": "Q3", "type": "regression", "y": "y_value", "xs": ["x_value"]}
 ]
}
```
（计划可用 `templates/analysis_plan.md` 手写或修改后重跑 `run_all.py`；若题面涉及 SQL，先跑 `db_schema.py` 再把 `sql_query` 问题加入 `questions`。）

## 3. 示意输出（`/tmp/toyo/result.json` 摘录，合成示例）
```json
{
 "case_id": "toy-demo-001",
 "status": "success",
 "results": [
  {"qid": "Q1", "type": "group_compare", "test": "Student t 检验（独立、方差齐）", "p_value": 0.3655,
   "effect_size": {"name": "Cohen's d", "value": -0.3772, "ci_95": [-1.2314, 0.4769]}},
  {"qid": "Q2", "type": "correlation", "test": "Pearson 相关", "p_value": 4.497e-11,
   "effect_size": {"name": "Pearson r", "value": 0.9372, "ci_95": [0.8556, 0.9734]}},
  {"qid": "Q3", "type": "regression", "design": "linear_regression", "r2": 0.8784, "adj_r2": 0.8726,
   "test": "OLS 一元线性回归", "effect_size": {"name": "R²", "value": 0.8784}}
 ],
 "output_contract_fulfilled": {
  "cleaned_data": {"required": true, "filled": true, "source": "result.cleaned_data"},
  "results": {"required": true, "filled": true, "source": "result.results"},
  "report_path": {"required": true, "filled": true, "source": "result.report_path"},
  "quality_checks": {"required": true, "filled": true, "source": "out/quality_checks.json"}
 },
 "limits": []
}
```
产物目录（示意）：`result.json`、`report.md`、`figures/Q1_group_compare.png` 等 3 张（`figure_index.json` 记 chart+why）、`clean/toy.csv`、`evidence/`（pipeline_state/run_manifest/run_ledger/clean_log/profile/field_map/field_alignment）、`code/`、`quality_checks.json`、`verification.json`、`audit_report.md`、`report_claims.json`、`data_dictionary.json`、`cleaning_audit.json`、`cleaning_impact.csv`、`figure_captions.md`、`reproduce.sh`、`contract_map.json`、`manifest.json`、`stats.json`（图为 PNG+SVG）。

## 4. 失败示例（示意）
把 `analysis_plan.json` 中某问题改成不存在的列 → `dry-run` 报 `Q1: 列不存在: ...`：直接跑 `run_pipeline.py` 会 FAIL 并提示改计划；跑 `run_all.py` 会移除该问题、记录 `removed_questions` 后继续其余问题，并在 `run_summary` 中留痕。若 SQL 写成写操作，该问题 `failed`、整体 `partial`、`selfcheck FAIL`，不会静默成功。
