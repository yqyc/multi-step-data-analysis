#!/usr/bin/env python3
"""profile.py — 数据概览（第 1 步，零模型请求）。

读 /input 下的所有数据文件（csv/tsv/sqlite/xlsx），输出每张表的：
行列数、列类型、缺失（含 -999/NA/空 等哨兵）、重复行、取值分布、候选分组/数值列。
同时列出数据字典文件（模型读它来确认字段语义与单位）。

用法：python3 scripts/profile.py --input /input --out /app/work/profile.json
"""
import argparse
import os
import sys

from common import find_dictionary, list_input_files, load_tables, write_json

SENTINELS_NUM = {-999, -9999, -99999, -99, -999.0, -9999.0}
SENTINELS_STR = {"", "na", "n/a", "null", "none", "nan", "-", "?", "missing", "-999", "-9999"}


def col_kind(s):
    import pandas as pd
    if pd.api.types.is_numeric_dtype(s):
        return "numeric"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "datetime"
    return "categorical_or_text"


def profile_df(df):
    import pandas as pd
    cols = []
    for c in df.columns:
        s = df[c]
        info = {"name": str(c), "dtype": str(s.dtype), "kind": col_kind(s)}
        n_null = int(s.isna().sum())
        low = s.astype(str).str.strip().str.lower()
        n_sent = int(low.isin(SENTINELS_STR).sum())
        info["missing_na"] = n_null
        info["missing_sentinel_like"] = n_sent
        info["n_unique"] = int(s.nunique(dropna=True))
        if info["kind"] == "numeric":
            x = pd.to_numeric(s, errors="coerce")
            info["numeric_sentinel_hits"] = int(x.isin(list(SENTINELS_NUM)).sum())
            info["min"] = None if x.dropna().empty else round(float(x.min()), 4)
            info["max"] = None if x.dropna().empty else round(float(x.max()), 4)
            info["mean"] = None if x.dropna().empty else round(float(x.mean()), 4)
            info["n_valid"] = int(x.notna().sum())
        else:
            vc = s.astype(str).value_counts(dropna=False).head(12)
            info["top_values"] = {str(k): int(v) for k, v in vc.items()}
        cols.append(info)
    dup = int(df.duplicated().sum())
    # 候选列
    group_cands = [c["name"] for c in cols if c["kind"] != "numeric" and 2 <= c["n_unique"] <= 10]
    # 数值型但取值极少的列（如 class=1/2/3、评分 0-10）也当分组候选
    for c in cols:
        if c["kind"] == "numeric" and 2 <= c["n_unique"] <= 8 and c["name"] not in group_cands:
            group_cands.append(c["name"])
    num_cands = [c["name"] for c in cols if c["kind"] == "numeric"]
    return {"n_rows": int(len(df)), "n_cols": int(df.shape[1]), "columns": cols,
            "duplicate_rows": dup, "group_candidates": group_cands, "numeric_candidates": num_cands}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    files = list_input_files(args.input)
    dictionaries = find_dictionary(args.input)
    tables = {}
    for f in files:
        if not f["rel"].lower().endswith((".csv", ".tsv", ".sqlite", ".db", ".xlsx", ".xls")):
            continue
        if os.path.basename(f["rel"]).startswith("~$"):
            continue
        try:
            ts = load_tables(f["path"])
        except Exception as e:  # noqa
            tables[f["rel"]] = {"error": str(e)[:200]}
            print(f"WARN: 读取失败 {f['rel']}: {e}", file=sys.stderr)
            continue
        for tname, df in ts.items():
            key = f"{f['rel']}::{tname}" if tname != os.path.splitext(os.path.basename(f["path"]))[0] else f["rel"]
            if df is None:
                tables[key] = {"error": "unreadable"}
            else:
                tables[key] = profile_df(df)
                tables[key]["source_file"] = f["rel"]

    out = {"input_dir": args.input, "files": files, "dictionaries": dictionaries, "tables": tables}
    write_json(args.out, out)

    print(f"OK: {len(tables)} 张表 | 字典文件 {len(dictionaries)} 个 -> {args.out}")
    for k, t in tables.items():
        if "error" in t:
            print(f"  [ERR] {k}: {t['error']}")
            continue
        miss_cols = [c["name"] for c in t["columns"] if c["missing_na"] or c["missing_sentinel_like"]]
        print(f"  - {k}: {t['n_rows']}行 x {t['n_cols']}列 | 重复行 {t['duplicate_rows']} | 有缺失列 {miss_cols[:6]}")
        print(f"      候选分组: {t['group_candidates'][:5]} | 数值列: {t['numeric_candidates'][:8]}")
    for d in dictionaries:
        print(f"  字典: {d['rel']} ({d['ext']})")
    if not tables:
        print("FAIL: /input 下没找到可读的数据文件", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
