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
    "萼片长度": "sepal length", "萼片宽度": "sepal width", "花瓣长度": "petal length", "花瓣宽度": "petal width",
    "鸢尾": "species", "批": "batch", "产线": "line", "操作": "operator", "收率": "yield",
    "缺陷": "defect", "温度": "temp", "压力": "pressure",
}


SQL_ZH = {
    "地区": "region", "区域": "region", "部门": "dept", "产品": "product", "类别": "category",
    "种类": "category", "单价": "unit_price", "价格": "price", "金额": "amount", "销售额": "amount",
    "销量": "qty", "数量": "qty", "订单": "order", "薪资": "salary", "工资": "salary",
    "负责人": "manager", "经理": "manager", "目标": "target", "利润": "profit", "成本": "cost",
    "客户": "customer", "日期": "date", "年龄": "age", "分数": "score", "温度": "temp",
}


def _map_sql_token(tok, cols):
    """把自然语言里的中文/英文 token 映到 SQLite 列名。"""
    t = str(tok or "").strip()
    if not t:
        return None
    tl = _nkey(t)
    for c in cols:
        cl = _nkey(c)
        if cl and (cl in tl or tl in cl):
            return c
    if ("类别" in t or "种类" in t or "category" in tl):
        cc = [c for c in cols if "category" in _nkey(c)]
        if cc:
            return cc[0]
    for zh in sorted(SQL_ZH, key=len, reverse=True):
        en = SQL_ZH[zh]
        if zh in t:
            cc = [c for c in cols if _nkey(en) in _nkey(c)]
            if cc:
                return cc[0]
    for zh, en in ZH2EN.items():
        if zh in t:
            cc = [c for c in cols if _nkey(en) in _nkey(c)]
            if cc:
                return cc[0]
    return None


def _nkey(x):
    """比较用归一：小写、下划线/连字符/多空白折成单空格（sepal length == sepal_length）。"""
    import re as _re
    return _re.sub(r"[\s_\-]+", " ", str(x or "").lower()).strip()


def pick_mentioned(text, cands):
    """返回文本提到的候选列名（按出现顺序）。显式列名（空白/下划线归一）优先于中文别名匹配。"""
    raw = text or ""
    tl = _nkey(raw)
    hits = []
    # 只保留“最长”的中文别名（如 萼片长度 命中时，忽略其子串 萼片/长度，避免 sepal_width/petal_length 误配）
    active_zh = [zh for zh in ZH2EN if zh in raw]
    active_zh = [zh for zh in active_zh if not any(zh != o and zh in o for o in active_zh)]
    for c in cands or []:
        if not c:
            continue
        cl = _nkey(c)
        pos = tl.find(cl) if cl else -1
        if pos >= 0:
            hits.append((0, pos, -len(cl), c))  # 显式写出的列名（归一后匹配）
            continue
        best = None
        for zh in active_zh:
            en = ZH2EN.get(zh, "")
            if not en:
                continue
            toks = en.split()
            if toks and all(tok in cl for tok in toks):
                p2 = raw.find(zh)
                if p2 >= 0 and (best is None or p2 < best[0] or (p2 == best[0] and len(zh) > best[1])):
                    best = (p2, len(zh))
        if best is not None:
            hits.append((1, best[0], -best[1], c))  # 中文别名推断（长别名优先）
            continue
        # 长列名模糊匹配：列名里的英文实词（>=3 字母、去停用词）作为整词出现在文本里
        _stop = {"the", "and", "for", "with", "from", "per", "concrete", "compressive",
                 "value", "values", "data", "study", "mpa", "megapascals", "day", "days", "cm", "kg",
                 "percent", "test", "measure", "measurement", "column", "field"}
        toks = [w for w in re.split(r"[^a-z0-9]+", cl) if len(w) >= 3 and w not in _stop]
        for w in toks:
            p2 = tl.find(w)
            if p2 >= 0 and re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", tl):
                hits.append((2, p2, -len(w), c))
                break
    if any(h[0] == 0 for h in hits):
        # 已有显式列名命中时，不再用长列名词元模糊匹配（避免 sepal_length 里的 length 命中 petal_length）
        hits = [h for h in hits if h[0] != 2]
    seen, out = set(), []
    for _, _, _, c in sorted(hits):
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out

def infer_type(text, cat_cols, num_cols, sql_hint=False):
    t = (text or "").lower()
    if re.search(r"\b(sql|select|join|group by|database)\b", t) or "数据库" in t or "查询" in t:
        return "sql_query"
    if sql_hint and re.search(r"统计|排序|平均|均值|总计|总数|合计|汇总|前\s*\d+|最高|找出|列出|关联|连接|join|按\s*\S+\s*(?:统计|分组|排序|汇总)|每个\S+的", text, re.I):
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
    if any(k in t for k in ("describe", "description", "descriptive", "statistics", "statistical", "summary", "summar",
                            "描述", "分布", "概况", "均值", "统计概况", "统计摘要", "统计描述")):
        return "describe"
    return None


def split_questions(text):
    if not text:
        return []
    raw_parts = re.split(r"[\n\r]+|(?<=[?？。!！;；])", str(text))
    verbs = (r"compare|contrast|check|test|fit|run|perform|examine|analy[sz]e|describe|relate|correlate|"
             r"draw|plot|query|use\s+sql|compute|calculate|investigate|assess|determine|model|"
             r"比较|检验|回归|相关|描述|画|查询|分析|建模|拟合|计算")
    clause_re = re.compile(
        r"(?:[,，;；]\s*(?:and\s+|then\s+|also\s+)?|\s+(?:and|then|also|以及|并且|并|同时|另外)\s+)"
        r"(?=(?:" + verbs + r")\b|(?:" + verbs + r"))", re.I)
    out = []
    for p in raw_parts:
        for c in clause_re.split(p or ""):
            s = re.sub(r"^\s*(?:\d+[.、)]|[Qq]\d+[:.、]?|[-*••])\s*", "", (c or "").strip())
            if len(s) < 8 or s.startswith("#") or s.lower().startswith(("http://", "https://")):
                continue
            if s.rstrip().endswith(("：", ":")):
                continue
            # 清洗/绘图要求不是统计问题（清洗由 plan.cleaning 记录、图表由 viz 自动生成）
            if re.search(r"^(?:清洗|预处理|数据清洗|数据预处理|cleaning|preprocess)", s, re.I):
                continue
            if re.search(r"影响行数|行数.{0,6}影响|对行数的影响", s):
                continue
            if re.search(r"(?:画|绘制|生成|做|给出|绘制出|制作).{0,6}(?:图|plot|figure|chart)|拟合图|散点图|箱线图|柱状图|直方图|可视化图|图表", s, re.I):
                continue
            if not re.search(r"[?？。.！!]|是否|什么|多少|如何|差异|相关|影响|关系|比较|描述|分布|概况|特征|统计|回归|"
                             r"预测|模型|配对|卡方|关联|显著|均值|中位|极值|describe|compare|correlat|"
                             r"differ|effect|relationship|predict|summar|test|regress|relate|varies|"
                             r"across|between|by\s+\w", s, re.I):
                continue
            out.append(s)
    # dedupe keep order (prefix key)
    seen, res = set(), []
    for s in out:
        k = re.sub(r"\s+", " ", s.lower())[:80]
        if k not in seen:
            seen.add(k)
            res.append(s)
    return res[:10]

def _canon(s):
    return str(s).strip().replace("  ", " ")


def cols_of(table):
    cols = table.get("columns") or []
    num = [_canon(c.get("name")) for c in cols if c.get("kind") == "numeric"]
    cat = [_canon(c.get("name")) for c in cols if c.get("kind") != "numeric" and 2 <= (c.get("n_unique") or 0) <= 20]
    # 低基数数值列（如龄期 14 个水平、品种编码）也可当分组列；同时仍保留在 num 中供回归/相关使用
    for c in cols:
        if c.get("kind") == "numeric" and 2 <= (c.get("n_unique") or 0) <= 20:
            nm = _canon(c.get("name"))
            if nm not in cat:
                cat.append(nm)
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
        if "::" in str(tk):
            _sheet = str(tk).split("::", 1)[1].lower().strip()
            if _sheet and _sheet in tl:
                score += 8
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
    """启发式为自然语言'用 SQL 查询…'起一条只读 SELECT 草稿；无法可靠判断时返回 None。"""
    if not metas:
        return None
    raw = text or ""
    tl = raw.lower()

    def _col_mentioned(m, text_norm):
        hits = []
        for n, _ in m["cols"]:
            cn = _nkey(n)
            if cn and cn in text_norm:
                hits.append((cn, n))
        return hits

    # 选表：显式提到的列名（归一后含中文别名）与表名命中最多的表
    tnorm = _nkey(raw)
    best, best_score = None, 0
    for m in metas:
        sc = 0
        if m["rel"].lower() in tl or m["table"].lower() in tl:
            sc += 3
        cols_m = [n for n, _ in m["cols"]]
        sc += 2 * len(_col_mentioned(m, tnorm))
        for zh in list(SQL_ZH) + list(ZH2EN):
            if zh in raw:
                en = SQL_ZH.get(zh) or ZH2EN.get(zh)
                if any(_nkey(en) in _nkey(c) for c in cols_m):
                    sc += 1
        if sc > best_score:
            best, best_score = m, sc
    if best is None:
        best = metas[0]
    cols = [n for n, _ in best["cols"]]
    numeric = [n for n in best["numeric"] if n in cols]

    # 分组列：'按 X / 每个 X / 各 X / 每 X / by X / per X / for each X'
    group_col = None
    gm = None
    for pat in (r"按\s*([A-Za-z_][\w]*|[\u4e00-\u9fa5]{1,6})",
                r"(?:每个|各|每)\s*(?:个)?\s*([\u4e00-\u9fa5]{1,6}|[A-Za-z_][\w]*)",
                r"\b(?:by|per|for\s+each)\s+([A-Za-z_][\w]*)"):
        m = re.search(pat, raw, re.I)
        if m:
            cand = _map_sql_token(m.group(1), cols)
            if cand:
                gm, group_col = m, cand
                break
    mentioned = pick_mentioned(raw, cols)
    _limit_pre = re.search(r"(?:前|top|limit)\s*(\d+)", raw, re.I)
    if not group_col and not _limit_pre and re.search(r"分组|group by|各|每|按|by\b|per\b|不同|between", raw, re.I):
        for c in cols:
            if c in mentioned and c not in numeric:
                group_col = c
                break
    if not group_col and not _limit_pre and re.search(r"分组|group by|各|每|按|by\b|per\b", raw, re.I):
        cats = [c for c in cols if c not in numeric]
        if cats:
            group_col = cats[0]

    # 指标列：显式提到的列（排除分组列）+ 中文短语（平均X/总X）映射
    metrics = [c for c in mentioned if c != group_col]
    has_avg = bool(re.search(r"平均|均值|avg|average|mean", raw, re.I))
    has_sum = bool(re.search(r"总和|总计|合计|总|sum\b|total", raw, re.I))
    has_max = bool(re.search(r"最大|最高|max\b", raw, re.I))
    has_min = bool(re.search(r"最小|最低|min\b", raw, re.I))
    has_cnt = bool(re.search(r"计数|数量|多少|条数|行数|记录数|个数|订单数|count\b", raw, re.I))
    # “平均/总 + 中文名词”：如 平均订单金额、平均单价、总销售额
    for mm in re.finditer(r"(?:平均|均值|总|最高|最低|最大|最小)([\u4e00-\u9fa5]{1,8})", raw):
        c = _map_sql_token(mm.group(1), cols)
        if c and c != group_col and c not in metrics:
            metrics.append(c)
    if not metrics and not has_cnt:
        metrics = [c for c in numeric if c != group_col]

    limit_n = None
    ml = re.search(r"(?:前|top|limit)\s*(\d+)", raw, re.I)
    if ml:
        limit_n = int(ml.group(1))
    order_desc = bool(re.search(r"从高到低|降序|最高|最大|top|前\s*\d+|desc", raw, re.I))

    # 前 N 条明细（找出销售额最高的前 5 个订单（order_id, region, amount））：直接选列 + 按数值列降序 + LIMIT N
    if limit_n and not group_col and not has_avg and not has_sum and not has_cnt:
        sel = [c for c in mentioned if c in cols][:6]
        if not sel:
            sel = ([c for c in cols if c in numeric][:3] + [c for c in cols if c not in numeric][:2])[:5]
        ord_col = None
        for c in numeric:
            if c in mentioned and re.search(r"销售额|金额|最高|最大|前", raw):
                ord_col = c
                break
        for mm in re.finditer(r"(?:销售额|金额|最高|最大)([\u4e00-\u9fa5]{1,6})|([\u4e00-\u9fa5]{1,6})(?:最高|最大)", raw):
            tok = mm.group(1) or mm.group(2)
            c = _map_sql_token(tok or "", cols)
            if c and c in cols:
                ord_col = c
                break
        if not ord_col:
            ord_col = next((c for c in numeric if c != group_col), None)
        sql = "SELECT " + ", ".join(_sql_ident(c) for c in sel) + f" FROM {_sql_ident(best['table'])}"
        if ord_col:
            sql += f" ORDER BY {_sql_ident(ord_col)} DESC"
        sql += f" LIMIT {limit_n}"
        return {"id": qid, "type": "sql_query", "question": (raw or "SQL 查询")[:200],
                "sql": sql, "database": best["rel"]}

    exprs = []
    if group_col:
        exprs.append(_sql_ident(group_col))
    if has_cnt and (not metrics or "数量" in raw or "订单数" in raw or "记录数" in raw):
        exprs.append("COUNT(*) AS n_records")
    for c in metrics[:4]:
        qc = _sql_ident(c)
        count_like = bool(re.search(r"(?:^|_)(?:count|num|n)$|数$|数量$", c, re.I))
        if count_like and not (has_max or has_min):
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
            exprs.append(qc)
    if not exprs and has_cnt:
        exprs.append("COUNT(*) AS n_records")
    if not exprs:
        exprs = [_sql_ident(c) for c in cols[:5]] or ["*"]
    sql = "SELECT " + ", ".join(exprs) + f" FROM {_sql_ident(best['table'])}"
    if group_col:
        sql += f" GROUP BY {_sql_ident(group_col)}"
        if order_desc and metrics:
            sql += f" ORDER BY average_{metrics[0]} DESC" if any("average_" + metrics[0] in e for e in exprs) \
                else f" ORDER BY sum_{metrics[0]} DESC" if any("sum_" + metrics[0] in e for e in exprs) \
                else f" ORDER BY {_sql_ident(metrics[0])} DESC"
        else:
            sql += f" ORDER BY {_sql_ident(group_col)}"
    elif limit_n and metrics:
        sql += f" ORDER BY {_sql_ident(metrics[-1])} DESC LIMIT {limit_n}"
    if not limit_n:
        sql += " LIMIT 500"
    return {"id": qid, "type": "sql_query", "question": (raw or "SQL 查询")[:200],
            "sql": sql, "database": best["rel"]}

def fill_question(item, text, num_cols, cat_cols, tables, qid, input_dir=None, sql_metas=None, sql_hint=False):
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
        t = infer_type(text, cat_cols, num_cols, sql_hint=sql_hint)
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
            if len(cand) > 1 and not (isinstance(item, dict) and (item.get("outcome") or item.get("outcome_col"))):
                q["_candidate_outcomes"] = cand[:3]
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
            # 英文常见写法：regression of Y on X / regress Y on X / predict Y from X / Y vs X model
            m = re.search(r"(?:regress(?:ion)?|model|predict|explain)\w*\s+(?:of\s+)?(.+?)\s+(?:on|from|against|by|using)\s+(.+)",
                          text, re.I)
            if m:
                ya = pick_mentioned(m.group(1), num_cols)
                xb = pick_mentioned(m.group(2), num_cols)
                y = (ya or [None])[0]
                if xb:
                    xs = [c for c in xb if c != y]
            if not y:
                m = re.split(r"\s+from\s+", text, maxsplit=1, flags=re.I)
                if len(m) == 2:
                    ma = pick_mentioned(m[0], num_cols)
                    mb = pick_mentioned(m[1], num_cols)
                    y = (ma or mb or [None])[0]
                    if not xs and mb:
                        xs = mb
            if not y:
                # 中文“…对…的回归”：A 对 B 的（线性）回归 → y=A，xs=B
                m = re.search(r"([^，。,；;]+?)对([^，。,；;]+?)的(?:多元|一元|线性)?回归", text)
                if m:
                    ya = pick_mentioned(m.group(1), num_cols)
                    xb = pick_mentioned(m.group(2), num_cols)
                    y = (ya or [None])[0]
                    if xb:
                        xs = [c for c in xb if c != y]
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
            q["vars"] = (mnum or num_cols)[:12]
    elif t == "sql_query":
        if not q.get("sql") and input_dir:
            draft = sql_draft(text, input_dir, q.get("id", qid), sql_metas or [])
            if draft:
                q["sql"] = draft["sql"]
                q.setdefault("database", draft.get("database"))
        if not q.get("sql"):
            return None
    return q



def cleaning_from_text(text):
    """从题面明确指令推断清洗规则（仅显式措辞才改默认；默认保持保守：不删重复/不填补/异常只标记）。"""
    raw = text or ""
    low = raw.lower()
    out = {"drop_duplicates": False, "missing_action": "keep",
           "outlier": {"method": "iqr", "k": 1.5, "action": "flag"}}
    if not re.search(r"(do not|don't|never|不要|勿|不得)\s*(remove|drop|delete|删除|去掉|剔除)[^。.;\n]{0,20}(duplicate|重复)", low):
        if re.search(r"(remove|drop|delete|eliminate|剔除|删除|去掉)\s*[^。.;\n]{0,20}(duplicate|重复)|去重|deduplicat", low):
            out["drop_duplicates"] = True
    if re.search(r"(remove|drop|delete|剔除|去除|删除)\s*[^。.;\n]{0,20}(outlier|异常值?)|异常值?\s*(剔除|删除|去除)", low):
        out["outlier"]["action"] = "remove"
    if re.search(r"(drop|delete|remove|删除|丢弃)\s*[^。.;\n]{0,20}(rows?\s+with\s+missing|missing\s+rows?|缺失行)|listwise\s+delet", low):
        out["missing_action"] = "drop_rows"
    if re.search(r"(impute|fill|replace|填补|填充)\s*[^。.;\n]{0,20}(median|中位)", low):
        out["missing_action"] = "impute_median"
    elif re.search(r"(impute|fill|replace|填补|填充)\s*[^。.;\n]{0,20}(mean|均值|平均)", low):
        out["missing_action"] = "impute_mean"
    return out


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
                    if str(k).lower() in ("output_contract", "outputcontract", "contract", "fields", "schema", "data",
                                          "columns", "case_id", "caseid", "id", "name", "title", "topic", "theme",
                                          "tags", "difficulty", "rubric", "scoring", "notes", "paper_id", "task_id",
                                          "datasets", "sources", "files", "meta", "metadata", "outputs"):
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
        explicit_items = []
        _sql_pat = r"(?s)\b(SELECT\s+.+?)(?=;|\n\s*\n|$)"
        for _m in re.finditer(_sql_pat, text):
            _sql = _m.group(1).strip()
            if re.search(r"\bFROM\b", _sql) and len(_sql) >= 15:
                explicit_items.append({"type": "sql_query", "question": "执行题面给定的只读 SQL 查询", "sql": _sql})
        if explicit_items:
            text = re.sub(_sql_pat, "", text)
            notes.append(f"explicit SQL in text: {len(explicit_items)}")
        qs = split_questions(text)
        if explicit_items:
            qs = explicit_items + qs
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
    _task_text = " ".join(str(case.get(k) or "") for k in ("task", "prompt", "instruction", "description"))
    if os.path.exists(os.path.join(args.input, "task.md")):
        try:
            _task_text += " " + open(os.path.join(args.input, "task.md"), encoding="utf-8", errors="replace").read()
        except Exception:
            pass
    sql_hint = bool(sql_metas) and bool(re.search(r"\bSQL\b|select|数据库|database|只读查询|表", _task_text, re.I))
    _db_cues = r"sql|数据库|database|\bdb\b|\btable\b|表|query|查询|orders?|products?|sales|employees|region|dept|salary|unit_price|category|amount|部门|产线|地区|订单|产品|员工|销售|薪资|工资|单价|金额"
    questions = []
    if items:
        for i, it in enumerate(items):
            txt = it.get("question") if isinstance(it, dict) else str(it)
            item_sql_hint = sql_hint and bool(re.search(_db_cues, txt, re.I))
            q = fill_question(it, txt, all_num, all_cat, tables, "Q%d" % (i + 1),
                              input_dir=args.input, sql_metas=sql_metas, sql_hint=item_sql_hint)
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
                if f["rel"].lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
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

    # 一个句子提到多个指标做组间比较（compare A and B across groups）→ 每个指标一条 group_compare
    expanded, did = [], False
    for q in questions:
        cands = q.pop("_candidate_outcomes", None)
        if cands and len(cands) > 1:
            did = True
            for oc in cands:
                qq = dict(q)
                qq["outcome"] = oc
                expanded.append(qq)
        else:
            expanded.append(q)
    if did:
        for i, q in enumerate(expanded):
            q["id"] = "Q%d" % (i + 1)
        questions = expanded
    # 题面清洗指令（task.md + case 文本字段）
    doc_parts = []
    for k in ("task", "prompt", "instruction", "instructions", "description", "objective", "question"):
        v = case.get(k)
        if isinstance(v, str):
            doc_parts.append(v)
    if os.path.exists(os.path.join(args.input, "task.md")):
        try:
            doc_parts.append(open(os.path.join(args.input, "task.md"), encoding="utf-8", errors="replace").read())
        except Exception:
            pass
    doc_text = "\n".join(doc_parts)
    cleaning_rules = cleaning_from_text(doc_text)
    if isinstance(case.get("cleaning"), dict):
        cleaning_rules.update(case["cleaning"])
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
        "cleaning": cleaning_rules,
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
