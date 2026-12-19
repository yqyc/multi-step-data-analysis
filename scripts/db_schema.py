#!/usr/bin/env python3
"""db_schema.py — 列出 /input 下 SQLite 数据库的库/表/列/行数/样例行（只读，零模型请求）。

用法：python3 scripts/db_schema.py --input /input --out /app/work/db_schema.json
"""
import argparse
import glob
import json
import os
import sqlite3
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/work/db_schema.json")
    args = ap.parse_args()
    dbs = sorted(glob.glob(os.path.join(args.input, "**", "*.sqlite"), recursive=True)
                 + glob.glob(os.path.join(args.input, "**", "*.db"), recursive=True))
    out = {"databases": []}
    lines = []
    for db in dbs:
        rel = os.path.relpath(db, args.input)
        rec = {"path": rel, "tables": []}
        try:
            con = sqlite3.connect("file:" + db.replace("\\", "/") + "?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            names = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            lines.append(f"DB {rel}: {len(names)} tables")
            for tn in names:
                cols = [dict(r) for r in con.execute(f'PRAGMA table_info("{tn}")')]
                try:
                    n = con.execute(f'SELECT COUNT(*) FROM "{tn}"').fetchone()[0]
                    sample = [dict(r) for r in con.execute(f'SELECT * FROM "{tn}" LIMIT 3')]
                except Exception as e:  # noqa
                    n, sample = None, [{"error": str(e)}]
                rec["tables"].append({"name": tn, "n_rows": n,
                                      "columns": [{"name": c.get("name"), "type": c.get("type"),
                                                   "pk": bool(c.get("pk"))} for c in cols],
                                      "sample_rows": sample})
                cl = ", ".join(f'{c.get("name")}:{c.get("type")}' for c in cols)
                lines.append(f"  - {tn} (n={n}) [{cl}]")
                if sample:
                    lines.append(f"    sample: {json.dumps(sample[0], ensure_ascii=False)[:240]}")
            con.close()
        except Exception as e:  # noqa
            rec["error"] = f"{type(e).__name__}: {e}"
            lines.append(f"DB {rel}: ERROR {e}")
        out["databases"].append(rec)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, default=str)
    if not dbs:
        print("NO_DB: input 下没有 .sqlite/.db 文件")
        return
    print("\n".join(lines))
    print(f"SQLite 只读查询请写成 analysis_plan.json 的 sql_query 问题（SELECT/WITH/PRAGMA/EXPLAIN 单条）；"
          f"schema 已存 {args.out}")


if __name__ == "__main__":
    main()
