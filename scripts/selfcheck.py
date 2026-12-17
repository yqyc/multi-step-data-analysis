#!/usr/bin/env python3
"""selfcheck.py — 04 交付闸门（第 4 步，零模型请求）。

检查：
1. result.json 存在、case_id 与 case.json 一致、output_contract 字段齐全
2. 流水线：pipeline_state.json 六段全 complete；run_manifest.json / run_ledger.jsonl 在
3. 每个结果有 qid/type/interpretation；统计类有 p（∈[0,1]）、效应量、CI 下界≤上界
4. 产物：report.md / report_numbers.json / figure_index.json 在，图文件存在
5. 报告回填：每个结论的 p 能在 report.md 中找到（同源可核）

用法：python3 scripts/selfcheck.py --out /app/output --case /input/case.json --work /app/work
"""
import argparse
import json
import math
import os
import sys

STAGES = ["import", "align", "clean", "analyze", "visualize", "report"]


def load(p, d=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


def contract_fields(case):
    raw = case.get("output_contract") or case.get("outputContract") or []
    out = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            out.append((str(k), bool(v) if isinstance(v, bool) else True))
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, str):
                out.append((it, True))
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("key") or it.get("field")
                if nm:
                    out.append((str(nm), bool(it.get("required", True))))
    return out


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
        if name not in r and req:
            problems.append(f"output_contract 字段缺失: {name}")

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
    for x in res:
        qid = x.get("qid")
        if not qid or not x.get("type"):
            problems.append(f"结果缺 qid/type: {qid}")
        if x.get("error"):
            warns.append(f"{qid}: {x['error']}")
            continue
        if not x.get("interpretation"):
            problems.append(f"{qid}: 缺 interpretation")
        t = x.get("type")
        if t in ("group_compare", "correlation", "paired_compare", "categorical_assoc"):
            p = x.get("p_value")
            if p is None:
                problems.append(f"{qid}: 缺 p_value")
            elif not finite(p) or not (0 <= float(p) <= 1):
                problems.append(f"{qid}: p_value 非法 ({p})")
            e = x.get("effect_size") or {}
            if not e.get("name") or e.get("value") is None:
                problems.append(f"{qid}: 缺效应量")
            ci = x.get("ci_95") or (x.get("difference") or {}).get("ci_95") or e.get("ci_95")
            if isinstance(ci, list) and len(ci) == 2 and None not in ci and float(ci[0]) > float(ci[1]):
                problems.append(f"{qid}: CI 下界>上界 {ci}")
        if t == "group_compare" and x.get("groups") and x.get("n") is not None:
            if int(x["n"]) != sum(g.get("n", 0) for g in x["groups"]):
                problems.append(f"{qid}: n 与各组 n 之和不一致")

    if r.get("status") != "success":
        problems.append(f"result.status={r.get('status')}（闸门只放行 success；partial/failed 请修 plan 重跑）")
    if any(x.get("error") for x in res):
        problems.append("存在 error 结果（详见 results[].error）")
    fg = load(os.path.join(args.out, "figure_index.json"), []) or []
    if not fg:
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
    for it in (load(os.path.join(args.out, "figure_index.json"), []) or []):
        fp = it.get("file")
        if fp and not os.path.exists(fp):
            warns.append(f"图文件不存在: {os.path.basename(fp)}")

    # 报告数字回填检查：p 值能在 report.md 找到
    if report:
        for x in res:
            if x.get("error") or x.get("p_value") is None:
                continue
            needle = str(x.get("p_value"))
            if x.get("p_value") == 0:
                continue
            probe = needle[:10]
            if probe not in report:
                problems.append(f"{x.get('qid')}: report.md 中未找到 p={probe}…（数字回填不一致）")

    if problems:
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
