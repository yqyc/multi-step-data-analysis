# DESIGN — 04 多步骤数据分析编排（v2.0）：为什么这样设计

## 1. 这道题在看什么

评分表主线（16 项，见 `RUBRIC_MAP.md`）：
- **实际效果 40**：五段（导入/清洗/分析/可视化/报告）是否真的在同一环境里串通；数值、统计口径与图是否算对、处理规则与实际执行一致；题目要求的字段、检查点与产物是否覆盖；证据链是否能重跑到结论。
- **使用增益 25**：相同输入下相比基础 Agent 的质量/效率增益，以及"增益本身可验证"。
- **创新增益 15**：新增能力、方法改进、创新证据。
- **可靠体验 10**：调用与易用性、运行稳定性、异常处理（空表、列缺失、类型不符、除零、编码错误、数据库连接失败、权限不足）。
- **生态贡献 10**：文档完整性、资源可复用性、分享推广价值；**GitHub 5**。

所以这题不是"再多算一个统计量"，而是**把整条链做成可审计、可停可续、数字可回算的流水线**。
v1（金标 66.67 分）只覆盖了前五种问题类型、生成文件少、契约字段只补 null；v2 补的是：
(1) 契约字段真实映射到产物并记录来源；(2) 回归与只读 SQL（固定案例里明确有 Concrete 回归与 SQLite 数据库）；
(3) 零请求计划草稿 `make_plan.py`；(4) 可复现的有无对比度量 `gain_report.py`；
(5) 清洗对"类型不符/哨兵/重复"更诚实且默认不静默删数据；(6) 产物自包含（`clean/ code/ evidence/` 进 out）。

## 2. 六段 + finalize + 三种证据文件

| 段 | 读 | 写 | 作用 |
|---|---|---|---|
| import | `/input` | `work/profile.json` + `work/field_map.json` | 先看清列/类型/缺失（含哨兵）/重复/候选分组列/字典；CSV/TSV/XLSX/XLS/SQLite 全部工作表读取，GBK/UTF-8 自动回退 |
| align | profile + 字典 | `work/field_alignment.json`（并实际应用到清洗表） | 列名去首尾空白、双空格合一；从字典抽单位；字典覆盖情况 |
| clean | plan + input | `work/clean/*.csv` + `work/clean_log.json` | 每步影响数量可查：缺失码/哨兵→NA、类型不符列→数值并记 NA、重复（默认只记不删）、IQR 标记、单位换算 |
| analyze | plan + clean + `/input`（SQL 用的 .sqlite/.db） | `out/result.json` + `out/stats.json` + `out/query_results/` | 七类问题：前提检验→选检验→效应量→95%CI→Holm→敏感性；OLS 回归；只读 SQL |
| visualize | result + clean | `out/figures/*.png` + `out/figure_index.json` | 图型 + 理由（箱线/散点/直方/分类条形/配对箱线/回归拟合/预测-实测/SQL 条形） |
| report | 全部 | `out/report.md` + `out/report_numbers.json` | 正文数字全部来自 result.json；账本可回查 |
| finalize | 全部 | `out/clean/ code/ evidence/` + `out/contract_map.json` + `out/manifest.json`；刷新 result 契约字段与产物清单 | 交付自包含；`all_complete`（含 `partial`）都会执行，保证"早点留下诚实产物" |

**证据三件套**（对应"可复算"）：
- `pipeline_state.json`：每段 `status`（complete / failed / skipped / stale）+ `reason` + `summary` + `duration_s`；`analyze` 跑完但有问题失败时 `status=partial` 且整条流水线状态为 `partial`（退出码 1，闸门不放行）
- `run_manifest.json`：每段 `script` / 输入文件 sha256 / `plan_sha256` / `scripts_sha256` / `versions` / `outputs` / `seed` / `params`
- `run_ledger.jsonl`：每段一行（ts / stage / action / status / reason）——时间顺序的审计轨

## 3. 状态机（借 Snakemake 语义，用轻量脚本实现）

- `--dry-run`：先预检（plan 合法、问题字段齐、**规范列名**存在、有 SQL 问题必须有 .sqlite/.db）→ PASS 才执行；不做任何写操作
- 全新运行（不带 `--resume/--only`）：先清掉 out 下旧的派生产物，避免旧 plan 的残图/残表混进交付
- `--resume`：只补跑非 complete 的阶段；输入文件或 plan 的 sha256 变了 → 从受影响段起标 `stale`（`input_changed` / `plan_changed`）并重跑
- 某段失败：记 `failed` + `reason`（stderr 末 200 字），下游标 `skipped`（从未跑过）或 `stale`（旧产物已不可信）；退出码 1；修 plan 后 `--resume` 从该段继续
- `--only STAGE`：单段调试；`--force`：强制重跑
- 问题级失败（SQL 报错/列不存在/样本不足）：该问题 `error` + `status=failed|limited`；`result.status=partial`；流水线仍生成已有报告与图，但退出码 1、`selfcheck` FAIL（"partial 不放行"）

## 4. 统计规范（脚本强制，同 02 但扩展到回归）

- 两组：Shapiro-Wilk（每组）+ Levene(center=median) → Student t（齐）/ Welch t（不齐）/ Mann-Whitney（非正态）
- 多组：ANOVA / Welch ANOVA / Kruskal-Wallis；事后两两 + Holm
- 效应量：Cohen d / Hedges g / rank-biserial r / eta² / omega² / ε² / Cramér's V + 大小阈值；95% CI（均值差解析；效应量与相关系数 bootstrap，seed 固定）
- 每条结论附 `sensitivity`（换相反家族检验后 p 与结论是否一致）
- 相关：正态 → Pearson + Fisher z CI；否则 Spearman + bootstrap CI
- 分类：卡方 + Cramér's V + 期望频数<5 提示（2×2 附 Fisher）
- **回归（新增）**：OLS 多元/一元，`lstsq` 求解 → F 检验、R²/调整 R²、RMSE/MAE、系数 b/SE/t/p/95%CI/标准化 β、VIF（k≥2）、Durbin-Watson、残差 Shapiro；仅显著变量重拟合的敏感性；n<k+3、y 零方差、设计矩阵秩不足 → `limited`（不硬报）；解读里注明"条件关联不等于因果"
- **SQL（新增）**：只允许单条 `SELECT/WITH/PRAGMA/EXPLAIN`，拒绝 `;` 多语句与写操作关键字；`mode=ro` 只读打开（URI）；结果写入 `result.results[]`（列/行数/前 100 行/SQL/库名）、`query_results.json` 与完整 CSV（前 5000 行）；自动出条形图（有数值列时）
- 报告回填：`selfcheck` 检查每个统计/回归问题的 `p_value` 字符串前 10 位能在 `report.md` 找到（同源）

## 5. 清洗的口径（避免"静默丢数据"）

- 缺失：字符串缺失码（`"" NA N/A na null NULL None NaN - ? missing` 等）与数值哨兵（`-999 -9999 -99999`）→ NA；**先数值后哨兵的顺序**：文本列若 ≥80% 可解析为数字且混有非数字 token（类型不符），先转数值，再识别数值哨兵与无法解析 token，二者都计入 `missing_to_NA` / `coerce_to_numeric` 并留痕
- 重复：默认 `drop_duplicates=false` → 只写 `duplicates_kept{n_found}`，不删（公开数据里完全重复行常是真实重复观测，如 Concrete 25 行）；显式 `true` 才删，但列数≤3 或重复占比>30% 仍只记录；可给 `dedupe_subset`
- 异常：IQR（k 可配）默认 `flag` 只标记；`remove` 才删并记数；`none` 关闭
- 缺失处理：默认 `keep`（分析时成对剔除）；`drop_rows` / `impute_median` / `impute_mean` 必须显式声明并记数
- 列名规整：`strip` + 双空格合一，实际应用到清洗表（解决 `Concrete_Data.xls` 这类列名带尾随/双空格的输入），并写入 `rename_columns` 步骤；plan 中写原始名或规范名都能命中（`canon_question`）
- 编码：CSV 依次尝试 `utf-8-sig → utf-8 → gbk → latin-1`；空表（0 行）照常走完并如实在报告里显示 0 行

## 6. `output_contract` 映射（v2 新增）

- `case.json` 的 `output_contract` 支持 `dict`（键=字段，值 bool 表必填）、`list[str]`、`list[dict]`（`name|key|field`，`required`）
- `contract_map.resolve()` 按关键词把字段名映射到真实产物：清洗/清洗日志/统计结果/回归/查询/假设/效应量/CI/图/图索引/报告/代码/质量检查/限制/不确定性/字段字典/字段映射/对齐/流水线/复现/输入快照/耗时/产物/变更/解读/摘要/描述统计/结果/表/数据；
- `apply_contract` 在 `analyze` 结束时先写一轮（保证即使中途失败 result.json 也有契约字段），`finalize` 在所有段完成后重算（此时 report/figures/quality 已生成），并保留第一次真实来源；映射不到才 `null` 且在 `limits` 记 "契约字段 X 未找到对应产物，已置 null"（`selfcheck` 给 warning）
- `out/contract_map.json` 是独立可复核文件：`{字段: {required, filled, source}}`

## 7. 零请求计划草稿 `make_plan.py`

- 输入来源优先级：`case.json` 的 `questions|analysis_questions|analysisQuestions|tasks|question_list`（结构化）→ `case.json` 的 `prompt|task|question|instruction|request|brief|objective` 文本 → 短 `task.md`（≤2500 字符）→ profile 默认问题集（describe + 2 个分组比较 + top-2 相关）
- 文本模式：按标点/换行切句并过滤问句；关键词推断七种类型；列名优先匹配显式英文列名，其次中文别名（水泥→cement、抗压强度→strength、养护龄期→age、萼片→sepal、花瓣→petal……）；多表时按"列都在哪张表"选 `table`
- 草稿带 `"draft": true` 与 `notes`；Agent 必须核对后再设 `false`（`selfcheck` 不强制 draft=false，但 SKILL 流程要求核对，避免盲信草稿）
- 价值：把"读懂题面 → 写 JSON plan"的模型请求压到 0（原流程至少 1–2 轮），且列名与 profile 对齐，减少 dry-run 往返

## 8. 有无对比度量 `gain_report.py`

- `baseline`：脚本化"无 Skill 朴素做法"——直接读表、直接 t 检验/ANOVA/Pearson/OLS，无列名规整、无清洗留痕、无前提检验、无效应量/CI、无图、无报告回填账本、无证据三件套、无契约映射；输出 `status=partial`
- `metrics`：从磁盘产物算 13 个指标（证据完整度、前提检验率、效应量&CI 率、清洗留痕步数与带数量比例、报告数字账本条数与可核率、图覆盖率与 why 率、证据三件套存在数、契约字段填充数、仍需人工补项数、阶段总耗时）
- `compare`：同输入、同 plan、同度量脚本并排表 + 复现命令
- **诚实边界**：基线是脚本化朴素做法，不是平台基础 Agent 的实测；平台会自行生成白板对照。`BASELINE_REPORT.md` 与 `evidence/gain_summary.json` 都写明这一点。

## 9. 参考过的开源做法（只借结构与清单，不抄代码）

- **addyosmani/agent-skills**（MIT）：SKILL.md 骨架 = When to Use / 流程表 / Common Rationalizations / Red Flags / Verification；"脚本优先于内联代码"
- **Technion-Kishony-lab/data-to-paper**（MIT）：每个数字可回链到生成它的代码/步骤（我们的 `report_numbers.json` + `run_manifest.json`）
- **Ten Simple Rules for Reproducible Computational Research**（CC BY）：版本、seed、中间产物、分层输出
- **SAMPL 统计报告清单**：n、效应量、95%CI、精确 p、前提检验、多重比较校正、缺失/离群处理
- **Snakemake**（MIT）：`--dry-run` / incomplete / `--rerun-incomplete` / summary 状态列语义（仅借概念）
- **W3C PROV**：entity/activity/agent 的最小字段（path+sha256+rows / step+script+params / versions）

## 10. 已知边界与诚实声明

- 不覆盖：生存分析、混合模型、时间序列、机器学习、多重插补、加权/复杂抽样、非线性回归、跨表实体对齐（跨表用 SQL）；
- 前提检验只覆盖 Shapiro-Wilk / Levene(median) / 残差 Shapiro / VIF / DW；不是完整统计咨询；
- 文本任务里如果题目用中文泛指列（没有写列名也没有可映射别名），`make_plan` 只能给候选草稿 → 需要 Agent 读字典/看 profile 后修正；
- 图是单图型对单问题；不做交互图/多面板；
- 报告数字与 result.json 同源，但若模型手改 `report.md`，`selfcheck` 的 p 回填检查会 FAIL（这是设计目标）；
- 依赖 scientific-python + matplotlib；缺库时对应段 `failed` 并在 `pipeline_state.json` 写 `reason`（不静默跳过）。
