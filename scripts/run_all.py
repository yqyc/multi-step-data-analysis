#!/usr/bin/env python3
"""run_all.py — 单命令入口：读 /input，写 /app/work 与 /app/output。

一条命令跑完整条链（零模型请求）：
  profile -> make_plan(草稿) -> dry-run 自修复 -> run_pipeline -> selfcheck -> 交付兜底

用法：
  python3 scripts/run_all.py
  python3 scripts/run_all.py --input /input --work /app/work --out /app/output \
      --case /input/case.json [--plan /app/work/analysis_plan.json] [--time-budget 900]

保证：
- 只要输入目录存在，结束时一定写出 out/result.json（成功或如实 failed/partial）与 out/report.md；
- 自动生成的 plan 是草稿；若 work/analysis_plan.json 已存在（人或上一步写的）优先用它；
- dry-run 报列的/缺字段的问题会被移除并记进 plan.removed_questions（不静默，写进 notes）；
- 退出码：0 = 已产出 result.json（无论 success/partial/failed，看 result.status）；
  2 = 连输入目录都没有 / 完全无法启动。
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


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


def run(script, args, timeout=600):
    cmd = [sys.executable, os.path.join(HERE, script)] + args
    t0 = time.time()
    try:
        pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return pr.returncode, pr.stdout or "", pr.stderr or "", round(time.time() - t0, 2)
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout}s", round(time.time() - t0, 2)
    except Exception as e:  # noqa
        return 125, "", f"{type(e).__name__}: {e}", round(time.time() - t0, 2)


def case_id_of(case_path):
    c = load(case_path, {}) or {}
    for k in ("case_id", "caseId", "id", "name"):
        if isinstance(c.get(k), (str, int)) and str(c.get(k)).strip():
            return str(c[k])
    return "unknown"


def contract_fields_safe(case_path):
    try:
        from contract_map import contract_fields
        return contract_fields(load(case_path, {}) or {})
    except Exception:
        return []


def write_fallback(out_dir, case_path, reason, steps):
    """最坏情况兜底：仍写出结构完整的 result.json（status=failed，字段 null + limits）。"""
    os.makedirs(out_dir, exist_ok=True)
    cid = case_id_of(case_path)
    r = {"case_id": cid, "status": "failed", "summary": "Pipeline could not complete; no results were produced.",
         "results": [], "limitations": [f"pipeline failed: {reason}"], "limits": [f"pipeline failed: {reason}"],
         "uncertainty": ["No statistical result is available; do not interpret any value."],
         "changes": [], "cleaning": {}, "figures": [], "artifacts": [],
         "output_contract_fulfilled": {},
         "attempted_steps": [{"name": s.get("name"), "rc": s.get("rc"), "seconds": s.get("seconds")} for s in steps],
         "run_summary": {"status": "failed", "reason": reason, "generated_at": now(), "entry": "run_all.py"}}
    for name, req in contract_fields_safe(case_path):
        r[name] = None
        r["output_contract_fulfilled"][name] = {"required": bool(req), "filled": False, "source": None}
    save(os.path.join(out_dir, "result.json"), r)
    rp = os.path.join(out_dir, "report.md")
    if not os.path.exists(rp):
        with open(rp, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"# 分析报告（失败占位）\n\n- case_id: {cid}\n- status: failed\n- 原因: {reason}\n"
                    "- 未产出可信统计结果；请查看 work/ 下日志与 limits。\n")
    return r


def simple_plan_from_profile(profile):
    """profile 驱动的保守计划：只做能保证跑通的问题（describe + 必要时 group_compare）。"""
    tables = {k: v for k, v in (profile.get("tables") or {}).items() if isinstance(v, dict) and "error" not in v}
    if not tables:
        return None
    key = next(iter(tables))
    t = tables[key]
    num = [str(c.get("name")).strip() for c in t.get("columns") or [] if c.get("kind") == "numeric"]
    cat = [str(c.get("name")).strip() for c in t.get("columns") or []
           if c.get("kind") != "numeric" and 2 <= (c.get("n_unique") or 0) <= 12]
    qs = []
    if num:
        qs.append({"id": "Q1", "type": "describe", "question": "主要数值变量的描述统计", "vars": num[:8]})
    grp = [c for c in cat if not c.lower().startswith("unnamed")]
    if grp and num:
        qs.append({"id": "Q%d" % (len(qs) + 1), "type": "group_compare",
                   "question": f"不同 {grp[0]} 组的 {num[0]} 是否存在差异", "outcome": num[0], "group": grp[0]})
    if not qs:
        qs.append({"id": "Q1", "type": "describe", "question": "表结构概述", "vars": []})
    return {"alpha": 0.05, "draft": False, "generated_by": "run_all.fallback",
            "notes": ["由 profile 自动生成的保守计划（仅 describe/基础分组比较）"],
            "cleaning": {"drop_duplicates": False, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
            "questions": qs}


def parse_bad_ids(out):
    ids = set()
    for line in (out or "").splitlines():
        s = line.strip()
        if not s.startswith("- "):
            continue
        s = s[2:].strip()
        if ":" in s:
            head = s.split(":", 1)[0].strip()
            if 0 < len(head) <= 24 and " " not in head:
                ids.add(head)
    return ids


def ensure_dirs():
    for d in ("",):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default=None)
    ap.add_argument("--plan", default=None)
    ap.add_argument("--time-budget", type=float, default=900.0)
    args = ap.parse_args()
    t0 = time.time()
    case_path = args.case or os.path.join(args.input, "case.json")
    steps = []
    if not os.path.isdir(args.input):
        print(f"FAIL: input 目录不存在: {args.input}")
        sys.exit(2)
    os.makedirs(args.work, exist_ok=True)
    os.makedirs(args.out, exist_ok=True)
    warn = []

    def step(name, script, sargs, timeout):
        left = args.time_budget - (time.time() - t0)
        to = max(5, min(timeout, int(left)))
        rc, o, e, sec = run(script, sargs, to)
        steps.append({"name": name, "script": script, "rc": rc, "seconds": sec})
        print(f"[{'ok' if rc == 0 else 'FAIL'}] {name} ({sec}s) rc={rc}"
              + (f" | {o.strip().splitlines()[-1][:160]}" if o.strip() else "")
              + (f" | {e.strip()[-160:]}" if rc != 0 and e.strip() else ""))
        return rc, o, e

    # 1) profile
    prof_path = os.path.join(args.work, "profile.json")
    rc, out, err = step("profile", "profile.py", ["--input", args.input, "--out", prof_path], 180)
    profile = load(prof_path, {}) if rc == 0 else {}
    if rc != 0 or not profile or not (profile.get("tables") or {}):
        write_fallback(args.out, case_path, f"profile failed rc={rc}: {err[-200:]}", steps)
        print("RUN_ALL failed (fallback result.json written)")
        sys.exit(0)

    # 2) plan
    plan_path = args.plan or os.path.join(args.work, "analysis_plan.json")
    plan = load(plan_path) if os.path.exists(plan_path) else None
    if not isinstance(plan, dict) or not (plan.get("questions") or []):
        rc, out, err = step("make_plan", "make_plan.py",
                            ["--input", args.input, "--profile", prof_path, "--out", plan_path, "--force"], 120)
        plan = load(plan_path) if rc == 0 else None
    if not isinstance(plan, dict) or not (plan.get("questions") or []):
        warn.append("make_plan 失败/空计划，改用 profile 保守计划")
        plan = simple_plan_from_profile(profile)
        if plan:
            plan_path = os.path.join(args.work, "analysis_plan.fallback.json")
            save(plan_path, plan)
    if not plan:
        write_fallback(args.out, case_path, "无法生成 analysis_plan", steps)
        print("RUN_ALL failed (fallback result.json written)")
        sys.exit(0)
    if plan.get("draft"):
        plan["draft"] = False
        plan.setdefault("notes", []).append("run_all.py 自动确认草稿（draft->false）")
        save(plan_path, plan)

    # 3) dry-run + 自动修计划（最多 6 轮）
    dry_ok = False
    for it in range(6):
        rc, out, err = step(f"dry-run#{it + 1}", "run_pipeline.py",
                            ["--plan", plan_path, "--input", args.input, "--work", args.work,
                             "--out", args.out, "--case", case_path, "--dry-run"], 120)
        if rc == 0:
            dry_ok = True
            break
        bad_ids = parse_bad_ids(out)
        cur = (plan.get("questions") or []) if isinstance(plan, dict) else []
        keep = [q for q in cur if str(q.get("id")) not in bad_ids]
        if bad_ids and keep and len(keep) < len(cur):
            removed = [q for q in cur if str(q.get("id")) in bad_ids]
            plan["questions"] = keep
            plan.setdefault("removed_questions", []).extend(
                {"id": q.get("id"), "type": q.get("type"), "question": str(q.get("question"))[:120],
                 "reason": "dry-run 未通过（列/字段不合法）"} for q in removed)
            plan.setdefault("notes", []).append(f"run_all 移除了 {len(removed)} 个 dry-run 不通过的问题")
            save(plan_path, plan)
            continue
        # 全部问题都不合法 / 结构问题 → 用 profile 保守计划重来
        fb = simple_plan_from_profile(profile)
        if fb and fb["questions"] != cur:
            warn.append("dry-run 未通过，改用 profile 保守计划")
            plan = fb
            plan_path = os.path.join(args.work, "analysis_plan.fallback.json")
            save(plan_path, plan)
            continue
        break
    if not dry_ok:
        warn.append("dry-run 最终未 PASS，继续尝试执行（产物可能 partial）")

    # 4) pipeline
    rc, out, err = step("pipeline", "run_pipeline.py",
                        ["--plan", plan_path, "--input", args.input, "--work", args.work,
                         "--out", args.out, "--case", case_path], 600)
    rp = os.path.join(args.out, "result.json")
    r = load(rp) if os.path.exists(rp) else None
    if rc != 0:
        # 若分析失败/无结果且还有时间：用保守计划重跑一次（只补能跑通的）
        left = args.time_budget - (time.time() - t0)
        if left > 60 and (not isinstance(r, dict) or r.get("status") == "failed"
                          or not (r.get("results") or [])):
            warn.append("首次 pipeline 未成功，改用 profile 保守计划重试一次")
            fb = simple_plan_from_profile(profile)
            if fb:
                fb_path = os.path.join(args.work, "analysis_plan.fallback.json")
                save(fb_path, fb)
                rc2, out2, err2 = step("pipeline-retry", "run_pipeline.py",
                                       ["--plan", fb_path, "--input", args.input, "--work", args.work,
                                        "--out", args.out, "--case", case_path], 600)
                r = load(rp) if os.path.exists(rp) else None
                rc = rc2

    # 5) selfcheck（只记录，不改产物）
    if os.path.exists(rp):
        sc_rc, sc_out, sc_err = step("selfcheck", "selfcheck.py",
                                     ["--out", args.out, "--case", case_path, "--work", args.work], 180)
        selfcheck_pass = (sc_rc == 0)
    else:
        selfcheck_pass = False

    # 5b) 独立复核（从清洗表重算 + 报告 claim 回查 + 交付完整性）
    audit_pass = False
    if os.path.exists(rp):
        au_rc, au_out, au_err = step("audit", "audit.py",
                                     ["--out", args.out, "--work", args.work, "--case", case_path], 180)
        audit_pass = (au_rc == 0)
        if not audit_pass:
            warn.append("audit 未通过（见 out/verification.json / audit_report.md）")

    # 6) 保证 result.json 存在
    if not os.path.exists(rp):
        r = write_fallback(args.out, case_path, f"no result.json after pipeline rc={rc}: {err[-200:]}", steps)
    else:
        r = load(rp, {}) or {}

    # 若 result 缺 status/summary 等必填字段，补齐但不改数值
    changed = False
    for k, dv in (("case_id", case_id_of(case_path)), ("status", "partial"), ("results", []),
                  ("limitations", []), ("limits", []), ("uncertainty", []), ("figures", [])):
        if k not in r or r.get(k) is None:
            r[k] = dv
            changed = True
    if warn:
        r.setdefault("limits", [])
        for w in warn:
            if w not in r["limits"]:
                r["limits"].append(w)
        r["limitations"] = r["limits"]
        changed = True
    r["run_summary"] = {"status": r.get("status"), "selfcheck_passed": selfcheck_pass,
                        "audit_passed": audit_pass,
                        "elapsed_s": round(time.time() - t0, 2), "entry": "run_all.py",
                        "steps": steps, "warnings": warn, "finished_at": now()}
    save(rp, r)

    # 报告兜底（report 段失败时也有一份可读说明）
    rep = os.path.join(args.out, "report.md")
    if not os.path.exists(rep):
        with open(rep, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"# 分析报告（自动摘要）\n\n- case_id: {r.get('case_id')}\n- status: {r.get('status')}\n"
                    f"- 结果条数: {len(r.get('results') or [])}\n\n## 限制\n"
                    + "\n".join(f"- {x}" for x in (r.get("limits") or ["无"])) + "\n")

    print(f"RUN_ALL {r.get('status')} | results={len(r.get('results') or [])} | "
          f"selfcheck={'PASS' if selfcheck_pass else 'FAIL'} | audit={'PASS' if audit_pass else 'FAIL'} | "
          f"elapsed={round(time.time() - t0, 1)}s | out={args.out}")
    if not selfcheck_pass and r.get("status") == "success":
        print("WARN: selfcheck 未通过，请查看 out/quality_checks.json")
    sys.exit(0)


if __name__ == "__main__":
    main()
