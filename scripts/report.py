#!/usr/bin/env python3
"""report.py — 第 5 段：报告生成与数字回填（零模型请求）。

从 result.json / stats.json / clean_log.json / figure_index.json / pipeline_state.json 读数，
生成 report.md（正文数字全部来自同一份 result.json，不手写）与 report_numbers.json（回填账本）。
用法：python3 scripts/report.py --work /app/work --out /app/output --case /input/case.json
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


def s(x):
    if x is None:
        return "NA"
    return str(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args()

    res = load(os.path.join(args.out, "result.json"), {}) or {}
    stats = load(os.path.join(args.out, "stats.json"), {}) or {}
    clean_log = load(os.path.join(args.work, "clean_log.json"), {}) or {}
    fig_index = load(os.path.join(args.out, "figure_index.json"), []) or []
    state = load(os.path.join(args.work, "pipeline_state.json"), {}) or {}
    prof = load(os.path.join(args.work, "profile.json"), {}) or {}
    align = load(os.path.join(args.work, "field_alignment.json"), {}) or {}

    raw_stages = state.get("stages") or {}
    if isinstance(raw_stages, dict):
        order = ["import", "align", "clean", "analyze", "visualize", "report"]
        stages = [dict(raw_stages.get(k) or {}, name=k) for k in order]
    else:
        stages = raw_stages
    case_id = res.get("case_id") or "unknown"
    L = []
    L.append(f"# 科研数据分析报告（{case_id}）")
    L.append("")
    L.append(f"- 状态：**{res.get('status')}**｜α = {res.get('alpha')}｜seed = {(res.get('reproducibility') or {}).get('seed')}")
    L.append("- 流水线：" + " → ".join(
        f"{st.get('name')}({st.get('status')})" for st in stages[:-1]) + " → report（本报告）")
    L.append("")

    # 1 数据与字段
    L.append("## 1. 数据与字段对齐")
    tables = {}
    for f in (prof.get("files") or []):
        if f.get("rel", "").lower().endswith((".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")):
            tables[f.get("rel")] = f
    L.append(f"- 输入数据文件：{', '.join(list(tables.keys())[:8]) or '见 profile.json'}")
    pt = prof.get("tables") or {}
    for k, t in pt.items():
        if "error" in t:
            L.append(f"- `{k}` 读取失败：{t['error']}")
            continue
        cols = t.get("columns") or []
        L.append(f"- `{k}`：{t.get('n_rows')} 行 × {t.get('n_cols')} 列；重复行 {t.get('duplicate_rows')}；"
                 f"字段：{', '.join(c['name'] for c in cols[:12])}{' …' if len(cols) > 12 else ''}")
    for k, a in (align.get("tables") or {}).items():
        ren = a.get("renamed") or []
        units = a.get("units") or {}
        if ren:
            rtxt = "; ".join("{}→{}".format(r["from"], r["to"]) for r in ren[:10])
            L.append(f"- `{k}` 字段名规整：{rtxt}")
        if units:
            L.append(f"- `{k}` 单位（来自字典）：{', '.join(f'{k2}:{v}' for k2, v in list(units.items())[:12])}")
    L.append("")

    # 2 清洗
    L.append("## 2. 数据清洗（逐步留痕）")
    for k, t in (res.get("cleaning") or {}).items():
        L.append(f"### {k}（{t.get('n_before')} → {t.get('n_after')} 行）")
        for st in t.get("steps", []):
            step = st.get("step")
            if step == "rename_columns":
                L.append("- 字段名规整（已应用到清洗表）：" + "; ".join(f"{r['from']!r}→{r['to']!r}" for r in (st.get("renamed") or [])[:8]))
            elif step == "add_row_id":
                L.append(f"- 行号溯源：清洗表首列 `{st.get('column')}` = 原始输入行号（1-based，不含表头），仅用于回查原始行，不参与统计")

            elif step == "missing_to_NA":
                pc = st.get("per_col") or {}
                L.append(f"- 缺失码→NA：共 {st.get('total')} 处" + (f"（{', '.join(f'{a}:{b}' for a, b in list(pc.items())[:8])}）" if pc else ""))
            elif step == "drop_duplicates":
                L.append(f"- 去重：删 {st.get('n_removed')} 行" + (f"（子集 {st.get('subset')}）" if st.get("subset") else ""))
            elif step == "duplicates_kept":
                L.append(f"- 去重：发现 {st.get('n_found')} 行重复但未删（{st.get('note')}）")
            elif step == "outlier_iqr":
                fl = st.get("flagged") or {}
                if fl:
                    L.append(f"- 异常值（IQR, k={st.get('k')}, {st.get('action')}）：" + ", ".join(f"{a}:{b.get('n')}" for a, b in list(fl.items())[:8]))
                else:
                    L.append(f"- 异常值（IQR, k={st.get('k')}, {st.get('action')}）：无")
            elif step == "unit_conversion":
                L.append(f"- 单位换算：{st.get('done')}")
            elif step == "coerce_to_numeric":
                L.append(f"- 非数值转数值产生的新缺失（errors='coerce'）：{st.get('new_na')}")
            elif step == "drop_missing_rows":
                L.append(f"- 缺失行删除（{st.get('rule')}）：删 {st.get('n_removed')} 行")
            elif step == "impute_missing":
                L.append(f"- 缺失填补（{st.get('method')}）：{st.get('filled')}")
            elif step == "outlier_iqr" and st.get("n_removed") is not None:
                pass
        L.append("")
    if not (res.get("cleaning") or {}):
        L.append("- （无清洗记录）")
        L.append("")

    # 3 统计分析
    L.append("## 3. 统计分析与假设检验")
    for r in res.get("results", []):
        L.append(f"### {r.get('qid')}｜{r.get('type')}（{r.get('question') or '—'}）")
        if r.get("error"):
            L.append(f"- 错误/限制：{r['error']}")
        if r.get("groups"):
            L.append("- 分组：" + "；".join(f"{g.get('level')} (n={g.get('n')}, 均值 {g.get('mean')}, SD {g.get('sd')}, 中位 {g.get('median')})" for g in r["groups"][:8]))
        a = r.get("assumptions") or {}
        norm = a.get("normality")
        if isinstance(norm, dict):
            norm_list = [dict(v, level=k) for k, v in norm.items()]
        elif isinstance(norm, list):
            norm_list = norm
        else:
            norm_list = []
        if norm_list:
            L.append("- 正态性（Shapiro-Wilk）：" + "；".join(
                f"{x.get('level')}: W={x.get('statistic')}, p={x.get('p_value')} → {'正态' if x.get('normal') else ('非正态' if x.get('normal') is False else '无法检验')}"
                for x in norm_list[:8]))
        if a.get("variance"):
            v = a["variance"]
            L.append(f"- 方差齐性（{v.get('test')}）：p={v.get('p_value')} → {'齐' if v.get('equal_var') else ('不齐' if v.get('equal_var') is False else '无法检验')}")
        if r.get("test"):
            pv = r.get('p_value')
            ptxt = "<1e-300" if pv == 0 else pv
            dftxt = f"；df={r.get('df')}" if r.get('df') is not None else ""
            L.append(f"- 检验：{r.get('test')}；统计量 {r.get('statistic')}{dftxt}；p={ptxt}")
        e = r.get("effect_size") or {}
        if e:
            magtxt = f"（{e.get('magnitude')}）" if e.get("magnitude") else ""
            L.append(f"- 效应量：{e.get('name')}={e.get('value')}{magtxt}"
                     + (f"，95% CI {e.get('ci_95')}" if e.get("ci_95") else ""))
        ci = (r.get("ci_95") or (r.get("difference") or {}).get("ci_95")
              or (r.get("difference") or {}).get("median_diff_ci_95"))
        if ci:
            L.append(f"- 95% CI：{ci}")
        if r.get("difference"):
            L.append(f"- 差值：{r['difference'].get('mean_diff')}（单位 {r['difference'].get('unit')}）")
        if r.get("posthoc"):
            L.append("- 两两比较（Holm）：" + "；".join(
                f"{p.get('pair')} p_adj={('<1e-300' if p.get('p_holm') == 0 else p.get('p_holm'))}{'*' if p.get('significant_holm') else ''}"
                for p in r["posthoc"]))
        if r.get("coefficients"):
            L.append(f"- 回归拟合：R²={r.get('r2')}，调整 R²={r.get('adj_r2')}，RMSE={r.get('rmse')}，MAE={r.get('mae')}；"
                     f"F({r.get('df_model')},{r.get('df_resid')})={r.get('statistic')}，p={('<1e-300' if r.get('p_value') == 0 else r.get('p_value'))}")
            for c in r["coefficients"]:
                L.append(f"  - 系数 {c.get('term')}: b={c.get('b')}，SE={c.get('se')}，t={c.get('t')}，p={c.get('p_value')}，"
                         f"95% CI {c.get('ci_95')}" + (f"，标准化 β={c.get('std_beta')}" if c.get("std_beta") is not None else "")
                         + ("（显著）" if c.get("significant") else ""))
            ra = r.get("assumptions") or {}
            if ra.get("durbin_watson") is not None:
                L.append(f"- 残差诊断：Durbin-Watson={ra.get('durbin_watson')}；VIF={ra.get('multicollinearity_vif')}")
        if r.get("sensitivity"):
            se = r["sensitivity"]
            if "alternative_test" in se:
                L.append(f"- 敏感性：换 {se.get('alternative_test')} p={se.get('alternative_p')}，结论{'一致' if se.get('consistent') else '不一致'}")
            else:
                L.append(f"- 敏感性：{se.get('alternative_test')}（保留 {se.get('kept')}，R²={se.get('r2')}）")
        if r.get("notes"):
            L.append("- 备注：" + "；".join(str(n) for n in r["notes"]))
        if r.get("interpretation"):
            L.append(f"- 解读：{r['interpretation']}")
        L.append("")

    # 3b 数据库查询
    qres = [x for x in res.get("results", []) if x.get("type") in ("sql_query", "sql")]
    if qres:
        L.append("## 3b. 数据库查询（只读 SQL）")
        for x in qres:
            L.append(f"### {x.get('qid')}｜{x.get('database') or '—'}｜{x.get('n_rows')} 行")
            L.append(f"- SQL：`{x.get('sql')}`")
            if x.get("error"):
                L.append(f"- 错误：{x['error']}")
                continue
            L.append(f"- 列：{', '.join(map(str, x.get('columns') or []))}")
            for row in (x.get("rows") or [])[:5]:
                L.append("- " + " | ".join("NULL" if v is None else str(v) for v in row))
            if x.get("file"):
                L.append(f"- 完整结果：{os.path.basename(x['file'])}（前 5000 行）")
            if x.get("interpretation"):
                L.append(f"- 解读：{x['interpretation']}")
        L.append("")

    # 4 图表
    L.append("## 4. 图表（选型与理由）")
    if fig_index:
        for it in fig_index:
            L.append(f"- {it.get('qid')}｜{it.get('chart')}｜{os.path.basename(it.get('file', ''))}｜{it.get('why')}")
    else:
        L.append("- （无图）")
    L.append("")

    # 5 结论摘要
    L.append("## 5. 结论摘要")
    for r in res.get("results", []):
        txt = (r.get("interpretation") or r.get("error") or "").strip()
        if txt:
            L.append(f"- **{r.get('qid')}**：{txt}")
    L.append("")

    # 6 限制
    L.append("## 6. 限制与不确定性")
    lims = [x for x in (res.get("limitations") or res.get("limits") or [])
            if not str(x).startswith("契约字段 ")]  # 契约映射在 finalize 重算，report 阶段尚未生成的产物不误报
    extra = [x for x in (res.get("limitations") or []) if str(x).startswith("契约字段 ")]
    L.extend([f"- {x}" for x in lims] if lims else ["- 未声明额外限制（见 results[].assumptions 与 sensitivity）"])
    if extra:
        L.append(f"- 契约字段尚未映射 {len(extra)} 个（交付前由 finalize/selfcheck 复核，见 quality_checks.json）")
    L.append("")

    # 7 复现
    L.append("## 7. 复现信息")
    rep = res.get("reproducibility") or {}
    L.append(f"- 版本：python {rep.get('python')}, pandas {rep.get('pandas')}, numpy {rep.get('numpy')}, scipy {rep.get('scipy')}；seed {rep.get('seed')}")
    for k, v in list((rep.get("input_sha256") or {}).items())[:8]:
        L.append(f"- sha256 `{k}`: `{str(v)[:16]}…`")
    L.append("- 流水线阶段：" + "；".join(
        (f"{st.get('name')}={st.get('status')}({st.get('duration_s')}s)" if st.get("status")
         else f"{st.get('name')}=生成中（本报告）") for st in stages) if stages else "- （无 state）")
    L.append("")

    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write("\n".join(L))

    # 数字回填账本：报告里用到的核心数字 → 来源路径
    led = []
    for r in res.get("results", []):
        if r.get("error"):
            continue
        qid = r.get("qid")
        for f in ("statistic", "p_value", "n"):
            if r.get(f) is not None:
                led.append({"qid": qid, "field": f, "value": r.get(f), "source": f"result.json:results[qid={qid}].{f}"})
        e = r.get("effect_size") or {}
        if e.get("name"):
            led.append({"qid": qid, "field": "effect_size", "value": f"{e.get('name')}={e.get('value')}",
                        "source": f"result.json:results[qid={qid}].effect_size"})
    json.dump(led, open(os.path.join(args.out, "report_numbers.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    claims = []
    for i, it in enumerate(led, 1):
        txt = str(it.get("value"))
        claims.append({"id": f"C{i:03d}", "qid": it.get("qid"), "field": it.get("field"),
                       "value": it.get("value"), "text": txt[:10], "source": it.get("source"),
                       "in_report": bool(txt[:10] in "\n".join(L))})
    json.dump({"report": "report.md", "n_claims": len(claims), "claims": claims},
              open(os.path.join(args.out, "report_claims.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print(f"OK: report.md + report_numbers.json / report_claims.json（{len(led)} 条数字）| 阶段 {[st.get('name') for st in stages]}")


if __name__ == "__main__":
    main()
