# result.json 结构（04：analyze.py 产出，viz.py/report.py 追加）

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
  "cleaning": {"iris.csv": {"n_before": 150, "n_after": 147, "steps": [
      {"step": "missing_to_NA", "total": 0, "per_col": {}},
      {"step": "drop_duplicates", "n_removed": 3, "subset": null},
      {"step": "outlier_iqr", "action": "flag", "k": 1.5, "flagged": {"sepal_width": {"n": 4, ...}}}]}},
  "reproducibility": {"python": "3.13", "pandas": "…", "numpy": "…", "scipy": "…", "seed": 20261215,
                      "input_sha256": {"iris.csv": "…"}, "plan_sha256": "…"},
  "artifacts": ["/app/output/report.md", "/app/output/stats.json", "/app/output/figures/Q1_box.png"],
  "figures": ["…png"],
  "limitations": ["…"], "uncertainty": [], "changes": [{"table": "iris.csv", "step": "drop_duplicates", "n_removed": 3}],
  "limits": ["…"]                            // 与 limitations 同源；契约字段占位也记这里
}
```

**`output_contract` 兼容**：`case.json` 的 `output_contract` 支持 `list[str]` / `dict` / `list[dict]`
（取 `name|key|field`）；`analyze.py` 会把缺失字段补 `null` 并在 `limits` 说明，不会崩。
