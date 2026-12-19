# CHANGELOG

## v5.0（2026-12-19）
针对 v4 降分与三路子代理盲审/对抗测试的修复：
- **修复重复检测失效（v4 最大回归）**：`clean.py` 去重/风险列数/异常值时排除 `_row_id`；`analyze/viz` 默认统计列排除 `_row_id`；报告补行号说明。恢复 Iris/Concrete 等夹具的重复记录发现（只记录不删）。
- **输入鲁棒性**：`common.py` 支持 `.data/.dat`、分隔符嗅探、无表头首行数字判定与语义列名恢复（公开文档形态或字典顺序，否则 col1..N）。
- **任务覆盖**：`make_plan.py` 子句级拆分（多项要求→多问）、多指标 group_compare 展开、中文别名最长优先、低基数数值列可作分组（如龄期）、回归 `regression of Y on X/from/对…的回归` 句式、题面清洗指令→plan.cleaning、自然语言 SQL 草稿增强（中文别名/前 N 排序/分组聚合/计数+均值）。
- **契约引擎**：多形态解析（list/dict/JSON-Schema/fields/required_files）；中文契约字段与近义关键词映射；`methods` 与无回归/无 SQL 的结构化说明；契约值统一为 out 相对 posix 路径；顶层补 `sources` 与 `change_records`。
- **独立复核**：SQL-only 结果不再误报 claims 失败；audit 仍逐项记录 verification。
- **SKILL.md**：新增 Agent 运行手册（先读题/列要求→一条命令→看计划与状态→交付名固定/预算/禁改脚本）；文档版本统一 v5.0。

## v4.0（2026-12-19）
**借鉴同题公开作品（GitHub 检索 agent-6aefb2fd，20+ 份公开仓库）的共性做法**：高分作品的差异不在更多模型/ML（同题公开作品也不做 logistic/PCA），而在**可核验的交付结构**——行级溯源、独立重算复核、报告数字 claim 回查、清洗对账、结构化字段字典、图表矢量副本/图注、一键复跑脚本。

- 新增 `scripts/audit.py`：独立复核（不信任报告自述），从清洗表重算 describe 均值/n、group 各组 n/mean/SD、Pearson/Spearman、OLS 系数与 R²，核对 SQL CSV 行数、清洗行数守恒、报告 claims 可在 report.md 找到且指向存在 qid、图表文件+chart+why、证据文件齐全；写 `out/verification.json`、`out/audit_report.md`，摘要写回 `result.json.verification` 并刷新契约/manifest；生成 `out/reproduce.sh`。`run_all` 最后调用，`RUN_ALL` 汇总多一个 `audit=PASS/FAIL`。
- 行级溯源：`clean.py` 为每张清洗表加 `_row_id`（1-based 原始行号，不含表头；记 `add_row_id` 步骤）；`analyze.py` 给每个统计/描述结果附 `data_source`（table、clean_file 相对路径、n_rows、row_ids_sample）。
- 清洗对账产物：`clean.py` 写 `work/cleaning_impact.csv`（逐步影响表）与 `work/cleaning_audit.json`（n_before/n_after/removed/flagged/reconciled/all_reconciled）；交付时拷到 `out/` 与 `out/evidence/`。
- 报告 claims：`report.py` 额外写 `report_claims.json`（每个数字 id/qid/field/text/source/in_report）。
- 结构化字段字典：`profile.py` 写 `work/data_dictionary.json`（每表每列 name/dtype/kind/role/unique/missing/unit/description，说明从字典文件匹配抽取），交付拷到 `out/data_dictionary.json`。
- 图表：`viz.py` 每图同时写 PNG + SVG（`figure_index.json` 加 `svg`/`caption`），写 `figure_captions.md`。
- `contract_map.py`：`verification/audit/claim/lineage/caption/cleaning_audit` 关键词映射与新产物接入；`prepare_outputs` 把 `data_dictionary.json`、`cleaning_audit.json`、`cleaning_impact.csv` 带到 out 根；`EVIDENCE_FILES` 追加审计文件。
- 文档同步（SKILL/README/DESIGN/VERIFICATION/SUBMISSION/templates）；模型依赖与既有命令不变。

## v3.0（2026-12-19）
**定位调整**：平台把 Skill 装到 `/skills/weekly-skill`，由官方 Harness 在固定案例上真实运行；分数取决于真实运行产物与材料可信度。v3 聚焦"任何情况下都跑出可用产物 + 不预置答案 + 失败诚实"。

- 新增 `scripts/run_all.py`：单命令总入口（profile→make_plan→dry-run→run_pipeline→selfcheck）；dry-run 不通过自动移除坏问题并记 `removed_questions`；pipeline 失败且预算允许时用 profile 保守计划重试；无 `result.json` 时写出 `failed` 兜底；写 `result.run_summary`（各步 rc/耗时/selfcheck）。退出码 0 表示已产出 `result.json`。
- 新增 `scripts/db_schema.py`：只读列出 SQLite 库/表/列/行数/样例行；`SKILL.md` 增加"题面涉及数据库/SQL 时先看 schema 再写 sql_query"流程。
- `run_pipeline.py`：partial 情况也调用 `finalize`，保证 `clean/`、`code/`、`evidence/` 与契约映射尽量交付（不改 status）。
- `make_plan.py`：递归收集 `case.json` 任意嵌套文本字段并合并 `task.md`（不限 2500 字）；增加按分析动词逐行抽句的兜底；支持 `questions/queries/items/requirements` 等结构化键。
- `make_plan.py` 续改（模拟 Harness 后）：多表时按文件名/列名（含中文别名）给表打分并只在选中的表内选列；文本 SQL 问句自动生成只读 SELECT 草稿（识别分组列与 AVG/SUM/MAX/MIN/COUNT 意图，计数列同时给 SUM 与 AVG）；`run_pipeline.dry-run` 改为按 `question.table` 校列并在报错写明表名。
- 清洁提交包：删除可能被视为"预置答案"的公开案例示例与本地实测结果汇总（原 `examples/iris_demo/`、`evidence/gain_summary.json` 及三份自评报告）；改为**合成玩具示例** `examples/toy/`（24 行，含 -999 哨兵）与重写的 `examples/minimal_example.md`。
- 文档重写：`SKILL.md`（以一条命令为首选）、`README.md`、`DESIGN.md`、`VERIFICATION.md`、`SUBMISSION.md`、`DEFECT_LOG.md`、`CHANGELOG.md`、`LICENSE.md`。所有自评只写可本地复现的方法与合成示例数字，不声称平台分数。
- 保留并沿用：契约自动映射、OLS 回归、SQLite 只读 SQL、清洗留痕、state/manifest/ledger、resume/stale、selfcheck 闸门、gain_report 诊断工具。

## v2.0（2026-12-19 早）
- 新增 `contract_map.py`（契约字段关键词映射 + finalize 交付物拷贝）、回归 OLS、`sql_query`、`make_plan.py`、`gain_report.py`、`selfcheck` 强化、清洗默认不删重复、类型不符列强制数值化+数值哨兵识别、`.xls`/多 sheet/空 sheet 处理、viz/report 覆盖回归与 SQL。
- 补齐单元/边界测试与缺陷记录。

## v1.0（2026-12-17）
- 初版：profile/clean/analyze/viz/report/run_pipeline 六段、plan 格式、基础统计（t/ANOVA/Mann-Whitney/Kruskal/相关/卡方/配对/描述）、效应量与 CI、Holm、敏感性、图与报告、state/manifest/ledger。
