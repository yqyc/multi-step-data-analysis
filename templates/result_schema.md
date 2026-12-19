# result.json 结构（示例为合成玩具数据，字段说明 v5.0）

```jsonc
{
  "case_id": "示例 id（与 /input/case.json 一致）",
  "status": "success | partial | failed",     // 有失败/受限问题即 partial
  "alpha": 0.05,
  "results": [                                 // 每个问题一条
    {
      "qid": "Q1", "type": "group_compare", "question": "…",
      "n": 24, "design": "independent_two_groups",
      "groups": [{"level": "ctrl", "n": 11, "mean": 12.3, "sd": 3.1, "median": 12.0}],
      "assumptions": {"normality": [{"level": "ctrl", "test": "Shapiro-Wilk", "p_value": 0.42, "normal": true}],
                      "variance": {"test": "Levene(center=median)", "p_value": 0.37, "equal_var": true}},
      "test": "Student t 检验（独立、方差齐）",
      "statistic": 0.93, "df": [21], "p_value": 0.3655,
      "effect_size": {"name": "Cohen's d", "value": -0.3772, "ci_95": [-1.2314, 0.4769], "magnitude": "小"},
      "difference": {"mean_diff": -2.1, "ci_95": [-6.8, 2.6]},
      "posthoc": [],
      "significant": false,
      "interpretation": "中文解读（统计量/df/p/效应量/CI 都在句子里）"
    },
    {
      "qid": "Q3", "type": "regression", "design": "linear_regression",
      "n": 24, "r2": 0.8784, "adj_r2": 0.8726, "statistic": 159.0, "df": [1, 22], "p_value": 4.5e-11,
      "coefficients": [{"term": "Intercept", "b": 2.1, "se": 0.6, "t": 3.5, "p_value": 0.002, "ci_95": [0.8, 3.4]},
                       {"term": "x_value", "b": 2.0, "se": 0.16, "t": 12.6, "p_value": 4.5e-11, "ci_95": [1.67, 2.33], "std_beta": 0.94}],
      "assumptions": {"normality_residuals": {"test": "Shapiro-Wilk", "p_value": 0.41, "normal": true}},
      "sensitivity": {"alternative_test": "仅显著预测变量重拟合 OLS", "kept": ["x_value"], "r2": 0.878, "consistent": true},
      "effect_size": {"name": "R²", "value": 0.8784, "magnitude": "大"},
      "interpretation": "…"
    }
  ],
  "assumptions": [{"qid": "Q1", "assumptions": {}}],
  "effect_sizes": [{"qid": "Q1", "name": "…", "value": 0.38, "magnitude": "小"}],
  "confidence_intervals": [{"qid": "Q1", "ci_95": [-1.23, 0.48]}],
  "interpretation": [{"qid": "Q1", "text": "…"}],
  "pipeline": {"status": "success",
               "stages": [{"name": "import", "status": "complete", "summary": "1 张表 / 24 行", "duration_s": 1.4}]},
  "figures": ["/app/output/figures/Q1_group_compare.png"],
  "figure_index": [{"qid": "Q1", "chart": "boxplot", "file": "…", "why": "组间比较看分布与离群值"}],
  "cleaning": {"toy.csv": {"n_before": 24, "n_after": 24, "steps": [
      {"step": "missing_to_NA", "total": 1, "per_col": {"y_value": 1}},
      {"step": "duplicates_kept", "n_found": 0, "n_removed": 0},
      {"step": "outlier_iqr", "action": "flag", "k": 1.5, "flagged": {}}]}},
  "reproducibility": {"python": "3.x", "pandas": "…", "numpy": "…", "scipy": "…", "seed": 20261215,
                      "input_sha256": {"toy.csv": "…"}, "plan_sha256": "…"},
  "artifacts": ["contract_map.json", "figure_index.json", "report.md", "result.json", "…（out/ 下交付文件）"],
  "limitations": ["…"], "uncertainty": [], "changes": [],
  "limits": ["…"],                            // 与 limitations 同源
  "output_contract_fulfilled": {"字段": {"required": true, "filled": true, "source": "…"}},
  "run_summary": {"status": "success", "selfcheck_passed": true, "elapsed_s": 20.1, "entry": "run_all.py",
                  "steps": [{"name": "profile", "rc": 0, "seconds": 3.9}], "warnings": []}
}
```

## 契约映射
`output_contract` 支持 `list[str]` / `dict` / `list[dict]`（取 `name|key|field`）。`finalize` 把每个字段映射到真实产物并写 `out/contract_map.json`；确实没有对应产物才置 `null` 并在 `limits` 写明。`results[].type` 可为 `group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe` / `regression` / `sql_query`。

## 关键附加字段
| 字段 | 含义 |
|---|---|
| `cleaned_data` / `cleaned_tables` | `out/clean/*.csv` 路径列表 / 每表清洗前后行数与步骤 |
| `results[]`（regression） | `y,xs,coefficients[{term,b,se,t,p_value,ci_95,std_beta,significant}],r2,adj_r2,df_model,df_resid,statistic(F),p_value,rmse,mae,assumptions{normality_residuals,multicollinearity_vif,durbin_watson},sensitivity,interpretation` |
| `results[]`（sql_query） | `sql,database,columns,n_rows,rows`（前 100 行预览）,`truncated,file`（完整 CSV）,`interpretation` |
| `query_results` | 全部 `sql_query` 结果列表（同 `out/query_results.json`，CSV 在 `out/query_results/<QID>.csv`） |
| `report_path` / `statistics_path` | `out/report.md`、`out/stats.json` 路径 |
| `code_files` / `evidence_files` | `out/code/*.py`、`out/evidence/*`（state/manifest/ledger/clean_log/profile/field_map/field_alignment） |
| `quality_checks` | `{passed, failures, warnings, file, checked_at}`，同 `out/quality_checks.json` |
| `input_snapshot` / `timing` | 输入文件 sha256/bytes；六段耗时与总耗时 |
| `output_contract_fulfilled` / `out/contract_map.json` | 每个契约字段的 `{required, filled, source}` |
| `out/manifest.json` | 交付产物清单 + 契约字段列表 |
| `run_summary` | `run_all.py` 汇总（status/selfcheck_passed/audit_passed/elapsed_s/steps/warnings） |
| `results[].data_source` | v4 行级溯源：`{table, clean_file, n_rows, row_id_column:"_row_id", row_ids_sample}` |
| `verification` | v4 独立复核摘要 `{passed, pass, warn, fail, file:"verification.json", audit_report:"audit_report.md"}` |
| `out/verification.json` / `audit_report.md` | 逐项检查（独立复算/报告 claims/清洗对账/交付完整性） |
| `out/report_claims.json` | 报告数字 claim 账本（id/qid/field/value/text/source/in_report） |
| `out/data_dictionary.json` | 结构化字段字典（每表每列类型/缺失/单位/说明） |
| `out/cleaning_audit.json` / `cleaning_impact.csv` | 清洗行数对账与逐步影响表（`_row_id` 原始行号） |
| `out/figure_captions.md` / `out/reproduce.sh` | 图注与一键复跑脚本 |
