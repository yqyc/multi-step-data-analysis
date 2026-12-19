#!/usr/bin/env python3
"""run_pipeline.py — 多步骤数据分析编排器（第 3 步入口，零模型请求）。

六段固定顺序：import → align → clean → analyze → visualize → report（末尾 finalize：拷交付物 + output_contract 映射）
- state：   work/pipeline_state.json   每阶段 status（complete / failed / skipped）+ reason + 输入产物
- manifest：work/run_manifest.json     每阶段 script / command / inputs_sha256 / params / seed / versions / outputs
- ledger：  work/run_ledger.jsonl      每阶段追加一行（ts, stage, action, status, reason）
- 失败可恢复：--resume 只补跑未 complete 的阶段；--only 单段；--dry-run 只预检不执行
- stale 检测：输入文件或 plan 的 sha256 变了 → 标 stale(reason) 并重跑受影响阶段

用法：
  python3 scripts/run_pipeline.py --plan /app/work/analysis_plan.json --input /input --work /app/work --out /app/output
  python3 scripts/run_pipeline.py ... --dry-run       # 只预检
  python3 scripts/run_pipeline.py ... --resume        # 续跑
  python3 scripts/run_pipeline.py ... --only visualize
"""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STAGES = ["import", "align", "clean", "analyze", "visualize", "report"]


def load(p, d=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


def save(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def sha256(p):
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def ledger(work, entry):
    entry = dict(entry, ts=now())
    with open(os.path.join(work, "run_ledger.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run_script(name, args, timeout=600):
    cmd = [sys.executable, os.path.join(HERE, name)] + args
    t0 = time.time()
    try:
        pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rc, out, err = pr.returncode, pr.stdout or "", pr.stderr or ""
    except subprocess.TimeoutExpired:
        rc, out, err = 124, "", f"timeout {timeout}s"
    return rc, out[-1500:], err[-1500:], round(time.time() - t0, 2)


def versions():
    v = {"python": platform.python_version(), "platform": platform.platform()}
    for m in ("pandas", "numpy", "scipy", "matplotlib"):
        try:
            v[m] = __import__(m).__version__
        except Exception:
            v[m] = None
    return v


def scripts_hash():
    d = {}
    for fn in sorted(os.listdir(HERE)):
        if fn.endswith(".py"):
            d[fn] = sha256(os.path.join(HERE, fn))
    return d


def input_snapshot(inp):
    out = []
    for f in input_files(inp):
        p = os.path.join(inp, f["rel"])
        try:
            out.append({"rel": f["rel"], "sha256": f["sha256"], "bytes": os.path.getsize(p)})
        except Exception:
            out.append({"rel": f["rel"], "sha256": f["sha256"], "bytes": None})
    return out


def input_files(inp):
    out = []
    for root, _, files in os.walk(inp):
        for fn in sorted(files):
            if fn.lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
                p = os.path.join(root, fn)
                out.append({"rel": os.path.relpath(p, inp), "sha256": sha256(p)})
    return out


# ---------------- 各阶段 ----------------
def stage_import(ctx):
    prof_path = os.path.join(ctx["work"], "profile.json")
    rc, out, err, dur = run_script("profile.py", ["--input", ctx["input"], "--out", prof_path])
    if rc != 0:
        return False, f"profile.py rc={rc}: {err[-200:]}", [], dur
    prof = load(prof_path, {}) or {}
    tables = {k: v for k, v in (prof.get("tables") or {}).items() if "error" not in v}
    if not tables:
        return False, "没有可读数据表", [], dur
    fm = {"tables": {}}
    for k, v in tables.items():
        fm["tables"][k] = {"n_rows": v.get("n_rows"), "n_cols": v.get("n_cols"),
                           "columns": [{"name": c.get("name"), "dtype": c.get("dtype"), "kind": c.get("kind"),
                                        "n_unique": c.get("n_unique"),
                                        "missing": (c.get("missing_na", 0) + c.get("missing_sentinel_like", 0))}
                                       for c in v.get("columns", [])]}
    save(os.path.join(ctx["work"], "field_map.json"), fm)
    rows = sum((v.get("n_rows") or 0) for v in tables.values())
    return True, f"{len(tables)} 张表 / {rows} 行", [prof_path, os.path.join(ctx["work"], "field_map.json")], dur


def stage_align(ctx):
    prof = load(os.path.join(ctx["work"], "profile.json"), {}) or {}
    out = {"tables": {}, "note": "字段名规整（strip）与字典单位抽取；不做重命名以外的改写"}
    for k, v in (prof.get("tables") or {}).items():
        if "error" in v:
            continue
        cols = v.get("columns") or []
        renamed = []
        canon = []
        for c in cols:
            nm = c.get("name") or ""
            c2 = nm.strip().replace("  ", " ")
            if c2 != nm:
                renamed.append({"from": nm, "to": c2})
            canon.append(c2)
        out["tables"][k] = {"canonical_names": canon, "renamed": renamed, "units": {}}
    # 从字典文件抽单位（形如 "col: ... 单位 cm" / "col: ..., unit: mg/L"）
    import re
    for d in (prof.get("dictionaries") or []):
        p = d.get("path")
        if not p or not os.path.exists(p):
            continue
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for line in txt.splitlines():
            m = re.match(r"^\s*[-*#]*\s*([^\s:：]{1,60})\s*[:：]\s*(.+)$", line)
            if not m:
                continue
            col, rest = m.group(1), m.group(2)
            out.setdefault("dict_columns", set()).add(col)
            mu = re.search(r"(?:单位|unit)\s*[:：]?\s*([^\s,，;；)）]{1,12})", rest, re.I)
            if mu:
                for k2 in out["tables"]:
                    if col in (out["tables"][k2].get("canonical_names") or []):
                        out["tables"][k2]["units"][col] = mu.group(1).strip("。.")
    doc_cols = out.pop("dict_columns", set()) or set()
    for k, t in out["tables"].items():
        names = t.get("canonical_names") or []
        t["dict_documented"] = [c for c in names if c in doc_cols]
        t["dict_undocumented"] = [c for c in names if c not in doc_cols]
    fp = os.path.join(ctx["work"], "field_alignment.json")
    save(fp, out)
    n_ren = sum(len(v.get("renamed") or []) for v in out["tables"].values())
    n_unit = sum(len(v.get("units") or {}) for v in out["tables"].values())
    n_doc = sum(len(v.get("dict_documented") or []) for v in out["tables"].values())
    n_undoc = sum(len(v.get("dict_undocumented") or []) for v in out["tables"].values())
    return True, f"字段 {sum(len(v['canonical_names']) for v in out['tables'].values())} 个；改名 {n_ren}；单位 {n_unit}；字典覆盖 {n_doc}/未说明 {n_undoc}", [fp], 0.0


def stage_clean(ctx):
    rc, out, err, dur = run_script("clean.py", ["--plan", ctx["plan"], "--input", ctx["input"], "--work", ctx["work"]])
    if rc != 0:
        return False, f"clean.py rc={rc}: {err[-200:]}", [], dur
    log = load(os.path.join(ctx["work"], "clean_log.json"), {}) or {}
    if not log.get("clean_files"):
        return False, "clean 未产出清洗表", [], dur
    return True, f"清洗表 {len(log.get('clean_files') or {})} 张", [os.path.join(ctx["work"], "clean_log.json")], dur


def stage_analyze(ctx):
    rc, out, err, dur = run_script("analyze.py", ["--plan", ctx["plan"], "--work", ctx["work"],
                                                  "--out", ctx["out"], "--case", ctx["case"]])
    rp = os.path.join(ctx["out"], "result.json")
    if rc != 0 or not os.path.exists(rp):
        return False, f"analyze.py rc={rc}: {err[-200:]}", [], dur
    r = load(rp, {}) or {}
    return True, f"问题 {len(r.get('results') or [])} 个；status={r.get('status')}", [rp], dur


def stage_visualize(ctx):
    rc, out, err, dur = run_script("viz.py", ["--plan", ctx["plan"], "--work", ctx["work"], "--out", ctx["out"]])
    if rc != 0:
        return False, f"viz.py rc={rc}: {err[-200:]}", [], dur
    idx = load(os.path.join(ctx["out"], "figure_index.json"), []) or []
    return True, f"图 {len(idx)} 张", [os.path.join(ctx["out"], "figure_index.json")], dur


def stage_report(ctx):
    rc, out, err, dur = run_script("report.py", ["--work", ctx["work"], "--out", ctx["out"], "--case", ctx["case"]])
    if rc != 0:
        return False, f"report.py rc={rc}: {err[-200:]}", [], dur
    return True, "report.md + report_numbers.json", [os.path.join(ctx["out"], "report.md")], dur


STAGE_FUNCS = {"import": stage_import, "align": stage_align, "clean": stage_clean,
               "analyze": stage_analyze, "visualize": stage_visualize, "report": stage_report}


# ---------------- 预检与状态 ----------------
def norm_type(t):
    t = str(t or "").strip().lower()
    return {"linear_regression": "regression", "ols": "regression", "multiple_regression": "regression",
            "multivariate_regression": "regression", "lm": "regression", "sql": "sql_query",
            "query": "sql_query", "database_query": "sql_query", "descriptive": "describe",
            "corr": "correlation", "paired": "paired_compare", "chi_square": "categorical_assoc",
            "categorical": "categorical_assoc"}.get(t, t)


def dry_run(ctx):
    """只预检不执行：plan 合法、问题字段齐、数据文件在。"""
    probs = []
    plan = load(ctx["plan"])
    if not plan:
        probs.append(f"plan 缺失或非法 JSON: {ctx['plan']}")
    else:
        qs = plan.get("questions") or []
        if not qs:
            probs.append("plan.questions 为空")
        for q in qs:
            t = norm_type(q.get("type"))
            req = {"group_compare": ["outcome", "group"], "correlation": ["x", "y"], "paired_compare": ["columns"],
                   "categorical_assoc": ["a", "b"], "describe": [], "regression": ["y"],
                   "sql_query": ["sql"]}.get(t)
            if t not in ("group_compare", "correlation", "paired_compare", "categorical_assoc", "describe",
                         "regression", "sql_query"):
                probs.append(f"{q.get('id')}: 未知 type {q.get('type')}")
                continue
            for f in (req or []):
                if not q.get(f):
                    probs.append(f"{q.get('id')}: 缺字段 {f}")
            if t == "paired_compare" and len(q.get("columns") or []) != 2:
                probs.append(f"{q.get('id')}: columns 需 2 个")
            if t == "group_compare" and q.get("groups") is not None and not isinstance(q.get("groups"), list):
                probs.append(f"{q.get('id')}: groups 需为数组")
            if t == "regression":
                xs = q.get("xs") or q.get("predictors") or q.get("x") or q.get("features")
                if not xs:
                    probs.append(f"{q.get('id')}: 缺字段 xs/x（预测变量）")
                elif not isinstance(xs, (list, str)):
                    probs.append(f"{q.get('id')}: xs 需为数组或列名")
    if not os.path.isdir(ctx["input"]):
        probs.append(f"input 目录不存在: {ctx['input']}")
    elif not input_files(ctx["input"]):
        probs.append("input 下无数据文件（csv/tsv/sqlite/xlsx）")
    if plan:
        wants_sql = any(norm_type(q.get("type")) == "sql_query" for q in (plan.get("questions") or []))
        if wants_sql:
            import glob as _glob
            dbs = _glob.glob(os.path.join(ctx["input"], "**", "*.sqlite"), recursive=True) + \
                _glob.glob(os.path.join(ctx["input"], "**", "*.db"), recursive=True)
            if not dbs:
                probs.append("plan 有 sql_query 问题但 input 下没有 .sqlite/.db 文件")
    # 字段存在性：对照 profile（若已有）；问题指定了 table 就按该表校验
    prof = load(os.path.join(ctx["work"], "profile.json"))
    if prof and plan:
        tab_cols = {}
        for k, v in (prof.get("tables") or {}).items():
            if "error" in v:
                continue
            tab_cols[k] = {str(c.get("name")).strip().replace("  ", " ") for c in (v.get("columns") or [])}
        allcols = set().union(*tab_cols.values()) if tab_cols else set()
        for q in plan.get("questions") or []:
            t = norm_type(q.get("type"))
            if t == "sql_query":
                continue
            xs = q.get("xs") or q.get("predictors") or q.get("x") or q.get("features") or []
            if isinstance(xs, str):
                xs = [xs]
            need = {"group_compare": [q.get("outcome"), q.get("group")], "correlation": [q.get("x"), q.get("y")],
                    "paired_compare": q.get("columns") or [], "categorical_assoc": [q.get("a"), q.get("b")],
                    "describe": q.get("vars") or [], "sql_query": [],
                    "regression": [q.get("y") or q.get("outcome")] + list(xs)}.get(t, [])
            need = [str(c).strip().replace("  ", " ") for c in need if c]
            if not need:
                continue
            qt = q.get("table")
            if qt and qt in tab_cols:
                missing = [c for c in need if c not in tab_cols[qt]]
                for c in missing:
                    probs.append(f"{q.get('id')}: 表 {qt} 中列不存在: {c}")
            else:
                missing = [c for c in need if c not in allcols]
                for c in missing:
                    probs.append(f"{q.get('id')}: 列不存在: {c}")
                if not missing and len(tab_cols) > 1 and not any(set(need) <= cols for cols in tab_cols.values()):
                    probs.append(f"{q.get('id')}: 这些列不在同一张表中（请用 table 指定）: {', '.join(need)}")
    if probs:
        print("DRY-RUN FAIL:")
        for p in probs:
            print("  -", p)
        return 1
    print(f"DRY-RUN PASS: {len((plan or {}).get('questions') or [])} 个问题；输入文件 {len(input_files(ctx['input']))} 个")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    ctx = {k: getattr(args, k) for k in ("plan", "input", "work", "out", "case")}
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)

    if args.dry_run:
        sys.exit(dry_run(ctx))

    state_p = os.path.join(args.work, "pipeline_state.json")
    man_p = os.path.join(args.work, "run_manifest.json")
    use_existing = bool(args.resume or args.only)
    if not use_existing:
        # 全新运行：清掉上一次的派生产物，避免旧 plan 的残图/残表混进交付目录
        import shutil as _sh
        for fn in ("result.json", "stats.json", "report.md", "report_numbers.json", "figure_index.json",
                   "quality_checks.json", "contract_map.json", "manifest.json", "query_results.json", "gain.json", "gain.md"):
            fp = os.path.join(args.out, fn)
            if os.path.exists(fp):
                os.remove(fp)
        for dn in ("figures", "clean", "code", "evidence", "query_results"):
            dp = os.path.join(args.out, dn)
            if os.path.isdir(dp):
                _sh.rmtree(dp, ignore_errors=True)
    state = load(state_p) if use_existing else None
    if not isinstance(state, dict) or not state.get("stages"):
        state = {"case_id": (load(args.case, {}) or {}).get("case_id") or (load(args.case, {}) or {}).get("id") or "unknown",
                 "plan": args.plan, "started": now(), "stages": {}}
    manifest = load(man_p) if use_existing else None
    if not isinstance(manifest, dict):
        manifest = {"stages": {}}

    # stale 检测：输入或 plan 变了 → 受影响阶段视为未完成并记原因
    cur_inp = {f["rel"]: f["sha256"] for f in input_files(args.input)}
    plan_sha = sha256(args.plan)
    redo_from = None
    if args.resume:
        old_man = manifest.get("stages") or {}
        prev_inp = (old_man.get("import") or {}).get("input_files") or {}
        if prev_inp and prev_inp != cur_inp:
            redo_from = "import"
            state["stale_reason"] = "input_changed"
        elif (old_man.get("clean") or {}).get("plan_sha256") not in (None, plan_sha):
            redo_from = "clean"
            state["stale_reason"] = "plan_changed"
        if redo_from:
            for st in STAGES[STAGES.index(redo_from):]:
                if (state["stages"].get(st) or {}).get("status") == "complete":
                    state["stages"][st]["status"] = "stale"
                    state["stages"][st]["reason"] = state.get("stale_reason")

    todo = [args.only] if args.only else STAGES
    for name in todo:
        if name not in STAGE_FUNCS:
            print(f"未知阶段: {name}", file=sys.stderr)
            sys.exit(2)
        prev = state["stages"].get(name) or {}
        if args.resume and not args.force and prev.get("status") == "complete" and name != args.only:
            print(f"[skip] {name}: already complete")
            continue

        # 依赖检查
        if name in ("clean", "analyze", "visualize", "report") and not os.path.exists(args.plan):
            ok, reason, outs, dur = False, f"缺少 plan: {args.plan}", [], 0.0
        elif name != "import" and not os.path.exists(os.path.join(args.work, "profile.json")):
            ok, reason, outs, dur = False, "缺 profile.json（先跑 import）", [], 0.0
        else:
            t0 = time.time()
            ok, reason, outs, dur = STAGE_FUNCS[name](ctx)
            if not dur:
                dur = round(time.time() - t0, 2)

        rec = {"name": name, "status": "complete" if ok else "failed", "reason": "" if ok else reason,
               "started": now(), "duration_s": dur, "outputs": outs, "summary": reason}
        state["stages"][name] = rec
        # manifest
        script = {"import": "profile.py", "align": "(in-process)", "clean": "clean.py",
                  "analyze": "analyze.py", "visualize": "viz.py", "report": "report.py"}[name]
        mrec = {"stage": name, "script": script, "outputs": outs, "seed": 20261215, "versions": versions(),
                "input_files": cur_inp, "plan_sha256": plan_sha, "finished": now(),
                "scripts_sha256": scripts_hash()}
        if name == "import":
            mrec["params"] = {"input": args.input}
        elif name == "clean":
            mrec["params"] = {"plan": args.plan}
        manifest["stages"][name] = mrec
        state["updated"] = now()
        ledger(args.work, {"stage": name, "action": "run", "status": rec["status"], "reason": rec["reason"]})
        manifest["input_snapshot"] = input_snapshot(args.input)
        save(state_p, state)
        save(man_p, manifest)
        print(f"[{'ok' if ok else 'FAIL'}] {name}: {reason} ({dur}s)")
        if not ok:
            # 下游标 skipped（从未跑过）或 stale（旧产物已不可信，--resume 会重跑）
            idx = STAGES.index(name)
            for later in STAGES[idx + 1:]:
                prev_l = (state["stages"].get(later) or {}).get("status")
                state["stages"][later] = {"name": later, "status": "stale" if prev_l == "complete" else "skipped",
                                          "reason": f"上游 {name} 失败"}
            save(state_p, state)
            break

    stages = [state["stages"].get(s, {}) for s in STAGES]
    rp = os.path.join(args.out, "result.json")
    r = load(rp)
    all_complete = all(s.get("status") == "complete" for s in stages)
    if all_complete:
        # analyze 跑完但有问题失败（result.status=partial）时流水线不算成功：如实标 partial 并让退出码非 0
        rs = (r or {}).get("status")
        state["status"] = "success" if rs in (None, "success") else "partial"
        if state["status"] == "partial":
            state["reason"] = f"analyze 结果 status={rs}（部分问题失败/受限，见 result.json limits 与 report.md）"
    elif any(s.get("status") == "complete" for s in stages):
        state["status"] = "partial"
    else:
        state["status"] = "failed"
    state["finished"] = now()
    save(state_p, state)

    # 把 pipeline 状态写进 result.json（若已存在），再 finalize：拷交付物 + 刷新 output_contract 映射（partial 也交付已有产物）
    if r:
        r["pipeline"] = {"status": state["status"], "stages": [{"name": s.get("name"), "status": s.get("status"),
                                                                 "summary": s.get("summary"), "duration_s": s.get("duration_s")} for s in stages]}
        r["timing"] = {"stage_duration_s": {s.get("name"): s.get("duration_s") for s in stages},
                       "total_stage_elapsed_s": round(sum(float(s.get("duration_s") or 0) for s in stages), 2)}
        if state.get("reason"):
            r["pipeline"]["reason"] = state["reason"]
        save(rp, r)
        # 即使部分失败也尽量交付已有产物：拷贝 clean/code/evidence 并刷新契约映射（不改 status）
        try:
            from contract_map import finalize
            finalize(args.out, args.work, load(args.case, {}) or {})
        except Exception as e:  # noqa
            print(f"WARN: finalize 失败（不改变退出码）: {type(e).__name__}: {e}", file=sys.stderr)

    print(f"PIPELINE {state['status']}: " + " ".join(f"{s.get('name')}={s.get('status')}" for s in stages))
    sys.exit(0 if state["status"] == "success" else 1)


if __name__ == "__main__":
    main()
