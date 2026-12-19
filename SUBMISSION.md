# SUBMISSION — 04 多步骤科研数据分析 Skill

## 好任务
科研人员交给 Agent 的常是"一批原始表 + 一句需求"：缺失码、重复记录、字段名不规整、类型混入文本、要做组间差异/回归/数据库查询、要图和能放进组会材料的说明。常见 Agent 能吐出结论，但过程不可复核：不知道清洗掉多少行、为什么选 t 还是 Welch、效应量和区间是多少、图为何这样画、换份同结构数据还能不能跑。本题要求把这条链做成可被 Agent 调用的 Skill，并在固定案例上给出可复核的结果与规则。它难在**多步耦合**：前一步口径走偏，后面数字和图全错；也难在**失败也要诚实**：缺表/错 SQL/单组样本要识别并说明，而不是编一个结果。

## 好作品
`multi-step-data-analysis`（v5.0）：一条命令跑完，人/Agent 可改计划复跑。

- **入口**：`python3 /skills/weekly-skill/scripts/run_all.py --input /input --work /app/work --out /app/output --case /input/case.json`
  自动串 `profile → make_plan → dry-run → run_pipeline（import→align→clean→analyze→visualize→report + finalize）→ selfcheck`。零模型请求、无网络、无密钥；`run_all` 自修复（移除 dry-run 不过的问题、失败用保守计划重试）并保证产出 `result.json` 与 `report.md`。
- **分析能力**：7 类问题——`group_compare`（Shapiro/Levene 前提 → t/Welch/Mann-Whitney/ANOVA/Welch ANOVA/Kruskal-Wallis + 效应量/95%CI/Holm/敏感性）、`paired_compare`、`correlation`（Pearson/Spearman + CI）、`categorical_assoc`（卡方/Cramér's V/Fisher）、`describe`、`regression`（OLS：R²/系数 CI/VIF/DW/残差 Shapiro/敏感性）、`sql_query`（SQLite 只读单条，拒写/多语句/缺表，结果 CSV+预览）。写 SQL 前可用 `scripts/db_schema.py` 查看库表结构与样例行。
- **清洗可审计**：列名规整、缺失码与数值哨兵→NA、类型不符列强制数值化、重复默认只记录不删、异常值 IQR 默认只标记、缺失处理可配；每一步影响数量写入 `clean_log.json`、`result.changes`。
- **证据链与独立复核**：`out/evidence/`（pipeline_state / run_manifest（输入与脚本 sha256、版本）/ run_ledger）、`out/clean/`（每表带 `_row_id` 原始行号）、`out/code/`、`contract_map.json`、`manifest.json`、`quality_checks.json`；报告数字由 `result.json` 回填（`report_numbers.json`/`report_claims.json` 账本），`selfcheck` 逐条检查 p 值在 `report.md` 可找到；`audit.py` 从清洗表独立重算均值/组均值/Pearson/OLS 并核对 SQL 行数、清洗行数守恒、交付完整性，写 `verification.json` 与 `audit_report.md`；`results[].data_source` 给出表与样例行号；`data_dictionary.json`、`cleaning_audit.json`/`cleaning_impact.csv`、`figure_captions.md`、`reproduce.sh` 一并交付。
- **契约映射**：`case.json` 的 `output_contract` 任意字段名自动映射到真实产物（按语义关键词，不依赖固定字段名）；确实没有的才 `null` 并写 `limits`。
- **文档与示例**：`SKILL.md`（Agent 流程、微调、排错、验证）、`DESIGN.md`、`VERIFICATION.md`、`DEFECT_LOG.md`、`CHANGELOG.md`、`templates/`、合成玩具示例 `examples/toy/`（24 行，含 -999 哨兵；**非评测数据**）与 `examples/minimal_example.md`。

## 好效果（本地可复现，不冒充平台分数）
平台对照与白板由组织方固定生成；本提交不声称任何官方测评分数。可核验的本地证据如下：

1. **同输入有无 Skill 对照（合成玩具案例，`examples/toy`）**：直接手算/朴素脚本只给零散结论且无留痕；用本 Skill 一条命令产出 3 个问题的完整结果、3 张有理由的图、清洗日志（识别 1 个 -999）、契约字段 4/4 填充、`quality_checks.passed=true`、`result.status=success`。可复现命令见 `examples/minimal_example.md`。
2. **方法增益（设计层面）**：不只看 p 值，还输出 n、前提检验、效应量+95%CI、两两 Holm、敏感性、回归残差诊断；清洗/分析/图/报告每一步有日志与产物路径，可逐步复算。
3. **失败可定位、可恢复（DEFECT_LOG.md 与 VERIFICATION.md）**：
   - 列名不存在、未知问题类型、回归缺预测变量、空计划、SQL 写操作/多语句/缺表/缺库、空表、单组样本等坏输入均被如实标记（`failed`/`limited`/`partial`），不静默产出假结果；
   - 失败后改计划重跑会重跑受影响段；输入/计划变更会触发 `stale`；
   - 最坏情况（脚本中途失败）仍写出 `result.json`（`status=failed` + limits）与占位报告，便于下游识别与恢复。
4. **效率**：运行零模型请求、单次全链在本地合成示例约 20 秒内完成（依赖已装环境），把 Agent 的推理预算留给"读懂题面与写/改计划"，而不是反复手工调库。合成 toy 上可用 `scripts/gain_report.py baseline/metrics/compare` 复现同一输入下"脚本化朴素做法 vs 本 Skill"的指标对照（仅为诊断性示意，非平台官方分数）。
5. **创新点与可验证证据**：清洗/分析/图表/复核全链确定性脚本 + 报告数字 claim 回账 + 独立 `audit.py` 从清洗表重算 + 清洗行数对账 + 行级 `_row_id`/`data_source` 溯源 + 契约自动映射；每项均可在 `out/verification.json`、`audit_report.md`、`report_claims.json`、`cleaning_audit.json` 中找到对应检查记录。

## 适用条件与限制
- 适用：CSV/TSV/XLSX/XLS/SQLite 的多步骤分析交付（描述/分组/配对/相关/分类关联/OLS/只读 SQL）。
- 限制：不做生存分析、混合模型、时间序列、机器学习建模、非线性回归；图不做多面板排版；中文字体缺失时图内文字可能显示方框（数字与报告不受影响）。做不到的均写入 `limits`，不编造。
- 依赖：Python ≥3.9，`pandas numpy scipy matplotlib openpyxl xlrd`（平台 scientific-python 环境）；SQLite 用标准库。安装与版本说明见 `README.md`。
