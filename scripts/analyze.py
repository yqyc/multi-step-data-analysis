#!/usr/bin/env python3
"""analyze.py — 统计分析与结果解读（第 3 步，零模型请求）。

对 analysis_plan.json 里的每个问题执行：
- describe         描述统计（n/均值/SD/中位/IQR/极值/偏度）
- group_compare    两组或 k 组比较：先前提（Shapiro-Wilk、Levene）→ 选检验
                   Student t / Welch t / Mann-Whitney U；单因素 ANOVA / Welch ANOVA / Kruskal-Wallis；
                   效应量（Cohen d/Hedges g/rank-biserial r/eta²/omega²/ε²）+ 95% CI（bootstrap, seed 固定）
                   + 多重比较 Holm 校正 + 两两比较
- paired_compare   配对 t / Wilcoxon signed-rank
- correlation      Pearson / Spearman + Fisher z CI / bootstrap CI
- categorical_assoc 卡方 + Cramér's V
- regression       OLS 一元/多元线性回归（F/R²/系数 CI/VIF/残差诊断）
- sql_query        SQLite 只读 SQL 查询（结果表 + CSV 证据）

产出：/app/output/result.json、stats.json、report.md、figures/*.png。
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats as ss

SEED = 20261215


def r4(x, nd=4):
    if x is None:
        return None
    try:
        if isinstance(x, (int, np.integer)):
            return int(x)
        v = float(x)
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, nd)
    except Exception:
        return None


def pval(p):
    try:
        p = float(p)
        if math.isnan(p):
            return None
        return float(f"{p:.6g}")
    except Exception:
        return None


def fmt_df(dfv):
    if dfv is None:
        return None
    if isinstance(dfv, (tuple, list)):
        return [int(x) if float(x).is_integer() else r4(x, 2) for x in dfv]
    return r4(dfv, 2)


def fmt_p(p):
    if p is None:
        return "NA"
    if float(p) == 0.0:
        return "<1e-300"
    return f"{p:.3g}"


# ---------- 基础统计工具 ----------
def shapiro_check(x):
    n = len(x)
    if n < 3:
        return {"test": "Shapiro-Wilk", "ok": None, "note": f"n={n}<3 无法检验"}
    if n > 5000:
        return {"test": "Shapiro-Wilk", "ok": None, "note": f"n={n}>5000 不适用；以偏度 {r4(ss.skew(x))} 参考"}
    try:
        w, p = ss.shapiro(x)
        return {"test": "Shapiro-Wilk", "statistic": r4(w), "p_value": pval(p), "normal": bool(p > 0.05)}
    except Exception as e:  # noqa
        return {"test": "Shapiro-Wilk", "ok": None, "note": str(e)[:80]}


def levene_check(groups):
    if min(len(g) for g in groups) < 2:
        return {"test": "Levene", "ok": None, "note": "组样本量 <2"}
    try:
        w, p = ss.levene(*groups, center="median")
        return {"test": "Levene(center=median)", "statistic": r4(w), "p_value": pval(p),
                "equal_var": bool(p > 0.05)}
    except Exception as e:  # noqa
        return {"test": "Levene", "ok": None, "note": str(e)[:80]}


def welch_df(a, b):
    sa, sb = np.var(a, ddof=1), np.var(b, ddof=1)
    na, nb = len(a), len(b)
    va, vb = sa / na, sb / nb
    num = (va + vb) ** 2
    den = va ** 2 / (na - 1) + vb ** 2 / (nb - 1)
    return num / den if den > 0 else float(na + nb - 2)


def cohen_d(a, b):
    na, nb = len(a), len(b)
    sa, sb = np.var(a, ddof=1), np.var(b, ddof=1)
    sp = math.sqrt(((na - 1) * sa + (nb - 1) * sb) / max(1, na + nb - 2))
    if sp == 0:
        return None
    return (np.mean(a) - np.mean(b)) / sp


def hedges_g(a, b):
    d = cohen_d(a, b)
    if d is None:
        return None
    n = len(a) + len(b)
    J = 1 - 3 / (4 * (n - 2) - 1) if n > 2 else 1.0
    return d * J


def magnitude(d):
    """标准化均值差类（Cohen d / Hedges g / r / dz）：|d|<.2 小,.5 中,.8 大"""
    if d is None:
        return None
    ad = abs(d)
    if ad < 0.2:
        return "极小"
    if ad < 0.5:
        return "小"
    if ad < 0.8:
        return "中等"
    return "大"


def mag_eta(v):
    """方差解释比例（eta²/omega²/epsilon²）：.01 小 / .06 中 / .14 大（Cohen 1988）"""
    if v is None:
        return None
    ad = abs(v)
    if ad < 0.01:
        return "极小"
    if ad < 0.06:
        return "小"
    if ad < 0.14:
        return "中等"
    return "大"


def mag_v(v):
    """Cramér's V（近似）：<.1 极小 / .1-.3 小 / .3-.5 中 / ≥.5 大"""
    if v is None:
        return None
    ad = abs(v)
    if ad < 0.1:
        return "极小"
    if ad < 0.3:
        return "小"
    if ad < 0.5:
        return "中等"
    return "大"


def boot_ci(func, groups, paired=False, B=1500, seed=SEED):
    """bootstrap 95% CI。paired=True 时按同一组索引重采样（相关/配对场景）。"""
    rng = np.random.default_rng(seed)
    vals = []
    n_pair = len(groups[0]) if groups else 0
    for _ in range(B):
        if paired:
            idx = rng.integers(0, n_pair, n_pair)
            samp = [g[idx] for g in groups]
        else:
            samp = [g[rng.integers(0, len(g), len(g))] for g in groups]
        try:
            v = func(*samp)
        except Exception:
            v = None
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            vals.append(v)
    if len(vals) < 20:
        return None
    return [r4(np.percentile(vals, 2.5)), r4(np.percentile(vals, 97.5))]


def holm(pairs):
    """pairs: list of (label, p). 返回 [(label, p_raw, p_adj)]。"""
    m = len(pairs)
    order = sorted(range(m), key=lambda i: (pairs[i][1] if pairs[i][1] is not None else 1.0))
    adj = [None] * m
    running = 0.0
    for rank, i in enumerate(order):
        p = pairs[i][1] if pairs[i][1] is not None else 1.0
        v = min(1.0, p * (m - rank))
        running = max(running, v)
        adj[i] = running
    return [(pairs[i][0], pairs[i][1], r4(adj[i], 6)) for i in range(m)]


def welch_anova(groups):
    k = len(groups)
    ns = np.array([len(g) for g in groups], float)
    means = np.array([np.mean(g) for g in groups], float)
    vars_ = np.array([np.var(g, ddof=1) for g in groups], float)
    if np.any(vars_ == 0):
        return None
    w = ns / vars_
    W = w.sum()
    xbar = (w * means).sum() / W
    A = ((w * (means - xbar) ** 2).sum()) / (k - 1)
    tmp = ((1 - w / W) ** 2 / (ns - 1)).sum()
    B = 1 + (2 * (k - 2) / (k * k - 1)) * tmp
    F = A / B
    df1 = k - 1
    df2 = (k * k - 1) / (3 * tmp) if tmp > 0 else np.nan
    p = 1 - ss.f.cdf(F, df1, df2)
    return F, df1, df2, p


def eta_sq_oneway(groups):
    allv = np.concatenate(groups)
    grand = np.mean(allv)
    ss_b = sum(len(g) * (np.mean(g) - grand) ** 2 for g in groups)
    ss_w = sum(np.sum((g - np.mean(g)) ** 2) for g in groups)
    ss_t = ss_b + ss_w
    k = len(groups)
    n = len(allv)
    eta2 = ss_b / ss_t if ss_t > 0 else None
    ms_w = ss_w / (n - k) if n > k else np.nan
    omega2 = (ss_b - (k - 1) * ms_w) / (ss_t + ms_w) if (ss_t + ms_w) > 0 else None
    return (r4(eta2), r4(omega2))


def eps2_from(groups):
    try:
        h, _ = ss.kruskal(*groups)
    except Exception:
        return None
    n = sum(len(g) for g in groups)
    k = len(groups)
    return (h - k + 1) / (n - k) if n > k else None


def desc_one(x):
    x = np.asarray(x, dtype=float)
    q1, q3 = np.percentile(x, [25, 75])
    return {"n": int(len(x)), "mean": r4(np.mean(x)), "sd": r4(np.std(x, ddof=1)) if len(x) > 1 else None,
            "median": r4(np.median(x)), "q1": r4(q1), "q3": r4(q3), "iqr": r4(q3 - q1),
            "min": r4(np.min(x)), "max": r4(np.max(x)),
            "skew": r4(ss.skew(x)) if len(x) > 2 else None}


# ---------- 各问题类型 ----------
def q_describe(q, df):
    out = {"qid": q.get("id"), "type": "describe", "question": q.get("question") or "",
           "variables": {}, "notes": []}
    for v in q.get("vars") or [c for c in df.columns if c != "_row_id" and pd.api.types.is_numeric_dtype(df[c])]:
        if v not in df.columns:
            out["notes"].append(f"列不存在: {v}")
            continue
        s = pd.to_numeric(df[v], errors="coerce").dropna()
        if len(s) < 1:
            out["notes"].append(f"{v} 无有效数值")
            continue
        out["variables"][v] = desc_one(s.values)
        out["variables"][v]["missing_after_clean"] = int(df[v].isna().sum())
    out["interpretation"] = "；".join(
        f"{v}: n={d['n']}，均值 {d['mean']}±{d['sd']}，中位 {d['median']}（IQR {d['iqr']}），范围 {d['min']}–{d['max']}"
        for v, d in out["variables"].items()) or "无可描述变量"
    if not out["variables"]:
        out["error"] = "describe: 指定/自动的数值列都不存在或全为空"
        out["status"] = "failed"
    return out


def q_group_compare(q, df, alpha):
    outcome, group = q.get("outcome"), q.get("group")
    out = {"qid": q.get("id"), "type": "group_compare", "question": q.get("question") or "",
           "outcome": outcome, "group": group, "notes": []}
    if outcome not in df.columns or group not in df.columns:
        out.update({"error": f"列不存在: outcome={outcome} group={group}", "status": "failed"})
        return out
    d = df[[group, outcome]].copy()
    d[outcome] = pd.to_numeric(d[outcome], errors="coerce")
    d = d.dropna()
    levels = [g for g in pd.unique(d[group].astype(str)) if g != "nan"]
    want = q.get("groups")
    if want:
        want = [str(w) for w in want]
        matched = []
        for w in want:
            w2 = w.strip().lower()
            hits = [l for l in levels if str(l).strip().lower() == w2]
            if not hits:   # 容错：子串/后缀匹配（如 setosa → Iris-setosa）
                hits = [l for l in levels if w2 in str(l).lower() or str(l).lower() in w2]
            for h in hits:
                if h not in matched:
                    matched.append(h)
        if len(matched) >= 2:
            if len(matched) < len(want):
                out["notes"].append(f"groups 容错匹配：{want} → {matched}")
            levels = matched
        else:
            out["notes"].append(f"groups {want} 匹配不到 ≥2 个真实水平（真实: {levels[:8]}），退回全部水平")
    level_order = {str(x): i for i, x in enumerate(pd.unique(df[group].astype(str)))}
    levels = sorted(levels, key=lambda x: level_order.get(x, 99))
    gs = [d.loc[d[group].astype(str) == l, outcome].to_numpy(float) for l in levels]
    gs = [g for g in gs if len(g) >= 1]
    keep = [l for l, g in zip(levels, gs) if len(g) >= 1]
    levels, gs = keep, gs

    out["groups"] = [{"level": l, **desc_one(g)} for l, g in zip(levels, gs)]
    out["n"] = int(sum(len(g) for g in gs))
    out["alpha"] = alpha
    if len(gs) < 2:
        out.update({"error": "有效分组不足 2 组，无法做组间比较", "status": "limited"})
        out["interpretation"] = "有效分组不足 2 组，不做检验；已如实记录。"
        return out

    sh = [shapiro_check(g) for g in gs]
    lev = levene_check(gs)
    out["assumptions"] = {"normality": [{"level": l, **s} for l, s in zip(levels, sh)], "variance": lev}

    def decide_norm():
        flags = [s.get("normal") for s in sh]
        if all(f is None for f in flags):
            return None  # 无法判定
        if any(f is False for f in flags):
            return False
        return True

    norm_ok = decide_norm()
    var_ok = lev.get("equal_var")

    if len(gs) == 2:
        a, b = gs
        out["design"] = "two_independent_groups"
        diff = float(np.mean(a) - np.mean(b))
        ci_is_median = False
        if norm_ok is not False and len(a) >= 3 and len(b) >= 3:
            if var_ok is not False:
                t, p = ss.ttest_ind(a, b, equal_var=True)
                dfv = len(a) + len(b) - 2
                test = "Student t 检验（独立、方差齐）"
                se = math.sqrt((np.var(a, ddof=1) / len(a)) + (np.var(b, ddof=1) / len(b)))
                se = se if var_ok is not None else se
                # 方差齐时的合并标准误
                sp2 = ((len(a) - 1) * np.var(a, ddof=1) + (len(b) - 1) * np.var(b, ddof=1)) / dfv
                se = math.sqrt(sp2 * (1 / len(a) + 1 / len(b)))
            else:
                t, p = ss.ttest_ind(a, b, equal_var=False)
                dfv = welch_df(a, b)
                test = "Welch t 检验（独立、方差不齐）"
                se = math.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))
            tcrit = ss.t.ppf(1 - alpha / 2, dfv)
            ci = [r4(diff - tcrit * se), r4(diff + tcrit * se)]
            dval = cohen_d(a, b)
            gval = hedges_g(a, b)
            if dval is not None:
                se_d = math.sqrt((len(a) + len(b)) / (len(a) * len(b)) + dval ** 2 / (2 * (len(a) + len(b))))
                tcrit_d = ss.t.ppf(1 - alpha / 2, len(a) + len(b) - 2)
                d_ci = [r4(dval - tcrit_d * se_d), r4(dval + tcrit_d * se_d)]
            else:
                d_ci = None
            eff = {"name": "Cohen's d", "value": r4(dval), "ci_95": d_ci, "magnitude": magnitude(dval),
                   "hedges_g": r4(gval), "direction": "level1 − level2（第一组 − 第二组）"}
        else:
            u, p = ss.mannwhitneyu(a, b, alternative="two-sided")
            r_rb = 1 - 2 * u / (len(a) * len(b))
            test = "Mann-Whitney U 检验（非参数；前提未满足或无法验证）"
            dfv = None
            t = None
            ci = boot_ci(lambda x, y: float(np.median(x) - np.median(y)), [a, b])
            ci_is_median = True
            eff = {"name": "rank-biserial r", "value": r4(r_rb), "ci_95": None,
                   "magnitude": magnitude(r_rb), "note": "U 的效应量；正值表示第一组较大",
                   "median_diff_ci_95": ci}
        out.update({"design": "two_independent_groups", "test": test, "statistic": r4(t) if t is not None else r4(u),
                    "df": fmt_df(dfv), "p_value": pval(p)})
        diff_obj = {"mean_diff": r4(diff), "median_diff": r4(float(np.median(a) - np.median(b))),
                    "unit": q.get("unit")}
        if ci_is_median:
            diff_obj["median_diff_ci_95"] = ci
        else:
            diff_obj["ci_95"] = ci
        out["difference"] = diff_obj
        out["effect_size"] = eff
        sig = (p is not None) and (p < alpha)
        out["significant"] = bool(sig)
        # 敏感性：换相反家族的检验看结论是否一致
        try:
            if test.startswith("Student") or test.startswith("Welch"):
                alt_p = pval(ss.mannwhitneyu(a, b, alternative="two-sided").pvalue); alt_name = "Mann-Whitney U"
            else:
                alt_p = pval(ss.ttest_ind(a, b, equal_var=False).pvalue); alt_name = "Welch t"
            out["sensitivity"] = {"alternative_test": alt_name, "alternative_p": alt_p,
                                  "consistent": bool(alt_p is not None and (alt_p < alpha) == bool(sig))}
        except Exception:
            pass
        g1, g2 = levels
        out["interpretation"] = (
            f"「{outcome}」在 {g1} 均值 {np.mean(a):.4g} 与 {g2} 均值 {np.mean(b):.4g}，"
            + (f"中位数差（{g1}−{g2}）{np.median(a) - np.median(b):.4g}，95% CI [{ci[0]}, {ci[1]}]；" if ci_is_median
             else f"差值（{g1}−{g2}）{diff:.4g}，95% CI [{ci[0]}, {ci[1]}]；")
            + f"{test}：统计量 {out['statistic']}"
            + (f"，df={out['df']}" if out["df"] is not None else "")
            + f"，p={fmt_p(p)}，效应量 {eff['name']}={eff['value']}（{eff.get('magnitude')}）。"
            + ("差异在统计上显著（p<α）；是否具有实际意义需结合效应量与领域阈值判断。" if sig
               else "差异在统计上不显著（p≥α）；样本量/不确定性见上。")
        )
        return out

    # k ≥ 3 组
    out["design"] = "k_independent_groups"
    k = len(gs)
    if norm_ok is not False and var_ok is not False and all(len(g) >= 2 for g in gs):
        f, p = ss.f_oneway(*gs)
        df1, df2 = k - 1, sum(len(g) for g in gs) - k
        test = "单因素 ANOVA"
        stat, dfv = r4(f), (df1, df2)
        eta2, omega2 = eta_sq_oneway(gs)
        eff = {"name": "eta²", "value": eta2, "omega2": omega2, "magnitude": mag_eta(eta2),
               "ci_95": boot_ci(lambda *xs: eta_sq_oneway(list(xs))[0], gs)}
        posthoc, pairs = [], []
        for i in range(k):
            for j in range(i + 1, k):
                t, p2 = ss.ttest_ind(gs[i], gs[j], equal_var=False)
                pairs.append((f"{levels[i]} vs {levels[j]}", pval(p2)))
                posthoc.append({"pair": f"{levels[i]} vs {levels[j]}", "p_raw": pval(p2),
                                "mean_diff": r4(float(np.mean(gs[i]) - np.mean(gs[j])))})
        adj = holm(pairs)
        for ph, (lab, praw, padj) in zip(posthoc, adj):
            ph["p_holm"] = padj
            ph["significant_holm"] = bool(padj < alpha) if padj is not None else None
        out["posthoc"] = posthoc
    elif norm_ok is not False and var_ok is False:
        wa = welch_anova(gs)
        if wa is None:
            out.update({"error": "组内方差为 0，Welch ANOVA 无法计算", "status": "limited"})
            return out
        f, df1, df2, p = wa
        test = "Welch ANOVA（方差不齐）"
        stat, dfv = r4(f), (df1, r4(df2, 2))
        eta2, omega2 = eta_sq_oneway(gs)
        eff = {"name": "eta²", "value": eta2, "omega2": omega2, "magnitude": mag_eta(eta2),
               "ci_95": boot_ci(lambda *xs: eta_sq_oneway(list(xs))[0], gs)}
        posthoc, pairs = [], []
        for i in range(k):
            for j in range(i + 1, k):
                t, p2 = ss.ttest_ind(gs[i], gs[j], equal_var=False)
                pairs.append((f"{levels[i]} vs {levels[j]}", pval(p2)))
                posthoc.append({"pair": f"{levels[i]} vs {levels[j]}", "p_raw": pval(p2),
                                "mean_diff": r4(float(np.mean(gs[i]) - np.mean(gs[j])))})
        adj = holm(pairs)
        for ph, (lab, praw, padj) in zip(posthoc, adj):
            ph["p_holm"] = padj
            ph["significant_holm"] = bool(padj < alpha) if padj is not None else None
        out["posthoc"] = posthoc
    else:
        h, p = ss.kruskal(*gs)
        test = "Kruskal-Wallis 检验（非参数）"
        stat, dfv = r4(h), (k - 1,)
        n_all = sum(len(g) for g in gs)
        eps2 = (h - k + 1) / (n_all - k) if n_all > k else None
        eff = {"name": "epsilon²", "value": r4(eps2), "magnitude": mag_eta(eps2),
               "ci_95": boot_ci(lambda *xs: eps2_from(list(xs)), gs)}
        posthoc, pairs = [], []
        for i in range(k):
            for j in range(i + 1, k):
                u, p2 = ss.mannwhitneyu(gs[i], gs[j], alternative="two-sided")
                pairs.append((f"{levels[i]} vs {levels[j]}", pval(p2)))
                posthoc.append({"pair": f"{levels[i]} vs {levels[j]}", "p_raw": pval(p2),
                                "median_diff": r4(float(np.median(gs[i]) - np.median(gs[j])))})
        adj = holm(pairs)
        for ph, (lab, praw, padj) in zip(posthoc, adj):
            ph["p_holm"] = padj
            ph["significant_holm"] = bool(padj < alpha) if padj is not None else None
        out["posthoc"] = posthoc

    out.update({"test": test, "statistic": stat, "df": fmt_df(dfv), "p_value": pval(p)})
    out["effect_size"] = eff
    sig = (p is not None) and (p < alpha)
    out["significant"] = bool(sig)
    try:
        if test.startswith("单因素") or test.startswith("Welch"):
            alt_p = pval(ss.kruskal(*gs).pvalue); alt_name = "Kruskal-Wallis"
        else:
            alt_p = pval(ss.f_oneway(*gs).pvalue); alt_name = "单因素 ANOVA"
        out["sensitivity"] = {"alternative_test": alt_name, "alternative_p": alt_p,
                              "consistent": bool(alt_p is not None and (alt_p < alpha) == bool(sig))}
    except Exception:
        pass
    sig_pairs = [ph["pair"] for ph in (out.get("posthoc") or []) if ph.get("significant_holm")]
    out["interpretation"] = (
        f"{k} 组「{outcome}」整体比较：{test} 统计量 {stat}，df={dfv}，p={fmt_p(p)}，"
        f"{eff['name']}={eff['value']}（{eff.get('magnitude')}）。"
        + ("整体差异显著（p<α）；Holm 校正后两两显著：" + "、".join(sig_pairs) + "。" if sig and sig_pairs else
           ("整体差异显著（p<α），但 Holm 校正后无两两显著差异（多重比较校正后未达阈）。" if sig
            else "整体差异不显著（p≥α）。"))
    )
    return out


def q_paired(q, df, alpha):
    c1, c2 = (q.get("columns") or [None, None])[:2]
    out = {"qid": q.get("id"), "type": "paired_compare", "question": q.get("question") or "",
           "columns": [c1, c2], "notes": []}
    if not c1 or not c2 or c1 not in df.columns or c2 not in df.columns:
        out.update({"error": f"列不存在: {c1}, {c2}", "status": "failed"})
        return out
    d = df[[c1, c2]].apply(pd.to_numeric, errors="coerce").dropna()
    a, b = d[c1].to_numpy(float), d[c2].to_numpy(float)
    n = len(a)
    out["n"] = n
    out["alpha"] = alpha
    if n < 2:
        out.update({"error": "配对样本不足", "status": "limited"})
        return out
    diff = a - b
    sh = shapiro_check(diff)
    if sh.get("normal") is not False and n >= 3:
        t, p = ss.ttest_rel(a, b)
        dfv = n - 1
        test = "配对 t 检验"
        se = np.std(diff, ddof=1) / math.sqrt(n)
        tcrit = ss.t.ppf(1 - alpha / 2, dfv)
        ci = [r4(np.mean(diff) - tcrit * se), r4(np.mean(diff) + tcrit * se)]
        dz = np.mean(diff) / np.std(diff, ddof=1) if np.std(diff, ddof=1) > 0 else None
        eff = {"name": "Cohen's dz（配对）", "value": r4(dz), "magnitude": magnitude(dz)}
    else:
        w, p = ss.wilcoxon(a, b) if np.any(diff != 0) else (np.nan, 1.0)
        dfv = None
        test = "Wilcoxon 符号秩检验"
        t = None
        ci = boot_ci(lambda x: float(np.median(x)), [diff])
        eff = {"name": "配对差值中位数", "value": r4(np.median(diff)), "ci_95": ci}
    out.update({"test": test, "statistic": r4(t) if t is not None else r4(w), "df": fmt_df(dfv), "p_value": pval(p),
                "mean_diff": r4(float(np.mean(diff))), "ci_95": ci, "effect_size": eff,
                "assumptions": {"normality_of_difference": sh}})
    sig = (p is not None) and (p < alpha)
    out["significant"] = bool(sig)
    try:
        if test.startswith("配对"):
            alt_p = pval(ss.wilcoxon(a, b).pvalue); alt_name = "Wilcoxon 符号秩"
        else:
            alt_p = pval(ss.ttest_rel(a, b).pvalue); alt_name = "配对 t"
        out["sensitivity"] = {"alternative_test": alt_name, "alternative_p": alt_p,
                              "consistent": bool(alt_p is not None and (alt_p < alpha) == bool(sig))}
    except Exception:
        pass
    out["interpretation"] = (f"配对比较 {c1} vs {c2}（n={n}）：差值均值 {np.mean(diff):.4g}（95% CI {ci}），"
                             f"{test} p={fmt_p(p)}，{eff['name']}={eff['value']}。"
                             + ("差异显著。" if sig else "差异不显著。"))
    return out


def q_correlation(q, df, alpha):
    x, y = q.get("x"), q.get("y")
    out = {"qid": q.get("id"), "type": "correlation", "question": q.get("question") or "", "x": x, "y": y}
    if x not in df.columns or y not in df.columns:
        out.update({"error": f"列不存在: {x}, {y}", "status": "failed"})
        return out
    d = df[[x, y]].apply(pd.to_numeric, errors="coerce").dropna()
    a, b = d[x].to_numpy(float), d[y].to_numpy(float)
    n = len(a)
    out["n"] = n
    out["alpha"] = alpha
    if n < 3:
        out.update({"error": "有效样本不足 3", "status": "limited"})
        return out
    shx, shy = shapiro_check(a), shapiro_check(b)
    normal = (shx.get("normal") is not False) and (shy.get("normal") is not False)
    if normal:
        r, p = ss.pearsonr(a, b)
        test = "Pearson 相关"
        z = np.arctanh(r)
        se_z = 1 / math.sqrt(n - 3)
        ci = [r4(np.tanh(z - 1.96 * se_z)), r4(np.tanh(z + 1.96 * se_z))]
        eff = {"name": "Pearson r", "value": r4(r), "ci_95": ci}
    else:
        r, p = ss.spearmanr(a, b)
        test = "Spearman 秩相关"
        ci = boot_ci(lambda u, v: float(ss.spearmanr(u, v)[0]), [a, b], paired=True)
        eff = {"name": "Spearman rho", "value": r4(r), "ci_95": ci}
    out.update({"test": test, "statistic": r4(r), "p_value": pval(p), "effect_size": eff,
                "ci_95": ci, "assumptions": {"normality": {x: shx, y: shy}}})
    sig = (p is not None) and (p < alpha)
    out["significant"] = bool(sig)
    try:
        if normal:
            alt_p = pval(ss.spearmanr(a, b).pvalue); alt_name = "Spearman"
        else:
            alt_p = pval(ss.pearsonr(a, b).pvalue); alt_name = "Pearson"
        out["sensitivity"] = {"alternative_test": alt_name, "alternative_p": alt_p,
                              "consistent": bool(alt_p is not None and (alt_p < alpha) == bool(sig))}
    except Exception:
        pass
    out["interpretation"] = (f"「{x}」与「{y}」的 {test}: r={r4(r)}（95% CI {ci}），n={n}，p={fmt_p(p)}；"
                             + ("相关显著。" if sig else "相关不显著。")
                             + "相关不等于因果。")
    return out


def q_categorical(q, df, alpha):
    a, b = q.get("a"), q.get("b")
    out = {"qid": q.get("id"), "type": "categorical_assoc", "question": q.get("question") or "", "a": a, "b": b}
    if a not in df.columns or b not in df.columns:
        out.update({"error": f"列不存在: {a}, {b}", "status": "failed"})
        return out
    d = df[[a, b]].dropna()
    ct = pd.crosstab(d[a].astype(str), d[b].astype(str))
    if ct.shape[0] < 2 or ct.shape[1] < 2:
        out.update({"error": "交叉表行列不足 2", "status": "limited"})
        return out
    chi2, p, dof, exp = ss.chi2_contingency(ct)
    n = int(ct.to_numpy().sum())
    v = math.sqrt(chi2 / (n * (min(ct.shape) - 1))) if n > 0 and min(ct.shape) > 1 else None
    out.update({"n": n, "test": "卡方独立性检验", "chi2": r4(chi2), "df": int(dof), "p_value": pval(p),
                "effect_size": {"name": "Cramér's V", "value": r4(v), "magnitude": mag_v(v)},
                "expected_min": r4(float(exp.min())), "expected_lt5_ratio": r4(float((exp < 5).mean())),
                "crosstab": ct.to_dict(), "alpha": alpha})
    sig = (p is not None) and (p < alpha)
    out["significant"] = bool(sig)
    try:
        if ct.shape == (2, 2):
            alt_p = pval(ss.fisher_exact(ct.to_numpy())[1]); alt_name = "Fisher 精确检验"
            out["sensitivity"] = {"alternative_test": alt_name, "alternative_p": alt_p,
                                  "consistent": bool(alt_p is not None and (alt_p < alpha) == bool(sig))}
    except Exception:
        pass
    out["interpretation"] = (f"「{a}」与「{b}」卡方检验 χ²={r4(chi2)}（df={dof}），p={fmt_p(p)}，"
                             f"Cramér's V={r4(v)}，n={n}；" + ("关联显著。" if sig else "关联不显著。")
                             + (" 注意：存在期望频数<5 的格子（比例 %.0f%%），卡方近似可能不稳。" % (100 * (exp < 5).mean())
                                if (exp < 5).mean() > 0.2 else ""))
    return out


TYPES = {
    "describe": "describe", "descriptive": "describe", "summary_stats": "describe",
    "group_compare": "group_compare", "group_comparison": "group_compare", "compare_groups": "group_compare",
    "group_diff": "group_compare", "anova": "group_compare", "t_test": "group_compare",
    "paired_compare": "paired_compare", "paired": "paired_compare", "paired_test": "paired_compare",
    "correlation": "correlation", "corr": "correlation", "correlate": "correlation",
    "categorical_assoc": "categorical_assoc", "categorical": "categorical_assoc", "chi_square": "categorical_assoc",
    "chi2": "categorical_assoc", "association": "categorical_assoc",
    "regression": "regression", "linear_regression": "regression", "ols": "regression",
    "multiple_regression": "regression", "multivariate_regression": "regression", "lm": "regression",
    "sql_query": "sql_query", "sql": "sql_query", "query": "sql_query", "database_query": "sql_query",
}


def q_regression(q, df, alpha):
    """OLS 线性回归（一元/多元）：F 检验 + R²/调整 R² + 系数 b/se/t/p/95%CI + VIF + 残差诊断。"""
    y = q.get("y") or q.get("outcome") or q.get("dependent") or q.get("target")
    xs = q.get("xs") or q.get("predictors") or q.get("x") or q.get("features") or q.get("vars")
    if isinstance(xs, str):
        xs = [xs]
    xs = [str(x) for x in (xs or [])]
    out = {"qid": q.get("id"), "type": "regression", "question": q.get("question") or "",
           "y": y, "xs": xs, "notes": []}
    if not y or not xs:
        out.update({"error": "regression 需要 y（因变量）与 xs/x（预测变量，至少 1 个）", "status": "failed"})
        return out
    miss = [c for c in [y] + xs if c not in df.columns]
    if miss:
        out.update({"error": f"列不存在: {miss}", "status": "failed"})
        return out
    d = df[[y] + xs].apply(pd.to_numeric, errors="coerce").dropna()
    n, k = len(d), len(xs)
    out["n"] = int(n)
    out["alpha"] = alpha
    if n < k + 3:
        out.update({"error": f"有效样本 {n} 不足以拟合 {k} 个预测变量（至少需 {k + 3}）", "status": "limited"})
        out["interpretation"] = f"有效样本不足（n={n}, k={k}），未拟合回归；已如实记录。"
        return out
    yv = d[y].to_numpy(float)
    xv = d[xs].to_numpy(float)
    if float(np.std(yv)) == 0:
        out.update({"error": "因变量方差为 0，无法回归", "status": "limited"})
        return out
    X = np.column_stack([np.ones(n), xv])
    if np.linalg.matrix_rank(X) < k + 1:
        out.update({"error": "设计矩阵秩不足（预测变量共线或存在常量列）", "status": "limited"})
        return out
    beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
    fitted = X @ beta
    resid = yv - fitted
    sse = float(np.sum(resid ** 2))
    sst = float(np.sum((yv - yv.mean()) ** 2))
    ssr = max(sst - sse, 0.0)
    dfm, dfr = k, n - k - 1
    r2 = 1 - sse / sst
    adj = 1 - (1 - r2) * (n - 1) / dfr
    mse = sse / dfr
    fstat = (ssr / dfm) / mse if mse > 0 else None
    pf = float(ss.f.sf(fstat, dfm, dfr)) if (fstat is not None and fstat > 0) else (0.0 if ssr > 0 else 1.0)
    cov = mse * np.linalg.inv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    tcrit = float(ss.t.ppf(1 - alpha / 2, dfr))
    names = ["(Intercept)"] + xs
    coefs = []
    for i, nm in enumerate(names):
        b = float(beta[i])
        s_e = float(se[i])
        t_v = b / s_e if s_e > 0 else None
        p_v = float(2 * ss.t.sf(abs(t_v), dfr)) if t_v is not None else None
        coefs.append({"term": nm, "b": r4(b), "se": r4(s_e), "t": r4(t_v),
                      "p_value": pval(p_v) if p_v is not None else None,
                      "ci_95": [r4(b - tcrit * s_e), r4(b + tcrit * s_e)],
                      "significant": bool(p_v is not None and p_v < alpha)})
    sy = float(np.std(yv, ddof=1))
    for i, nm in enumerate(xs, start=1):
        sx = float(np.std(xv[:, i - 1], ddof=1))
        if sy > 0 and sx > 0:
            coefs[i]["std_beta"] = r4(beta[i] * sx / sy)
    vif = {}
    if k >= 2:
        for i, nm in enumerate(xs):
            others = [j for j in range(k) if j != i]
            Xo = np.column_stack([np.ones(n), xv[:, others]])
            try:
                bo, *_ = np.linalg.lstsq(Xo, xv[:, i], rcond=None)
                ro = xv[:, i] - Xo @ bo
                s_oj = float(np.sum((xv[:, i] - xv[:, i].mean()) ** 2))
                r2o = 1 - float(np.sum(ro ** 2)) / s_oj if s_oj > 0 else 1.0
                vif[nm] = r4(1 / (1 - r2o)) if r2o < 0.999999 else None
            except Exception:
                vif[nm] = None
    sh = shapiro_check(resid) if n >= 3 else {"test": "Shapiro-Wilk", "p_value": None, "normal": None}
    dw = float(np.sum(np.diff(resid) ** 2) / sse) if sse > 0 else None
    rmse = math.sqrt(sse / n)
    mae = float(np.mean(np.abs(resid)))
    mag = "大" if r2 >= 0.26 else ("中" if r2 >= 0.13 else ("小" if r2 >= 0.02 else "极小"))
    sig = bool(pf < alpha)
    out.update({
        "test": ("OLS 多元线性回归" if k > 1 else "OLS 一元线性回归"),
        "design": "linear_regression",
        "statistic": r4(fstat), "df": [dfm, dfr], "df_model": dfm, "df_resid": dfr,
        "p_value": pval(pf), "r2": r4(r2), "adj_r2": r4(adj), "rmse": r4(rmse), "mae": r4(mae),
        "effect_size": {"name": "R²", "value": r4(r2), "adj_r2": r4(adj), "magnitude": mag},
        "ci_95": coefs[1]["ci_95"] if k >= 1 else coefs[0]["ci_95"],
        "coefficients": coefs, "significant": sig,
        "assumptions": {"normality_residuals": sh, "multicollinearity_vif": vif or None,
                        "durbin_watson": r4(dw)},
        "residual_summary": desc_one(resid),
    })
    try:
        # 稳健性：仅保留显著预测变量重拟合（若不同则记录）
        keep = [i for i, nm in enumerate(xs, start=1) if coefs[i]["significant"]]
        if keep and len(keep) < k:
            X2 = np.column_stack([np.ones(n)] + [xv[:, i - 1] for i in keep])
            b2, *_ = np.linalg.lstsq(X2, yv, rcond=None)
            r2b = 1 - float(np.sum((yv - X2 @ b2) ** 2)) / sst
            out["sensitivity"] = {"alternative_test": "仅显著预测变量重拟合 OLS",
                                  "kept": [xs[i - 1] for i in keep], "r2": r4(r2b),
                                  "consistent": bool((r2b - r2) > -0.1)}
    except Exception:
        pass
    if sh.get("normal") is False:
        out["notes"].append("残差 Shapiro-Wilk 偏离正态：大样本下系数 CI/p 近似可用，小样本需谨慎")
    if vif and any(v is not None and v > 5 for v in vif.values()):
        out["notes"].append("存在 VIF>5 的预测变量（多重共线性），系数解释需谨慎")
    coef_txt = "；".join(f"{c['term']}: b={c['b']}（95% CI {c['ci_95']}, p={fmt_p(c['p_value'])}）" for c in coefs[1:])
    out["interpretation"] = (f"以「{y}」为因变量、{'、'.join(xs)} 为预测变量的{out['test']}：n={n}，"
                             f"R²={r4(r2)}（调整 R²={r4(adj)}），F({dfm},{dfr})={r4(fstat)}，p={fmt_p(pf)}；"
                             f"{coef_txt}；" + ("模型整体显著。" if sig else "模型整体不显著。")
                             + " 系数是控制其他变量后的条件关联，不等于因果。")
    return out


def q_sql(q, input_dir, out_dir):
    """只读 SQL 查询（SQLite）：单条 SELECT/WITH/PRAGMA/EXPLAIN；完整结果写 CSV，预览写 result.json。"""
    import csv
    import glob
    import re
    import sqlite3
    sql = (q.get("sql") or q.get("query") or q.get("statement") or "").strip()
    out = {"qid": q.get("id"), "type": "sql_query", "question": q.get("question") or "", "sql": sql}
    if not sql:
        out.update({"error": "sql_query 需要 sql 字段（单条只读查询）", "status": "failed"})
        return out
    core = sql.rstrip().rstrip(";").strip()
    low = core.lower()
    if ";" in core:
        out.update({"error": "sql 只允许单条只读查询（检测到多个语句）", "status": "failed"})
        return out
    if not re.match(r"^(select|with|pragma|explain)\b", low):
        out.update({"error": "sql 只允许 SELECT/WITH/PRAGMA/EXPLAIN 只读查询", "status": "failed"})
        return out
    if re.search(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|vacuum|reindex|trigger)\b", low):
        out.update({"error": "sql 含写操作关键字，被拒绝（只读）", "status": "failed"})
        return out
    dbs = sorted(glob.glob(os.path.join(input_dir, "**", "*.sqlite"), recursive=True)
                 + glob.glob(os.path.join(input_dir, "**", "*.db"), recursive=True))
    db = q.get("database") or q.get("db") or q.get("source")
    db_path = None
    if db:
        cand = db if os.path.isabs(db) else os.path.join(input_dir, db)
        if os.path.exists(cand):
            db_path = cand
        else:
            hits = [d for d in dbs if os.path.basename(d).lower() == os.path.basename(str(db)).lower()
                    or os.path.splitext(os.path.basename(d))[0].lower() == str(db).lower()]
            db_path = hits[0] if hits else None
        if db_path is None:
            out.update({"error": f"找不到数据库: {db}（input 里有: {[os.path.relpath(d, input_dir) for d in dbs]}）",
                        "status": "failed"})
            return out
    elif len(dbs) == 1:
        db_path = dbs[0]
    elif not dbs:
        out.update({"error": "input 下没有 .sqlite/.db 数据库文件", "status": "failed"})
        return out
    else:
        out.update({"error": "input 下有多个数据库文件，请用 database 指定: "
                             + ", ".join(os.path.relpath(d, input_dir) for d in dbs), "status": "failed"})
        return out
    con = sqlite3.connect("file:%s?mode=ro" % db_path.replace("\\", "/"), uri=True)
    try:
        cur = con.execute(core)
        cols = [d[0] for d in (cur.description or [])]
        raw_rows = cur.fetchall()
    finally:
        con.close()
    vals = []
    for row in raw_rows:
        vals.append([(v if isinstance(v, (int, float, str, bytes)) or v is None else str(v)) for v in row])
    out.update({"database": os.path.relpath(db_path, input_dir), "columns": cols, "n_rows": len(vals),
                "rows": vals[:100], "truncated": len(vals) > 100, "status": "ok"})
    qdir = os.path.join(out_dir, "query_results")
    os.makedirs(qdir, exist_ok=True)
    fp = os.path.join(qdir, "%s.csv" % (q.get("id") or "query"))
    with open(fp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for row in vals[:5000]:
            w.writerow(["" if v is None else v for v in row])
    out["file"] = fp
    preview = " | ".join(", ".join("NULL" if v is None else str(v) for v in r) for r in vals[:3])
    out["interpretation"] = (f"只读 SQL 查询（{out['database']}）返回 {len(vals)} 行 × {len(cols)} 列"
                             f"（列：{', '.join(map(str, cols[:12]))}）；前 3 行：{preview[:180]}"
                             + ("（预览截断 100 行，完整见 CSV）" if len(vals) > 100 else ""))
    return out


# ---------- 主流程 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="/input/case.json")
    args = ap.parse_args()

    from common import read_json, sha256_file, write_json, list_input_files, canon_question

    plan = read_json(args.plan, None)
    if not plan:
        print(f"FAIL: 读不到 plan: {args.plan}", file=sys.stderr)
        sys.exit(2)
    case = read_json(args.case, {}) or {}
    case_id = case.get("case_id") or case.get("id") or "unknown"
    alpha = float(plan.get("alpha", 0.05))
    questions = plan.get("questions") or []
    clean_log = read_json(os.path.join(args.work, "clean_log.json"), {}) or {}

    # 读清洗后的表（key 同 clean_log.clean_files）
    tables = {}
    for key, path in (clean_log.get("clean_files") or {}).items():
        try:
            tables[key] = pd.read_csv(path).rename(columns=lambda c: str(c).strip().replace("  ", " "))
        except Exception as e:  # noqa
            print(f"WARN: 读不到清洗表 {path}: {e}", file=sys.stderr)

    def choose_key(q):
        t = q.get("table")
        if t and t in tables:
            return t
        if len(tables) == 1:
            return next(iter(tables))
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
                return k
        return next(iter(tables)) if tables else None

    def get_df(q):
        k = choose_key(q)
        return tables.get(k) if k else None

    input_dir = os.path.dirname(os.path.abspath(args.case)) if args.case and os.path.isfile(args.case) else "/input"

    results = []
    for q0 in questions:
        q = canon_question(q0)
        t = TYPES.get(str(q.get("type") or "").strip().lower(), q.get("type"))
        if t == "sql_query":
            try:
                r = q_sql(q, input_dir, args.out)
            except Exception as e:  # noqa
                r = {"qid": q.get("id"), "type": "sql_query", "error": f"{type(e).__name__}: {e}"[:300],
                     "status": "failed"}
            results.append(r)
            continue
        df = get_df(q)
        if df is None:
            results.append({"qid": q.get("id"), "type": q.get("type"), "error": "无可用数据表",
                            "status": "failed", "p_value": None, "effect_size": None})
            continue
        try:
            if t == "describe":
                r = q_describe(q, df)
            elif t == "group_compare":
                r = q_group_compare(q, df, alpha)
            elif t == "paired_compare":
                r = q_paired(q, df, alpha)
            elif t == "correlation":
                r = q_correlation(q, df, alpha)
            elif t == "categorical_assoc":
                r = q_categorical(q, df, alpha)
            elif t == "regression":
                r = q_regression(q, df, alpha)
            else:
                r = {"qid": q.get("id"), "type": t, "error": f"未知问题类型 {t}", "status": "failed"}
        except Exception as e:  # noqa
            import traceback
            traceback.print_exc()
            r = {"qid": q.get("id"), "type": q.get("type"), "error": f"{type(e).__name__}: {e}"[:300],
                 "status": "failed", "p_value": None, "effect_size": None}
        results.append(r)

    # 行级溯源：每个统计/描述结果附清洗表来源与样例行号（_row_id 指原始输入行，1-based 不含表头）
    clean_files = clean_log.get("clean_files") or {}
    for q0, r in zip(questions, results):
        if not isinstance(r, dict) or r.get("type") == "sql_query" or r.get("error"):
            continue
        k = choose_key(canon_question(q0))
        if not k or k not in tables:
            continue
        df = tables[k]
        cf = clean_files.get(k)
        rec = {"table": k, "clean_file": (("clean/" + os.path.basename(cf).replace("\\", "/")) if cf else None),
               "n_rows": int(len(df))}
        if "_row_id" in df.columns:
            vals = []
            for x in df["_row_id"].dropna().head(5).tolist():
                try:
                    vals.append(int(x) if float(x).is_integer() else float(x))
                except Exception:
                    vals.append(x)
            rec["row_id_column"] = "_row_id"
            rec["row_ids_sample"] = vals
        r["data_source"] = rec

    figs = []  # 04: 图形由 viz.py 生成；analyze 不写图

    # 汇总
    assumptions = []
    effect_sizes, cis = [], []
    for r in results:
        if "assumptions" in r:
            assumptions.append({"qid": r["qid"], "assumptions": r["assumptions"]})
        if r.get("effect_size"):
            e = dict(r["effect_size"])
            e["qid"] = r["qid"]
            effect_sizes.append(e)
        ci = r.get("ci_95") or (r.get("difference") or {}).get("ci_95")
        if ci:
            cis.append({"qid": r["qid"], "ci_95": ci})

    limits = []
    failed = [r["qid"] for r in results if r.get("status") == "failed" or (r.get("error") and r.get("status") != "limited")]
    limited = [r["qid"] for r in results if r.get("status") == "limited"]
    if failed:
        limits.append("以下问题分析失败，未产出有效结论: " + ", ".join(map(str, failed)))
    if limited:
        limits.append("以下问题因数据限制仅部分完成: " + ", ".join(map(str, limited)))
    if not questions:
        limits.append("plan.questions 为空：未执行任何统计")

    # 输出契约字段检查
    def contract_fields(c):
        raw = c.get("output_contract") or c.get("outputContract") or []
        out = []
        if isinstance(raw, dict):
            for k, v in raw.items():
                out.append((str(k), bool(v) if isinstance(v, bool) else True))
        elif isinstance(raw, list):
            for it in raw:
                if isinstance(it, str):
                    out.append((it, True))
                elif isinstance(it, dict):
                    nm = it.get("name") or it.get("key") or it.get("field")
                    if nm:
                        out.append((str(nm), bool(it.get("required", True))))
        return out

    status = "success" if results and not failed and not limited and questions else ("partial" if results else "failed")

    result = {
        "case_id": case_id,
        "status": status,
        "alpha": alpha,
        "results": results,
        "assumptions": assumptions,
        "effect_sizes": effect_sizes,
        "confidence_intervals": cis,
        "interpretation": [{"qid": r.get("qid"), "text": r.get("interpretation")} for r in results],
        "cleaning": {k: v for k, v in _short_clean(clean_log).items()},
        "reproducibility": {
            "python": sys.version.split()[0],
            "pandas": pd.__version__, "numpy": np.__version__, "scipy": __import__("scipy").__version__,
            "seed": SEED,
            "input_sha256": {f["rel"]: sha256_file(f["path"]) for f in list_input_files(os.path.dirname(args.case) or "/input") if f["ext"] in (".csv", ".tsv", ".data", ".dat", ".sqlite", ".db", ".xlsx", ".xls")},
            "plan_sha256": sha256_file(args.plan),
        },
        "artifacts": [os.path.join(args.out, "report.md"), os.path.join(args.out, "stats.json")] + figs,
        "figures": figs,
        "limitations": limits,
        "uncertainty": [],
        "changes": _changes_from_clean(clean_log),
        "limits": limits,
    }

    result["query_results"] = [r for r in results if r.get("type") == "sql_query"]
    result["change_records"] = result.get("changes") or []
    in_sha = result.get("reproducibility", {}).get("input_sha256") or {}
    result["sources"] = [{"file": rel, "sha256": sha, "kind": os.path.splitext(rel)[1].lstrip(".").lower() or "data",
                          "rows": None} for rel, sha in in_sha.items()]
    for qr in result["query_results"]:
        if qr.get("database"):
            if not any((s0.get("file") == qr.get("database")) for s0 in result["sources"]):
                result["sources"].append({"file": qr.get("database"), "sha256": None, "kind": "sqlite",
                                          "query": qr.get("sql")})
    write_json(os.path.join(args.out, "query_results.json"), result["query_results"])

    write_json(os.path.join(args.out, "result.json"), result)
    write_json(os.path.join(args.out, "stats.json"), {"results": results, "meta": {
        "case_id": case_id, "alpha": alpha, "seed": SEED, "n_questions": len(questions)}})
    try:
        from contract_map import apply_contract
        apply_contract(args.out, args.work, result, case, write=True)
    except Exception as e:  # noqa
        print(f"WARN: contract_map 失败（不阻断主流程）: {type(e).__name__}: {e}", file=sys.stderr)
    print(f"OK: {len(results)} 个问题 -> result.json / stats.json | status={status} | limits {len(limits)}")
    if failed or limited:
        print("  limits:", limits)


def _short_clean(log):
    out = {}
    for k, t in (log.get("tables") or {}).items():
        if "error" in t:
            continue
        out[k] = {"n_before": t.get("n_before"), "n_after": t.get("n_after"),
                  "steps": t.get("steps", [])}
    return out


def _changes_from_clean(log):
    ch = []
    for k, t in (log.get("tables") or {}).items():
        for s in t.get("steps", []):
            step = s.get("step")
            if step == "rename_columns" and s.get("renamed"):
                ch.append({"table": k, "step": step, "renamed": s["renamed"]})
            elif step == "drop_duplicates" and s.get("n_removed"):
                ch.append({"table": k, "step": step, "n_removed": s["n_removed"]})
            elif step == "duplicates_kept" and s.get("n_found"):
                ch.append({"table": k, "step": step, "n_found": s["n_found"], "note": s.get("note")})
            elif step == "missing_to_NA" and s.get("total"):
                ch.append({"table": k, "step": step, "n": s["total"]})
            elif step == "coerce_to_numeric" and s.get("new_na"):
                ch.append({"table": k, "step": step, "new_na": s["new_na"]})
            elif step == "drop_missing_rows" and s.get("n_removed"):
                ch.append({"table": k, "step": step, "n_removed": s["n_removed"]})
            elif step == "impute_missing" and s.get("filled"):
                ch.append({"table": k, "step": step, "method": s.get("method"),
                           "n_filled": {c: v.get("n_filled") for c, v in s["filled"].items()}})
            elif step == "unit_conversion" and s.get("done"):
                ch.append({"table": k, "step": step, "converted": s["done"]})
            elif step == "outlier_iqr" and s.get("n_removed"):
                ch.append({"table": k, "step": step, "n_removed": s["n_removed"],
                           "action": s.get("action")})
    return ch


if __name__ == "__main__":
    main()
