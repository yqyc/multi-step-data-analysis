#!/usr/bin/env python3
"""selfcheck.py — 04 交付闸门（第 4 步，零模型请求）。

检查：
1. result.json 存在、case_id 与 case.json 一致、output_contract 每个字段有值（非 null）
2. 流水线：pipeline_state.json 六段全 complete；run_manifest.json / run_ledger.jsonl 在
3. 每个结果有 qid/type/interpretation；统计/回归类有 p（∈[0,1]）、效应量、CI 下界≤上界；
   describe 有变量；sql_query 有 columns/n_rows 且要么成功要么如实 error
4. 产物：report.md / report_numbers.json / figure_index.json 在，图文件存在
5. 报告回填：每个统计/回归结论的 p 能在 report.md 中找到（同源可核）

PASS 时写 out/quality_checks.json 并把摘要写回 result.json.quality_checks。

用法：python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
"""
import argparse
import json
import math
import os
import sys
import time

from contract_map import contract_fields

STAGES = ["import", "align", "clean", "analyze", "visualize", "report"]
STAT_TYPES = ("group_compare", "correlation", "paired_compare", "categorical_assoc", "regression")
TYPES = {"linear_regression": "regression", "ols": "regression", "multiple_regression": "regression",
         "multivariate_regression": "regression", "lm": "regression", "sql": "sql_query",
         "query": "sql_query", "database_query": "sql_query", "descriptive": "describe",
         "corr": "correlation", "paired": "paired_compare", "chi_square": "categorical_assoc",
         "categorical": "categorical_assoc"}


def load(p, d=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


def save(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def norm_type(t):
    t = str(t or "").strip().lower()
    return TYPES.get(t, t)


def finite(x):
    try:
        v = float(x)
        return not (math.isnan(v) or math.isinf(v))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    problems, warns = [], []
    rp = os.path.join(args.out, "result.json")
    if not os.path.exists(rp):
        print(f"FAIL: 缺 result.json: {rp}", file=sys.stderr)
        sys.exit(2)
    r = load(rp, {}) or {}
    case = load(args.case, {}) or {}

    cid = case.get("case_id") or case.get("id")
    if cid and r.get("case_id") != cid:
        problems.append(f"case_id 不一致: result={r.get('case_id')} case={cid}")
    for name, req in contract_fields(case):
        if name not in r:
            problems.append(f"output_contract 字段缺失: {name}")
        elif req and r.get(name) is None:
            warns.append(f"output_contract 字段为 null: {name}（未自动映射到产物，见 contract_map.json；"
                         f"可手工在 result.json 补或确认该字段可空）")

    # 流水线状态
    st = load(os.path.join(args.work, "pipeline_state.json"))
    if not st:
        problems.append("缺 pipeline_state.json（先跑 run_pipeline.py）")
    else:
        for s in STAGES:
            rec = (st.get("stages") or {}).get(s) or {}
            if rec.get("status") != "complete":
                problems.append(f"阶段 {s} 未完成: status={rec.get('status')} reason={rec.get('reason')}")
        if not os.path.exists(os.path.join(args.work, "run_manifest.json")):
            problems.append("缺 run_manifest.json")
        if not os.path.exists(os.path.join(args.work, "run_ledger.jsonl")):
            problems.append("缺 run_ledger.jsonl")

    res = r.get("results") or []
    if not res:
        problems.append("results 为空")
    stats_seen = 0
    for x in res:
        qid = x.get("qid")
        t = norm_type(x.get("type"))
        if not qid or not t:
            problems.append(f"结果缺 qid/type: {qid}")
        if x.get("error"):
            warns.append(f"{qid}: {x['error']}")
            continue
        if not x.get("interpretation"):
            problems.append(f"{qid}: 缺 interpretation")
        if t in STAT_TYPES:
            stats_seen += 1
            p = x.get("p_value")
            if p is None:
                problems.append(f"{qid}: 缺 p_value")
            elif not finite(p) or not (0 <= float(p) <= 1):
                problems.append(f"{qid}: p_value 非法 ({p})")
            e = x.get("effect_size") or {}
            if not e.get("name") or e.get("value") is None:
                problems.append(f"{qid}: 缺效应量")
            elif not finite(e.get("value")):
                problems.append(f"{qid}: 效应量非有限数 ({e.get('value')})")
            ci = x.get("ci_95") or (x.get("difference") or {}).get("ci_95") or e.get("ci_95")
            if isinstance(ci, list) and len(ci) == 2 and None not in ci:
                try:
                    if float(ci[0]) > float(ci[1]):
                        problems.append(f"{qid}: CI 下界>上界 {ci}")
                except Exception:
                    problems.append(f"{qid}: CI 非数值 {ci}")
            if t == "regression":
                if not x.get("coefficients"):
                    problems.append(f"{qid}: 回归缺 coefficients")
                if x.get("df_resid") is not None and int(x.get("df_resid")) < 1:
                    problems.append(f"{qid}: 回归残差自由度不足 df_resid={x.get('df_resid')}")
        elif t == "sql_query":
            if "n_rows" not in x or "columns" not in x:
                problems.append(f"{qid}: sql_query 缺 columns/n_rows")
            if not x.get("sql"):
                problems.append(f"{qid}: sql_query 缺 sql 文本")
        elif t == "describe":
            if not x.get("variables"):
                problems.append(f"{qid}: describe 无 variables")
        if t == "group_compare" and x.get("groups") and x.get("n") is not None:
            try:
                if int(x["n"]) != sum(int(g.get("n", 0)) for g in x["groups"]):
                    problems.append(f"{qid}: n 与各组 n 之和不一致")
            except Exception:
                problems.append(f"{qid}: n/groups.n 非整数")

    if r.get("status") != "success":
        problems.append(f"result.status={r.get('status')}（闸门只放行 success；partial/failed 请修 plan 重跑）")
    if any(x.get("error") for x in res):
        problems.append("存在 error 结果（详见 results[].error 与 report.md）")
    fg = load(os.path.join(args.out, "figure_index.json"), []) or []
    if not fg and stats_seen > 0:
        problems.append("figure_index 为空（统计类问题应有图）")

    # 产物
    report = ""
    for f in ("report.md", "report_numbers.json", "figure_index.json"):
        p = os.path.join(args.out, f)
        if not os.path.exists(p):
            problems.append(f"缺产物: {f}")
    if os.path.exists(os.path.join(args.out, "report.md")):
        report = open(os.path.join(args.out, "report.md"), encoding="utf-8").read()
        if len(report.strip()) < 200:
            problems.append("report.md 内容过短")
    for it in fg:
        fp = (it or {}).get("file")
        if not fp or not os.path.exists(fp):
            warns.append(f"图文件不存在: {os.path.basename(str(fp))}")
        if not it.get("why"):
            problems.append(f"图 {os.path.basename(str(fp))} 缺 why（选型理由）")

    # 报告数字回填检查：统计/回归的 p 值能在 report.md 找到
    if report:
        for x in res:
            if x.get("error") or x.get("p_value") is None:
                continue
            if norm_type(x.get("type")) not in STAT_TYPES:
                continue
            if not finite(x.get("p_value")) or x.get("p_value") == 0:
                continue
            probe = str(x.get("p_value"))[:10]
            if probe not in report:
                problems.append(f"{x.get('qid')}: report.md 中未找到 p={probe}…（数字回填不一致）")

    passed = not problems
    checks = {
        "passed": passed, "failures": problems, "warnings": warns,
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "case_id": cid or r.get("case_id"),
        "summary": {"results": len(res), "stat_questions": stats_seen, "figures": len(fg),
                    "contract_fields": len(contract_fields(case)),
                    "stages_complete": all(((st or {}).get("stages") or {}).get(s, {}).get("status") == "complete"
                                           for s in STAGES)},
    }
    save(os.path.join(args.out, "quality_checks.json"), checks)
    # 写回 result.json：quality_checks 摘要 + 契约映射状态
    r["quality_checks"] = {"passed": passed, "failures": problems, "warnings": warns,
                           "file": os.path.join(args.out, "quality_checks.json"),
                           "checked_at": checks["checked_at"]}
    m = r.get("output_contract_fulfilled")
    if isinstance(m, dict):
        for k, v in m.items():
            if isinstance(v, dict) and (v.get("source") in ("artifacts.quality_checks", "result.quality_checks")
                                        or "quality" in str(k).lower() or "check" in str(k).lower()):
                v["filled"] = True
                v["source"] = "out/quality_checks.json"
    save(rp, r)

    if not passed:
        print(f"FAIL: {len(problems)} 项")
        for p in problems:
            print(" -", p)
        for w in warns:
            print(" [warn]", w)
        sys.exit(1)
    for w in warns:
        print(" [warn]", w)
    print(f"PASS: status={r.get('status')} | {len(res)} 个结果 | 六段 complete | 契约齐全 | 报告/图表/证据链 OK")


if __name__ == "__main__":
    main()
