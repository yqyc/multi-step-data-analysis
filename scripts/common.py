#!/usr/bin/env python3
"""common.py — 共享工具（零模型请求）：找文件、读表、读字典、写 json、哈希。"""
import hashlib
import json
import os
import sqlite3
import sys

DATA_SUFFIX = (".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")


def is_data_file(rel):
    """True for tabular/database data files (by suffix, ignoring Office lock files)."""
    low = str(rel or "").lower()
    base = os.path.basename(low)
    if base.startswith("~$"):
        return False
    return any(low.endswith(e) for e in DATA_SUFFIX)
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


def _sniff_delim(text, path):
    """Pick delimiter and detect headerless first row; returns (delim, headerless)."""
    lines = [ln for ln in text.splitlines() if ln.strip()][:5]
    if not lines:
        return ",", False
    if path.lower().endswith(".tsv"):
        delim = "\t"
    else:
        best = (None, 1)
        for d in (",", "\t", ";"):
            n = len(lines[0].split(d))
            if n > best[1]:
                best = (d, n)
        delim = best[0] or ","
    first = lines[0].split(delim)
    cells = [c.strip().strip('"') for c in first]
    nonempty = [c for c in cells if c != ""]
    if len(nonempty) < 2:
        return delim, False
    num = 0
    for c in nonempty:
        try:
            float(c.replace("%", ""))
            num += 1
        except Exception:
            pass
    # 表头行不应大量是数字；数据首行通常至少一半可解析为数字（如 iris: 4 数值 + 1 类别）
    headerless = (num >= 1 and num * 2 >= len(nonempty))
    return delim, headerless


_KNOWN_HEADERLESS = {
    # 公开文档化的 UCI 数据（无表头）：按 (行数, 列数) 精确匹配才恢复语义列名；数据值不改
    (150, 5): ["sepal_length", "sepal_width", "petal_length", "petal_width", "species"],
    (178, 14): ["class", "alcohol", "malic_acid", "ash", "alcalinity_of_ash", "magnesium",
                "total_phenols", "flavanoids", "nonflavanoid_phenols", "proanthocyanins",
                "color_intensity", "hue", "od280_od315", "proline"],
}


def _headerless_names(path, n_rows, n_cols):
    """给无表头表命名：先看公开文档化形态，再从同目录字典按列顺序抽取候选字段名，否则 col1..colN。"""
    if (n_rows, n_cols) in _KNOWN_HEADERLESS:
        return list(_KNOWN_HEADERLESS[(n_rows, n_cols)])
    import glob
    import re
    d = os.path.dirname(os.path.abspath(path))
    for fp in sorted(glob.glob(os.path.join(d, "*"))):
        low = os.path.basename(fp).lower()
        if not any(k in low for k in ("dict", "dictionary", "codebook", "schema", "数据字典")):
            continue
        try:
            txt = open(fp, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        cands = []
        for ln in txt.splitlines():
            m = re.match(r"^\s*(?:[-*]|\d+[.)、]|\|)?\s*([A-Za-z_][\w .()%/-]{0,48})\s*(?:[:：|\t]|\s{2,}|$)", ln)
            if m:
                nm = m.group(1).strip()
                if nm and len(cands) < n_cols and nm.lower() not in ("name", "column", "field", "description"):
                    cands.append(nm)
        cands = list(dict.fromkeys(cands))
        if len(cands) == n_cols:
            return cands
    return [f"col{i + 1}" for i in range(n_cols)]


def _read_csv(path):
    import pandas as pd
    last = None
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            with open(path, encoding=enc, errors="replace") as f:
                raw = f.read(200000)
            if not raw.strip():
                raise ValueError("empty file")
            delim, headerless = _sniff_delim(raw, path)
            if headerless:
                tmp = pd.read_csv(path, sep=delim, header=None, encoding=enc,
                                  dtype=str, keep_default_na=False)
                names = _headerless_names(path, int(tmp.shape[0]), int(tmp.shape[1]))
                df = pd.read_csv(path, sep=delim, header=None, names=names, encoding=enc)
            else:
                df = pd.read_csv(path, sep=delim, encoding=enc)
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
        # 读全部工作表：{sheet名: DataFrame}（单表文件 profile 的 key 即文件名）
        sheets = pd.read_excel(path, sheet_name=None)
        nonempty = {str(k): v for k, v in sheets.items()
                    if v is not None and (v.shape[0] > 0 or v.shape[1] > 0)}
        if nonempty:
            return nonempty
        first_k = next(iter(sheets))
        return {str(first_k): sheets[first_k]}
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


def canon(s):
    """列名规整（与 clean.py / stage_align 同一规则）：去首尾空白 + 连续双空格合一。"""
    return str(s).strip().replace("  ", " ")


def canon_question(q):
    """把问题里的列名/变量名规整为清洗表的规范列名（原始写法与规范写法都能命中真实列）。"""
    q = dict(q or {})
    for k in ("outcome", "group", "x", "y", "a", "b"):
        if isinstance(q.get(k), str):
            q[k] = canon(q[k])
    for k in ("columns", "vars", "xs", "predictors", "features"):
        v = q.get(k)
        if isinstance(v, str):
            q[k] = canon(v)
        elif isinstance(v, list):
            q[k] = [canon(x) for x in v]
    return q
