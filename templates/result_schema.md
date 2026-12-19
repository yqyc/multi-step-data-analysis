# result.json 结构（04 v2：analyze.py 产出，viz.py/report.py 追加，run_pipeline.py finalize 刷新契约映射）

```jsonc
{
  "case_id": "案例 id（与 /input/case.json 一致）",
  "status": "success | partial | failed",     // 有失败/受限问题即 partial
  "alpha": 0.05,
  "results": [                                 // 每个问题一条
    {
      "qid": "Q1", "type": "group_compare", "question": "…",
      "n": 150, "design": "k_independent_groups",
      "groups": [{"level": "setosa", "n": 50, "mean": 5.01, "sd": 0.35, "median": 5.0, …}],
      "assumptions": {"normality": [{"level": "...", "test": "Shapiro-Wilk", "p_value": 0.03, "normal": false}],
                      "variance": {"test": "Levene(center=median)", "p_value": 0.42, "equal_var": true}},
      "test": "Kruskal-Wallis 检验（非参数）",
      "statistic": 305.6, "df": [2], "p_value": 1e-40,
      "effect_size": {"name": "epsilon²", "value": 0.97, "magnitude": "大"},
      "difference": {"mean_diff": 2.1, "ci_95": [1.9, 2.3], "unit": "cm"},
      "posthoc": [{"pair": "setosa vs versicolor", "p_raw": 1e-12, "p_holm": 1e-12, "significant_holm": true}],
      "significant": true,
      "interpretation": "中文解读（统计量/df/p/效应量/CI 都在句子里）"
    }
  ],
  "assumptions": [{"qid": "Q1", "assumptions": {…}}],
  "effect_sizes": [{"qid": "Q1", "name": "…", "value": 0.97, "magnitude": "大"}],
  "confidence_intervals": [{"qid": "Q1", "ci_95": [1.9, 2.3]}],
  "interpretation": [{"qid": "Q1", "text": "…"}],
  "pipeline": {"status": "success",
               "stages": [{"name": "import", "status": "complete", "summary": "1 张表 / 150 行", "duration_s": 3.3}, "…"]},
  "figures": ["/app/output/figures/Q1_box.png"],
  "figure_index": [{"qid": "Q1", "chart": "boxplot", "file": "…", "why": "组间比较看分布/离群"}],
  "cleaning": {"iris.csv": {"n_before": 150, "n_after": 150, "steps": [
      {"step": "missing_to_NA", "total": 0, "per_col": {}},
      {"step": "duplicates_kept", "n_found": 3, "n_removed": 0, "note": "默认只记录不删…"},
      {"step": "outlier_iqr", "action": "flag", "k": 1.5, "flagged": {"sepal_width": {"n": 4, ...}}}]}},
  "reproducibility": {"python": "3.13", "pandas": "…", "numpy": "…", "scipy": "…", "seed": 20261215,
                      "input_sha256": {"iris.csv": "…"}, "plan_sha256": "…"},
  "artifacts": ["contract_map.json", "figure_index.json", "report.md", "result.json", "…（out/ 下全部交付文件，finalize 刷新）"],
  "figures": ["…png"],
  "limitations": ["…"], "uncertainty": [], "changes": [{"table": "iris.csv", "step": "duplicates_kept", "n_found": 3, "note": "…"}],
  "limits": ["…"]                            // 与 limitations 同源；契约字段占位也记这里
}
```

**`output_contract` 兼容**：`case.json` 的 `output_contract` 支持 `list[str]` / `dict` / `list[dict]`
（取 `name|key|field`）；`analyze.py` 先把每个字段写进 `result.json`（映射得到真实产物，否则 `null` + `limits`），
`finalize` 在全部段完成后重算一遍（此时报告/图/质量检查都已生成，别名也能落到真实产物），不会崩。
演示里 `cleaning` 若是混合类型文本列会多出 `coerce_to_numeric` 步骤与 `missing_to_NA`（哨兵码）第二条记录。

## v2 追加字段（finalize / contract_map.py）

| 字段 | 含义 |
|---|---|
| `cleaned_data` / `cleaned_tables` | `out/clean/*.csv` 路径列表 / 每表清洗前后行数与步骤 |
| `results[].type` | 可为 `group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe` / `regression` / `sql_query` |
| `results[]`（regression） | `y,xs,coefficients[{term,b,se,t,p_value,ci_95,std_beta,significant}],r2,adj_r2,df_model,df_resid,statistic(F),p_value,r2,rmse,mae,assumptions{normality_residuals,multicollinearity_vif,durbin_watson},sensitivity,interpretation` |
| `results[]`（sql_query） | `sql,database,columns,n_rows,rows`（前 100 行预览）,`truncated,file`（完整 CSV）,`interpretation` |
| `query_results` | 全部 `sql_query` 结果列表（同 `out/query_results.json`，CSV 在 `out/query_results/<QID>.csv`） |
| `report_path` / `statistics_path` | `out/report.md`、`out/stats.json` 绝对路径 |
| `code_files` | 复制到 `out/code/*.py` 的分析脚本（交付的"代码"证据） |
| `evidence_files` | 复制到 `out/evidence/` 的证据三件套 + clean_log/profile/field_map/field_alignment |
| `quality_checks` | `selfcheck.py` 写出的 `{passed, failures, warnings, file, checked_at}`（同时写 `out/quality_checks.json`） |
| `input_snapshot` | 输入数据文件 `{rel, sha256, bytes}` |
| `timing` | 六段 `stage_duration_s` 与 `total_stage_elapsed_s` |
| `output_contract_fulfilled` | `{字段: {required, filled, source}}`，记录每个 `output_contract` 字段映射到哪个产物；未映射 → `null` + `limits` |
| `out/contract_map.json` | 同上映射表（单独文件，便于评审） |
| `out/manifest.json` | 本次交付产物清单 + 契约字段列表 |

`output_contract` 字段名按关键词解析（清洗/结果/回归/查询/图/报告/代码/质量/限制/字段字典/流水线/复现/输入快照/耗时/产物/变更/解读/描述统计/假设/效应量/CI 等）；映射表在 `scripts/contract_map.py::resolve`。
