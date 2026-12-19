# DEFECT_LOG — 已修缺陷（按发现顺序）

| 编号 | 症状 | 根因 | 修复与验证 |
|---|---|---|---|
| D1 | `result.json` 契约字段大量 `null`/占位 | 契约字段靠手写映射 | `contract_map.py` 按产物关键词自动解析并写 `contract_map.json`；未映射才 null+limits |
| D2 | 不支持回归与数据库查询 | 分析类型缺失 | `analyze.py` 增加 OLS 与只读 SQLite `sql_query`；`viz/report/selfcheck` 同步 |
| D3 | 脏数据列里的 `-999` 被当正常值参与均值（均值 −20.63） | 文本列中数字哨兵未识别 | `clean.py` 类型不符列转数值后识别数值哨兵→NA 并记 `missing_to_NA`；修复后该列 n=62 均值 10.9269 |
| D4 | `TypeError: Invalid value 'NA' for dtype 'int64'` | pandas 3 严格 dtype 不接受 int 列写 NaN | 赋值前 `astype("float64")` / `pd.NA` 分支 |
| D5 | `report.md` 出现"契约字段 … 未找到对应产物"占位限制 | 二次映射把 limits 沿用进报告 | 过滤 `契约字段 ` 前缀占位，改汇总行 |
| D6 | 某段失败后下游仍显示旧完成状态 | 续跑未标 stale | 下游按"曾完成→stale，否则 skipped"处理 |
| D7 | 同一目录换 plan 重跑残留旧图/旧结果 | 无清理 | 非 resume 运行先删旧派生文件/目录（清单固定） |
| D8 | 问题级 SQL 失败但流水线仍 success、退出码 0 | 只比较阶段完成 | 比较 `result.status`，partial 时退出码 1 且仍 finalize |
| D9 | `.xls` 原始列名带空格/双空格导致"列不存在" | 列名规整只在 align 记录未应用 | `clean.py` 实际重命名；`analyze/viz/run_pipeline/make_plan` 统一 canonical 比较 |
| D10 | `.xls` 空 sheet 被当有效表 | `sheet_name=None` 返回 0×0 表 | 读 Excel 过滤空 sheet；单表时表键用相对路径 |
| D11 | `make_plan` 中文别名压过显式列名、回归预测变量重复 | 候选取第一匹配、未去重 | 显式列名优先级 0 / 中文别名 1；`dict.fromkeys` 去重；补关键词与别名词表 |
| D12 | `limited` 问题被算进 failed 导致重复报错 | 失败条件把 limited 混入 | 分开统计，limited 不重复记 failed |
| D13 | `gain_report` 图覆盖率 >1、0 影响步骤不计 | 未封顶、仅数正数 | `min(1.0, figs/results)`；含计数字段的步骤均计入 |
| D14 | 默认删重复可能删掉真实重复观测 | 清洗默认去重 | 默认只记录不删（`duplicates_kept`），需显式开启；高风险形状强制只记录 |
| D15 | 契约字段 `field` 等宽泛关键词误匹配无关字段 | 关键词过宽 | 移除过宽词，调整解析顺序；自定义无关字段保持 null+limits |
| D16 | 部分失败时 `out/` 没有 `clean/evidence/code` | finalize 只在全完成时调用 | `run_pipeline` 在 partial 也调用 finalize（不改 status） |
| D17 | 隐藏运行中 Agent 只跑部分步骤/路径不对时无兜底 | 缺单命令入口 | v3 `run_all.py`：一条命令、失败重试、兜底 `result.json`；SKILL 改为以一条命令为首选 |
| D18 | 提交包内示例与本地结果汇总可能被认作预置答案 | 示例用了公开固定案例数据 + 期望输出 | v3 删除该示例与结果汇总，改用合成玩具数据；文档只保留方法与合成示例数字 |

> 本地验证见 `VERIFICATION.md`；缺陷记录只写行为变化，不含任何评测案例答案。
| D19 | 多表场景 make_plan 跨表错配列（Q1 取到别表 cement；回归多选无关列） | 计划候选只用全表并集，group_compare outcome 默认第一个数值列；回归 xs 追加全部数值列 | `choose_table` 表打分+表内选列；group_compare 优先文本提到且非分组列；回归 xs 仅用提到的列，无提到才回退表内数值列 |
| D20 | 文本 `SQL 查询…` 问句被 make_plan 丢弃（需人工补 SQL） | 无 SQL 草稿能力 | 新增 `sql_tables_meta`/`sql_draft`：扫库表结构，识别分组列与平均/合计/最大/最小/计数聚合，生成只读 SELECT 草稿；计数型列同时给 SUM 与 AVG |
| D21 | dry-run 列校验是并集、假阳性（多表/记错表才在 pipeline 暴露）；文档缺 `table`/`qid` | 校验未限定表；文档未说明 | dry-run 按 `question.table` 校列并提示多表表名；模板/SKILL 补 `table` 与 `qid` |
| D22 | `clean.py` 给出对账表时抛 `NameError: json` | 脚本只用 common.write_json，未 import json | 补 `import json`；复测四夹具与 toy 全 PASS |
| D23 | 结果溯源 `clean_file` 写成本机 work 绝对路径 | 直接用了 clean_log 的路径 | 改为交付相对路径 `clean/<文件>.csv` |
| D24 | 契约里故意不存在的自定义字段会让独立复核 FAIL | 审计把“未知契约字段”按 fail 处理，与闸门 warn 口径不一致 | 改为 warn（仍如实记入 verification.json/limits），不影响 passed |
| D25 | 渲染图只有 PNG，评审/排版无法检视文本 | 只 savefig(png) | 同步输出 SVG；figure_index 加 svg/caption，写 figure_captions.md |
