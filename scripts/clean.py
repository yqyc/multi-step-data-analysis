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
    drop_dup = cl.get("drop_duplicates", True)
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
             if f["rel"].lower().endswith((".csv", ".tsv", ".sqlite", ".db", ".xlsx", ".xls"))]
    for f in files:
        try:
            ts = load_tables(f["path"])
        except Exception as e:  # noqa
            log["tables"][f["rel"]] = {"error": str(e)[:200]}
            continue
        for tname, df in ts.items():
            if df is None:
                continue
            key = f["rel"] if tname == os.path.splitext(os.path.basename(f["path"]))[0] else f"{f['rel']}::{tname}"
            tlog = {"n_before": int(len(df)), "steps": []}
            d = df.copy()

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
                    d.loc[hit, c] = pd.NA if not pd.api.types.is_numeric_dtype(s) else float("nan")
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
            if drop_dup:
                before = len(d)
                dup_n = int(d.duplicated().sum()) if not dedupe_subset else int(d.duplicated(subset=dedupe_subset).sum())
                risky = (d.shape[1] <= 3) or (before > 0 and dup_n / before > 0.3)
                if dup_n == 0:
                    tlog["steps"].append({"step": "drop_duplicates", "n_removed": 0, "subset": dedupe_subset})
                elif risky and not dedupe_subset:
                    tlog["steps"].append({"step": "duplicates_kept", "n_found": dup_n,
                                          "note": "列数≤3 或重复占比>30%：疑似真实重复观测，未删除（需要删请在 plan 写 dedupe_subset）"})
                else:
                    if dedupe_subset:
                        d = d.drop_duplicates(subset=dedupe_subset, keep="first")
                    else:
                        d = d.drop_duplicates(keep="first")
                    tlog["steps"].append({"step": "drop_duplicates", "n_removed": int(before - len(d)),
                                          "subset": dedupe_subset})

            # 4) 异常值：IQR 规则，只标不删（除非 plan 明说 remove）
            out_rule = outlier or {}
            act = out_rule.get("action", "flag")
            k = float(out_rule.get("k", 1.5))
            flagged = {}
            if act != "none":
                for c in d.columns:
                    if not pd.api.types.is_numeric_dtype(d[c]):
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
    print(f"OK: 清洗完成 {len(tables_out)} 张表 -> {clean_dir} | 日志 {os.path.join(args.work, 'clean_log.json')}")
    if not tables_out:
        sys.exit(2)


if __name__ == "__main__":
    main()
