# DEFECT_LOG — v1 → v2.0 已修缺陷与本地复现发现

> 每条：现象 → 根因 → 修复（文件）→ 验证。仅记录真正改了行为的问题；纯格式改动不列。

| # | 现象（谁发现的） | 根因 | 修复 | 验证 |
|---|---|---|---|---|
| D1 | `result.json` 里 `output_contract` 字段大多为 `null`，v1 只按字段名补空（v1 官方 66.67 诊断） | 没有把契约字段映射到真实产物 | 新增 `scripts/contract_map.py`：`contract_fields` 支持 dict/list[str]/list[dict]；`resolve` 关键词映射；`apply_contract` 在 analyze 末尾先写一轮、`finalize` 再重算；写 `out/contract_map.json`；映射不到才 null + limits | P1 9/10、P2 7/7、P3 10/11、P4 6/6 填充；不可映射字段 → null + limits + selfcheck warn |
| D2 | 固定案例涉及回归与 SQLite，v1 无对应能力（仅有 5 类问题） | 缺少 `regression` / `sql_query` | `analyze.py` 增 `q_regression`（OLS+诊断+敏感性）与 `q_sql`（只读单条、CSV）；`viz.py` 增回归/条形图；`report.py` 增回归块与 3b 节；`run_pipeline.py` dry-run 校验；`selfcheck.py` 校验 | P2 Q2、P3 Q2/Q3/Q4、P4 Q1 全部 success；N6–N9 拒绝/失败路径 |
| D3 | 混合类型列（含 `-999` 与 `bad`）清洗后 `-999` 仍留在数值里（Q6 min=-999，均值 -20.6） | 该列读入为文本 → 缺失码循环只认字符串缺失码，数值哨兵不匹配；后续只在 analyze 里 `to_numeric` 静默丢弃 `bad` | `clean.py` 新增 1b：文本列 ≥80% 可解析为数字且有非数字 token → 按数值列处理；转数值后再次识别数值哨兵并写 `missing_to_NA`（带 note），非数字 token 写 `coerce_to_numeric{new_na,detail,bad_examples}`；进 `changes` | P3 dirty：`value` n=62, mean 10.9269, SD 1.8347；清洗步骤含 2 条 `missing_to_NA` + `coerce_to_numeric` |
| D4 | pandas 3.1.2 下向整数列写入 NaN/NA 抛 `TypeError: Invalid value 'NA' for dtype 'int64'` | pandas 3 不再隐式 upcast | `clean.py`：数值列先 `astype("float64")` 再写 NaN；字符串列写 `pd.NA` | 全部本地案例在 pandas 3.1.2 下通过 |
| D5 | `report.md` 限制段残留"契约字段 report 未找到对应产物" | `report.py` 在 `finalize` 之前运行，此时 report.md 尚不存在，analyze 阶段的占位 limits 被写进报告 | `report.py` 过滤 `契约字段 ` 前缀的占位项（改为"尚未映射 N 个，见 quality_checks.json"）；`contract_map.apply_contract` 每次重算前清掉旧占位；二次映射保留首次真实来源 | P1/P2/P4 报告限制段不再出现假限制；不可映射字段仍如实出现在 result.json limits 与 selfcheck warn |
| D6 | 阶段失败后旧下游产物仍是 complete，`--resume` 会跳过它们 | 失败分支只在"下游从未跑过"时标 skipped | `run_pipeline.py`：失败时下游 `complete → stale`、未跑过 → `skipped`；`--resume` 重跑非 complete | N12：改坏 plan → analyze failed、visualize/report skipped → 修复后只重跑 clean..report 并 PASS |
| D7 | 换 plan 不加 `--resume` 时，旧 plan 的残图/残表留在 `out/` | 没有清理上一轮派生产物 | 全新运行（非 resume/only）先删除 out 下已知派生产物与 `figures/ clean/ code/ evidence/ query_results/` | P1–P4 重复运行 out 文件与当前 plan 一致（P3 只有 6 图 2 个 SQL CSV） |
| D8 | 问题级失败（如 SQL 报错）时 analyze 阶段仍算 ok，流水线打印 `PIPELINE success` 退出 0 | 只看阶段状态不看 `result.status` | `run_pipeline.py`：全部阶段 complete 但 `result.status != success` → `state.status=partial`（记 reason）、退出码 1、仍执行 finalize 保留已有产物；`finalize` 对 partial 也执行 | N6–N11：`PIPELINE partial` rc=1，报告/clean/evidence 仍生成，selfcheck FAIL |
| D9 | 列名带尾随空格/双空格的 `.xls`（Concrete 原表）：`--dry-run` 对规整列名 PASS，但 analyze 报"列不存在"；align 算出的改名没有实际应用 | dry-run 拿 strip 后的列名集合校验，而清洗表仍保留原列名；align 只写报告不改数据 | `clean.py` 开头按 align 同规则实际重命名并写 `rename_columns{renamed}`；`common.canon/canon_question` 让 analyze/viz 用规范列名查列（原始写法和规范写法都能命中）；dry-run 改为只认规范列名；`make_plan` 输出规范列名 | P4：改名 3 列，PASS；`report.md` 清洗段显示"字段名规整（已应用到清洗表）" |
| D10 | 读 `.xls` 用 sheet_name=None 时出现 `Sheet2/Sheet3` 两张 0×0 空表，且表 key 变成 `file.xls::Sheet1` | 原实现只读第一个 sheet；改为读全部后没过滤空 sheet，且 key 规则按所在 sheet 名 | `common.load_tables` 丢弃 0 行 0 列的空 sheet（全空则回退第一个）；`profile.py/clean.py` 仅在多非空表时用 `rel::sheet` 作 key，单表用文件相对路径 | P4：1 张表 `Concrete_Data.xls` 1030×9；P3 SQLite 仍 `results.db::batches/process` |
| D11 | `make_plan` 在文本含"萼片… sepal_length"时把 `outcome` 选成 `sepal_width`；回归 `xs` 出现重复列；"描述统计各数值变量"被问句过滤丢掉 | 中文别名命中被当普通命中（位置早于显式列名）；`pick_mentioned + num_cols` 未去重；过滤器缺"描述/统计/回归"等词 | `make_plan.py`：显式列名（优先级 0）先于中文别名（优先级 1）；`dict.fromkeys` 去重；扩充问句关键词与中文别名表（水泥/抗压强度/龄期/酒精度/类黄酮/收率……） | P1 草稿 3 问列名正确；P4 文本推断出 3 问（回归/描述/相关，相关选到 `strength` 与 `Age (day)`） |
| D12 | 单个 limited 问题同时出现在"分析失败"和"因数据限制仅部分完成"两条 limits | `failed` 条件用了 `or r.get("error")`，而 limited 结果也带 error | `analyze.py`：limited 不再计入 failed | N10：limits 只有"仅部分完成: Q1" |
| D13 | `figure_coverage` 可 >1（有 SQL 图的案例算成 1.5）；`cleaning_counted_rate` 把"0 处缺失/0 删除"这类带数量的步骤判为未计数 | 覆盖率分母排除了 SQL 题但分子含 SQL 图；计数判断要求数值 >0 | `gain_report.py`：覆盖率 = min(1, 图数/结果数)；留痕计数按是否含计数字段判断（0 也是具体数字） | P1–P4：coverage=1.0、counted_rate=1.0 |
| D14 | 默认 `drop_duplicates=true` 会删掉公开数据里的完全重复行（Concrete 1030→1005、Iris 150→147），可能与"标准口径"不符 | 默认值偏激进 | `clean.py` 与 `make_plan.py`：默认 `drop_duplicates=false`，只写 `duplicates_kept{n_found}`；显式 true 才删，且列数≤3 或重复占比>30% 仍只记录；可给 `dedupe_subset` | P1 150→150（3 重复记录）、P3 1030→1030（25 重复记录）、P4 同；P2 脏表 181→181（3 重复） |
| D15 | 契约字段 `zzz_unrelated_field` 竟映射到 `field_map`（关键词 `field` 太宽）；`dirty_cleaning_log` 与 `data_dictionary` 选中错误候选；"artifacts" 只列 2 个文件 | 关键词过宽/顺序不当；result.artifacts 是早期占位 | `contract_map.resolve`：去裸 `field`；`dictionary/codebook/datadict` 先查 `data_dictionary`；`align` 先查 `field_alignment`；`finalize` 用 out 下实际文件刷新 `result.artifacts` | P1 不可映射字段 null；P3 `dirty_cleaning_log`→`cleaning`、`data_dictionary`→字典列表、`artifacts` 40 个文件 |

## 已知未修 / 有意保留

- `correlation` 结果不带 `df`（Fisher z 近似不算 t 自由度）：`evidence_completeness` 因此不会到 1.0（P1/P2/P4 为 0.95–0.967），这是诚实缺口而非 bug。
- `make_plan` 文本模式只能给列名候选草稿（中文泛指或表内无别名时）；SKILL 明确要求 Agent 对照 profile/字典核对后再把 `draft` 设为 `false`。
- `report.md` 只渲染单图型单问题的文字描述，不做多面板排版；图内中文依赖系统字体。
