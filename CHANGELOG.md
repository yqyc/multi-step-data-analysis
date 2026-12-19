# CHANGELOG

## v2.0（2026-12-19，本地验证通过，待平台评测）

**新增脚本/模块**
- `scripts/contract_map.py`：`output_contract` 解析（dict / list[str] / list[dict]）、字段→产物映射（关键词）、`apply_contract`、`finalize`（复制 `clean/ code/ evidence/`、写 `contract_map.json`/`manifest.json`、刷新 `result.artifacts`）
- `scripts/make_plan.py`：零模型请求草拟 `analysis_plan.json`（结构化问题 / 任务文本 / 短 `task.md` / profile 默认；显式列名优先 + 中文别名；多表按列选表；`draft:true` 提示）
- `scripts/gain_report.py`：`baseline`（无 Skill 朴素做法）/ `metrics`（13 项指标）/ `compare`（并排表 + 复现命令）
- `templates/result_schema.md` 增加 v2 字段表；`evidence/gain_summary.json`、`examples/iris_demo/`

**analyze.py**
- 新增 `regression`（OLS 一元/多元：F、R²/调整 R²、RMSE/MAE、系数 b/SE/t/p/95%CI/标准化 β、VIF、Durbin-Watson、残差 Shapiro、仅显著变量重拟合敏感性；不足/共线 → `limited`）
- 新增 `sql_query`（SQLite 只读单条 SELECT/WITH/PRAGMA/EXPLAIN；拒绝多语句/写操作；`mode=ro`；CSV + `query_results.json` + result）
- 问题字段统一经 `canon_question` 规整（原始/规范列名都能命中），读清洗表时列名再规整；`TYPES` 接受别名；契约字段映射交给 `contract_map`；limits 中 limited 不再误计为 failed
- `input_dir` 由 `--case` 所在目录推出（SQL 相对路径按输入目录解析）

**clean.py**
- 列名规整实际应用到清洗表（`rename_columns{renamed}`）
- 数值列写 NaN 前先转 float64（pandas 3 兼容）
- 新增"类型不符列"处理：文本列 ≥80% 可解析为数字且含非数字 token → 按数值列处理；转数值后识别数值哨兵（`-999/-9999/-99999`）写 `missing_to_NA`（带 note），坏 token 写 `coerce_to_numeric{new_na, detail, bad_examples}`
- 去重默认改为**只记录不删**（`duplicates_kept{n_found, n_removed:0, note}`）；`drop_duplicates:true` 才删，列数≤3 或重复占比>30% 即使 true 仍只记录；`dedupe_subset` 可指定列

**profile.py / common.py**
- `.xlsx/.xls` 读取全部非空工作表（丢弃 0×0 空 sheet）；单表文件 key 用文件相对路径，多表用 `rel::sheet`
- 缺失计数：NaN 不再被 `astype(str)` 后重复计入 `missing_sentinel_like`
- 新增 `canon()` 与 `canon_question()`

**run_pipeline.py**
- `--dry-run` 增加：`sql_query` 需有 .db/.sqlite；`regression` 需 xs/x 且列存在（规范列名）；未知类型/空问题/缺字段报错
- 全新运行先清理 out 下旧的派生产物（避免旧 plan 残图/残表混入）
- 失败时下游 `complete → stale`（未跑过 → `skipped`）
- 计时 `timing.stage_duration_s` / `total_stage_elapsed_s` 写入 result；`pipeline` 状态写回 result
- 全部阶段 complete 但 `result.status != success` → `state.status=partial`（记 reason）、退出码 1；partial 也执行 finalize
- 新增 `norm_type` 归一化问题类型

**viz.py**
- 新增回归图（一元：散点+OLS 拟合线；多元：预测值 vs 实测值+对角线）
- 新增 SQL 结果条形图（取数值列 vs 首个标签列前 12 行）
- `figure_index` 每项含 `chart` 与 `why`（选型理由）

**report.py**
- 新增回归段（拟合指标、F(df1,df2)、逐系数 b/SE/t/p/CI/标准化 β/是否显著、残差诊断 DW/VIF、敏感性）与"3b. 数据库查询（只读 SQL）"段（库、SQL、列、前 5 行、CSV 名、解读）
- 清洗段新增 `rename_columns` 输出；去重区分 `duplicates_kept`；后验 Holm p=0 显示 `<1e-300`
- 过滤 `契约字段 …` 占位限制（finalize 前不误报）
- 流水线行对 report 自身显示"生成中（本报告）"

**selfcheck.py（重写）**
- 检查：case_id 一致、契约字段存在且非空（空 → warn）、六段 complete、manifest/ledger 存在、每结果 qid/type/interpretation、统计/回归 p∈[0,1]、效应量有限、CI 下界≤上界、回归有系数且 `df_resid≥1`、sql_query 有 columns/n_rows/sql、describe 有 variables、group_compare n=各组 n 之和、`result.status=success`、无 error 结果、统计问题有图且图有 why、报告 ≥200 字、p 回填可在 report.md 找到
- 写 `out/quality_checks.json` 并把摘要写回 `result.quality_checks`、更新契约映射里质量字段来源

**SKILL.md / templates**
- SKILL.md 重写为 v2：步骤表（含 1b、4b）、七种问题类型、硬规则 9 条、Common Rationalizations、Red Flags、Verification
- `templates/analysis_plan.md`：补齐 `regression`/`sql_query` 示例、清洗默认值（去重默认只记录、类型不符、哨兵）、契约说明；移除重复段落
- `templates/result_schema.md`：v2 追加字段与示例数字更新

## v1.0（2026-12-17，官方 66.6667）

- 六段流水线 `profile → align → clean → analyze → visualize → report`；`run_pipeline.py`（state/manifest/ledger、dry-run/resume/only/force、stale）；`selfcheck.py`；`tick.py`
- 五类问题：`group_compare` / `paired_compare` / `correlation` / `categorical_assoc` / `describe`
- 前提检验（Shapiro-Wilk、Levene(center=median)）+ 效应量 + 95% CI + Holm + 敏感性；IQR 异常值标记；缺失码→NA
- `report.md` + `report_numbers.json` 数字回填；`figure_index.json`（chart+why）
- 已知不足：`output_contract` 字段只补 null；无回归/SQL；计划全靠手写；默认删重复；产物未自包含
