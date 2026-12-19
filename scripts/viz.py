#!/usr/bin/env python3
"""viz.py — 第 4 段：可视化与图表选型（零模型请求）。

按问题类型出图（箱线图/散点/直方图/分类条形/配对箱线/回归拟合图/SQL 结果条形），并把"图型 + 理由"写回：
- out/figures/*.png
- out/figure_index.json  [{qid, chart, file, why}]
- 更新 out/result.json 的 figures / figure_spec

用法：python3 scripts/viz.py --plan /app/work/analysis_plan.json --work /app/work --out /app/output
"""
import argparse
import json
import os
import sys


def load(p, d=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


def get_df(q, tables):
    t = q.get("table")
    if t and t in tables:
        return tables[t]
    if len(tables) == 1:
        return next(iter(tables.values()))
    cols = set()
    for c in ("outcome", "group", "x", "y", "a", "b"):
        if q.get(c):
            cols.add(q[c])
    for c in (q.get("columns") or []):
        if c:
            cols.add(c)
    for c in (q.get("vars") or []):
        if c:
            cols.add(c)
    for k, v in tables.items():
        if cols <= set(v.columns):
            return v
    return next(iter(tables.values())) if tables else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()

    from common import read_json

    plan = read_json(args.plan, {}) or {}
    clean_log = read_json(os.path.join(args.work, "clean_log.json"), {}) or {}
    res = read_json(os.path.join(args.out, "result.json"), {}) or {}
    tables = {}
    for key, path in (clean_log.get("clean_files") or {}).items():
        try:
            import pandas as pd
            tables[key] = pd.read_csv(path)
        except Exception as e:  # noqa
            print(f"WARN: 读不到清洗表 {path}: {e}", file=sys.stderr)

    import warnings
    warnings.filterwarnings("ignore")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm
    import numpy as np
    import pandas as pd

    _avail = {f.name for f in fm.fontManager.ttflist}
    for _fn in ("Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans CN", "WenQuanYi Zen Hei",
                "Microsoft YaHei", "SimHei", "Arial Unicode MS", "Noto Sans SC"):
        if _fn in _avail:
            plt.rcParams["font.sans-serif"] = [_fn, "DejaVu Sans"]
            plt.rcParams["axes.unicode_minus"] = False
            break

    fdir = os.path.join(args.out, "figures")
    os.makedirs(fdir, exist_ok=True)
    index = []

    def save_fig(fig, fp):
        fig.savefig(fp)
        try:
            fig.savefig(os.path.splitext(fp)[0] + ".svg")  # 矢量副本（文本可检视，便于复核/排版）
        except Exception:
            pass

    def _canon(s):
        return str(s).strip().replace("  ", " ")
    by_qid = {}
    for q in (plan.get("questions") or []):
        q = dict(q or {})
        for k in ("outcome", "group", "x", "y", "a", "b"):
            if isinstance(q.get(k), str):
                q[k] = _canon(q[k])
        for k in ("columns", "vars", "xs"):
            if isinstance(q.get(k), list):
                q[k] = [_canon(x) for x in q[k]]
        by_qid[q.get("id")] = q
    for r in res.get("results", []):
        qid = r.get("qid")
        q = by_qid.get(qid, {})
        t = r.get("type")
        if r.get("error"):
            continue
        try:
            if t == "group_compare" and r.get("groups"):
                df = get_df(q, tables)
                if df is None:
                    continue
                d = df[[r["group"], r["outcome"]]].copy()
                d[r["outcome"]] = pd.to_numeric(d[r["outcome"]], errors="coerce")
                levels = [g["level"] for g in r["groups"]]
                data = [d.loc[d[r["group"]].astype(str) == lv, r["outcome"]].dropna().to_numpy(float) for lv in levels]
                fig, ax = plt.subplots(figsize=(5.2, 3.6), dpi=130)
                ax.boxplot(data, showmeans=True)
                ax.set_xticks(range(1, len(levels) + 1))
                ax.set_xticklabels(levels, rotation=15, fontsize=8)
                ax.set_ylabel(str(r["outcome"]), fontsize=9)
                ax.set_title(f"{qid}: {r['outcome']} by {r['group']}", fontsize=9)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_box.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "组间比较：箱线图看分布/中位数/IQR/离群点，比均值±SD 更稳"
                index.append({"qid": qid, "chart": "boxplot", "file": fp, "why": why, "x": r["group"], "y": r["outcome"]})
                r["figure_spec"] = {"chart": "boxplot", "why": why}

            elif t == "correlation":
                df = get_df(q, tables)
                if df is None or r.get("x") not in df.columns or r.get("y") not in df.columns:
                    continue
                dd = df[[r["x"], r["y"]]].apply(pd.to_numeric, errors="coerce").dropna()
                fig, ax = plt.subplots(figsize=(4.2, 3.4), dpi=130)
                ax.scatter(dd[r["x"]], dd[r["y"]], s=8, alpha=0.6)
                ax.set_xlabel(str(r["x"]), fontsize=9)
                ax.set_ylabel(str(r["y"]), fontsize=9)
                ax.set_title(f"{qid}: {r['x']} vs {r['y']}", fontsize=9)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_scatter.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "两数值变量：散点看关系形态、离群点与线性/单调趋势"
                index.append({"qid": qid, "chart": "scatter", "file": fp, "why": why, "x": r["x"], "y": r["y"]})
                r["figure_spec"] = {"chart": "scatter", "why": why}

            elif t == "describe":
                df = get_df(q, tables)
                if df is None:
                    continue
                vars = q.get("vars") or [c for c in df.columns if c != "_row_id" and pd.api.types.is_numeric_dtype(df[c])]
                vars = [v for v in vars if v in df.columns][:6]
                if not vars:
                    continue
                n = len(vars)
                ncol = min(3, n)
                nrow = int(np.ceil(n / ncol))
                fig, axes = plt.subplots(nrow, ncol, figsize=(3.0 * ncol, 2.4 * nrow), dpi=120, squeeze=False)
                for i, v in enumerate(vars):
                    ax = axes[i // ncol][i % ncol]
                    s = pd.to_numeric(df[v], errors="coerce").dropna()
                    ax.hist(s, bins=min(20, max(5, int(len(s) ** 0.5))), color="#4C78A8", alpha=0.85)
                    ax.set_title(str(v), fontsize=8)
                    ax.tick_params(labelsize=6)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_hist.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "描述性分布：直方图看形态/偏态/多峰（配合 describe 的 n/均值/SD/中位/IQR）"
                index.append({"qid": qid, "chart": "histogram", "file": fp, "why": why, "vars": vars})
                r["figure_spec"] = {"chart": "histogram", "why": why}

            elif t == "categorical_assoc":
                df = get_df(q, tables)
                if df is None:
                    continue
                ct = pd.crosstab(df[r["a"]].astype(str), df[r["b"]].astype(str))
                fig, ax = plt.subplots(figsize=(4.6, 3.2), dpi=130)
                ct.plot(kind="bar", stacked=False, ax=ax, width=0.7)
                ax.set_xlabel(str(r["a"]), fontsize=8)
                ax.set_ylabel("count", fontsize=8)
                ax.set_title(f"{qid}: {r['a']} × {r['b']}", fontsize=9)
                ax.tick_params(labelsize=7)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_bar.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "分类×分类：分簇条形看各格频数（与卡方期望频数一起读）"
                index.append({"qid": qid, "chart": "bar", "file": fp, "why": why})
                r["figure_spec"] = {"chart": "bar", "why": why}

            elif t == "paired_compare":
                df = get_df(q, tables)
                if df is None:
                    continue
                c1, c2 = (r.get("columns") or [None, None])[:2]
                if not c1 or c1 not in df.columns or c2 not in df.columns:
                    continue
                dd = df[[c1, c2]].apply(pd.to_numeric, errors="coerce").dropna()
                fig, ax = plt.subplots(figsize=(4.0, 3.2), dpi=130)
                ax.boxplot([dd[c1], dd[c2]], showmeans=True)
                ax.set_xticks([1, 2])
                ax.set_xticklabels([str(c1), str(c2)], fontsize=8)
                ax.set_title(f"{qid}: paired {c1} vs {c2}", fontsize=9)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_pairbox.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "配对两列：并列箱线看整体位移（配对差值分布见 paired_compare 结果）"
                index.append({"qid": qid, "chart": "paired_box", "file": fp, "why": why})
                r["figure_spec"] = {"chart": "paired_box", "why": why}

            elif t == "regression":
                df = get_df(q, tables)
                y = r.get("y")
                xs = r.get("xs") or []
                coefs = {c.get("term"): c.get("b") for c in (r.get("coefficients") or [])}
                if df is None or not y or not xs or y not in df.columns:
                    continue
                fig, ax = plt.subplots(figsize=(4.4, 3.4), dpi=130)
                if len(xs) == 1 and xs[0] in df.columns:
                    dd = df[[xs[0], y]].apply(pd.to_numeric, errors="coerce").dropna()
                    xv = dd[xs[0]].to_numpy(float)
                    yv = dd[y].to_numpy(float)
                    ax.scatter(xv, yv, s=10, alpha=0.55)
                    b0 = coefs.get("(Intercept)")
                    b1 = coefs.get(xs[0])
                    if b0 is not None and b1 is not None and len(xv):
                        xx = np.linspace(float(xv.min()), float(xv.max()), 50)
                        ax.plot(xx, b0 + b1 * xx, color="#d62728", lw=1.4)
                    ax.set_xlabel(str(xs[0]), fontsize=9)
                    ax.set_ylabel(str(y), fontsize=9)
                    chart = "scatter_with_fit"
                    why = "一元线性回归：散点看线性趋势/离群点，红线为 OLS 拟合（斜率与 CI 见结果）"
                else:
                    cols = [c for c in xs + [y] if c in df.columns]
                    dd = df[cols].apply(pd.to_numeric, errors="coerce").dropna()
                    if not dd.empty and len(coefs) == len(xs) + 1:
                        pred = np.full(len(dd), float(coefs.get("(Intercept)") or 0.0))
                        for c in xs:
                            pred = pred + float(coefs.get(c) or 0.0) * dd[c].to_numpy(float)
                        obs = dd[y].to_numpy(float)
                        ax.scatter(obs, pred, s=10, alpha=0.55)
                        lo, hi = float(min(obs.min(), pred.min())), float(max(obs.max(), pred.max()))
                        ax.plot([lo, hi], [lo, hi], ls="--", color="#888", lw=1.0)
                    ax.set_xlabel("observed " + str(y), fontsize=9)
                    ax.set_ylabel("predicted " + str(y), fontsize=9)
                    chart = "pred_vs_actual"
                    why = "多元线性回归：预测值对实测值（对角虚线=完美预测），看整体拟合与系统性偏差"
                ax.set_title(f"{qid}: {y} ~ {'+'.join(xs)}", fontsize=8.5)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_regression.png")
                save_fig(fig, fp)
                plt.close(fig)
                index.append({"qid": qid, "chart": chart, "file": fp, "why": why, "y": y, "xs": xs})
                r["figure_spec"] = {"chart": chart, "why": why}

            elif t == "sql_query":
                cols = r.get("columns") or []
                rows = r.get("rows") or []
                if not cols or not rows:
                    continue
                num_i = None
                for i, c in enumerate(cols):
                    vals = [row[i] for row in rows if i < len(row) and isinstance(row[i], (int, float))]
                    if len(vals) >= max(1, len(rows) // 2):
                        num_i = i
                        break
                if num_i is None:
                    continue
                lab_i = next((i for i in range(len(cols)) if i != num_i), None)
                top = rows[:12]
                labels = [str(row[lab_i])[:14] if lab_i is not None else str(i + 1) for i, row in enumerate(top)]
                vals = [float(row[num_i]) if isinstance(row[num_i], (int, float)) else 0.0 for row in top]
                fig, ax = plt.subplots(figsize=(4.8, 3.2), dpi=120)
                ax.bar(range(len(vals)), vals, color="#4C78A8")
                ax.set_xticks(range(len(vals)))
                ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=6.5)
                ax.set_ylabel(str(cols[num_i]), fontsize=8)
                ax.set_title(f"{qid}: {cols[num_i]} by {cols[lab_i] if lab_i is not None else 'row'}", fontsize=8.5)
                fig.tight_layout()
                fp = os.path.join(fdir, f"{qid}_query.png")
                save_fig(fig, fp)
                plt.close(fig)
                why = "SQL 查询结果：柱状看各行的数值列（前 12 行），完整表格见 query_results CSV"
                index.append({"qid": qid, "chart": "bar", "file": fp, "why": why})
                r["figure_spec"] = {"chart": "bar", "why": why}
        except Exception as e:  # noqa
            import traceback
            traceback.print_exc()
            r.setdefault("notes", []).append(f"绘图失败: {type(e).__name__}: {e}"[:200])

    cap = ["# 图注（figure captions）", ""]
    for it in index:
        svg = os.path.splitext(it["file"])[0] + ".svg"
        if os.path.exists(svg):
            it["svg"] = svg
        it["caption"] = f"{it.get('qid')} [{it.get('chart')}] {it.get('why')}（n/统计见 report.md 对应问题）"
        cap.append(f"- **{it.get('qid')}** `{os.path.basename(it['file'])}` [{it.get('chart')}]：{it.get('why')}")
    try:
        open(os.path.join(args.out, "figure_captions.md"), "w", encoding="utf-8").write("\n".join(cap) + "\n")
    except Exception:
        pass
    res["figures"] = [it["file"] for it in index]
    res["figure_index"] = index
    json.dump(res, open(os.path.join(args.out, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    json.dump(index, open(os.path.join(args.out, "figure_index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(f"OK: 图 {len(index)} 张 -> figures/ | 索引 figure_index.json")


if __name__ == "__main__":
    main()
