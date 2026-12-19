#!/usr/bin/env python3
"""make_plan.py — 自动草稿 analysis_plan.json（零模型请求）。

读 /input/case.json（结构化 questions 或 prompt/task 文本）+ work/profile.json（真实列名）：
- 有结构化问题（case.json 的 questions / analysis_questions / tasks 列表）→ 逐条转成 plan 问题；
- 只有任务文本 → 按关键词推断问题类型（group_compare / paired_compare / correlation /
  categorical_assoc / regression / describe / sql_query），列名从文本里提到或被提到的候选列里选；
- 都没有 → 按 profile 生成默认草稿（describe + 主分组列比较 + 相关性最强的数值对）。
草稿带 "draft": true；请对照 profile.json / 数据字典核对列名、方向与类型（必要时改），
确认后把 "draft" 改成 false 或删掉该键，再跑 run_pipeline.py --dry-run。

用法：python3 scripts/make_plan.py --input /input --profile /app/work/profile.json --out /app/work/analysis_plan.json
"""
import argparse
import json
import os
import re
import sys

TYPE_SYN = {
    "linear_regression": "regression", "ols": "regression", "multiple_regression": "regression",
    "multivariate_regression": "regression", "lm": "regression", "sql": "sql_query",
    "query": "sql_query", "database_query": "sql_query", "descriptive": "describe",
    "corr": "correlation", "paired": "paired_compare", "chi_square": "categorical_assoc",
    "chi2": "categorical_assoc", "categorical": "categorical_assoc", "group_comparison": "group_compare",
    "t_test": "group_compare", "anova": "group_compare", "compare": "group_compare",
}
FIELDS = ("id", "type", "question", "table", "outcome", "group", "groups", "unit", "x", "y", "xs",
          "predictors", "columns", "a", "b", "vars", "sql", "database")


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


def norm_type(t):
    t = str(t or "").strip().lower().replace(" ", "_").replace("-", "_")
    return TYPE_SYN.get(t, t)


ZH2EN = {
    "水泥": "cement", "矿渣": "slag", "粉煤灰": "fly ash", "减水剂": "superplasticizer",
    "粗骨料": "coarse aggregate", "细骨料": "fine aggregate", "水": "water",
    "龄期": "age", "养护": "age", "强度": "strength", "抗压": "strength",
    "酒精度": "alcohol", "酒精": "alcohol", "苹果酸": "malic", "灰分": "ash", "碱度": "alcalinity",
    "镁": "magnesium", "总多酚": "total_phenols", "多酚": "phenols", "类黄酮": "flavanoids",
    "原花青素": "proanthocyanins", "颜色": "color", "色调": "hue", "脯氨酸": "proline",
    "萼片": "sepal", "花瓣": "petal", "长度": "length", "宽度": "width", "品种": "species",
    "鸢尾": "species", "批": "batch", "产线": "line", "操作": "operator", "收率": "yield",
    "缺陷": "defect", "温度": "temp", "压力": "pressure",
}


def pick_mentioned(text, cands):
    """返回文本提到的候选列名（按出现顺序）。显式列名优先于中文别名匹配。"""
    tl = (text or "").lower()
    raw = text or ""
    hits = []
    for c in cands or []:
        if not c:
            continue
        cl = str(c).lower()
        pos = tl.find(cl)
        if pos >= 0:
            hits.append((0, pos, -len(str(c)), c))  # 显式写出的列名
            continue
        best = None
        for zh, en in ZH2EN.items():
            if zh in raw and (en in cl or any(tok in cl for tok in en.split())):
                p2 = raw.find(zh)
                if p2 >= 0 and (best is None or p2 < best):
                    best = p2
        if best is not None:
            hits.append((1, best, -len(str(c)), c))  # 中文别名推断
    seen, out = set(), []
    for _, _, _, c in sorted(hits):
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def infer_type(text, cat_cols, num_cols):
    t = (text or "").lower()
    if re.search(r"\b(sql|select|join|group by|database)\b", t) or "数据库" in t or "查询" in t:
        return "sql_query"
    if any(k in t for k in ("回归", "regression", "predict", "预测", "explained by", "linear model",
                            "模型拟合", "影响因素")):
        return "regression"
    if any(k in t for k in ("paired", "配对", "before-after", "before and after", "前后", "前后测")):
        return "paired_compare"
    if any(k in t for k in ("卡方", "chi-square", "chi square", "categorical", "分类变量", "列联",
                            "contingency", "cramer")):
        return "categorical_assoc"
    if any(k in t for k in ("correlation", "correlat", "相关", "relationship between", "association between")):
        if len(pick_mentioned(t, cat_cols)) >= 2 and not pick_mentioned(t, num_cols):
            return "categorical_assoc"
        return "correlation"
    if any(k in t for k in ("difference", "differ", "compare", "comparison", "比较", "差异", "不同",
                            "higher", "lower", "greater", "effect of", "influence of", "影响")):
        return "group_compare"
    if any(k in t for k in ("describe", "description", "summary", "描述", "分布", "概况", "均值", "mean",
                            "summar")):
        return "describe"
    return None


def split_questions(text):
    if not text:
        return []
    parts = re.split(r"[\n\r]+|(?<=[?？。!！;；])", str(text))
    out = []
    for p in parts:
        s = re.sub(r"^\s*(?:\d+[.、)]|[Qq]\d+[:.、]?|[-*•])\s*", "", p or "").strip()
        if len(s) < 8:
            continue
        if not re.search(r"[?？。.！!]|是否|什么|多少|如何|差异|相关|影响|关系|比较|描述|分布|概况|特征|统计|回归|"
                         r"预测|模型|配对|卡方|关联|显著|均值|中位|极值|describe|compare|correlat|"
                         r"differ|effect|relationship|predict|summar|test|regress", s, re.I):
            continue
        out.append(s)
    # dedupe keep order
    seen, res = set(), []
    for s in out:
        k = s.lower()[:60]
        if k not in seen:
            seen.add(k)
            res.append(s)
    return res[:8]


def _canon(s):
    return str(s).strip().replace("  ", " ")


def cols_of(table):
    cols = table.get("columns") or []
    num = [_canon(c.get("name")) for c in cols if c.get("kind") == "numeric"]
    cat = [_canon(c.get("name")) for c in cols if c.get("kind") != "numeric" and 2 <= (c.get("n_unique") or 0) <= 12]
    grp = [_canon(x) for x in (table.get("group_candidates") or [])]
    # categorical candidates include group candidates (may be low-cardinality numeric codes)
    cats = []
    for c in grp + cat:
        if c not in cats:
            cats.append(c)
    # pure numeric grouping candidates excluded from num? keep in both but group pref uses cats
    return num, cats


def all_col_names(table):
    return [_canon(c.get("name")) for c in (table.get("columns") or []) if c.get("name") is not None]


def choose_table(text, tables):
    """按文本里出现的表名/列名（含中文别名）给表打分，返回 (表键, 分数)。"""
    raw = text or ""
    tl = raw.lower()
    best = (None, -1)
    for tk, tv in tables.items():
        score = 0
        base = os.path.basename(str(tk)).lower()
        stem = os.path.splitext(base)[0]
        if base and base in tl:
            score += 8
        elif stem and stem in tl:
            score += 5
        tname = str(tk).lower()
        if tname in tl and tname != base:
            score += 2
        for c in all_col_names(tv):
            if c.lower() in tl:
                score += 2
        for zh, en in ZH2EN.items():
            if zh in raw:
                for c in all_col_names(tv):
                    if en.lower() in c.lower():
                        score += 1
                        break
        if score > best[1]:
            best = (tk, score)
    return best


def sql_tables_meta(input_dir):
    """扫描 input 下 SQLite 库，返回 [{db, rel, table, cols:[(name,type)], numeric:[...]}]."""
    import glob
    import sqlite3
    metas = []
    dbs = sorted(glob.glob(os.path.join(input_dir, "**", "*.sqlite"), recursive=True)
                 + glob.glob(os.path.join(input_dir, "**", "*.db"), recursive=True))
    for db in dbs:
        try:
            con = sqlite3.connect("file:" + db.replace("\\", "/") + "?mode=ro", uri=True)
            names = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            for tn in names:
                info = list(con.execute(f'PRAGMA table_info("{tn}")'))
                cols = [(r[1], (r[2] or "").upper()) for r in info]
                num = [n for n, ty in cols if any(k in ty for k in ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC"))]
                metas.append({"db": db, "rel": os.path.relpath(db, input_dir), "table": tn, "cols": cols, "numeric": num})
            con.close()
        except Exception:
            continue
    return metas


def _sql_ident(x):
    return '"%s"' % str(x).replace('"', '""')


def sql_draft(text, input_dir, qid, metas):
    """启发式为'用 SQL 查询…'类问题起一条只读 SELECT 草稿；无法可靠判断时返回 None。"""
    if not metas:
        return None
    raw = text or ""
    tl = raw.lower()
    # 选表：列名（含中文别名）命中最多的表
    best, best_score = None, 0
    for m in metas:
        sc = 0
        if m["rel"].lower() in tl or m["table"].lower() in tl:
            sc += 3
        for n, _ in m["cols"]:
            nl = n.lower()
            if nl in tl:
                sc += 2
                continue
            for zh, en in ZH2EN.items():
                if zh in raw and (en in nl or any(tok in nl for tok in en.split())):
                    sc += 1
                    break
        if sc > best_score:
            best, best_score = m, sc
    if best is None:
        best = metas[0]
    cols = [n for n, _ in best["cols"]]
    numeric = [n for n in best["numeric"] if n in cols]
    # 明确提到（含中文别名）的列
    mentioned = pick_mentioned(raw, cols)
    # 分组列：'按X分组 / 各X / 每X / by X'
    group_col = None
    gm = re.search(r"按\s*([^，。,；;的\s]{1,20}?)\s*(?:分组|group)",
                   raw, re.I) or re.search(r"(?:各|每)\s*([^，。,；;的\s]{1,20})", raw)
    if gm:
        tok = gm.group(1)
        cand = pick_mentioned(tok, cols)
        if cand:
            group_col = cand[0]
        else:
            for zh, en in ZH2EN.items():
                if zh in tok:
                    cc = [c for c in cols if en in c.lower()]
                    if cc:
                        group_col = cc[0]
                        break
        if not group_col:
            for c in cols:
                if c.lower() in tok.lower():
                    group_col = c
                    break
    if not group_col:
        for c in cols:
            if c in mentioned and c not in numeric:
                group_col = c
                break
    if not group_col and re.search(r"分组|group by|各|每|by\b", raw):
        cats = [c for c in cols if c not in numeric]
        if cats:
            group_col = cats[0]

    metrics = [c for c in mentioned if c != group_col]
    if not metrics:
        metrics = [c for c in numeric if c != group_col]
    has_avg = bool(re.search(r"平均|均值|avg|average|mean", raw, re.I))
    has_sum = bool(re.search(r"总和|总计|合计|sum\b|total", raw, re.I))
    has_max = bool(re.search(r"最大|最高|max\b", raw, re.I))
    has_min = bool(re.search(r"最小|最低|min\b", raw, re.I))
    has_cnt = bool(re.search(r"计数|数量|多少|条数|行数|count\b", raw, re.I))

    exprs = []
    if group_col:
        exprs.append(_sql_ident(group_col))
    if metrics:
        for c in metrics[:4]:
            qc = _sql_ident(c)
            count_like = bool(re.search(r"(?:^|_)(?:count|num|n)$|数$|数量$", c, re.I))
            if count_like and not (has_max or has_min):
                # 计数型列：“缺陷数”这类既可合计也可平均 → 同时给 SUM 与 AVG
                exprs.append(f"SUM({qc}) AS sum_{c}")
                exprs.append(f"ROUND(AVG({qc}),4) AS average_{c}")
            elif has_max and not (has_avg or has_sum or has_min):
                exprs.append(f"MAX({qc}) AS max_{c}")
            elif has_min and not (has_avg or has_sum or has_max):
                exprs.append(f"MIN({qc}) AS min_{c}")
            elif has_sum and not has_avg:
                exprs.append(f"SUM({qc}) AS sum_{c}")
            elif has_avg and not (has_sum or has_max or has_min):
                exprs.append(f"ROUND(AVG({qc}),4) AS average_{c}")
            elif has_avg and has_sum:
                exprs.append(f"ROUND(AVG({qc}),4) AS average_{c}")
                exprs.append(f"SUM({qc}) AS sum_{c}")
            else:
                exprs.append(_sql_ident(c))
    elif has_cnt:
        exprs.append("COUNT(*) AS n")
    if not exprs:
        exprs = [_sql_ident(c) for c in cols[:5]] or ["*"]
    sql = "SELECT " + ", ".join(exprs) + f" FROM {_sql_ident(best['table'])}"
    if group_col:
        sql += f" GROUP BY {_sql_ident(group_col)} ORDER BY {_sql_ident(group_col)}"
    sql += " LIMIT 500"
    return {"id": qid, "type": "sql_query", "question": (raw or "SQL 查询")[:200],
            "sql": sql, "database": best["rel"]}


def fill_question(item, text, num_cols, cat_cols, tables, qid, input_dir=None, sql_metas=None):
    q = {}
    if isinstance(item, dict):
        q = {k: item[k] for k in FIELDS if k in item and item[k] is not None}
        for k in ("outcome", "group", "x", "y", "a", "b"):
            if isinstance(q.get(k), str):
                q[k] = _canon(q[k])
        for k in ("columns", "vars", "xs", "predictors"):
            if isinstance(q.get(k), list):
                q[k] = [_canon(x) for x in q[k]]
        text = q.get("question") or q.get("prompt") or text
    else:
        q = {"question": text}
    # 选表：优先用问题文本里出现的列名/文件名；选定后只用该表的列
    if not q.get("table") and len(tables) > 1:
        tk, sc = choose_table(text, tables)
        if tk and sc > 0:
            q["table"] = tk
    local_tables = tables
    if q.get("table") in tables:
        local_tables = {q["table"]: tables[q["table"]]}
    local_num, local_cat = [], []
    for tv in local_tables.values():
        n2, c2 = cols_of(tv)
        local_num += [c for c in n2 if c not in local_num]
        local_cat += [x for x in c2 if x not in local_cat]
    if local_num or local_cat:
        num_cols, cat_cols = local_num, local_cat

    t = norm_type(q.get("type")) if q.get("type") else None
    if t not in ("describe", "group_compare", "paired_compare", "correlation", "categorical_assoc",
                 "regression", "sql_query"):
        t = infer_type(text, cat_cols, num_cols)
    if not t:
        return None
    q["type"] = t
    q.setdefault("id", qid)
    q.setdefault("question", (text or t)[:160])

    mnum = pick_mentioned(text, num_cols)
    mcat = pick_mentioned(text, cat_cols)
    local_cols_all = []
    for tv in local_tables.values():
        local_cols_all += [c for c in all_col_names(tv) if c not in local_cols_all]
    m_all = pick_mentioned(text, local_cols_all)

    def first(seq, default=None):
        return seq[0] if seq else default

    if t == "group_compare":
        g = q.get("group") or q.get("group_col") or first(mcat)
        if not g:
            # maybe text mentions a numeric grouping candidate
            g = first([c for c in cat_cols if c in text], first(cat_cols))
        if g:
            q["group"] = g
        if not q.get("outcome"):
            # 文本里提到、又不是分组列的那一列（可为数值或待转数值的混合列）
            cand = [c for c in m_all if c != q.get("group")]
            q["outcome"] = q.get("outcome_col") or first(cand, first([c for c in mnum if c != q.get("group")],
                                                                     first([c for c in num_cols if c != q.get("group")])))
        if not q.get("outcome") or not q.get("group"):
            return None
    elif t == "paired_compare":
        if not q.get("columns"):
            cols = (mnum or num_cols)[:2]
            if len(cols) < 2:
                return None
            q["columns"] = cols
    elif t == "correlation":
        x, y = q.get("x"), q.get("y")
        if not (x and y):
            pools = list(dict.fromkeys(mnum + [c for c in num_cols if c not in mnum]))
            if len(pools) < 2:
                return None
            x, y = pools[0], pools[1]
            q["x"], q["y"] = x, y
    elif t == "categorical_assoc":
        a, b = q.get("a"), q.get("b")
        if not (a and b):
            pools = list(dict.fromkeys(mcat + [c for c in cat_cols if c not in mcat]))
            if len(pools) < 2:
                return None
            q["a"], q["b"] = pools[0], pools[1]
    elif t == "regression":
        y = q.get("y") or q.get("outcome")
        xs = q.get("xs") or q.get("predictors")
        if isinstance(xs, str):
            xs = [xs]
        if not y:
            m = re.split(r"\s+from\s+", text, maxsplit=1, flags=re.I)
            if len(m) == 2:
                ma = pick_mentioned(m[0], num_cols)
                mb = pick_mentioned(m[1], num_cols)
                y = (ma or mb or [None])[0]
                if not xs and mb:
                    xs = mb
            if not y:
                mn = pick_mentioned(text, num_cols)
                y = mn[-1] if mn else (num_cols[-1] if num_cols else None)
        if not xs:
            ment = [c for c in dict.fromkeys(pick_mentioned(text, num_cols)) if c != y]
            xs = ment[:4] if ment else [c for c in num_cols if c != y][:4]
        if not y or not xs:
            return None
        q["y"] = y
        q["xs"] = xs
    elif t == "describe":
        if not q.get("vars"):
            q["vars"] = (mnum or num_cols)[:6]
    elif t == "sql_query":
        if not q.get("sql") and input_dir:
            draft = sql_draft(text, input_dir, q.get("id", qid), sql_metas or [])
            if draft:
                q["sql"] = draft["sql"]
                q.setdefault("database", draft.get("database"))
        if not q.get("sql"):
            return None
    return q


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--profile", default="/app/work/profile.json")
    ap.add_argument("--out", default="/app/work/analysis_plan.json")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    if os.path.exists(args.out) and not args.force:
        print(f"SKIP: {args.out} 已存在（加 --force 覆盖）")
        return
    prof = load(args.profile)
    if not prof:
        print(f"FAIL: 读不到 profile: {args.profile}（先跑 profile.py）", file=sys.stderr)
        sys.exit(2)
    tables = {k: v for k, v in (prof.get("tables") or {}).items() if isinstance(v, dict) and "error" not in v}
    if not tables:
        print("FAIL: profile 里没有可读数据表", file=sys.stderr)
        sys.exit(2)
    main_key = next(iter(tables))
    main_t = tables[main_key]
    num_cols, cat_cols = cols_of(main_t)
    # union over all tables for text mention matching
    all_num, all_cat = list(num_cols), list(cat_cols)
    for k, t in tables.items():
        n2, c2 = cols_of(t)
        all_num += [c for c in n2 if c not in all_num]
        all_cat += [c for c in c2 if c not in all_cat]

    case = load(os.path.join(args.input, "case.json"), {}) or {}
    notes = []
    items = None
    for key in ("questions", "analysis_questions", "analysisQuestions", "tasks", "question_list",
                "queries", "items", "requirements"):
        v = case.get(key)
        if isinstance(v, list) and v and all(isinstance(x, (str, dict)) for x in v):
            items = v
            notes.append(f"source: case.json[{key}] ({len(v)})")
            break
    if items is None:
        # 递归收集 case.json 里所有文本型字段（题目可能嵌在 task/instruction/description 等任意键下）
        texts = []

        def _walk(o, depth=0):
            if depth > 6:
                return
            if isinstance(o, str) and 8 <= len(o) <= 20000:
                texts.append(o)
            elif isinstance(o, dict):
                for k, v in o.items():
                    if str(k).lower() in ("output_contract", "contract", "fields", "schema", "data", "columns"):
                        continue
                    _walk(v, depth + 1)
            elif isinstance(o, list):
                for v in o[:20]:
                    _walk(v, depth + 1)

        _walk(case)
        text = "\n".join(texts)
        notes.append(f"source: case.json 全文本 ({len(texts)} 字段)")
        if os.path.exists(os.path.join(args.input, "task.md")):
            try:
                md = open(os.path.join(args.input, "task.md"), encoding="utf-8", errors="replace").read()
            except Exception:
                md = ""
            if md.strip():
                text = (text + "\n" + md[:8000]).strip()
                notes.append(f"+ task.md ({len(md)} chars)")
        qs = split_questions(text)
        if not qs:
            # 文本没有问句结构：从文本行中直接找含列名/分析动词的行
            for line in text.splitlines():
                s = re.sub(r"^\s*(?:\d+[.、)]|[-*•])\s*", "", line).strip()
                if 8 <= len(s) <= 300 and re.search(
                        r"回归|regress|相关|correlat|比较|compare|差异|differ|描述|describe|分布|"
                        r"配对|paired|卡方|chi|关联|associat|sql|select|查询|query", s, re.I):
                    qs.append(s)
            qs = list(dict.fromkeys(qs))[:8]
        if qs:
            items = qs
            notes.append(f"text 问句 {len(qs)} 条")

    sql_metas = sql_tables_meta(args.input)
    questions = []
    if items:
        for i, it in enumerate(items):
            txt = it.get("question") if isinstance(it, dict) else str(it)
            q = fill_question(it, txt, all_num, all_cat, tables, "Q%d" % (i + 1),
                              input_dir=args.input, sql_metas=sql_metas)
            if q:
                questions.append(q)
            else:
                notes.append(f"跳过无法映射的问题 {i + 1}: {str(txt)[:80]}")
    else:
        notes.append("source: profile 默认草稿（describe + 分组比较 + 相关性）")
        # default draft from profile
        qid = 1
        if num_cols:
            questions.append({"id": "Q%d" % qid, "type": "describe", "question": "主要数值指标的描述统计",
                              "vars": num_cols[:6]})
            qid += 1
        def _nuniq(c):
            for cc in (main_t.get("columns") or []):
                if _canon(cc.get("name")) == c:
                    return cc.get("n_unique") or 0
            return 99
        grp = [c for c in cat_cols if 2 <= _nuniq(c) <= 6]
        for g in grp[:2]:
            for oc in num_cols[:2]:
                if len(questions) >= 8:
                    break
                questions.append({"id": "Q%d" % qid, "type": "group_compare",
                                  "question": f"不同 {g} 组的 {oc} 是否存在差异",
                                  "outcome": oc, "group": g})
                qid += 1
        # correlation: top |r| pairs if pandas available
        pairs = []
        try:
            import numpy as np
            import pandas as pd
            from common import load_tables, list_input_files
            df = None
            for f in list_input_files(args.input):
                if f["rel"].lower().endswith((".csv", ".tsv", ".sqlite", ".db", ".xlsx", ".xls")):
                    ts = load_tables(f["path"])
                    if ts:
                        cand = next(iter(ts.values()))
                        if cand is not None and len(cand) >= 5:
                            df = cand
                            break
            if df is not None:
                sub = df[all_num].apply(pd.to_numeric, errors="coerce") if set(all_num) <= set(df.columns) else None
                if sub is not None:
                    cm = sub.corr(numeric_only=True).abs()
                    cs = []
                    for i, a in enumerate(cm.columns):
                        for b in cm.columns[i + 1:]:
                            v = cm.loc[a, b]
                            if v == v and v < 0.999:
                                cs.append((float(v), a, b))
                    cs.sort(reverse=True)
                    pairs = cs[:2]
        except Exception as e:  # noqa
            notes.append(f"corr 预选跳过: {type(e).__name__}")
        for rval, a, b in pairs:
            if len(questions) >= 8:
                break
            questions.append({"id": "Q%d" % qid, "type": "correlation",
                              "question": f"{a} 与 {b} 是否相关（|r|≈{round(rval, 2)}）", "x": a, "y": b})
            qid += 1
        if not questions and all_num:
            questions.append({"id": "Q1", "type": "describe", "question": "数据概况", "vars": all_num[:6]})

    if not questions:
        print("FAIL: 无法从 case.json / profile 生成任何问题；请手写 analysis_plan.json（见 templates/analysis_plan.md）",
              file=sys.stderr)
        sys.exit(2)
    plan = {
        "alpha": 0.05,
        "draft": True,
        "generated_by": "make_plan.py",
        "notes": notes + ["draft 自动草稿：请对照 profile.json/数据字典核对列名、分组标签、方向与问题类型，"
                          "确认后把 draft 改为 false 再 --dry-run"],
        "cleaning": {"drop_duplicates": False, "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}},
        "questions": questions,
    }
    save(args.out, plan)
    print(f"PLAN_DRAFT: {len(questions)} 个问题 -> {args.out} | " + "; ".join(notes[:2]))
    for q in questions:
        extra = ""
        if q["type"] == "group_compare":
            extra = f" outcome={q.get('outcome')} group={q.get('group')}"
        elif q["type"] == "correlation":
            extra = f" x={q.get('x')} y={q.get('y')}"
        elif q["type"] == "regression":
            extra = f" y={q.get('y')} xs={q.get('xs')}"
        elif q["type"] == "categorical_assoc":
            extra = f" a={q.get('a')} b={q.get('b')}"
        elif q["type"] == "paired_compare":
            extra = f" columns={q.get('columns')}"
        elif q["type"] == "describe":
            extra = f" vars={q.get('vars')}"
        elif q["type"] == "sql_query":
            extra = f" sql={str(q.get('sql'))[:60]}"
        print(f"  {q.get('id')} [{q['type']}]{extra} | {str(q.get('question'))[:70]}")


if __name__ == "__main__":
    main()
