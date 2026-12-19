# examples/iris_demo — 最小调用示例（示例，不是正式案例答案）

公开 UCI Iris（bezdek 150 行，4 个形态测量 + species）上的本地演示。全部为文本文件，可直接复跑。

| 文件 | 说明 |
|---|---|
| `input/iris.csv` | 150 行输入（sepal_length, sepal_width, petal_length, petal_width, species） |
| `input/dictionary.md` | 数据字典（单位 cm；species 取值） |
| `input/case.json` | 示例任务：中文任务文本 + `output_contract`（dict 形态；`unknown_custom_field` 故意不存在，用来演示"映射不到 → null + limits + warn"） |
| `work_analysis_plan.json` | `make_plan.py` 草稿核对后的计划（`draft:false`；默认清洗：重复只记录不删、IQR 只标记） |
| `expected_result_excerpt.json` | 本机真实运行的产物摘录（路径脱敏为 `/app/output`、`/app/work`、`/input`） |
| `expected_report_excerpt.md` | `report.md` 前 ~2.6KB 摘录（脱敏） |

## 复跑（在解压后的包根目录）

```bash
mkdir -p /tmp/w /tmp/o
python3 scripts/profile.py --input examples/iris_demo/input --out /tmp/w/profile.json
cp examples/iris_demo/work_analysis_plan.json /tmp/w/analysis_plan.json   # 或跑 make_plan.py 再改 draft:false
python3 scripts/run_pipeline.py --plan /tmp/w/analysis_plan.json --input examples/iris_demo/input --work /tmp/w --out /tmp/o --case examples/iris_demo/input/case.json --dry-run
python3 scripts/run_pipeline.py --plan /tmp/w/analysis_plan.json --input examples/iris_demo/input --work /tmp/w --out /tmp/o --case examples/iris_demo/input/case.json
python3 scripts/selfcheck.py --out /tmp/o --case examples/iris_demo/input/case.json --work /tmp/w
```

期望：`DRY-RUN PASS` → `PIPELINE success` → `PASS`（1 条预期 warn：`unknown_custom_field` 为 null）。
本机实测（Python 3.13.14 / pandas 3.1.2 / numpy 2.5.5 / scipy 1.18.1，seed 20261215）：
Q1 Welch ANOVA F=138.9083 df=[2,92.21] p<1e-300 η²=0.6187 [0.5383,0.6986]；Q2 Spearman ρ=0.936 [0.9125,0.9501] p=5.38e-69；Q3 describe 4 列；150→150 行（重复 3 行只记录）；3 图；9/10 契约字段自动映射。
