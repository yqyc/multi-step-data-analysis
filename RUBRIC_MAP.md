# RUBRIC_MAP — 评分项 → 包内落点 → 证据 → 复核

> 赛题 16 项 100 分：实际效果 40（任务完成度 15 / 结果正确性 15 / 结果完整性 5 / 结果可核验性 5）；使用增益 25（质量增益 15 / 效率增益 5 / 增益可验证性 5）；创新增益 15（新增能力 5 / 方法改进 5 / 创新证据 5）；可靠体验 10（调用与易用性 3 / 运行稳定性 4 / 异常处理 3）；生态贡献 10（文档完整性 3 / 资源可复用性 4 / 分享推广价值 3）；GitHub 公开链接 5。**官方分以平台评测为准；本包数字均为本地复现（`VERIFICATION.md`、`evidence/gain_summary.json`）。**

## 实际效果（40）

| 子项 | 落点（文件/字段） | 包内证据 | 复核命令 / 边界 |
|---|---|---|---|
| 任务完成度 15 | `SKILL.md` 流程表 0–6；`profile.py → make_plan.py → dry-run → run_pipeline.py`（六段+finalize）`→ selfcheck.py`；七种问题类型（`templates/analysis_plan.md`） | 4 个本地案例全部 `PIPELINE success` + `selfcheck PASS`：Iris 3 问、Wine 3 问、Concrete+SQLite 6 问（含 2 SQL）、Concrete `.xls` 3 问；`report.md` 各 3.4–4.6 KB；`out/` 自包含产物 20+ 文件 | `examples/iris_demo` 冷启动：`profile → make_plan → dry-run → run_pipeline → selfcheck` → PASS；平台固定案例由平台用本 Skill 运行 |
| 结果正确性 15 | `analyze.py`：前提检验→选检验（Shapiro/Levene → Student t/Welch t/Mann-Whitney/ANOVA/Welch ANOVA/Kruskal-Wallis）、效应量+CI+Holm+敏感性；`q_regression`（OLS 诊断）；`q_sql`（只读）；`clean.py`（缺失/哨兵/类型不符/重复/其他）；`report.py` 只从 result.json 回填 | P1 Welch ANOVA F=138.91 p<1e-300 η²=0.619；P2 OLS R²=0.6212, F(2,175)=143.47, p=1.30e-37, VIF 3.96, DW 1.09；P3 OLS n=1030 R²=0.4519（cement 0.0697/water -0.2843/age 0.1042 均显著）、Kruskal-Wallis p=6.49e-07；P3 dirty `-999`/`bad`→NA 后 mean 10.9269（修复前 -20.63，见 `DEFECT_LOG.md` D3）；P4 `.xls` 列名规整后 OLS R²=0.3314 | `result.json` 的 `results[]`、`cleaning`、`changes`；`report.md` 数字与之一一对应（`report_numbers_rate=1.0`，selfcheck 逐条 p 回填检查） |
| 结果完整性 5 | `result.json` 契约字段自动映射（`contract_map.py`：清洗表/统计/回归/查询/假设/效应量/CI/图/报告/代码/质量检查/限制/字典/字段映射/流水线/复现/输入快照/耗时/产物/变更/解读/摘要/描述）；`out/` 下 `clean/ code/ evidence/ figures/ query_results/`、`report.md`、`stats.json`、`manifest.json`、`contract_map.json`、`quality_checks.json`、`output/` | P1 9/10、P2 7/7、P3 10/11、P4 6/6 契约自动填充（唯一未填的是故意造的不存在字段 → null+limits+warn）；每例 3–6 张图、8–12 条报告数字、12 个脚本、7 个证据文件 | 打开 `out/contract_map.json` 与 `out/manifest.json`；`evidence/gain_summary.json.cases[].contract` |
| 结果可核验性 5 | `work/pipeline_state.json`（每段状态/原因/耗时）、`run_manifest.json`（输入/plan/脚本 sha256、版本、seed、outputs）、`run_ledger.jsonl`（时间序）；`report_numbers.json`（数字→result.json 路径）；`evidence/` 拷入 `out/evidence/`；`code/*.py` | 每例 6 段 complete + 耗时 7.5–9.6 s；`input_snapshot` 含 sha256；`reproducibility` 含 python/pandas/numpy/scipy 版本与 seed；`timing.stage_duration_s`；`output_contract_fulfilled[].source` | `python3 scripts/gain_report.py metrics --out /app/output --work /app/work`；查看 `out/evidence/run_manifest.json`、`out/report_numbers.json` |

## 使用增益（25）

| 子项 | 落点 | 包内证据 | 复核 / 边界 |
|---|---|---|---|
| 质量增益 15 | `BASELINE_REPORT.md` 同输入同指标基线对照；`gain_report.py compare` 输出 `out/gain.json` + `gain.md`；`evidence/gain_summary.json` | 4 案例：证据完整度 0.30→0.95 / 0.267→0.967 / 0.20→0.967 / 0.0→0.95；前提检验率 0→1；效应量+CI 率 0→1；报告数字可核率 0→1；图覆盖率与 why 率 0→1；证据三件套 0→3 | 基线是**脚本化朴素做法**（无 Skill 路径），不是平台基础 Agent 实测；平台会自行生成白板 |
| 效率增益 5 | `make_plan.py`（计划草稿零模型请求，省去 1–2 轮"读 profile 写 plan"）；`--dry-run`（列名/字段在跑之前拦住）；`--resume` 只补非 complete/stale 段（N12/N13）；`human_fix_items`（人工补证据项） | 人工补项：17→2、25→1、11→2、3→1；P4 基线因未规整列名缺列需人工重写，技能无需；N12 修复 plan 后只重跑 clean..report；N13 只重跑 clean 起 4 段 | 脚本零请求，模型只在"读题/核对计划"消耗；耗时（7.5–9.6 s）仅脚本阶段、不含模型请求 |
| 增益可验证性 5 | `gain_report.py baseline/metrics/compare` 一条命令链；`BASELINE_REPORT.md` 度量定义与复现命令；`evidence/gain_summary.json`（脱敏路径）；`VERIFICATION.md` 声称可对照 | 13 项指标全部由脚本从磁盘产物计算（不手写）；`evidence/gain_summary.json` 含每案例 `gain` 表与逐题数字摘录 | `python3 scripts/gain_report.py baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline` → `metrics` ×2 → `compare`；不需要联网/付费 |

## 创新增益（15）

| 子项 | 落点 | 包内证据 | 复核 / 边界 |
|---|---|---|---|
| 新增能力 5 | `INNOVATION.md` §1：契约字段自动映射、OLS 完整诊断、SQLite 只读 SQL + CSV 证据、类型不符/哨兵/重复的诚实清洗、零请求计划草稿、stale/续跑状态机 | P1–P4 实测（见 `INNOVATION.md` 表最后一列）；`DEFECT_LOG.md` 15 条（含 P3 修复前后均值对比） | 边界：无交互项/稳健 SE；不做跨表实体对齐（跨表用 SQL）；文本草稿需 Agent 核对 |
| 方法改进 5 | 证据三件套 + 回填账本 + 闸门；前提检验驱动选检验 + 敏感性；列名规范化贯通 profile→align→clean→canon_question→dry-run；交付自包含；partial 不放行但保留产物 | `DESIGN.md` §2/§3/§4/§6；N12/N13 续跑/stale；P4 列名规整前后；P2/P3 敏感性 | 单机串行流水线；不做并行/调度 |
| 创新证据 5 | `INNOVATION.md` §3；`VERIFICATION.md`（P1–P5 正例、N1–N14 负例/边界）；`evidence/gain_summary.json`；`DEFECT_LOG.md` | 正例 5 项全 PASS；负例 14 项全部按预期失败/受限/续跑；修复前 -999 mean -20.63 vs 修复后 10.9269 | 本地消融与合成反例，非官方评分 |

## 可靠体验（10）

| 子项 | 落点 | 包内证据 | 复核 / 边界 |
|---|---|---|---|
| 调用与易用性 3 | `SKILL.md`（When to Use / 步骤表 / Common Rationalizations / Red Flags / Verification）；`README.md` 快速开始与产物表；`templates/`；`examples/iris_demo` + `minimal_example.md` | P5 冷启动 5 步跑通 PASS；`make_plan` 草稿可直接起手 | 需要 Python 3.10+ 与 pandas/numpy/scipy/matplotlib；`.xls` 需 xlrd（或 pandas 引擎） |
| 运行稳定性 4 | `profile.py`（编码回退、空表、全工作表）、`clean.py`（pandas 3 兼容：int→float 再写 NaN）、`run_pipeline.py`（清旧产物、异常标 failed+reason、退出码）、`contract_map.py`（try/except 不阻断主流程） | 4 案例多次重跑稳定；P3 含 0×2 空表、GBK 表、SQLite 两表、混合类型脏表仍 PASS；P4 `.xls` 空 Sheet 被忽略 | 未在 Windows 以外的系统实测；极端大表未测（无分块） |
| 异常处理 3 | `clean.py` 缺失码/哨兵/类型不符；`analyze.py` 列不存在/样本不足/零方差/秩不足/常数/除零（VIF 用 0.999999 保护，MSE=0 时 F 置 None）；`q_sql` 写操作/多语句/表不存在/库不存在/多库未指定；编码 GBK/UTF-8/latin-1；`selfcheck.py` 闸门；`--dry-run` 预检 | N1–N11 全部按预期：dry-run 拦住 5 类坏 plan；SQL 4 类坏查询拒绝/失败并使闸门 FAIL；单组 limited；空表 failed；GBK/空表/重复/哨兵均如实记录 | "数据库连接失败/权限不足"在 SQLite 本地文件场景等价于库不存在/只读拒绝（用 `mode=ro`）；不覆盖远程数据库服务 |

## 生态贡献（10）

| 子项 | 落点 | 包内证据 | 复核 / 边界 |
|---|---|---|---|
| 文档完整性 3 | `README.md`（安装依赖、快速开始、产物表、边界）、`SKILL.md`、`DESIGN.md`、`INNOVATION.md`、`BASELINE_REPORT.md`、`VERIFICATION.md`、`DEFECT_LOG.md`、`SUBMISSION.md`、`RUBRIC_MAP.md`、`CHANGELOG.md`、`templates/analysis_plan.md`、`templates/result_schema.md`、`LICENSE.md` | 依赖版本与安装方式（pip install pandas numpy scipy matplotlib xlrd）；数据字典由输入提供；字段字典=profile.json+field_map.json+field_alignment.json；示例输出明确标注示例/摘录 | 打开 README 的"快速开始"按步骤即可复跑 `examples/iris_demo` |
| 资源可复用性 4 | `scripts/` 12 个独立可执行脚本（每个带 `--help` 式 argparse 与 docstring）；`examples/iris_demo`（输入+plan+产物摘录全文本）；`templates/`；`evidence/gain_summary.json` | 全部零模型请求、无硬编码路径（`--input/--work/--out/--case/--plan` 参数化）；列名来自 profile 与 plan，换同结构数据无需改代码（P1↔P4 同一套脚本跑 CSV 与 .xls、P3 跑脏表+SQLite） | 脚本按"单机脚本"设计，未做 pip 打包/CLI 入口；需自行 `PYTHONPATH` 指向已装库的环境 |
| 分享推广价值 3 | `LICENSE.md`（MIT）；`INNOVATION.md`/`DESIGN.md` 给可迁移的方法（契约映射、证据三件套、诚清洗、零请求计划草稿、有无度量）；`SUBMISSION.md` 三块说明 | GitHub 仓库公开；后续可把同一套六段骨架迁到其它数据形态（只换 profile/问题类型） | 不含组织方固定案例或官方答案；本地样例数据来自公开 UCI |

## GitHub（5）

- 仓库：`https://github.com/yqyc/multi-step-data-analysis`（`GITHUB_URL.txt` 第一行；公开、无需登录可打开）
- 仓库根即本提交包（`SKILL.md`、`scripts/`、`templates/`、`examples/`、文档与 `evidence/`）
