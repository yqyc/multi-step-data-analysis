# VERIFICATION — 本地验证矩阵（v2.0，本地结果，非官方分数）

所有测试都在工作区 `_qa/` 下本地执行（**不进入提交包**），使用提交包同款脚本；Python 3.13.14 / pandas 3.1.2 / numpy 2.5.5 / scipy 1.18.1 / matplotlib 3.11.2 / xlrd 2.0.2，seed 20261215。数据集：公开 UCI Iris（bezdek 150 行）、Wine（178 行）与 Concrete（1030 行 `.xls`/`.csv`）及其上构造的脏表/空表/GBK 表/SQLite 两表。**这些是本地自测样例，不是组织方固定案例，也不冒充官方评测环境。**

## 1. 正向矩阵（`selfcheck` PASS）

| # | 案例 | 输入要点 | 问题 | 闸门 | 关键数字（实测） |
|---|---|---|---|---|---|
| P1 | Iris（150×5） | CSV + 字典 + 中文任务文本；`make_plan` 文本模式推断 | group_compare / correlation / describe | PASS（1 warn：故意造的 `unknown_custom_field` 无产物） | Welch ANOVA F=138.9083, df=[2, 92.21], p<1e-300, η²=0.6187 [0.5383, 0.6986], n=150；Spearman ρ=0.936 [0.9125, 0.9501], p=5.38e-69；describe 4 列；150→150 行（重复 3 行只记录不删）；3 图（box/scatter/hist） |
| P2 | Wine（178 + 181 脏表） | 干净表 + 含 `-999`/备注 `NA`/3 重复行的脏表 + 字典 + `list[str]` 契约 + 结构化 3 问 | group_compare / regression（多元）/ correlation | PASS（0 warn，7/7 契约） | ANOVA F=135.0776, df=[2,175], p=3.32e-36, η²=0.6069 [0.528, 0.6857]；OLS R²=0.6212, adj 0.6168, F(2,175)=143.4682, p=1.30e-37；flavanoids b=0.5124 SE 0.0658 p=5.82e-13 CI[0.3825, 0.6423]；total_phenols b=0.087 p=0.4085 CI[-0.1203, 0.2943]；VIF 3.96/3.96；DW 1.0927；残差 Shapiro p=0.0951；敏感性 R²=0.6197；Spearman ρ=0.6354 [0.5301, 0.7091]；脏表缺失→NA 3（malic_acid/ash/notes 各 1）、重复 3 只记录；3 图（box/pred_vs_actual/scatter） |
| P3 | Concrete + 脏表 + 空表 + GBK + SQLite 两表（`list[dict]` 11 字段） | 6 张表（含 0×2 空表、GBK 编码中文表、`results.db::batches/process`）；混合类型列（-999、`bad`、缺失、5 重复）；2 条 SQL（聚合 + JOIN）；故意 1 个不可映射契约字段 | group_compare / regression / 2×sql_query / correlation / describe | PASS（1 warn：`zzz_unrelated_field` → null + limits；10/11 契约填充） | 清洗 dirty：缺失 1（group）+ 转换后哨兵 2（value -999→NA）+ 非数字 token 1（`bad`→NA）+ 重复 5 只记录；value 描述 n=62, mean 10.9269, SD 1.8347；Kruskal-Wallis p=6.49e-07, ε²=0.4568 [0.2994, 0.6207]（A 21 / B 22 / C 18）；OLS n=1030, R²=0.4519, adj 0.4503, F(3,1026)=281.9338, p=1.93e-133，cement 0.0697 / water -0.2843 / age 0.1042 均 p<1e-45，VIF≤1.10；SQL 聚合 2 行（L1 mean_yield 88.2, defects 9；L2 92.1, 3）、JOIN 4 行 → `query_results/Q3.csv,Q4.csv`；Pearson r=-0.9891 [−0.9998, −0.567], p=0.0109；6 图（box/pred_vs_actual/2 bar/scatter/hist） |
| P4 | Concrete 原始 `.xls`（1030×9） | 列名带尾随/双空格与 `m^3`/`MPa` 符号；中文任务文本推断 3 问（回归/描述/相关）；修 plan 为 cement+age 回归 | regression / describe / correlation | PASS（0 warn，6/6 契约） | 对齐改名 3 列并实际应用于清洗表；重复 25 行只记录；OLS R²=0.3314, F(2,1027)=254.5102, p=1.68e-90；Spearman ρ=0.596 [0.5543, 0.6338], p=4.47e-100；describe 6 列（Cement mean 281.1656 SD 104.5071 等）；3 图 |
| P5 | 冷启动示例（包内 `examples/iris_demo/input`） | 仅用包内文件与脚本，在全新临时目录按 SKILL 步骤跑 | 3 问 | PASS（同 P1） | 与 P1 数字一致；确认包自包含、无本机路径依赖 |

产物计数（P1–P4）：`out/` 下每例含 `result.json / report.md / report_numbers.json / stats.json / figure_index.json / figures/*.png / clean/*.csv / code/*.py(12) / evidence/*(7) / contract_map.json / manifest.json / quality_checks.json / query_results.json`，P3 另有 `query_results/*.csv`；`report_numbers.json` 每例 8–12 条，全部能在 `report.md` 中找到（`report_numbers_rate=1.0`）。

## 2. 负向与边界矩阵（全部按预期拦住/如实失败）

| # | 场景 | 构造 | 预期 | 实测 |
|---|---|---|---|---|
| N1 | plan 列不存在 | `outcome=not_a_col` | dry-run FAIL | `DRY-RUN FAIL: Q1: 列不存在: not_a_col`，rc=1 |
| N2 | 未知问题类型 | `type=quantum_teleport` | dry-run FAIL | `未知 type quantum_teleport`，rc=1 |
| N3 | 空问题列表 | `questions: []` | dry-run FAIL | `plan.questions 为空`，rc=1 |
| N4 | 回归缺预测变量 | 只有 `y` | dry-run FAIL | `缺字段 xs/x（预测变量）`，rc=1 |
| N5 | plan 缺失/非法 JSON | `nope/plan.json` | dry-run FAIL | `plan 缺失或非法 JSON`，rc=1 |
| N6 | SQL 写操作 | `DELETE FROM tbl` / `DROP TABLE tbl` | 拒绝 | 两问均 `sql 只允许 SELECT/WITH/PRAGMA/EXPLAIN 只读查询`；pipeline rc=1；`selfcheck FAIL`（partial + error） |
| N7 | SQL 多语句 | `SELECT ...; SELECT 1` | 拒绝 | `sql 只允许单条只读查询（检测到多个语句）`；同样 partial/FAIL |
| N8 | SQL 表不存在 | `SELECT * FROM no_such_table` | 如实失败 | `OperationalError: no such table: no_such_table`；partial/FAIL；报告 3b 节记录错误 |
| N9 | SQL 数据库不存在 | `database: nope.db` | 如实失败 | `找不到数据库: nope.db（input 里有: ['t.db']）`；partial/FAIL |
| N10 | 仅 1 组 | 分组列只有 A | limited | `有效分组不足 2 组，无法做组间比较`；status=limited → pipeline partial（rc=1）；limits 只列"仅部分完成"不再误报"分析失败" |
| N11 | 空表描述统计 | 只有表头 0 行 CSV，describe `x,y` 非数值列 | failed | `describe: 指定/自动的数值列都不存在或全为空`；pipeline partial（仍交付 clean/report/evidence） |
| N12 | 阶段失败 + 续跑 | 运行到一半把 plan 改坏 → `--resume` → 修复后 `--resume` | 失败定位 + 只补必要段 | 第一次：`[FAIL] analyze: analyze.py rc=2 ...`，下游标 `skipped`，rc=1；修复后：`[skip] import/align`，重跑 clean→report，`PIPELINE success`，`selfcheck PASS` |
| N13 | plan 改变 → stale | 改 `alpha` 后 `--resume` | 受影响的 clean 起重跑 | `stale_reason=plan_changed`，`[skip] import, align`，clean/analyze/visualize/report 重跑，成功 |
| N14 | 混合类型/哨兵/GBK/空表/Sheet2-3 | P3/P4 输入本身 | 不静默改数据、不留空崩 | `-999`→NA 计入 `missing_to_NA`（转换后）；`bad`→NA 计入 `coerce_to_numeric`；GBK 表正常读 5 行；空表 0→0 不崩；`.xls` 只保留非空 Sheet1，空 Sheet2/3 被忽略 |

（N1–N11 用 `_qa/neg/` 下的小合成目录复现；N12–N13 在 Iris 运行目录上复现。）

## 3. 复现命令

```bash
# 任一正向案例（以 P1 为例；PATH 指向装了 pandas/numpy/scipy/matplotlib 的 python）
python3 scripts/profile.py --input /input --out /app/work/profile.json
python3 scripts/make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json
# （对照 profile/字典核对，把 draft 改 false）
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json --dry-run
python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output --case /input/case.json
python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
# 有无对比
python3 scripts/gain_report.py baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline
python3 scripts/gain_report.py metrics --out /app/work/baseline --work /app/work/baseline -o /app/work/gain_baseline.json
python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/work/gain_skill.json
python3 scripts/gain_report.py compare /app/work/gain_baseline.json /app/work/gain_skill.json -o /app/output/gain.json --md /app/output/gain.md
```
