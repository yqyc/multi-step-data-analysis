#!/usr/bin/env python3
"""contract_map.py — output_contract 字段映射与产物索引（零模型请求）。

case.json 的 output_contract 可能是 dict / list[str] / list[dict]。本模块把每个契约字段
映射到真实产物（清洗表、统计结果、图表、报告、代码、查询、质量检查、证据三件套……），
写回 result.json 并在 out/contract_map.json 记录每个字段的来源；映射不到才置 null 并写 limits。

用法（由 analyze.py / run_pipeline.py 调用）：
    from contract_map import contract_fields, finalize
    result = finalize(out_dir, work_dir, result, case)
"""
import glob
import hashlib
import json
import os
import re
import shutil

EVIDENCE_FILES = ("pipeline_state.json", "run_manifest.json", "run_ledger.jsonl",
                  "clean_log.json", "profile.json", "field_map.json", "field_alignment.json",
                  "cleaning_audit.json", "cleaning_impact.csv")


def _load(p, d=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return d


def _save(p, obj):
    os.makedirs(os.path.dirname(os.path.abspath(p)) or ".", exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def _sha(p):
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def contract_fields(case):
    """Return [(name, required)] from case.json output_contract (all supported shapes).

    支持：list[str]、list[dict]（name/key/field/id + required）、dict[name->bool/spec]、
    JSON-Schema 形（{type, properties, required}）、{fields/required_files/...} 包装形。
    """
    raw = (case or {}).get("output_contract")
    if raw is None:
        raw = (case or {}).get("outputContract")
    if raw is None:
        raw = (case or {}).get("contract")
    out = []
    seen = set()

    def add(nm, req=True):
        nm = str(nm)
        if nm and nm not in seen:
            seen.add(nm)
            out.append((nm, bool(req)))

    def from_list(lst):
        for it in lst or []:
            if isinstance(it, str):
                add(it, True)
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("key") or it.get("field") or it.get("id")
                if nm:
                    add(nm, it.get("required", True))

    def from_obj(obj):
        if isinstance(obj, dict):
            if isinstance(obj.get("properties"), dict):
                reqs = obj.get("required") or []
                props = obj["properties"]
                for k, v in props.items():
                    if isinstance(reqs, list) and reqs:
                        req = k in reqs
                    elif isinstance(v, dict) and "required" in v:
                        req = bool(v.get("required"))
                    else:
                        req = True
                    add(k, req)
                return True
            for k in ("fields", "required_files", "requiredFields", "outputs", "deliverables", "artifacts"):
                if k in obj:
                    v = obj[k]
                    if isinstance(v, list):
                        from_list(v)
                        if k == "required_files":
                            pass
                        return True
                    if isinstance(v, dict):
                        for kk, vv in v.items():
                            add(kk, vv if isinstance(vv, bool) else (vv.get("required", True) if isinstance(vv, dict) else True))
                        return True
            if isinstance(obj.get("required"), list) and all(isinstance(x, str) for x in obj["required"]):
                for nm in obj["required"]:
                    add(nm, True)
                return True
        return False

    if isinstance(raw, str):
        add(raw, True)
    elif isinstance(raw, list):
        from_list(raw)
    elif isinstance(raw, dict):
        if not from_obj(raw):
            for k, v in raw.items():
                if isinstance(v, bool):
                    add(k, v)
                elif isinstance(v, dict):
                    add(k, v.get("required", True))
                elif v is None:
                    add(k, True)
                else:
                    add(k, True)
    return out

def _norm(s):
    return "".join(ch.lower() for ch in str(s) if ch.isalnum())


def prepare_outputs(out_dir, work_dir):
    """Copy cleaned tables, analysis scripts and evidence files into out/ so deliverables are self-contained."""
    os.makedirs(out_dir, exist_ok=True)
    clean_src = os.path.join(work_dir, "clean")
    clean_dst = os.path.join(out_dir, "clean")
    cleaned = []
    if os.path.isdir(clean_src):
        os.makedirs(clean_dst, exist_ok=True)
        for fn in sorted(os.listdir(clean_src)):
            if fn.lower().endswith(".csv"):
                shutil.copyfile(os.path.join(clean_src, fn), os.path.join(clean_dst, fn))
                cleaned.append(os.path.join(clean_dst, fn))
    if not cleaned:
        cleaned = sorted(glob.glob(os.path.join(work_dir, "clean", "*.csv")))
    ev_dst = os.path.join(out_dir, "evidence")
    os.makedirs(ev_dst, exist_ok=True)
    for fn in EVIDENCE_FILES:
        src = os.path.join(work_dir, fn)
        if os.path.exists(src):
            try:
                shutil.copyfile(src, os.path.join(ev_dst, fn))
            except Exception:
                pass
    # copy the scripts that produced the run (code deliverable)
    here = os.path.dirname(os.path.abspath(__file__))
    code_dst = os.path.join(out_dir, "code")
    os.makedirs(code_dst, exist_ok=True)
    for fn in sorted(os.listdir(here)):
        if fn.endswith(".py"):
            try:
                shutil.copyfile(os.path.join(here, fn), os.path.join(code_dst, fn))
            except Exception:
                pass
    # 额外把工作区里的审计/字典/声明文件带到 out 根（若已生成）
    for src_name, dst_name in (("data_dictionary.json", "data_dictionary.json"),
                               ("cleaning_audit.json", "cleaning_audit.json"),
                               ("cleaning_impact.csv", "cleaning_impact.csv")):
        sp = os.path.join(work_dir, src_name)
        if os.path.exists(sp):
            try:
                shutil.copyfile(sp, os.path.join(out_dir, dst_name))
            except Exception:
                pass
    return cleaned


def _first_list(paths):
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None


def build_artifacts(out_dir, work_dir, result):
    """Collect every deliverable category once; resolvers below pick from this dict."""
    cleaned = sorted(glob.glob(os.path.join(out_dir, "clean", "*.csv")))
    if not cleaned:
        cleaned = sorted(glob.glob(os.path.join(work_dir, "clean", "*.csv")))
    code_files = sorted(glob.glob(os.path.join(out_dir, "code", "*.py")))
    if not code_files:
        here = os.path.dirname(os.path.abspath(__file__))
        code_files = sorted(glob.glob(os.path.join(here, "*.py")))
    figures = [str(f) for f in (result.get("figures") or []) if f]
    figure_index = result.get("figure_index") or ([it for it in (_load(os.path.join(out_dir, "figure_index.json"), []) or [])])
    results = result.get("results") or []
    stats_results = [r for r in results if r.get("type") not in ("sql_query", "describe")]
    describe_results = [r for r in results if r.get("type") == "describe"]
    regression_results = [r for r in results if r.get("type") in ("regression", "linear_regression", "ols")]
    queries = result.get("query_results")
    if queries is None:
        queries = [r for r in results if r.get("type") in ("sql_query", "sql")]
    report_path = os.path.join(out_dir, "report.md")
    state = _load(os.path.join(work_dir, "pipeline_state.json"), {}) or {}
    manifest = _load(os.path.join(work_dir, "run_manifest.json"), {}) or {}
    clean_log = _load(os.path.join(work_dir, "clean_log.json"), {}) or {}
    profile = _load(os.path.join(work_dir, "profile.json"), {}) or {}
    align = _load(os.path.join(work_dir, "field_alignment.json"), {}) or {}
    field_map = _load(os.path.join(work_dir, "field_map.json"), {}) or {}
    snapshot = manifest.get("input_snapshot")
    if snapshot is None:
        snap = []
        for f in (profile.get("files") or []):
            rel = f.get("rel")
            if rel and rel.lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
                p = os.path.join(profile.get("input_dir") or "", rel)
                snap.append({"rel": rel, "sha256": _sha(p) if os.path.exists(p) else None,
                             "bytes": f.get("size")})
        snapshot = snap
    out_files = []
    for dp, _, fns in os.walk(out_dir):
        for fn in sorted(fns):
            out_files.append(os.path.relpath(os.path.join(dp, fn), out_dir).replace("\\", "/"))
    durations = []
    for s in (state.get("stages") or {}).values():
        if isinstance(s, dict) and s.get("duration_s") is not None:
            durations.append(float(s.get("duration_s") or 0))
    timing = {"stage_duration_s": {k: (v or {}).get("duration_s") for k, v in (state.get("stages") or {}).items()
                                   if isinstance(v, dict)},
              "total_stage_elapsed_s": round(sum(durations), 2) if durations else None,
              "updated": state.get("updated") or state.get("finished")}
    quality = result.get("quality_checks") or {
        "pipeline_status": state.get("status"),
        "stages": {k: (v or {}).get("status") for k, v in (state.get("stages") or {}).items() if isinstance(v, dict)},
        "artifacts_present": sorted(out_files),
        "note": "final selfcheck verdict is written to out/quality_checks.json by selfcheck.py",
    }
    interpretations = [{"qid": r.get("qid"), "type": r.get("type"), "text": r.get("interpretation")}
                       for r in results if r.get("interpretation")]
    summary_text = " ".join((r.get("interpretation") or "") for r in results if r.get("interpretation"))[:1500]
    field_tables = {}
    for k, t in (align.get("tables") or {}).items():
        field_tables[k] = {"columns": t.get("canonical_names"), "units": t.get("units"),
                           "dict_documented": t.get("dict_documented"), "renamed": t.get("renamed")}
    cleaned_summary = []
    for k, t in (clean_log.get("tables") or {}).items():
        if "error" in t:
            continue
        cleaned_summary.append({"table": k, "n_before": t.get("n_before"), "n_after": t.get("n_after"),
                                "steps": t.get("steps"), "file": t.get("cleaned_file")})
    arts = {
        "cleaned_data": cleaned, "cleaned_tables": cleaned_summary,
        "results": results, "statistical_results": stats_results, "describe_results": describe_results,
        "regression_results": regression_results, "query_results": queries,
        "effect_sizes": result.get("effect_sizes") or [], "confidence_intervals": result.get("confidence_intervals") or [],
        "assumptions": result.get("assumptions") or [], "interpretations": interpretations,
        "methods": {"summary": "；".join(
                        f"{r.get('qid')}:{r.get('type')}({r.get('test') or r.get('design') or 'n/a'})" for r in results),
                    "by_question": [{"qid": r.get("qid"), "type": r.get("type"),
                                     "method": r.get("test") or r.get("design"),
                                     "n": r.get("n"), "alpha": r.get("alpha")} for r in results]},
        "regression_results_empty": {"n_models": 0, "models": [],
                                     "note": "no regression question was requested/performed in this run"},
        "query_results_empty": {"n_queries": 0, "queries": [],
                                "note": "no SQL query was requested/performed in this run"},
        "summary_text": summary_text,
        "figures": figures, "figure_index": figure_index,
        "report_path": report_path if os.path.exists(report_path) else None,
        "code": code_files, "quality_checks": quality,
        "limitations": result.get("limitations") or result.get("limits") or [],
        "uncertainty": result.get("uncertainty") or [],
        "cleaning": result.get("cleaning") or {}, "cleaning_rules": clean_log.get("rules") or {},
        "cleaning_log_tables": cleaned_summary,
        "cleaning_audit": clean_log.get("cleaning_audit") or _load(os.path.join(work_dir, "cleaning_audit.json"), {}),
        "field_map": field_map, "field_alignment": field_tables,
        "data_dictionary": (_load(os.path.join(out_dir, "data_dictionary.json"), None)
                            or _load(os.path.join(work_dir, "data_dictionary.json"), None)
                            or (profile.get("dictionaries") or [])),
        "verification": result.get("verification") or _load(os.path.join(out_dir, "verification.json"), {}),
        "claims": _load(os.path.join(out_dir, "report_claims.json"), None) or _load(os.path.join(out_dir, "report_numbers.json"), []),
        "figure_captions": os.path.join(out_dir, "figure_captions.md") if os.path.exists(os.path.join(out_dir, "figure_captions.md")) else None,
        "lineage": [{"qid": r.get("qid"), "type": r.get("type"), **(r.get("data_source") or {})}
                    for r in results if r.get("data_source")],
        "pipeline": result.get("pipeline") or {"status": state.get("status"),
                                                "stages": state.get("stages")},
        "reproducibility": result.get("reproducibility") or {}, "manifest": manifest,
        "input_snapshot": snapshot, "profile_tables": {k: {"n_rows": v.get("n_rows"), "n_cols": v.get("n_cols"),
                                                            "columns": [c.get("name") for c in (v.get("columns") or [])]}
                                                        for k, v in (profile.get("tables") or {}).items() if isinstance(v, dict)},
        "artifacts": out_files, "artifacts_abs": [os.path.join(out_dir, f) for f in out_files],
        "evidence": sorted([os.path.join(out_dir, "evidence", f) for f in os.listdir(os.path.join(out_dir, "evidence"))]
                           + [os.path.join(out_dir, f) for f in os.listdir(out_dir) if f in ("verification.json", "audit_report.md", "report_claims.json", "cleaning_audit.json", "cleaning_impact.csv")]
                           ) if os.path.isdir(os.path.join(out_dir, "evidence")) else [],
        "profile_tables": {k: {"n_rows": v.get("n_rows"), "n_cols": v.get("n_cols"),
                               "columns": [c.get("name") for c in (v.get("columns") or [])]}
                           for k, v in (profile.get("tables") or {}).items() if isinstance(v, dict)},
        "timing": timing, "changes": result.get("changes") or [],
    }
    return arts


def resolve(field, result, arts):
    """Map one contract field name to (value, source). Returns (None, None) when unknown."""
    f = _norm(field)
    raw_l = str(field).lower()
    _zh = [("清洗", "clean"), ("统计", "stat"), ("回归", "regress"), ("模型", "regress"),
           ("可视化", "fig"), ("图表", "fig"), ("图", "fig"), ("报告", "report"), ("说明", "report"),
           ("代码", "code"), ("脚本", "code"), ("质量", "quality"), ("校验", "quality"),
           ("检查", "quality"), ("限制", "limit"), ("局限", "limit"), ("不确定", "uncertain"),
           ("字典", "dictionary"), ("字段", "field"), ("可复现", "reproduc"), ("复现", "reproduc"),
           ("证据", "evidence"), ("溯源", "lineage"), ("血缘", "lineage"), ("查询", "quer"),
           ("数据库", "quer"), ("输入", "input"), ("快照", "input"), ("产物", "artifact"),
           ("交付", "artifact"), ("文件", "artifact"), ("摘要", "summary"), ("结论", "interpret"),
           ("发现", "interpret"), ("解读", "interpret"), ("效应", "effect"), ("区间", "confidence"),
           ("前提", "assumption"), ("假设", "assumption"), ("变化", "change"), ("变更", "change"),
           ("方法", "method"), ("流程", "pipeline"), ("日志", "cleanlog"), ("图注", "caption")]
    _raw_name = str(field)
    for _k, _v in _zh:
        if _k in _raw_name:
            f = f + _v

    def pick(key, src=None):
        v = arts.get(key)
        if v is None or (isinstance(v, (list, dict, str)) and len(v) == 0):
            return None, None
        return v, src or ("artifacts." + key)

    def has(*kw):
        return any(k in f for k in kw)

    # order matters: specific before generic
    if has("clean"):
        if has("audit", "impact", "reconcil", "log", "rule", "step", "action", "missing", "outlier", "dedup", "change"):
            v, s = pick("cleaning_audit")
            if v is not None:
                return v, s
            v, s = pick("cleaning")
            return (v, s) if v is not None else pick("cleaning_rules")
        v, s = pick("cleaned_data")
        if v is not None:
            return v, s
        return pick("cleaned_tables")
    if has("verif", "audit", "selfcheck", "valid"):
        v, s = pick("verification")
        return (v, s) if v is not None else pick("quality_checks")
    if has("outlier", "missing", "duplicate", "imput", "sentinel", "dedup"):
        v, s = pick("cleaning_audit")
        return (v, s) if v is not None else pick("cleaning")
    if has("quality", "qc", "gate", "dataquality"):
        v, s = pick("verification")
        return (v, s) if v is not None else pick("quality_checks")
    if has("evidence", "proof", "supporting"):
        v, s = pick("evidence")
        if v is not None:
            return v, s
    if has("describe", "descriptive"):
        return pick("describe_results") if pick("describe_results")[0] is not None else pick("results")
    if has("claim",):
        return pick("claims")
    if has("lineage", "provenance", "rowid", "row_id", "source_rows"):
        return pick("lineage") if pick("lineage")[0] is not None else result.get("results")
    if has("caption",):
        v, s = pick("figure_captions")
        return (v, s) if v is not None else pick("figure_index")
    if has("sql", "quer", "database", "dbquery"):
        v, s = pick("query_results")
        return (v, s) if v is not None else pick("query_results_empty")
    if has("regress", "model", "coefficient", "predict"):
        v, s = pick("regression_results")
        return (v, s) if v is not None else pick("regression_results_empty")
    if has("method", "protocol", "workflow"):
        v, s = pick("methods")
        if v is not None:
            return v, s
    if has("effect",):
        return pick("effect_sizes")
    if has("confidence", "ci95", "ci_") or f in ("ci",):
        return pick("confidence_intervals")
    if has("assumption", "normality", "levene", "diagnos", "shapiro"):
        return pick("assumptions")
    if has("fig", "chart", "plot", "visual", "image"):
        if has("index", "why", "choice", "reason"):
            return pick("figure_index")
        return pick("figures")
    if has("fignum", "figurecount"):
        v = arts.get("figures") or []
        return len(v), "len(artifacts.figures)"
    if has("report", "writeup", "narrative", "markdown"):
        return pick("report_path")
    if re.search(r"(?:^|[_\- ])(code|script|scripts|program|programs)(?:$|[_\- ])|codefiles|codes(?:$|[_\- ])", raw_l):
        return pick("code")
    if has("quality", "check", "validate", "qc", "gate", "selfcheck"):
        return pick("quality_checks")
    if has("uncertain", "limit", "caveat", "risk", "caveats"):
        if has("uncertain"):
            u = result.get("uncertainty")
            if isinstance(u, list) and u:
                return u, "result.uncertainty"
        return pick("limitations")
    if has("dictionary", "codebook", "datadict"):
        v, s = pick("data_dictionary")
        if v is not None:
            return v, s
    if has("align"):
        return pick("field_alignment")
    if has("profile", "tableshape", "tablesummary", "tableoverview"):
        v, s = pick("profile_tables")
        if v is not None:
            return v, s
    if has("dict", "schema", "fieldmap", "fields", "fieldlist", "column", "variable", "variables"):
        v, s = pick("field_map")
        return (v, s) if v is not None else pick("field_alignment")
    if has("pipeline", "stage", "state", "step"):
        return pick("pipeline")
    if has("manifest") and not has("reproduc"):
        return pick("manifest")
    if has("manifest", "reproduc", "version", "env", "runtime", "provenance"):
        v, s = pick("reproducibility")
        return (v, s) if v is not None else pick("manifest")
    if has("input", "raw", "source", "snapshot", "original", "sha", "hash"):
        return pick("input_snapshot")
    if has("time", "elapsed", "duration", "latency"):
        return pick("timing")
    if has("artifact", "deliver", "output", "file", "product", "bundle"):
        return pick("artifacts")
    if has("change", "diff", "revision"):
        return pick("changes")
    if has("interpret", "conclusion", "insight", "finding", "narrative"):
        if has("list", "all", "each"):
            return pick("interpretations")
        v, s = pick("summary_text")
        return (v, s) if v is not None else pick("interpretations")
    if has("stat", "test", "pvalue", "p_value", "hypothes", "analysis", "result", "group", "comparison", "posthoc", "inference"):
        return pick("results")
    if has("summary", "abstract", "overview"):
        v, s = pick("summary_text")
        return (v, s) if v is not None else pick("interpretations")
    if has("describe", "descriptive"):
        return pick("describe_results")
    if has("table", "data", "dataset", "cleaned"):
        return pick("cleaned_tables") if has("summary", "log") else pick("cleaned_data")
    if field in result and result.get(field) is not None:
        return result.get(field), "result." + field
    # fuzzy: normalized key contained in an existing result key or vice versa
    for k, v in result.items():
        if v is None or isinstance(v, (dict, list)) and not v:
            continue
        nk = _norm(k)
        if f and (f in nk or nk in f):
            return v, "result." + k
    return None, None


def _rel_val(v, out_dir, work_dir):
    """把交付目录内/工作清洗目录内的绝对路径转成交付相对 posix 路径（契约字段值更可移植）。"""
    if isinstance(v, str):
        if not (os.path.isabs(v) or (len(v) > 2 and v[1] == ":")):
            return v
        try:
            ap = os.path.abspath(v)
            od = os.path.abspath(out_dir)
            wd = os.path.abspath(work_dir)
            if ap == od:
                return "."
            if ap.startswith(od + os.sep):
                return os.path.relpath(ap, od).replace("\\", "/")
            if ap.startswith(wd + os.sep):
                rel = os.path.relpath(ap, wd).replace("\\", "/")
                cand = os.path.join(out_dir, rel)
                if os.path.exists(cand):
                    return rel
                base = os.path.basename(ap)
                for sub in ("clean", "evidence", "code", "figures", "query_results"):
                    for cand2 in (os.path.join(out_dir, sub, base),):
                        if os.path.exists(cand2):
                            return f"{sub}/{base}"
        except Exception:
            return v
        return v
    if isinstance(v, list):
        return [_rel_val(x, out_dir, work_dir) for x in v]
    if isinstance(v, dict):
        return {k: _rel_val(x, out_dir, work_dir) for k, x in v.items()}
    return v


def apply_contract(out_dir, work_dir, result, case, write=True):
    """Fill every output_contract field in result from real artifacts; record mapping."""
    arts = build_artifacts(out_dir, work_dir, result)
    limits = [x for x in (result.get("limitations") or []) if not str(x).startswith("契约字段 ")]
    limit_keys = {str(x) for x in limits}
    mapping = result.get("output_contract_fulfilled")
    if not isinstance(mapping, dict):
        mapping = {}
    for name, req in contract_fields(case):
        val, src = resolve(name, result, arts)
        if val is None and name in result and result.get(name) is not None:
            val, src = result.get(name), "result." + name
        val = _rel_val(val, out_dir, work_dir)
        result[name] = val
        filled = val is not None
        old = mapping.get(name) or {}
        # keep a previously-filled mapping unless this pass found something
        if filled or not old.get("filled"):
            src_out = src
            if (old.get("source") and str(old.get("source")).startswith(("artifacts.", "out/"))
                    and src == "result." + name):
                src_out = old["source"]  # 二次映射只是读回已写入的 result.X，保留第一次的真实来源
            mapping[name] = {"required": bool(req), "filled": bool(filled), "source": src_out}
        if not filled and req:
            msg = f"契约字段 {name} 未找到对应产物，已置 null"
            if msg not in limit_keys:
                limits.append(msg)
                limit_keys.add(msg)
    result["limitations"] = limits
    result["limits"] = limits
    result["output_contract_fulfilled"] = mapping
    if write:
        _save(os.path.join(out_dir, "result.json"), result)
        _save(os.path.join(out_dir, "contract_map.json"), mapping)
    return result


def finalize(out_dir, work_dir, case):
    """Pipeline end hook: copy deliverables, refresh result.json contract fields, timing, evidence."""
    rp = os.path.join(out_dir, "result.json")
    result = _load(rp, None)
    if not isinstance(result, dict):
        return None
    prepare_outputs(out_dir, work_dir)
    arts = build_artifacts(out_dir, work_dir, result)
    result["cleaned_data"] = arts["cleaned_data"]
    result["cleaned_tables"] = arts["cleaned_tables"]
    result["report_path"] = arts["report_path"] or os.path.join(out_dir, "report.md")
    result["statistics_path"] = os.path.join(out_dir, "stats.json")
    result["code_files"] = arts["code"]
    result["input_snapshot"] = arts["input_snapshot"]
    result["timing"] = arts["timing"]
    result["query_results"] = result.get("query_results") or arts["query_results"] or []
    result["evidence_files"] = [os.path.join(out_dir, "evidence", fn) for fn in EVIDENCE_FILES
                                if os.path.exists(os.path.join(out_dir, "evidence", fn))]
    result["quality_checks"] = arts["quality_checks"]
    result["artifacts"] = arts["artifacts"]
    result.pop("output_contract_fulfilled", None)  # recompute fresh at finalize
    result = apply_contract(out_dir, work_dir, result, case, write=True)
    _save(os.path.join(out_dir, "manifest.json"), {
        "case_id": result.get("case_id"), "status": result.get("status"),
        "artifacts": arts["artifacts"], "contract_fields": contract_fields(case),
        "generated_by": "multi-step-data-analysis v5.0",
    })
    return result
