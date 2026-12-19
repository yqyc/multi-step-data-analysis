#!/usr/bin/env python3
"""audit.py — 独立复核（交付前最后一道）：不信任报告/结果自述，从清洗表独立重算并逐项记录。

输出：
- out/verification.json  {passed, pass, warn, fail, checks:[{id, level, detail}]}
- out/audit_report.md    人可读的逐项复核表
- 把摘要写回 result.json 的 verification 字段，并刷新契约映射 / manifest
- out/reproduce.sh       一键复跑脚本（若不存在）

检查分三类：
A 结构与状态（case_id/契约/结果字段/质量闸门）
B 独立重算（describe 均值、group 均值/SD/n、Pearson r、OLS 系数与 R²、SQL 行数、清洗行数守恒）
C 交付完整性（报告、claims、图表文件与理由、证据文件、字典、复跑脚本）

用法：python3 scripts/audit.py --out /app/output --work /app/work --case /input/case.json
退出码：0=无 fail（可有 warn）；1=有 fail。
"""
import argparse
import csv
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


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


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def close(a, b, rel=1e-3, abs_=2e-3):
    try:
        a, b = float(a), float(b)
    except Exception:
        return a == b
    if math.isnan(a) or math.isnan(b):
        return False
    return abs(a - b) <= max(abs_, rel * max(1.0, abs(a), abs(b)))


class Audit:
    def __init__(self):
        self.checks = []

    def add(self, cid, ok, detail, level="pass", warn=False):
        if level == "pass":
            lvl = "pass" if ok else ("warn" if warn else "fail")
        else:
            lvl = level
        self.checks.append({"id": cid, "level": lvl, "detail": str(detail)[:500]})

    def counts(self):
        c = {"pass": 0, "warn": 0, "fail": 0}
        for x in self.checks:
            c[x["level"]] = c.get(x["level"], 0) + 1
        return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args()
    out, work, case_p = args.out, args.work, args.case
    A = Audit()
    case = load(case_p, {}) or {}
    res = load(os.path.join(out, "result.json"), None)
    if not isinstance(res, dict):
        A.add("result_json", False, "result.json 缺失或非法")
        finish(A, out, work, case, None)
        return
    A.add("result_json", True, "result.json 已读取")

    # ---------- A 结构与状态 ----------
    cid_case = case.get("case_id") or case.get("id") or "unknown"
    A.add("case_id_match", str(res.get("case_id")) == str(cid_case),
          f"result.case_id={res.get('case_id')} case={cid_case}")
    st = res.get("status")
    A.add("status_valid", st in ("success", "partial", "failed"), f"status={st}")
    qc = load(os.path.join(out, "quality_checks.json"), {}) or {}
    A.add("selfcheck_passed", qc.get("passed") is True or res.get("status") != "success" and qc.get("passed") is False,
          f"quality_checks.passed={qc.get('passed')} failures={len(qc.get('failures') or [])} warnings={len(qc.get('warnings') or [])}",
          warn=False)
    try:
        from contract_map import contract_fields
        cfs = contract_fields(case)
        mapping = res.get("output_contract_fulfilled") or {}
        missing = [n for n, req in cfs if req and not (mapping.get(n) or {}).get("filled") and res.get(n) is None]
        A.add("contract_required_filled", not missing,
              f"{len(cfs)} fields, required missing: {missing[:8]}" if missing else f"{len(cfs)} contract fields all required filled",
              warn=True)
    except Exception as e:  # noqa
        A.add("contract_required_filled", False, f"contract check error: {type(e).__name__}: {e}")

    results = res.get("results") or []
    bad_struct, bad_p, bad_fx = [], [], []
    for r in results:
        qid = r.get("qid")
        if not qid or not r.get("type"):
            bad_struct.append(str(qid))
        if r.get("error") or r.get("status") in ("failed", "limited"):
            if r.get("status") == "failed" or r.get("error"):
                pass
        p = r.get("p_value")
        if p is not None:
            try:
                if not (0.0 <= float(p) <= 1.0) or math.isnan(float(p)):
                    bad_p.append(qid)
            except Exception:
                bad_p.append(qid)
        e = r.get("effect_size") or {}
        if e and e.get("value") is not None:
            try:
                float(e.get("value"))
            except Exception:
                bad_fx.append(qid)
        ci = e.get("ci_95") or r.get("ci_95")
        if isinstance(ci, list) and len(ci) == 2:
            try:
                if float(ci[0]) > float(ci[1]):
                    bad_fx.append(qid)
            except Exception:
                bad_fx.append(qid)
    failed_qs = [r.get("qid") for r in results if r.get("status") == "failed" or r.get("error")]
    A.add("results_structure", bool(results) and not bad_struct,
          f"{len(results)} results; missing qid/type: {bad_struct[:5]}" if bad_struct else f"{len(results)} results have qid/type")
    A.add("p_values_valid", not bad_p, f"invalid p: {bad_p[:5]}" if bad_p else "all p in [0,1]")
    A.add("effect_ci_valid", not bad_fx, f"invalid effect/CI: {bad_fx[:5]}" if bad_fx else "effect sizes & CI ordered")
    if failed_qs:
        A.add("no_failed_results", False, f"failed/limited results: {failed_qs}", warn=True)

    # ---------- B 独立重算 ----------
    clean_log = load(os.path.join(work, "clean_log.json"), {}) or {}
    clean_files = clean_log.get("clean_files") or {}
    plan = load(os.path.join(work, "analysis_plan.json"), {}) or {}
    qmap = {q.get("id"): q for q in (plan.get("questions") or [])}
    try:
        import numpy as np
        import pandas as pd
    except Exception as e:  # noqa
        np = pd = None
        A.add("recompute_available", False, f"pandas/numpy unavailable: {e}", level="warn")

    # 清洗行数守恒
    ca = load(os.path.join(out, "cleaning_audit.json"), None) or clean_log.get("cleaning_audit") or {}
    ctabs = ca.get("tables") or {}
    bad_rows = []
    for k, path in clean_files.items():
        rec = ctabs.get(k) or {}
        n_after = rec.get("n_after")
        if pd is not None and os.path.exists(path):
            try:
                n_actual = len(pd.read_csv(path))
            except Exception:
                n_actual = None
            if n_after is not None and n_actual != n_after:
                bad_rows.append(f"{k}:csv={n_actual}!=n_after={n_after}")
        if rec and rec.get("reconciled") is False:
            bad_rows.append(f"{k}:reconcile_false")
    A.add("cleaning_reconcile", not bad_rows, f"issues: {bad_rows[:5]}" if bad_rows else
          f"{len(clean_files)} cleaned tables rows reconcile with clean_log")

    def _clean_df_for(q, r):
        if pd is None:
            return None
        key = (r.get("data_source") or {}).get("table") or None
        if not key:
            t = (q or {}).get("table")
            key = t if t in clean_files else (next(iter(clean_files)) if len(clean_files) == 1 else None)
        if not key or key not in clean_files:
            # match via data_source / columns
            for k, p in clean_files.items():
                if k == (q or {}).get("table"):
                    key = k
                    break
        if not key:
            return None
        try:
            return pd.read_csv(clean_files[key])
        except Exception:
            return None

    if pd is not None:
        recomputed = 0
        mismatches = []
        skipped = []
        for r in results:
            if not isinstance(r, dict) or r.get("error"):
                continue
            t = r.get("type")
            q = qmap.get(r.get("qid"), {})
            if t in ("describe", "group_compare", "correlation", "regression"):
                df = _clean_df_for(q, r)
                if df is None:
                    skipped.append(f"{r.get('qid')}:no clean table")
                    continue
            if t == "describe":
                for v, st in (r.get("variables") or {}).items():
                    if v not in df.columns:
                        skipped.append(f"{r.get('qid')}:{v} missing")
                        continue
                    s = pd.to_numeric(df[v], errors="coerce").dropna()
                    if len(s) == 0:
                        skipped.append(f"{r.get('qid')}:{v} empty")
                        continue
                    recomputed += 1
                    if int(st.get("n") or -1) != int(len(s)) or not close(st.get("mean"), float(s.mean())):
                        mismatches.append(f"{r.get('qid')}.{v}: n={st.get('n')}/{len(s)} mean={st.get('mean')}/{round(float(s.mean()),4)}")
            elif t == "group_compare":
                gcol, ocol = r.get("group"), r.get("outcome")
                if gcol in df.columns and ocol in df.columns:
                    d = df[[gcol, ocol]].copy()
                    d[ocol] = pd.to_numeric(d[ocol], errors="coerce")
                    d = d.dropna(subset=[ocol])
                    for g in (r.get("groups") or []):
                        lv = g.get("level")
                        sub = d.loc[d[gcol].astype(str) == str(lv), ocol]
                        if len(sub) == 0:
                            skipped.append(f"{r.get('qid')}:level {lv} no rows")
                            continue
                        recomputed += 1
                        if int(g.get("n") or -1) != int(len(sub)) or not close(g.get("mean"), float(sub.mean())):
                            mismatches.append(f"{r.get('qid')}.{lv}: n={g.get('n')}/{len(sub)} mean={g.get('mean')}/{round(float(sub.mean()),4)}")
                        elif g.get("sd") is not None and len(sub) > 1 and not close(g.get("sd"), float(sub.std(ddof=1))):
                            mismatches.append(f"{r.get('qid')}.{lv}: sd={g.get('sd')}/{round(float(sub.std(ddof=1)),4)}")
            elif t == "correlation":
                x, y = r.get("x"), r.get("y")
                if x in df.columns and y in df.columns:
                    d = df[[x, y]].apply(pd.to_numeric, errors="coerce").dropna()
                    if len(d) >= 3:
                        recomputed += 1
                        test_name = str(r.get("test") or "")
                        if "Pearson" in test_name or "pearson" in test_name.lower():
                            rv = float(np.corrcoef(d[x].to_numpy(float), d[y].to_numpy(float))[0, 1])
                        else:
                            from scipy.stats import spearmanr
                            rv = float(spearmanr(d[x], d[y]).correlation)
                        got = (r.get("effect_size") or {}).get("value")
                        if got is None:
                            got = r.get("statistic")
                        if not close(rv, got, rel=2e-3, abs_=2e-3):
                            mismatches.append(f"{r.get('qid')}: r={got}/{round(rv,4)}")
            elif t == "regression":
                yv, xs = r.get("y"), r.get("xs") or []
                if isinstance(xs, str):
                    xs = [xs]
                if yv in df.columns and all(c in df.columns for c in xs):
                    d = df[[yv] + list(xs)].apply(pd.to_numeric, errors="coerce").dropna()
                    if len(d) >= len(xs) + 2:
                        recomputed += 1
                        X = np.column_stack([np.ones(len(d))] + [d[c].to_numpy(float) for c in xs])
                        y = d[yv].to_numpy(float)
                        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
                        yhat = X @ beta
                        ss_res = float(((y - yhat) ** 2).sum())
                        ss_tot = float(((y - y.mean()) ** 2).sum())
                        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")
                        if not close(r2, r.get("r2"), rel=2e-3, abs_=2e-3):
                            mismatches.append(f"{r.get('qid')}: R2={r.get('r2')}/{round(r2,4)}")
                        bmap = dict(zip(["(Intercept)"] + list(xs), beta))
                        for co in (r.get("coefficients") or []):
                            term = co.get("term")
                            key = term if term in bmap else ("(Intercept)" if str(term).lower() in ("intercept", "const") else term)
                            if key in bmap and not close(co.get("b"), bmap[key], rel=2e-3, abs_=2e-3):
                                mismatches.append(f"{r.get('qid')}.{term}: b={co.get('b')}/{round(float(bmap[key]),4)}")
            elif t == "sql_query":
                if r.get("status") == "ok" or r.get("columns"):
                    n = r.get("n_rows")
                    fp = r.get("file")
                    if fp and os.path.exists(fp):
                        recomputed += 1
                        try:
                            with open(fp, encoding="utf-8", newline="") as f:
                                nrows = sum(1 for _ in csv.reader(f)) - 1
                            if not r.get("truncated") and n is not None and int(n) != nrows:
                                mismatches.append(f"{r.get('qid')}: sql csv rows={nrows}!=n_rows={n}")
                        except Exception as e:  # noqa
                            skipped.append(f"{r.get('qid')}:csv {e}")
                    else:
                        skipped.append(f"{r.get('qid')}: sql file missing")
        A.add("independent_recompute", not mismatches,
              ("mismatches: " + "; ".join(mismatches[:6])) if mismatches else
              f"{recomputed} values re-derived from cleaned data with tolerance; skipped={skipped[:4]}")

    # ---------- C 交付完整性 ----------
    rep_p = os.path.join(out, "report.md")
    rep = open(rep_p, encoding="utf-8").read() if os.path.exists(rep_p) else ""
    A.add("report_present", len(rep) >= 100, f"report.md {len(rep)} chars")
    claims_doc = load(os.path.join(out, "report_claims.json"), None)
    if claims_doc is None:
        claims_doc = {"claims": load(os.path.join(out, "report_numbers.json"), []) or []}
    claims = claims_doc.get("claims") or []
    bad_claims = []
    for c in claims:
        txt = str(c.get("text") or str(c.get("value"))[:10])
        if txt and txt not in rep:
            bad_claims.append(c.get("id") or c.get("field"))
        src = c.get("source")
        # 结果路径必须能在 result.json 里找到（qid 存在）
        if c.get("qid") and not any(str(r.get("qid")) == str(c.get("qid")) for r in results):
            bad_claims.append(f"{c.get('id')}:qid??")
    _expect_claims = any((r.get("p_value") is not None or r.get("effect_size"))
                         for r in results if isinstance(r, dict) and not r.get("error"))
    if not claims and not _expect_claims:
        A.add("report_claims_verified", len(rep) >= 100,
              "no p/effect numeric claims expected for this run type (e.g., SQL-only); report present")
    else:
        A.add("report_claims_verified", bool(claims) and not bad_claims,
              f"{len(claims)} claims checked; missing in report: {bad_claims[:6]}" if bad_claims else
              f"{len(claims)} report numbers re-found in report.md and linked to results")
    fig_idx = res.get("figure_index") or load(os.path.join(out, "figure_index.json"), []) or []
    bad_fig = []
    for it in fig_idx:
        fp = it.get("file")
        if not fp or not os.path.exists(fp):
            bad_fig.append(f"{it.get('qid')}:file")
        if not it.get("chart") or not it.get("why"):
            bad_fig.append(f"{it.get('qid')}:chart/why")
    A.add("figures_consistent", not bad_fig, f"issues: {bad_fig[:6]}" if bad_fig else
          f"{len(fig_idx)} figures exist with chart + why + svg={sum(1 for i in fig_idx if i.get('svg'))}")
    need_files = [os.path.join(out, "evidence", f) for f in
                  ("pipeline_state.json", "run_manifest.json", "run_ledger.jsonl", "clean_log.json")]
    missing = [os.path.relpath(p, out) for p in need_files if not os.path.exists(p)]
    A.add("evidence_present", not missing, f"missing: {missing}" if missing else "state/manifest/ledger/clean_log present in out/evidence/")
    dd = load(os.path.join(out, "data_dictionary.json"), None)
    A.add("data_dictionary_present", isinstance(dd, dict) and bool(dd.get("tables")),
          f"tables={len((dd or {}).get('tables') or {})} dictionary files={len((dd or {}).get('dictionary_files') or [])}")
    # reproduce 脚本（写一份，便于他人复跑）
    repro = os.path.join(out, "reproduce.sh")
    if not os.path.exists(repro):
        with open(repro, "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/usr/bin/env bash\nset -euo pipefail\n"
                    'SKILL="${SKILL_DIR:-/skills/weekly-skill}"\n'
                    'python3 "$SKILL/scripts/run_all.py" --input /input --work /app/work --out /app/output --case /input/case.json\n'
                    'python3 "$SKILL/scripts/audit.py" --out /app/output --work /app/work --case /input/case.json\n')
    A.add("reproduce_script", os.path.exists(repro), "out/reproduce.sh present")

    # ---------- 写出 ----------
    c = A.counts()
    summary = {"passed": c["fail"] == 0, "pass": c["pass"], "warn": c["warn"], "fail": c["fail"],
               "checks": A.checks, "generated_at": now()}
    save(os.path.join(out, "verification.json"), summary)
    lines = ["# 独立复核报告（audit）", "",
             f"- 结果：{'PASS' if summary['passed'] else 'FAIL'}（pass {c['pass']} / warn {c['warn']} / fail {c['fail']}）",
             f"- 生成时间：{summary['generated_at']}", "", "| 检查 | 级别 | 说明 |", "|---|---|---|"]
    for x in A.checks:
        lines.append(f"| {x['id']} | {x['level']} | {x['detail'].replace('|', '/')} |")
    with open(os.path.join(out, "audit_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    # 写回 result.json.verification 并刷新契约/产物清单
    res["verification"] = {"passed": summary["passed"], "pass": c["pass"], "warn": c["warn"],
                           "fail": c["fail"], "file": "verification.json",
                           "audit_report": "audit_report.md", "generated_at": summary["generated_at"]}
    save(os.path.join(out, "result.json"), res)
    try:
        from contract_map import finalize
        finalize(out, work, case)
    except Exception as e:  # noqa
        print(f"WARN: finalize after audit failed: {type(e).__name__}: {e}", file=sys.stderr)
    print(f"AUDIT {'PASS' if summary['passed'] else 'FAIL'}: pass {c['pass']} / warn {c['warn']} / fail {c['fail']}")
    for x in A.checks:
        if x["level"] in ("fail", "warn"):
            print(f"  [{x['level']}] {x['id']}: {x['detail']}")
    sys.exit(0 if summary["passed"] else 1)


def finish(A, out, work, case, res):
    c = A.counts()
    save(os.path.join(out, "verification.json"),
         {"passed": False, "pass": c["pass"], "warn": c["warn"], "fail": c["fail"], "checks": A.checks,
          "generated_at": now()})
    print("AUDIT FAIL: result.json missing")
    sys.exit(1)


if __name__ == "__main__":
    main()
