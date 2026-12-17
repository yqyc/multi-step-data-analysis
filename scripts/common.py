#!/usr/bin/env python3
"""common.py — 共享工具（零模型请求）：找文件、读表、读字典、写 json、哈希。"""
import hashlib
import json
import os
import sqlite3
import sys

DATA_SUFFIX = (".csv", ".tsv", ".txt", ".sqlite", ".db", ".xlsx", ".xls")
MISSING_STR = {"", "na", "n/a", "null", "none", "nan", "-", "?", "missing"}


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_input_files(input_dir):
    out = []
    for root, _, files in os.walk(input_dir):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            out.append({"path": p, "rel": os.path.relpath(p, input_dir),
                        "ext": os.path.splitext(fn)[1].lower(),
                        "size": os.path.getsize(p)})
    return out


def _read_csv(path):
    import pandas as pd
    last = None
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            if path.lower().endswith(".tsv"):
                return pd.read_csv(path, sep="\t", encoding=enc)
            df = pd.read_csv(path, encoding=enc, sep=None, engine="python")
            return df
        except Exception as e:  # noqa
            last = e
    raise last


def _read_sqlite(path):
    import pandas as pd
    out = {}
    con = sqlite3.connect(path)
    try:
        cur = con.cursor()
        tabs = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for t in tabs:
            try:
                out[t] = pd.read_sql_query(f'SELECT * FROM "{t}"', con)
            except Exception as e:  # noqa
                out[t] = None
                print(f"WARN: table {t} 读取失败: {e}", file=sys.stderr)
    finally:
        con.close()
    return out


def load_tables(path):
    """返回 {表名或文件名: DataFrame}。"""
    import pandas as pd
    ext = os.path.splitext(path)[1].lower()
    if ext in (".sqlite", ".db"):
        return _read_sqlite(path)
    if ext in (".xlsx", ".xls"):
        df = pd.read_excel(path)
        return {os.path.basename(path): df}
    df = _read_csv(path)
    return {os.path.splitext(os.path.basename(path))[0]: df}


def find_dictionary(input_dir):
    """在 input 里找数据字典文件（json/yaml/md/txt/csv 名字含 dict/dictionary/数据字典）。"""
    hits = []
    for root, _, files in os.walk(input_dir):
        for fn in files:
            low = fn.lower()
            if low.endswith((".py", ".sqlite", ".db", ".pdf")):
                continue
            if any(k in low for k in ("dict", "dictionary", "数据字典", "codebook", "schema")):
                p = os.path.join(root, fn)
                hits.append({"path": p, "rel": os.path.relpath(p, input_dir),
                             "ext": os.path.splitext(fn)[1].lower()})
    return hits
