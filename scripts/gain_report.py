#!/usr/bin/env python3
"""gain_report.py — 有无对比：无 Skill 朴素基线 vs 本 Skill（同输入、同指标、同脚本）。

子命令：
  baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline
      用朴素做法（只读表、直接算均值/t 检验/p 相关/R²，无清洗留痕、无前提检验、无效应量/CI、
      无图表选型、无 state/manifest/ledger、无报告数字账本）生成一份 minimal result.json。
  metrics --out OUT --work WORK [-o FILE]
      从磁盘产物计算机读度量（证据完整度、前提检验率、清洗留痕、报告回填率、图表理由覆盖、
      证据三件套、契约字段填充率、人工修补项、端到端阶段耗时）。
  compare BASE.json SKILL.json -o OUT.json --md OUT.md
      并排对照表。

用法：baseline / metrics / compare 三段；自写朴素对照，仅供诊断（非官方基础 Agent 对照）。
"""
import argparse
import json
import math
import os
import sys

STAT = ("group_compare", "correlation", "paired_compare", "categorical_assoc", "regression")
TYPES = {"linear_regression": "regression", "ols": "regression", "sql": "sql_query", "query": "sql_query"}


def load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def save(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def norm_type(t):
    t = str(t or "").strip().lower()
    return TYPES.get(t, t)


def has(r, k):
    v = r.get(k)
    return v not in (None, "", [], {})


# ---------------------------------------------------------------- baseline (no Skill)
def cmd_baseline(args):
    import numpy as np
    import pandas as pd
    from scipy import stats as ss
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from common import load_tables, list_input_files
    plan = load(args.plan, {}) or {}
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    df = None
    for f in list_input_files(args.input):
        if f["rel"].lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
            try:
                ts = load_tables(f["path"])
                cand = next((v for v in ts.values() if v is not None and len(v) >= 3), None)
                if cand is not None:
                    df = cand
                    break
            except Exception:
                continue
    if df is None:
        print("FAIL: baseline 读不到数据", file=sys.stderr)
        sys.exit(2)
    results = []
    for q in (plan.get("questions") or []):
        t = norm_type(q.get("type"))
        r = {"qid": q.get("id"), "type": t, "question": q.get("question") or ""}
        try:
            if t == "group_compare":
                g, y = q.get("group"), q.get("outcome")
                d = df[[g, y]].apply(lambda s: s) if g in df.columns and y in df.columns else None
                if d is None:
                    r["error"] = "缺列"
                else:
                    d = d.copy()
                    d[y] = pd.to_numeric(d[y], errors="coerce")
                    d = d.dropna()
                    levels = list(pd.unique(d[g].astype(str)))[:6]
                    gs = [d.loc[d[g].astype(str) == lv, y].to_numpy(float) for lv in levels]
                    gs = [x for x in gs if len(x) > 1]
                    if len(gs) == 2:
                        p = float(ss.ttest_ind(gs[0], gs[1], equal_var=True).pvalue)
                    elif len(gs) > 2:
                        p = float(ss.f_oneway(*gs).pvalue)
                    else:
                        p, gs = None, gs
                    r.update({"n": int(d.shape[0]), "p_value": p,
                              "means": {lv: round(float(np.mean(x)), 4) for lv, x in zip(levels, gs)}})
                    r["interpretation"] = f"{len(gs)} 组均值比较 p={p}"
            elif t == "correlation":
                x, y = q.get("x"), q.get("y")
                if x in df.columns and y in df.columns:
                    d = df[[x, y]].apply(pd.to_numeric, errors="coerce").dropna()
                    pr = ss.pearsonr(d[x].to_numpy(float), d[y].to_numpy(float))
                    r.update({"n": int(len(d)), "p_value": float(pr.pvalue), "r": round(float(pr.statistic), 4)})
                    r["interpretation"] = f"Pearson r={round(float(pr.statistic), 4)}, p={pr.pvalue}"
                else:
                    r["error"] = "缺列"
            elif t == "regression":
                y = q.get("y") or q.get("outcome")
                xs = q.get("xs") or q.get("x") or []
                if isinstance(xs, str):
                    xs = [xs]
                cols = [c for c in [y] + list(xs) if c in df.columns]
                if y in df.columns and len(cols) == len(xs) + 1 and len(xs) >= 1:
                    d = df[cols].apply(pd.to_numeric, errors="coerce").dropna()
                    yv = d[y].to_numpy(float)
                    X = np.column_stack([np.ones(len(d))] + [d[c].to_numpy(float) for c in xs])
                    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
                    res = yv - X @ beta
                    sse, sst = float(np.sum(res ** 2)), float(np.sum((yv - yv.mean()) ** 2))
                    r2 = 1 - sse / sst
                    r.update({"n": int(len(d)), "r2": round(r2, 4),
                              "p_value": None, "interpretation": f"OLS R²={round(r2, 4)}"})
                else:
                    r["error"] = "缺列"
            elif t == "describe":
                vs = [v for v in (q.get("vars") or []) if v in df.columns]
                r.update({"variables": {v: {"mean": round(float(pd.to_numeric(df[v], errors="coerce").mean()), 4),
                                            "n": int(pd.to_numeric(df[v], errors="coerce").notna().sum())} for v in vs}})
                r["interpretation"] = "均值：" + ", ".join(f"{v}={r['variables'][v]['mean']}" for v in vs)
            else:
                r["error"] = f"baseline 未实现 {t}"
        except Exception as e:  # noqa
            r["error"] = f"{type(e).__name__}: {e}"[:200]
        results.append(r)
    out = {"case_id": (load(os.path.join(args.input, "case.json"), {}) or {}).get("case_id", "unknown"),
           "status": "partial", "alpha": float(plan.get("alpha", 0.05)), "results": results,
           "method": "naive baseline (no Skill): direct t-test/correlation/OLS, no cleaning log, no assumptions, "
                     "no effect sizes/CIs, no figures, no state/manifest/ledger, no report ledger",
           "limitations": ["baseline 无清洗留痕/前提检验/效应量 CI/图表/证据链"]}
    save(os.path.join(out_dir, "result.json"), out)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write("# baseline 报告（朴素做法）\n\n" + "\n".join(f"- {r.get('qid')}: {r.get('interpretation') or r.get('error')}"
                                                               for r in results) + "\n")
    print(f"BASELINE: {len(results)} 个问题 -> {out_dir}/result.json")


# ---------------------------------------------------------------- metrics
def compute(out, work):
    res = load(os.path.join(out, "result.json"), {}) or {}
    results = res.get("results") or []
    stat = [r for r in results if norm_type(r.get("type")) in STAT and not r.get("error")]
    def has_ci(r):
        return bool(has(r, "ci_95") or has(r.get("effect_size") or {}, "ci_95")
                    or has(r.get("difference") or {}, "ci_95"))
    complete, total = 0, 0
    for r in stat:
        for k in ("n", "test", "statistic", "df", "p_value", "effect_size", "ci_95", "interpretation"):
            total += 1
            complete += 1 if (has_ci(r) if k == "ci_95" else has(r, k)) else 0
        total += 2
        complete += 1 if has(r, "assumptions") else 0
        complete += 1 if (has(r, "sensitivity") or has(r, "coefficients")) else 0
    evidence_completeness = round(complete / total, 3) if total else 0.0
    assumptions_rate = round(sum(1 for r in stat if has(r, "assumptions")) / len(stat), 3) if stat else 0.0
    effect_ci_rate = round(sum(1 for r in stat if has(r, "effect_size") and has_ci(r)) / len(stat), 3) if stat else 0.0

    clean_log = load(os.path.join(work, "clean_log.json"), {}) or {}
    steps = 0
    steps_with_counts = 0
    for t in (clean_log.get("tables") or {}).values():
        if not isinstance(t, dict):
            continue
        for s in (t.get("steps") or []):
            steps += 1
            if any(k in s for k in ("total", "n_removed", "n_found", "new_na", "flagged", "per_col",
                                    "renamed", "done", "filled", "n_before")):
                steps_with_counts += 1
    cleaning_steps_logged = steps
    cleaning_counted_rate = round(steps_with_counts / steps, 3) if steps else 0.0

    fig_index = load(os.path.join(out, "figure_index.json"), []) or []
    figs = res.get("figures") or []
    figure_why_rate = round(sum(1 for f in fig_index if (f or {}).get("why")) / len(fig_index), 3) if fig_index else 0.0
    figure_coverage = round(min(1.0, len(figs) / len(results)), 3) if results else 0.0

    report = ""
    rp = os.path.join(out, "report.md")
    if os.path.exists(rp):
        report = open(rp, encoding="utf-8", errors="replace").read()
    rn = load(os.path.join(out, "report_numbers.json"), []) or []
    rn_ok = 0
    for e in rn:
        val = e.get("value")
        if val is None:
            continue
        probe = str(val)[:8]
        if probe and probe in report:
            rn_ok += 1
    report_numbers_rate = round(rn_ok / len(rn), 3) if rn else 0.0

    state = load(os.path.join(work, "pipeline_state.json"))
    manifest = load(os.path.join(work, "run_manifest.json"))
    ledger_p = os.path.join(work, "run_ledger.jsonl")
    ledger_lines = 0
    if os.path.exists(ledger_p):
        ledger_lines = sum(1 for ln in open(ledger_p, encoding="utf-8", errors="replace") if ln.strip())
    evidence_files = int(state is not None) + int(manifest is not None) + int(ledger_lines > 0)
    stages_complete = 0
    if isinstance(state, dict):
        stages_complete = sum(1 for s in (state.get("stages") or {}).values()
                              if isinstance(s, dict) and s.get("status") == "complete")

    contract = res.get("output_contract_fulfilled") or {}
    c_total = len(contract)
    c_filled = sum(1 for v in contract.values() if isinstance(v, dict) and v.get("filled"))

    dur = (res.get("timing") or {}).get("stage_duration_s")
    if isinstance(dur, dict) and dur:
        elapsed = round(sum(float(v or 0) for v in dur.values()), 2)
    elif isinstance(state, dict):
        elapsed = round(sum(float((s or {}).get("duration_s") or 0) for s in (state.get("stages") or {}).values()
                            if isinstance(s, dict)), 2)
    else:
        elapsed = None

    human_fix_items = ((total - complete) + (3 - evidence_files) + (c_total - c_filled)
                       + sum(1 for f in fig_index if not (f or {}).get("why")))
    return {
        "measured_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "out_dir": out, "work_dir": work,
        "questions_total": len(results),
        "questions_ok": len(stat),
        "evidence_completeness": evidence_completeness,
        "assumptions_tested_rate": assumptions_rate,
        "effect_size_and_ci_rate": effect_ci_rate,
        "cleaning_steps_logged": cleaning_steps_logged,
        "cleaning_counted_rate": cleaning_counted_rate,
        "figure_coverage": figure_coverage,
        "figure_why_rate": figure_why_rate,
        "report_numbers_count": len(rn),
        "report_numbers_rate": report_numbers_rate,
        "evidence_files_present": evidence_files,
        "stages_complete": stages_complete,
        "contract_fields_total": c_total,
        "contract_fields_filled": c_filled,
        "contract_fill_rate": round(c_filled / c_total, 3) if c_total else 1.0,
        "human_fix_items": human_fix_items,
        "e2e_stage_elapsed_s": elapsed,
        "report_chars": len(report),
    }


def cmd_metrics(args):
    m = compute(args.out, args.work)
    if args.output:
        save(args.output, m)
    print(json.dumps(m, ensure_ascii=False, indent=1))


ROWS = [
    ("evidence_completeness", "统计/回归问题的证据项完整度（n/test/统计量/df/p/效应量/CI/前提/敏感性与解读）", "越高越好"),
    ("assumptions_tested_rate", "先做前提检验（Shapiro/Levene/残差诊断）的问题比例", "越高越好"),
    ("effect_size_and_ci_rate", "同时给出效应量与 95% CI 的问题比例", "越高越好"),
    ("cleaning_steps_logged", "清洗步骤留痕数（每步带影响数量）", "越高越好"),
    ("cleaning_counted_rate", "留痕步骤中带具体数量的比例", "越高越好"),
    ("report_numbers_count", "报告数字回填账本条目数", "越高越好"),
    ("report_numbers_rate", "账本数字能在 report.md 中核到的比例", "越高越好"),
    ("figure_coverage", "每问题配图覆盖率", "越高越好"),
    ("figure_why_rate", "图有选型理由（why）的比例", "越高越好"),
    ("evidence_files_present", "证据三件套（state/manifest/ledger）存在数", "3"),
    ("contract_fields_filled", "output_contract 字段已映射到真实产物数", "越全越好"),
    ("human_fix_items", "仍需人工补证据/补文件的项数", "越低越好"),
    ("e2e_stage_elapsed_s", "流水线六段总耗时（秒，同机参考）", "记录"),
]


def fmt(v):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return str(round(v, 3))
    return str(v)


def cmd_compare(args):
    b = load(args.base, {}) or {}
    s = load(args.skill, {}) or {}
    out = {"protocol": "same input, same plan, same metrics script (gain_report.py)", "baseline": b, "skill": s,
           "rows": {}}
    for k, meaning, direction in ROWS:
        out["rows"][k] = {"meaning": meaning, "direction": direction, "baseline": b.get(k), "skill": s.get(k)}
    if args.output:
        save(args.output, out)
    lines = ["# 有无对比：无 Skill 朴素基线 vs 本 Skill（本地可复现度量）", "",
             "同一输入、同一问题计划、同一度量脚本 `scripts/gain_report.py`；数字由脚本从磁盘产物计算。",
             "**基线是脚本化朴素做法（`gain_report.py baseline`：直接 t 检验/相关/OLS，无清洗留痕、无前提检验、"
             "无效应量/CI、无图表/报告回填、无证据三件套），不是平台基础 Agent 的实测结果。**", "",
             "| 指标 | 含义 | 期望方向 | 基线 | 技能 |", "|---|---|---|---|---|"]
    for k, meaning, direction in ROWS:
        lines.append(f"| `{k}` | {meaning} | {direction} | {fmt(b.get(k))} | {fmt(s.get(k))} |")
    lines += ["", "## 复现命令", "", "```bash",
              "python3 scripts/gain_report.py baseline --input /input --plan /app/work/analysis_plan.json --out /app/work/baseline",
              "python3 scripts/gain_report.py metrics --out /app/work/baseline --work /app/work/baseline -o /app/work/gain_baseline.json",
              "python3 scripts/gain_report.py metrics --out /app/output --work /app/work -o /app/work/gain_skill.json",
              "python3 scripts/gain_report.py compare /app/work/gain_baseline.json /app/work/gain_skill.json -o /app/output/gain.json --md /app/output/gain.md",
              "```", ""]
    if args.md:
        os.makedirs(os.path.dirname(os.path.abspath(args.md)) or ".", exist_ok=True)
        open(args.md, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("OK: compare ->", args.output, args.md)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baseline")
    b.add_argument("--input", default="/input")
    b.add_argument("--plan", required=True)
    b.add_argument("--out", required=True)
    m = sub.add_parser("metrics")
    m.add_argument("--out", required=True)
    m.add_argument("--work", required=True)
    m.add_argument("-o", dest="output", default=None)
    c = sub.add_parser("compare")
    c.add_argument("base")
    c.add_argument("skill")
    c.add_argument("-o", dest="output", default=None)
    c.add_argument("--md", default=None)
    args = ap.parse_args()
    if args.cmd == "baseline":
        cmd_baseline(args)
    elif args.cmd == "metrics":
        cmd_metrics(args)
    else:
        cmd_compare(args)


if __name__ == "__main__":
    main()
