# INNOVATION — 创新点、方法改进与可复现证据（v2.0）

对照「创新增益 15 分（新增能力 5 / 方法改进 5 / 创新证据 5）」与「效率增益 5 分」。所有数字来自本地脚本实测（`VERIFICATION.md`、`evidence/gain_summary.json`），不是官方评分。

## 1. 新增能力（5 分）：通用"问答式数据分析"默认不具备、或很难稳定做到的

| 能力 | 常见做法 | 本 Skill 的做法（实现位置） | 本地实测证据 | 边界 |
|---|---|---|---|---|
| **契约字段自动映射到真实产物** | 模型读完题面后手填字段，常缺/编造/只放字符串 | `scripts/contract_map.py`：解析 `dict/list[str]/list[dict]` 三种 `output_contract`；按关键词把字段解析到清洗表/统计结果/回归/查询/假设/效应量/CI/图/图索引/报告/代码/质量检查/限制/字典/字段映射/流水线/复现/输入快照/耗时/产物/变更/解读/摘要等；`finalize` 在全部段后重算并保留首次真实来源；输出 `out/contract_map.json`；未映射才 `null` + `limits` | P1 9/10、P2 7/7、P3 10/11、P4 6/6 自动填充；故意造的 `unknown_custom_field`/`zzz_unrelated_field` 如实 null + limits + selfcheck warn | 只能映射到本 Skill 真实产出的类别；不能凭空生成题面自创格式的产物 |
| **OLS 回归（一元/多元）+ 完整诊断** | 只报 R²/系数或只给 `sklearn` 一行，缺 CI/VIF/残差诊断/敏感性 | `analyze.q_regression`：`lstsq` + 解析 SE/t/p/95%CI/标准化 β、F 检验与 p、R²/调整 R²、RMSE/MAE、VIF（k≥2）、Durbin-Watson、残差 Shapiro、仅显著变量重拟合敏感性；n<k+3、零方差、秩不足 → `limited`；`viz` 画一元拟合线 / 多元预测-实测图；`report` 输出系数表 | P2：R²=0.6212, adj 0.6168, F(2,175)=143.47, p=1.30e-37, 系数 CI 全报, VIF 3.96, DW 1.0927, 敏感性 R²=0.6197；P3：n=1030, R²=0.4519, F(3,1026)=281.93, VIF≤1.10；P4：R²=0.3314, p=1.68e-90 | 线性 OLS（含截距）为主；不做交互项/多项式/稳健标准误/广义线性模型（写 `limits`） |
| **SQLite 只读 SQL 查询 + 证据落盘** | 让模型写 SQL 直接跑，可能写操作、多语句、报错即弃；结果只留在对话里 | `analyze.q_sql`：只允许单条 `SELECT/WITH/PRAGMA/EXPLAIN`；拒绝 `;` 多语句与写关键字；`mode=ro` URI 只读打开；支持按文件名/子串选库（多库必须指定）；结果写 `result.results[]`（列/行数/前 100 行/SQL/库名）、`query_results.json`、`out/query_results/<QID>.csv`（前 5000 行）、报告 3b 节；有数值列自动条形图 | P3：聚合查询 2 行（L1 mean_yield 88.2/defects 9；L2 92.1/3）+ JOIN 4 行，CSV 落盘；N6 写操作拒绝、N7 多语句拒绝、N8 表不存在、N9 库不存在全部如实失败并使闸门 FAIL | 只读查询；不把 JOIN 结果回灌成后续统计表（需要时另列问题并如实说明） |
| **类型不符/哨兵/重复的诚实清洗** | 哨兵 `-999` 被当数值算进均值；文本数字混排静默丢行；重复行一律删掉 | `clean.py`：文本列 ≥80% 可解析为数字且含非数字 token → 按数值列处理；转数值后再识别数值哨兵（`-999/-9999/-99999`）与坏 token，二者分别写入 `missing_to_NA`（带 note）与 `coerce_to_numeric{new_na,detail,bad_examples}`；重复行默认只记录（`duplicates_kept{n_found}`）不删；列名规整实际应用到清洗表并写 `rename_columns` | P3 dirty：`-999` 2 处 + `bad` 1 处 → NA，value n=62 mean 10.9269 SD 1.8347（修复前 mean -20.63 SD 177.1）；Concrete 1030 行保留 25 条重复记录；Iris 保留 3 条；P4 改名 3 列后正常分析 | 不做智能插补/自动合并近似重复；所有删除/填补都必须显式声明 |
| **零请求计划草稿** | 模型逐字读 profile 手写 plan，至少 1–2 轮请求且易把列名写错 | `make_plan.py`：读 `case.json` 结构化问题 / 任务文本 / 短 `task.md` / profile 默认；按标点切问句、关键词判七种类型、显式列名优先 + 中文别名（水泥/抗压强度/龄期/酒精度/类黄酮/收率/萼片/花瓣……）、多表时按列选表；输出 `draft:true` + `notes` | P1 文本模式 3 问列名全对（group_compare sepal_length/species、correlation petal_length/petal_width、describe 4 列）；P4 文本推断 3 问含回归与"强度×龄期"相关；P2/P3 结构化问题 3/6 问原样落地 | 草稿仍要 Agent 核对（`draft:false`）；泛指中文或别名缺失时只能给候选 |
| **流水线状态机 + stale/续跑** | 步骤失败只能重来；改了 plan/输入后不知道哪些产物过期 | `run_pipeline.py`：`--dry-run` 预检（规范列名存在/SQL 有库/字段齐）；`--resume` 对 plan/输入 sha256 变化标 `stale(input_changed/plan_changed)` 并重跑；阶段失败 `failed+reason`，下游 `skipped`（未跑）或 `stale`（旧产物不可信）；问题级失败 → `PIPELINE partial` + 退出码 1 但仍交付已有产物 | N12：中途改坏 plan → analyze failed，下游 skipped；修复后只重跑 clean..report 并 PASS；N13：改 alpha → `stale_reason=plan_changed`，跳过 import/align 重跑其余 | 串行本机流水线，不做并行/分布式调度 |

## 2. 方法改进（5 分）：不是"把几个统计包一层"

- **证据三件套 + 数字回填账本 + 闸门**：`pipeline_state.json`（状态/原因/耗时）、`run_manifest.json`（输入/plan/脚本 sha256、版本、seed、outputs）、`run_ledger.jsonl`（时间序审计轨）；`report_numbers.json` 把报告数字回链到 `result.json:results[qid].field`；`selfcheck.py` 逐条检查 p 回填、效应量/CI 合法、n=各组 n 之和、回归有系数与 `df_resid≥1`、图有 `why`、契约字段有产物。
- **前提检验驱动选检验 + 敏感性**：Shapiro-Wilk + Levene(center=median) 决定 Student t/Welch t/Mann-Whitney 或 ANOVA/Welch ANOVA/Kruskal-Wallis，每条附"换相反家族检验"的敏感性；效应量家族阈值 + bootstrap CI（seed 固定）可复现。
- **列名规范化贯通**：profile 呈现原始列名 → align 计算规整名 → clean 实际改名 → `canon_question` 让原始写法/规范写法都能命中 → dry-run 只认规范名，消除"预检 PASS、运行缺列"的假通过（P4 的 `.xls` 就是实例）。
- **交付自包含**：`finalize` 把清洗表、脚本、证据文件复制到 `out/clean`、`out/code`、`out/evidence`，写 `manifest.json` + `contract_map.json`，评审无需进入 `/app/work` 也能核对。
- **诚实闸门语义**：partial 不放行；分析问题失败不让整条流水线假装 success；但 partial 仍执行 finalize 保留已有产物（"Save honest partial deliverables early"）。
- **可复现的有无度量**：`gain_report.py` 的 baseline/metrics/compare 用同一套指标从磁盘产物计算，且明确声明基线是脚本化朴素做法而非平台 Agent 实测。

## 3. 创新证据（5 分）：正例、反例与消融

- **消融对照（有/无本 Skill 的同一输入）**：4 个本地案例 13 项指标全部同向改善（`evidence/gain_summary.json.gain`；`BASELINE_REPORT.md` §2）。例：P3 证据完整度 0.20→0.967、清洗留痕 0→20 步、报告回填 0→12 条且可核率 1.0、证据三件套 0→3、契约字段 0→10、人工补项 11→2；P4 朴素基线因未规整列名直接"缺列"（0.0），技能 0.95 且回归/相关全部算出。
- **反例（闸门拦截）**：N1–N5 五类坏 plan 被 `--dry-run` 拦住（列不存在/未知类型/空问题/回归缺 xs/plan 非法）；N6–N9 四类坏 SQL（写操作/多语句/表不存在/库不存在）被拒绝或如实失败并使 `selfcheck` FAIL；N10 单组 → limited；N11 空表 → failed；N12 中途失败 → 下游 skipped、可续跑。
- **边界证据**：`DEFECT_LOG.md` 15 条缺陷逐条给出"修复前现象（如 P3 的 -999 导致 mean -20.63、SD 177.1）→ 根因 → 修复 → 修复后实测（n=62, mean 10.9269, SD 1.8347）"。
- **可复核路径**：`VERIFICATION.md` 第 3 节命令；`evidence/gain_summary.json` 机读；`examples/iris_demo/` 可用包内文件冷启动复跑。
