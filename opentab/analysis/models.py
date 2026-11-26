"""Regression, fitted line plot, one-way and two-way ANOVA."""
from __future__ import annotations

import math

import numpy as np

from .. import stats as S
from ..output import (ACCENT, DANGER, MUTED, WARN, Band, Heading, HLine, Line, Note, PlotSpec, Points, Text, series, table)
from .common import AnalysisError, K, ci_str, f4, fa, first, fmt_num, fp, group_data, level_sort, need, opt
from .graphs import box_plot, hist_plot, normal_prob_plot


def _equation(resp, terms, beta):
    e = f"{resp} = {f4(beta[0])}"
    for t, b in zip(terms, beta[1:]):
        e += f" {'−' if b < 0 else '+'} {f4(abs(b))} {t}"
    return e


def _std_resid(fit):
    sd_e = math.sqrt(fit.mse)
    return [float(e / (sd_e * math.sqrt(max(1 - h, 1e-9)))) if sd_e > 0 else 0.0 for e, h in zip(fit.resid, fit.leverage)]


def residual_plots(fit, fits_label):
    std = _std_resid(fit)
    a = normal_prob_plot("Normal Probability Plot of Residuals", "Standardized residual", std)
    a.height = 280.0
    b = PlotSpec("Residuals vs Fitted Values", fits_label, "Standardized residual",
                 [Points("", [[float(x), y] for x, y in zip(fit.fitted, std)], series(0), 3.5), HLine("0", 0.0, MUTED, True)])
    b.height = 280.0
    c = hist_plot("Histogram of Residuals", "Standardized residual", std, 0, True, 2)
    c.height = 280.0
    pts = [[i + 1.0, v] for i, v in enumerate(std)]
    d = PlotSpec("Residuals vs Order", "Observation order", "Standardized residual",
                 [Line("", pts, series(0), False, 1.5), Points("", pts, series(0), 3.0), HLine("0", 0.0, MUTED, True)])
    d.height = 280.0
    return [Heading("Residual Plots"), a, b, c, d]


def _unusual(fit, rows, y):
    sd_e = math.sqrt(fit.mse)
    out = []
    for i in range(fit.n):
        sr = fit.resid[i] / (sd_e * math.sqrt(max(1 - fit.leverage[i], 1e-9))) if sd_e > 0 else 0.0
        high_lev = fit.leverage[i] > 3.0 * fit.p / fit.n
        if abs(sr) > 2 or high_lev:
            out.append([rows[i] + 1, f4(y[i]), f4(fit.fitted[i]), f4(fit.resid[i]), f4(sr),
                        ("R" if abs(sr) > 2 else "") + ("X" if high_lev else "")])
        if len(out) >= 15:
            break
    return table(["Obs", "Y", "Fit", "Resid", "Std Resid", ""], out) if out else None


def _effect_coding(cats, levels):
    """Sum-to-zero indicator columns for a categorical factor."""
    l = len(levels)
    idx = {v: i for i, v in enumerate(levels)}
    cols = []
    for k in range(l - 1):
        col = []
        for c in cats:
            i = idx[c]
            col.append(1.0 if i == k else (-1.0 if i == l - 1 else 0.0))
        cols.append(col)
    return cols


def _summary(fit):
    return table(["S", "R-sq", "R-sq(adj)", "R-sq(pred)"],
                 [[f4(math.sqrt(fit.mse)), f"{fit.r2 * 100:.2f}%", f"{fit.r2_adj * 100:.2f}%", f"{fit.r2_pred * 100:.2f}%"]])


def run(kind, ws, p):
    out = []
    alpha = 1.0 - p.conf / 100.0
    pc = fmt_num(p.conf)

    if kind in (K.Regression, K.FittedLine):
        yc = first(p.a, "Response")
        xcs = [first(p.b, "Predictor")] if kind == K.FittedLine else list(p.b)
        need(bool(xcs), "Select at least one predictor.")
        need(yc not in xcs, "The response cannot also be a predictor.")
        ycol = ws.num_opt(yc)
        xcol = [ws.num_opt(c) for c in xcs]
        degree = min(max(p.degree, 1), 5) if kind == K.FittedLine else 1
        intercept = p.flag1 or kind == K.FittedLine
        rows = [r for r in range(len(ycol)) if ycol[r] is not None and all(r < len(c) and c[r] is not None for c in xcol)]
        y = [ycol[r] for r in rows]
        xn = [ws.col_label(c) for c in xcs]
        xmean0 = (sum(xcol[0][r] for r in rows) / max(len(rows), 1)) if kind == K.FittedLine else 0.0
        term_names = []
        design = [[1.0] if intercept else [] for _ in rows]
        for k, col in enumerate(xcol):
            for d in range(1, degree + 1):
                term_names.append(xn[k] if d == 1 else f"{xn[k]}^{d}")
                for i, r in enumerate(rows):
                    v = col[r]
                    design[i].append((v - xmean0) ** d if kind == K.FittedLine else v)
        pcount = len(design[0]) if design else len(term_names) + (1 if intercept else 0)
        need(len(rows) > pcount, f"Not enough observations ({len(rows)}) for {pcount} parameters.")
        fit = S.ols_fit(design, y, intercept)
        if fit is None:
            raise AnalysisError("The design matrix is singular (predictors are perfectly correlated or constant).")
        off = 1 if intercept else 0
        coef_names = (["Constant"] if intercept else [])
        for t in term_names:
            if kind == K.FittedLine and degree > 1:
                base, _, pw = t.partition("^")
                coef_names.append(f"({base}−{f4(xmean0)})" + (f"^{pw}" if pw else ""))
            else:
                coef_names.append(t)
        tcrit = S.t_ppf(1 - alpha / 2, fit.df_resid)
        vifs = []
        if kind == K.Regression and len(xcs) > 1:
            for k in range(len(xcs)):
                target = [xcol[k][r] for r in rows]
                des = [[1.0] + [c[r] for j, c in enumerate(xcol) if j != k] for r in rows]
                f = S.ols_fit(des, target, True)
                vifs.append(f4(1.0 / max(1 - f.r2, 1e-12)) if f is not None else "*")
        crow = []
        for i in range(fit.p):
            b, se = float(fit.beta[i]), float(fit.se[i])
            t, pv = S.coef_p(b, se, fit.df_resid)
            r = [coef_names[i], f4(b), f4(se), ci_str(b - tcrit * se, b + tcrit * se), f4(t), fp(pv)]
            if vifs:
                r.append(vifs[i - off] if i >= off else "")
            crow.append(r)
        ynm = ws.col_label(yc)
        out.append(Heading(f"Regression Analysis: {ynm} versus {', '.join(xn)}" if kind == K.Regression else f"Fitted Line: {ynm} versus {xn[0]}"))
        if intercept:
            eq = _equation(ynm, coef_names[1:], [float(b) for b in fit.beta])
        else:
            eq = f"{ynm} = " + " ".join(f"{'−' if b < 0 else '+'}{f4(abs(b))} {t}" for t, b in zip(coef_names, fit.beta))
        out.append(Heading("Regression Equation"))
        out.append(Text(eq))
        hdr = ["Term", "Coef", "SE Coef", f"{pc}% CI", "T-Value", "P-Value"] + (["VIF"] if vifs else [])
        out.append(Heading("Coefficients"))
        out.append(table(hdr, crow))
        out.append(Heading("Model Summary"))
        out.append(_summary(fit))
        dfm = float(fit.p - off)
        ssr = fit.sst - fit.sse
        fstat = (ssr / dfm) / fit.mse if fit.mse > 0 else math.nan
        arows = [["Regression", f4(dfm), f4(ssr), f4(ssr / dfm), f4(fstat), fp(S.f_sf(fstat, dfm, fit.df_resid))]]
        if kind == K.Regression and len(xcs) > 1:
            for k in range(len(xcs)):
                t, pv = S.coef_p(float(fit.beta[k + off]), float(fit.se[k + off]), fit.df_resid)
                ss = t * t * fit.mse
                arows.append([f"  {xn[k]}", "1", f4(ss), f4(ss), f4(t * t), fp(pv)])
        arows.append(["Error", f4(fit.df_resid), f4(fit.sse), f4(fit.mse), "", ""])
        arows.append(["Total", f4(fit.n - off), f4(fit.sst), "", "", ""])
        out.append(Heading("Analysis of Variance"))
        out.append(table(["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], arows))
        u = _unusual(fit, rows, y)
        if u is not None:
            out.append(Heading("Unusual Observations"))
            out.append(u)
            out.append(Note("R: large standardized residual (|r| > 2).  X: high leverage (h > 3p/n)."))
        if kind == K.FittedLine:
            xs = [xcol[0][r] for r in rows]
            lo, hi = min(xs), max(xs)
            grid = [lo + (hi - lo) * i / 80 for i in range(81)]
            yhat, cl, ch, pl, ph = [], [], [], [], []
            for gx in grid:
                row = [1.0] + [(gx - xmean0) ** d for d in range(1, degree + 1)]
                yh = float(np.dot(row, fit.beta))
                h = S.quad_form(fit.xtx_inv, row)
                sec = math.sqrt(fit.mse * h) * tcrit
                sep = math.sqrt(fit.mse * (1 + h)) * tcrit
                yhat.append(yh); cl.append(yh - sec); ch.append(yh + sec); pl.append(yh - sep); ph.append(yh + sep)
            sp = PlotSpec(f"Fitted Line Plot: {ynm} vs {xn[0]}", xn[0], ynm)
            sp.items.append(Band(f"{pc}% PI", grid, pl, ph, MUTED))
            sp.items.append(Band(f"{pc}% CI", grid, cl, ch, ACCENT))
            sp.items.append(Line("Fit", [[a, b] for a, b in zip(grid, yhat)], DANGER, False, 2.5))
            sp.items.append(Points("Data", [[a, b] for a, b in zip(xs, y)], series(0), 4.0))
            sp.legend = True
            sp.height = 400.0
            out.append(sp)
        if p.flag2:
            out.extend(residual_plots(fit, "Fitted value"))

    elif kind == K.OneWayAnova:
        r, f = first(p.a, "Response"), opt(p.c, "Select the Factor column.")
        groups = group_data(ws, r, f)
        need(len(groups) >= 2, "The factor needs at least two levels with data.")
        k = float(len(groups))
        n = float(sum(len(v) for _, v in groups))
        need(n > k, "Not enough observations.")
        allv = [x for _, v in groups for x in v]
        gm = S.mean(allv)
        ssb = sum(len(v) * (S.mean(v) - gm) ** 2 for _, v in groups)
        ssw = sum(sum((x - S.mean(v)) ** 2 for x in v) for _, v in groups)
        dfb, dfw = k - 1, n - k
        msb, msw = ssb / dfb, ssw / dfw
        need(msw > 0, "There is no variation within groups; the F test is undefined.")
        fs = msb / msw
        pv = S.f_sf(fs, dfb, dfw)
        sst = ssb + ssw
        rn, fnm = ws.col_label(r), ws.col_label(f)
        out.append(Heading(f"One-Way ANOVA: {rn} versus {fnm}"))
        out.append(Text(f"Null hypothesis: all means are equal\nAlternative:     at least one mean is different\nα = {fa(alpha)}"))
        out.append(table(["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], [
            [fnm, f4(dfb), f4(ssb), f4(msb), f4(fs), fp(pv)], ["Error", f4(dfw), f4(ssw), f4(msw), "", ""],
            ["Total", f4(n - 1), f4(sst), "", "", ""]]))
        press = sum(sum(((x - S.mean(v)) * len(v) / max(len(v) - 1.0, 1.0)) ** 2 for x in v) for _, v in groups)
        out.append(table(["S", "R-sq", "R-sq(adj)", "R-sq(pred)"], [[f4(math.sqrt(msw)), f"{100 * ssb / sst:.2f}%",
                                                                    f"{100 * (1 - msw / (sst / (n - 1))):.2f}%", f"{100 * (1 - press / sst):.2f}%"]]))
        tc = S.t_ppf(1 - alpha / 2, dfw)
        out.append(Heading("Means"))
        mrows = []
        for g, v in groups:
            m = S.mean(v)
            se = math.sqrt(msw / len(v))
            mrows.append([g, len(v), f4(m), f4(S.sd(v)), ci_str(m - tc * se, m + tc * se)])
        out.append(table([fnm, "N", "Mean", "StDev", f"{pc}% CI (pooled StDev)"], mrows))
        if p.comparison != "None":
            m = k * (k - 1) / 2
            if p.comparison == "Tukey":
                mname, crit = "Tukey", S.qtukey(1 - alpha, k, dfw) / math.sqrt(2)
            elif p.comparison == "Fisher":
                mname, crit = "Fisher LSD", tc
            else:
                mname, crit = "Bonferroni", S.t_ppf(1 - alpha / (2 * m), dfw)
            rows = []
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    a, b = groups[i], groups[j]
                    d = S.mean(b[1]) - S.mean(a[1])
                    se = math.sqrt(msw * (1 / len(a[1]) + 1 / len(b[1])))
                    t = d / se
                    if p.comparison == "Tukey":
                        pa = 1 - S.ptukey(abs(t) * math.sqrt(2), k, dfw)
                    elif p.comparison == "Fisher":
                        pa = S.t_p2(t, dfw)
                    else:
                        pa = min(S.t_p2(t, dfw) * m, 1.0)
                    rows.append([f"{b[0]} − {a[0]}", f4(d), f4(se), ci_str(d - crit * se, d + crit * se), f4(t), fp(max(pa, 0.0)),
                                 "Yes" if pa < alpha else "No"])
            out.append(Heading(f"{mname} Pairwise Comparisons"))
            out.append(table(["Difference of Levels", "Difference of Means", "SE of Difference", f"{pc}% CI", "T-Value",
                              "Adjusted P-Value", "Significant"], rows))
        ip = PlotSpec(f"Interval Plot of {rn} ({pc}% CI, pooled StDev)", fnm, rn)
        ms = []
        for i, (g, v) in enumerate(groups):
            x = i + 1.0
            m = S.mean(v)
            se = math.sqrt(msw / len(v))
            ip.items.append(Line(g, [[x, m - tc * se], [x, m + tc * se]], series(i), False, 3.5))
            for e in (m - tc * se, m + tc * se):
                ip.items.append(Line("", [[x - 0.08, e], [x + 0.08, e]], series(i), False, 3.5))
            ms.append([x, m])
            ip.x_ticks.append((x, g))
        ip.items.append(Line("Means", ms, MUTED, True, 1.0))
        ip.items.append(Points("Mean", ms, WARN, 6.0))
        out.append(ip)
        out.append(box_plot(f"Boxplot of {rn}", fnm, rn, groups, True))

    elif kind == K.TwoWayAnova:
        r = first(p.a, "Response")
        f1, f2 = opt(p.c, "Select Factor 1."), opt(p.d, "Select Factor 2.")
        need(f1 != f2, "Choose two different factors.")
        yall = ws.num_opt(r)
        c1, c2 = ws.cats(f1), ws.cats(f2)
        rows = [i for i in range(len(yall)) if yall[i] is not None and i < len(c1) and c1[i] is not None and i < len(c2) and c2[i] is not None]
        yv = [yall[i] for i in rows]
        a = [c1[i] for i in rows]
        b = [c2[i] for i in rows]
        la, lb = level_sort(a), level_sort(b)
        need(len(la) >= 2 and len(lb) >= 2, "Each factor needs at least two levels.")
        ea, eb = _effect_coding(a, la), _effect_coding(b, lb)
        ia = [[u * v for u, v in zip(x, z)] for x in ea for z in eb]
        n1, n2 = ws.col_label(f1), ws.col_label(f2)
        terms = [(n1, ea), (n2, eb)]
        if p.flag1:
            terms.append((f"{n1}*{n2}", ia))

        def build(skip=None):
            return [[1.0] + [c[i] for t, (_, cols) in enumerate(terms) if t != skip for c in cols] for i in range(len(yv))]

        full = S.ols_fit(build(), yv, True)
        if full is None:
            raise AnalysisError("Model could not be fit (empty cells or too few observations). Try removing the interaction.")
        dfm = float(sum(len(t[1]) for t in terms))
        ssm = full.sst - full.sse
        fm = ssm / dfm / full.mse if full.mse > 0 else math.nan
        arows = [["Model", f4(dfm), f4(ssm), f4(ssm / dfm), f4(fm), fp(S.f_sf(fm, dfm, full.df_resid))]]
        for t, (nm, cols) in enumerate(terms):
            red = S.ols_fit(build(t), yv, True)
            if red is None:
                raise AnalysisError("Reduced model singular.")
            ss = red.sse - full.sse
            df = float(len(cols))
            fv = ss / df / full.mse if full.mse > 0 else math.nan
            arows.append([f"  {nm}", f4(df), f4(ss), f4(ss / df), f4(fv), fp(S.f_sf(fv, df, full.df_resid))])
        arows.append(["Error", f4(full.df_resid), f4(full.sse), f4(full.mse), "", ""])
        arows.append(["Total", f4(full.n - 1), f4(full.sst), "", "", ""])
        out.append(Heading(f"Two-Way ANOVA: {ws.col_label(r)} versus {n1}, {n2}"))
        out.append(Note("Adjusted (Type III) sums of squares with sum-to-zero coding."))
        out.append(table(["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], arows))
        out.append(_summary(full))

        def mean_of(ai=None, bi=None):
            v = [yv[i] for i in range(len(yv)) if (ai is None or a[i] == ai) and (bi is None or b[i] == bi)]
            return S.mean(v) if v else None

        me = PlotSpec("Main Effects Plot (data means)", "Factor level", ws.col_label(r))
        x = 1.0
        ticks = []
        for fi, (lv, is_a) in enumerate([(la, True), (lb, False)]):
            pts = []
            for l in lv:
                m = mean_of(l, None) if is_a else mean_of(None, l)
                if m is not None:
                    pts.append([x, m])
                    ticks.append((x, l))
                    x += 1.0
            nm = n1 if fi == 0 else n2
            me.items.append(Line(nm, pts, series(fi), False, 2.5))
            me.items.append(Points(nm, pts, series(fi), 5.0))
            x += 1.0
        me.items.append(HLine("Grand mean", S.mean(yv), MUTED, True))
        me.x_ticks = ticks
        me.legend = True
        out.append(me)
        ip = PlotSpec("Interaction Plot (data means)", n1, ws.col_label(r))
        for j, lbl in enumerate(lb):
            pts = [[i + 1.0, m] for i, l in enumerate(la) if (m := mean_of(l, lbl)) is not None]
            ip.items.append(Line(f"{n2} = {lbl}", pts, series(j), False, 2.5))
            ip.items.append(Points(f"{n2} = {lbl}", pts, series(j), 5.0))
        ip.x_ticks = [(i + 1.0, l) for i, l in enumerate(la)]
        ip.legend = True
        out.append(ip)
        if p.flag2:
            out.extend(residual_plots(full, "Fitted value"))
    else:
        raise AnalysisError("Unsupported")
    return out
