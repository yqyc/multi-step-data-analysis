#!/usr/bin/env python3
"""clean.py — 按规则清洗并留痕（第 2 步，零模型请求）。

规则来自 analysis_plan.json 的 "cleaning" 段（都可省，有默认值）：
{
  "missing_codes": ["", "NA", "-999", -9999],
  "drop_duplicates": true,
  "dedupe_subset": null,
  "outlier": {"method": "iqr", "k": 1.5, "action": "flag"},
  "unit_conversions": {"col": {"from": "mg/L", "to": "ug/mL", "factor": 1000}}
}

不做任何静默修改：每步影响行数/数量都写入 cleaning_log.json；
默认只标异常值（flag）不删，删/填补都必须在 plan 里显式声明。

用法：python3 scripts/clean.py --plan /app/work/analysis_plan.json --input /input --work /app/work
"""
import json
import argparse
import os
import sys

from common import load_tables, list_input_files, read_json, write_json

DEFAULT_MISSING_STR = ["", "NA", "N/A", "na", "null", "NULL", "None", "NaN", "-", "?", "missing"]
DEFAULT_MISSING_NUM = [-999, -9999, -99999]  # 与 profile.SENTINELS_NUM 对齐


def safe_name(key):
    base = key.replace("::", "__").replace("/", "__").replace("\\", "__")
    if base.lower().endswith((".csv", ".tsv")):
        base = base.rsplit(".", 1)[0]
    return base + ".csv"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args()

    plan = read_json(args.plan, {})
    cl = (plan or {}).get("cleaning") or {}
    miss_str = [str(x).strip().lower() for x in (cl.get("missing_codes_str") or DEFAULT_MISSING_STR)]
    miss_num = cl.get("missing_codes_num") or DEFAULT_MISSING_NUM
    drop_dup = cl.get("drop_duplicates", False)  # 默认只记录不删；显式 true 才删
    dedupe_subset = cl.get("dedupe_subset") or None
    outlier = cl.get("outlier") or {"method": "iqr", "k": 1.5, "action": "flag"}
    miss_action = (cl.get("missing_action") or "keep").lower()  # keep / drop_rows / impute_median / impute_mean
    impute_cols = cl.get("impute_columns") or None
    unit_conv = cl.get("unit_conversions") or {}

    import pandas as pd
    clean_dir = os.path.join(args.work, "clean")
    os.makedirs(clean_dir, exist_ok=True)

    tables_out, log = {}, {"rules": {"missing_codes_str": miss_str, "missing_codes_num": miss_num,
                                     "drop_duplicates": drop_dup, "dedupe_subset": dedupe_subset,
                                     "outlier": outlier, "unit_conversions": unit_conv},
                           "tables": {}}

    files = [f for f in list_input_files(args.input)
             if f["rel"].lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls"))]
    for f in files:
        try:
            ts = load_tables(f["path"])
        except Exception as e:  # noqa
            log["tables"][f["rel"]] = {"error": str(e)[:200]}
            continue
        multi = len(ts) > 1
        for tname, df in ts.items():
            if df is None:
                continue
            key = f"{f['rel']}::{tname}" if multi else f["rel"]
            tlog = {"n_before": int(len(df)), "steps": []}
            d = df.copy()
            # 0) 字段名规整（与 stage_align 同一规则：去首尾空白 + 连续双空格合一）；实际应用到清洗表，保证 plan 用规整列名可跑
            _orig = [str(c) for c in d.columns]
            _canon = [str(c).strip().replace("  ", " ") for c in d.columns]
            _ren = [{"from": a, "to": b} for a, b in zip(_orig, _canon) if a != b]
            if _ren:
                d.columns = _canon
                tlog["steps"].append({"step": "rename_columns", "renamed": _ren})

            # 0b) 行级溯源：加原始行号列 _row_id（1-based，不含表头），后续清洗保留；供结果回指数据行
            if "_row_id" not in d.columns:
                d.insert(0, "_row_id", range(1, len(d) + 1))
                tlog["steps"].append({"step": "add_row_id", "column": "_row_id",
                                      "note": "原始行号(1-based，不含表头)，供行级溯源"})

            # 1) 哨兵/缺失码 → NaN（只按规则，不改数据）
            n_missing_total = 0
            per_col = {}
            for c in d.columns:
                s = d[c]
                if pd.api.types.is_numeric_dtype(s):
                    hit = s.isin(miss_num)
                    n = int(hit.sum())
                else:
                    low = s.astype(str).str.strip().str.lower()
                    hit = low.isin(miss_str) | s.isna()
                    n = int(hit.sum())
                    if str(s.dtype) == "object":
                        hit = hit | s.isna()
                if n:
                    if pd.api.types.is_numeric_dtype(s):
                        if not pd.api.types.is_float_dtype(s):
                            d[c] = s.astype("float64")
                        d.loc[hit, c] = float("nan")
                    else:
                        d.loc[hit, c] = pd.NA
                    per_col[str(c)] = n
                    n_missing_total += n
            tlog["steps"].append({"step": "missing_to_NA", "total": int(n_missing_total), "per_col": per_col})
            coerced = {}
            for c in list(d.columns):
                if pd.api.types.is_numeric_dtype(d[c]):
                    bn = int(d[c].isna().sum())
                    d[c] = pd.to_numeric(d[c], errors="coerce")
                    an = int(d[c].isna().sum())
                    if an > bn:
                        coerced[str(c)] = an - bn
            if coerced:
                tlog["steps"].append({"step": "coerce_to_numeric", "new_na": coerced})
            # 1b) 类型不符（文本列里混着数字与非数字）：≥80% 可解析为数字且存在非数字 token → 转数值并记新增缺失
            mixed = {}
            sent_after = {}
            for c in list(d.columns):
                if pd.api.types.is_numeric_dtype(d[c]):
                    continue
                s = d[c]
                present = s.notna()
                npres = int(present.sum())
                if npres < 3:
                    continue
                parsed = pd.to_numeric(s, errors="coerce")
                npar = int(parsed.notna().sum())
                nbad = npres - npar
                if npar > 0 and nbad > 0 and npar / npres >= 0.8:
                    hit = parsed.isin(miss_num)
                    nsent = int(hit.sum())
                    if nsent:
                        parsed = parsed.mask(hit, float("nan"))
                        sent_after[str(c)] = nsent
                    d[c] = parsed
                    mixed[str(c)] = {"n_parsed": npar - nsent, "n_new_na": nbad,
                                     "n_sentinel_na": nsent,
                                     "bad_examples": [str(x)[:20] for x in s[present & parsed.isna()].head(3)
                                                      if pd.to_numeric(pd.Series([x]), errors="coerce").isna().iloc[0]]}
            if sent_after:
                tlog["steps"].append({"step": "missing_to_NA", "total": int(sum(sent_after.values())),
                                      "per_col": sent_after, "note": "类型转数值后识别的数值哨兵码（如 -999）→NA"})
            if mixed:
                tlog["steps"].append({"step": "coerce_to_numeric", "new_na": {k: v["n_new_na"] for k, v in mixed.items()},
                                      "detail": mixed,
                                      "note": "文本列中 ≥80% 可解析为数字且存在非数字 token，按数值列处理；非数字项记为缺失并列入 changes"})

            # 2b) 缺失值处理动作（显式声明才做；默认 keep）
            if miss_action == "drop_rows":
                before_m = len(d)
                d = d.dropna()
                tlog["steps"].append({"step": "drop_missing_rows", "n_removed": int(before_m - len(d)),
                                      "rule": "删掉任一字段缺失的行（plan.cleaning.missing_action=drop_rows）"})
            elif miss_action in ("impute_median", "impute_mean"):
                filled = {}
                cols = impute_cols or [c for c in d.columns if pd.api.types.is_numeric_dtype(d[c])]
                for c in cols:
                    if c in d.columns and pd.api.types.is_numeric_dtype(d[c]):
                        n_fill = int(d[c].isna().sum())
                        if n_fill:
                            val = d[c].median() if miss_action == "impute_median" else d[c].mean()
                            d[c] = d[c].fillna(val)
                            filled[str(c)] = {"n_filled": n_fill, "value": round(float(val), 6)}
                if filled:
                    tlog["steps"].append({"step": "impute_missing", "method": miss_action, "filled": filled})

            # 2) 单位换算（plan 显式给系数）
            conv_log = {}
            for c, spec in (unit_conv or {}).items():
                if c in d.columns and isinstance(spec, dict):
                    factor = spec.get("factor")
                    if factor is not None:
                        d[c] = pd.to_numeric(d[c], errors="coerce") * float(factor)
                        conv_log[c] = {"from": spec.get("from"), "to": spec.get("to"), "factor": factor}
            if conv_log:
                tlog["steps"].append({"step": "unit_conversion", "done": conv_log})

            # 3) 重复行：列少或重复占比高 → 只报告不删（可能是真实重复观测）
            # 注意：_row_id 是行号辅助列（每行唯一），判断重复必须排除，否则永远查不到重复
            _dup_cols = [c for c in d.columns if c != "_row_id"]
            _orig_ncols = len(_dup_cols)
            before = len(d)
            dup_n = int(d.duplicated(subset=_dup_cols).sum()) if not dedupe_subset else int(d.duplicated(subset=dedupe_subset).sum())
            risky = (_orig_ncols <= 3) or (before > 0 and dup_n / before > 0.3)
            if dup_n == 0:
                tlog["steps"].append({"step": "drop_duplicates", "n_removed": 0, "subset": dedupe_subset})
            elif not drop_dup and not dedupe_subset:
                tlog["steps"].append({"step": "duplicates_kept", "n_found": dup_n, "n_removed": 0,
                                      "note": "默认只记录不删（完整重复行可能是真实重复观测）；确认属录入重复可在 plan 设 drop_duplicates:true 或 dedupe_subset"})
            elif dedupe_subset:
                _sub = [c for c in dedupe_subset if c in d.columns]
                d = d.drop_duplicates(subset=_sub, keep="first")
                tlog["steps"].append({"step": "drop_duplicates", "n_removed": int(before - len(d)),
                                      "subset": dedupe_subset})
            else:
                # 计划显式 drop_duplicates:true 时尊重指令；高风险形状只加一条提示，不改变用户明确要求
                d = d.drop_duplicates(subset=_dup_cols, keep="first")
                st_rec = {"step": "drop_duplicates", "n_removed": int(before - len(d)), "subset": dedupe_subset}
                if risky:
                    st_rec["note"] = "列数≤3 或重复占比>30%：已按计划显式要求删除重复，请确认属录入重复"
                tlog["steps"].append(st_rec)

            # 4) 异常值：IQR 规则，只标不删（除非 plan 明说 remove）
            out_rule = outlier or {}
            act = out_rule.get("action", "flag")
            k = float(out_rule.get("k", 1.5))
            flagged = {}
            if act != "none":
                for c in d.columns:
                    if c == "_row_id" or not pd.api.types.is_numeric_dtype(d[c]):
                        continue
                    s = d[c]
                    q1, q3 = s.quantile(0.25), s.quantile(0.75)
                    iqr = q3 - q1
                    lo, hi = q1 - k * iqr, q3 + k * iqr
                    mask = (s < lo) | (s > hi)
                    n = int(mask.sum())
                    if n:
                        flagged[str(c)] = {"n": n, "lower": round(float(lo), 4), "upper": round(float(hi), 4)}
                        if act == "remove":
                            flagged[str(c)]["n_removed"] = int(mask.sum())
                            d = d.loc[~mask]
                ostep = {"step": "outlier_iqr", "action": act, "k": k, "flagged": flagged}
                if act == "remove":
                    ostep["n_removed"] = int(sum(v.get("n_removed", 0) for v in flagged.values()))
                tlog["steps"].append(ostep)
            tlog["n_after"] = int(len(d))
            tlog["missing_after"] = int(d.isna().sum().sum())

            out_csv = os.path.join(clean_dir, safe_name(key))
            d.to_csv(out_csv, index=False)
            tlog["cleaned_file"] = out_csv
            tlog["n_cols"] = int(d.shape[1])
            tables_out[key] = out_csv
            log["tables"][key] = tlog
            print(f"  {key}: {tlog['n_before']} -> {tlog['n_after']} 行 | 缺失转NA {n_missing_total} 处 | 重复删 "
                  f"{sum(s.get('n_removed', 0) for s in tlog['steps'])} | 异常列 {list(flagged)}")

    log["clean_files"] = tables_out
    write_json(os.path.join(args.work, "clean_log.json"), log)

    # 清洗影响表与对账摘要（可复核：每步影响数量 + 行数守恒）
    impact = []
    audited = {}
    for k, t in log.get("tables", {}).items():
        if "error" in t:
            audited[k] = {"error": t.get("error")}
            continue
        removed_total = 0
        flagged_total = 0
        for st in t.get("steps") or []:
            nm = st.get("step")
            removed = int(st.get("n_removed") or 0)
            if nm == "drop_missing_rows":
                removed = int(st.get("n_removed") or 0)
            removed_total += removed
            fl = st.get("flagged") or {}
            if isinstance(fl, dict):
                for vv in fl.values():
                    if isinstance(vv, dict):
                        flagged_total += int(vv.get("n") or 0)
            extra = {kk: vv for kk, vv in st.items() if kk not in ("step", "flagged", "renamed")}
            impact.append({"table": k, "step": nm, "n_before": t.get("n_before"), "n_after": t.get("n_after"),
                           "n_removed": removed, "n_flagged": sum(int(vv.get("n") or 0) for vv in fl.values()
                                                                  if isinstance(vv, dict)) if isinstance(fl, dict) else 0,
                           "detail": json.dumps(extra, ensure_ascii=False, default=str)[:300]})
        rec = {"n_before": t.get("n_before"), "n_after": t.get("n_after"), "n_removed_total": removed_total,
               "n_flagged_total": flagged_total,
               "reconciled": (t.get("n_before") is not None and t.get("n_after") is not None
                              and int(t["n_after"]) == int(t["n_before"]) - removed_total),
               "cleaned_file": t.get("cleaned_file"), "steps": len(t.get("steps") or [])}
        audited[k] = rec
    log["cleaning_audit"] = {"tables": audited, "all_reconciled": all(
        v.get("reconciled") for v in audited.values() if "error" not in v)}
    write_json(os.path.join(args.work, "clean_log.json"), log)
    write_json(os.path.join(args.work, "cleaning_audit.json"), log["cleaning_audit"])
    import csv as _csv
    with open(os.path.join(args.work, "cleaning_impact.csv"), "w", encoding="utf-8", newline="") as _f:
        w = _csv.DictWriter(_f, fieldnames=["table", "step", "n_before", "n_after", "n_removed", "n_flagged", "detail"])
        w.writeheader()
        for row in impact:
            w.writerow(row)
    print(f"OK: 清洗完成 {len(tables_out)} 张表 -> {clean_dir} | 日志 {os.path.join(args.work, 'clean_log.json')}"
          f" | 影响表 cleaning_impact.csv / cleaning_audit.json")
    if not tables_out:
        sys.exit(2)


if __name__ == "__main__":
    main()
