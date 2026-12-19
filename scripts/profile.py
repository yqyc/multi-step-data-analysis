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

SENTINELS_NUM = {-999, -9999, -99999, -999.0, -9999.0}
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
        n_sent = max(0, int(low.isin(SENTINELS_STR).sum()) - n_null)  # NaN→"nan" 已被 n_null 计过，不重复计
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
    group_cands = [c["name"] for c in cols if c["kind"] != "numeric" and 2 <= c["n_unique"] <= 20]
    # 数值型但取值极少的列（如 class=1/2/3、评分 0-10）也当分组候选
    for c in cols:
        if c["kind"] == "numeric" and 2 <= c["n_unique"] <= 20 and c["name"] not in group_cands:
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
        if not f["rel"].lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
            continue
        if os.path.basename(f["rel"]).startswith("~$"):
            continue
        try:
            ts = load_tables(f["path"])
        except Exception as e:  # noqa
            tables[f["rel"]] = {"error": str(e)[:200]}
            print(f"WARN: 读取失败 {f['rel']}: {e}", file=sys.stderr)
            continue
        multi = len(ts) > 1
        for tname, df in ts.items():
            key = f"{f['rel']}::{tname}" if multi else f["rel"]
            if df is None:
                tables[key] = {"error": "unreadable"}
            else:
                tables[key] = profile_df(df)
                tables[key]["source_file"] = f["rel"]

    out = {"input_dir": args.input, "files": files, "dictionaries": dictionaries, "tables": tables}
    write_json(args.out, out)

    # 结构化字段字典（可直接交付/复核）：列名、类型、缺失、单位/说明（从字典文件按列名匹配抽取）
    import re as _re
    dd_lines = []
    for d in dictionaries:
        try:
            dd_lines += open(d["path"], encoding="utf-8", errors="replace").read().splitlines()
        except Exception:
            pass
    dd = {"generated_from": "profile.py (input data + dictionary files)", "dictionary_files": [d["rel"] for d in dictionaries],
          "tables": {}}
    for k, t in tables.items():
        if "error" in t:
            dd["tables"][k] = {"error": t.get("error")}
            continue
        cols = []
        for c0 in t.get("columns") or []:
            nm = str(c0.get("name"))
            desc, unit = None, None
            for ln in dd_lines:
                m = _re.match(r"^\s*[-*#]*\s*([^\s:：]{1,80})\s*[:：]\s*(.+)$", ln)
                if m and m.group(1).strip() == nm:
                    desc = m.group(2).strip()[:200]
                    mu = _re.search(r"(?:单位|unit)\s*[:：]?\s*([^\s,，;；)）]{1,16})", desc, _re.I)
                    if mu:
                        unit = mu.group(1).strip("。.")
                    break
            cols.append({"name": nm, "dtype": c0.get("dtype"), "kind": c0.get("kind"),
                         "role": ("outcome/feature candidate" if c0.get("kind") == "numeric" else "categorical/group candidate"),
                         "n_unique": c0.get("n_unique"), "missing_na": c0.get("missing_na"),
                         "missing_sentinel_like": c0.get("missing_sentinel_like"),
                         "unit": unit, "description": desc})
        dd["tables"][k] = {"source_file": t.get("source_file"), "n_rows": t.get("n_rows"),
                           "n_cols": t.get("n_cols"), "duplicate_rows": t.get("duplicate_rows"),
                           "columns": cols}
    write_json(os.path.join(os.path.dirname(os.path.abspath(args.out)), "data_dictionary.json"), dd)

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
