"""Extended Minitab statistical, MSA, SPC, DOE, Multivariate, and Reliability analyses."""
from __future__ import annotations

import itertools
import math

import numpy as np

from .. import stats as S
from ..data import Worksheet
from ..output import (
    ACCENT, DANGER, GOOD, MUTED, WARN, Band, Bars, HBars, Heading, HLine, Line,
    Note, PlotSpec, Points, Stats, TextItem, VLine, series, table,
)
from .common import (
    AnalysisError, Kind, Params, alt_sym, ci_str, ci_title, f4, fa, first, fp,
    level_sort, names, need, opt, z_inference,
)
from .spc import c4, control_plot, d2, d3, flag_table, special_causes

K = Kind


def run(kind: Kind, ws: Worksheet, p: Params) -> list:
    if kind == K.OneSampleZ:
        return _one_sample_z(ws, p)
    if kind == K.OutlierTest:
        return _outlier_test(ws, p)
    if kind == K.FactorialAnova:
        return _factorial_anova(ws, p)
    if kind == K.PCA:
        return _pca(ws, p)
    if kind == K.NPChart:
        return _np_chart(ws, p)
    if kind == K.UChart:
        return _u_chart(ws, p)
    if kind == K.CapabilitySixpack:
        return _capability_sixpack(ws, p)
    if kind == K.GageRR:
        return _gage_rr(ws, p)
    if kind == K.WeibullAnalysis:
        return _weibull_analysis(ws, p)
    if kind == K.BeforeAfterCapability:
        return _before_after_capability(ws, p)
    if kind == K.BeforeAfterSPC:
        return _before_after_spc(ws, p)
    raise AnalysisError(f"Unsupported analysis: {kind}")


# ---------------------------------------------------------------------------- 1. 1-Sample Z
def _one_sample_z(ws: Worksheet, p: Params) -> list:
    need(bool(p.a), "Select at least one sample column.")
    need(p.sigma > 0, "Known standard deviation (σ) must be positive.")
    alpha = 1.0 - p.conf / 100.0
    out = [
        Heading("One-Sample Z"),
        Note(f"The assumed standard deviation = {f4(p.sigma)}"),
        Note(f"Null hypothesis H₀: μ = {f4(p.mu0)}   ·   Alternative H₁: μ {alt_sym(p.alt)} {f4(p.mu0)}   (α = {fa(alpha)})"),
    ]
    desc_rows, inf_rows = [], []
    first_x = None
    first_nm = ""
    for c in p.a:
        x = ws.nums(c)
        need(len(x) >= 1, f"Column “{ws.col_label(c)}” has no numeric values.")
        nm = ws.col_label(c)
        n = len(x)
        m = S.mean(x)
        sd_sample = S.sd(x) if n >= 2 else math.nan
        se_known = p.sigma / math.sqrt(n)
        z, pv, lo, hi = z_inference(m, p.mu0, se_known, p.conf, p.alt)
        desc_rows.append([nm, str(n), f4(m), f4(sd_sample), f4(se_known), ci_str(lo, hi)])
        inf_rows.append([nm, f4(z), fp(pv), "Reject H₀" if pv < alpha else "Fail to reject H₀"])
        if first_x is None:
            first_x, first_nm = (m, se_known, lo, hi, z, pv), nm
    out.append(table(["Variable", "N", "Mean", "StDev", "SE Mean", ci_title(p.conf, p.alt)], desc_rows))
    out.append(table(["Variable", "Z-Value", "P-Value", "Decision"], inf_rows))
    if first_x is not None:
        m, se, lo, hi, z, pv = first_x
        span = max(4.0 * se, abs(m - p.mu0) * 1.4, 1e-6)
        xs = np.linspace(min(m, p.mu0) - span, max(m, p.mu0) + span, 160)
        ys = [S.norm_pdf((xi - m) / se) / se for xi in xs]
        sp = PlotSpec(f"Sampling Distribution for {first_nm}", first_nm, "Density")
        sp.items.append(Line("Normal(x̄, σ/√n)", [[float(a), float(b)] for a, b in zip(xs, ys)], series(0), False, 2.0))
        sp.items.append(VLine(f"x̄ = {f4(m)}", m, ACCENT, False))
        sp.items.append(VLine(f"μ₀ = {f4(p.mu0)}", p.mu0, DANGER, True))
        if math.isfinite(lo):
            sp.items.append(VLine("CI", lo, GOOD, True))
        if math.isfinite(hi):
            sp.items.append(VLine("CI", hi, GOOD, True))
        sp.legend = True
        sp.height = 280.0
        out.append(sp)
    return out


# ---------------------------------------------------------------------------- 2. Outlier Test (Grubbs)
def _outlier_test(ws: Worksheet, p: Params) -> list:
    need(bool(p.a), "Select at least one numeric column.")
    alpha = min(max(p.alpha if 0 < p.alpha < 1 else (1.0 - p.conf / 100.0), 0.001), 0.5)
    two_sided = p.alt == "two"
    alt_desc = {
        "two": "Smallest or largest data value is an outlier",
        "less": "Smallest data value is an outlier",
        "greater": "Largest data value is an outlier",
    }[p.alt]
    out = [
        Heading("Outlier Test (Grubbs' Test)"),
        Note(f"Null hypothesis: All data values come from the same normal population   ·   Alternative: {alt_desc} (α = {fa(alpha)})"),
    ]
    rows = []
    plots = []
    for c in p.a:
        nm = ws.col_label(c)
        raw = ws.num_opt(c)
        indexed = [(r + 1, v) for r, v in enumerate(raw) if v is not None]
        need(len(indexed) >= 3, f"“{nm}” needs at least 3 non-missing observations for Grubbs' test.")
        vals = [v for _, v in indexed]
        n = len(vals)
        m, s = S.mean(vals), S.sd(vals)
        need(s > 0, f"“{nm}” has zero standard deviation.")
        if p.alt == "less":
            row_idx, ext_val = min(indexed, key=lambda pair: pair[1])
            g = (m - ext_val) / s
        elif p.alt == "greater":
            row_idx, ext_val = max(indexed, key=lambda pair: pair[1])
            g = (ext_val - m) / s
        else:
            row_idx, ext_val = max(indexed, key=lambda pair: abs(pair[1] - m))
            g = abs(ext_val - m) / s
        g_crit = S.grubbs_crit(n, alpha, two_sided=two_sided)
        # Exact Grubbs upper bound p-value via t_(n-2)
        g_max = (n - 1) / math.sqrt(n)
        if g >= g_max - 1e-14:
            pv = 0.0
        else:
            t2 = (n - 2) * (g * g) / max(g_max * g_max - g * g, 1e-30)
            tail = 1.0 - S.t_cdf(math.sqrt(t2), n - 2)
            pv = min(1.0, (2.0 * n if two_sided else float(n)) * tail)
        flagged = pv < alpha
        rows.append([
            nm, str(n), f4(m), f4(s), f4(min(vals)), f4(max(vals)),
            f4(g), f4(g_crit), fp(pv),
            f"Row {row_idx} ({f4(ext_val)})" if flagged else "None",
        ])
        sp = PlotSpec(f"Outlier Plot of {nm}", nm, "")
        normal_pts = [[v, 1.0] for r_i, v in indexed if not (flagged and r_i == row_idx)]
        sp.items.append(Points("Observation", normal_pts, series(0), 4.0))
        if flagged:
            sp.items.append(Points(f"Outlier (Row {row_idx})", [[ext_val, 1.0]], DANGER, 6.0))
        sp.items.append(VLine(f"Mean = {f4(m)}", m, GOOD, False))
        if p.alt in ("two", "less"):
            sp.items.append(VLine(f"Lower crit = {f4(m - g_crit * s)}", m - g_crit * s, DANGER, True))
        if p.alt in ("two", "greater"):
            sp.items.append(VLine(f"Upper crit = {f4(m + g_crit * s)}", m + g_crit * s, DANGER, True))
        sp.y_ticks = [(1.0, nm)]
        sp.legend = True
        sp.height = 240.0
        plots.append(sp)
    out.append(table(["Variable", "N", "Mean", "StDev", "Min", "Max", "G", "G Crit", "P-Value", "Smallest/Largest Outlier"], rows))
    out.extend(plots)
    return out


# ---------------------------------------------------------------------------- 3. Analyze Factorial Design (DOE)
def _factorial_anova(ws: Worksheet, p: Params) -> list:
    yc = first(p.a, "Response (Y)")
    need(len(p.b) >= 2, "Select at least 2 factor columns for Analyze Factorial Design.")
    need(yc not in p.b, "The response column cannot also be a factor.")
    y_opt = ws.num_opt(yc)
    fac_cols = [ws.cats(c) for c in p.b]
    n_rows = min(len(y_opt), *(len(fc) for fc in fac_cols))
    valid_rows = [
        r for r in range(n_rows)
        if y_opt[r] is not None and all(fac_cols[j][r] is not None for j in range(len(p.b)))
    ]
    need(len(valid_rows) >= 4, "Not enough complete runs to analyze factorial design.")
    y = np.array([float(y_opt[r]) for r in valid_rows], dtype=float)
    k = len(p.b)
    fac_names = names(ws, p.b)

    # Code each factor into [-1, +1] (for numeric or 2-level text; multi-level mapped across [-1, +1])
    coded_cols = []
    level_maps = []
    for j in range(k):
        raw_lvls = [fac_cols[j][r] for r in valid_rows]
        lvls = level_sort(raw_lvls)
        need(len(lvls) >= 2, f"Factor “{fac_names[j]}” must have at least 2 levels.")
        try:
            num_vals = np.array([float(v) for v in raw_lvls], dtype=float)
            lo, hi = float(num_vals.min()), float(num_vals.max())
            mid, half = 0.5 * (lo + hi), 0.5 * (hi - lo)
            coded = (num_vals - mid) / half if half > 0 else np.zeros_like(num_vals)
            level_maps.append((fac_names[j], str(lo), str(hi), len(lvls)))
        except ValueError:
            idx_map = {lv: -1.0 + 2.0 * idx / (len(lvls) - 1) for idx, lv in enumerate(lvls)}
            coded = np.array([idx_map[v] for v in raw_lvls], dtype=float)
            level_maps.append((fac_names[j], lvls[0], lvls[-1], len(lvls)))
        coded_cols.append(coded)

    include_2way = p.flag1
    terms = [("Constant", np.ones(len(y), dtype=float), "const")]
    for j in range(k):
        terms.append((fac_names[j], coded_cols[j], "main"))
    if include_2way:
        for i, j in itertools.combinations(range(k), 2):
            terms.append((f"{fac_names[i]}*{fac_names[j]}", coded_cols[i] * coded_cols[j], "2way"))

    X = np.column_stack([t[1] for t in terms])
    # If saturated (df_resid == 0), use Lenth's method for PSE so unreplicated 2^k designs still work like Minitab!
    n, p_terms = X.shape
    alpha = 1.0 - p.conf / 100.0
    resp_name = ws.col_label(yc)
    out = [
        Heading(f"Factorial Regression: {resp_name} versus {', '.join(fac_names)}"),
        table(["Factor", "Levels", "Low (-1)", "High (+1)"], [[fn, str(nl), lo, hi] for fn, lo, hi, nl in level_maps]),
    ]

    if n > p_terms and np.linalg.matrix_rank(X) == p_terms:
        fit = S.ols_fit(X, y, True)
        need(fit is not None, "Design matrix is collinear; check duplicate factors or missing combinations.")
        df_err = fit.df_resid
        t_crit = abs(S.t_ppf(1.0 - alpha / 2.0, df_err))
        coef_rows = []
        abs_t_effects = []
        for idx_t, (tname, col_vec, kind_tag) in enumerate(terms):
            b = float(fit.beta[idx_t])
            se = float(fit.se[idx_t])
            tv, pv = S.coef_p(b, se, df_err)
            eff = "" if kind_tag == "const" else f4(2.0 * b)
            coef_rows.append([tname, eff, f4(b), f4(se), f4(tv), fp(pv)])
            if kind_tag != "const" and math.isfinite(tv):
                abs_t_effects.append((tname, abs(tv)))

        # ANOVA breakdown: Model, Linear (Main), 2-Way Interactions, Error, Total
        ym = float(y.mean())
        sst = float(np.sum((y - ym) ** 2))
        sse = fit.sse
        ssm = max(sst - sse, 0.0)
        df_m = p_terms - 1
        mse = fit.mse
        X_main = np.column_stack([t[1] for t in terms if t[2] in ("const", "main")])
        beta_m, _, _, _ = np.linalg.lstsq(X_main, y, rcond=None)
        sse_main_only = float(np.sum((y - X_main @ beta_m) ** 2))
        ss_linear = max(sst - sse_main_only, 0.0)
        ss_2way = max(sse_main_only - sse, 0.0)
        df_lin = k
        df_2w = df_m - k
        anova_rows = [
            ["Model", str(df_m), f4(ssm), f4(ssm / df_m), f4((ssm / df_m) / mse), fp(S.f_sf((ssm / df_m) / mse, df_m, df_err))],
            ["  Linear", str(df_lin), f4(ss_linear), f4(ss_linear / df_lin), f4((ss_linear / df_lin) / mse), fp(S.f_sf((ss_linear / df_lin) / mse, df_lin, df_err))],
        ]
        if include_2way and df_2w > 0:
            anova_rows.append([
                "  2-Way Interactions", str(df_2w), f4(ss_2way), f4(ss_2way / df_2w),
                f4((ss_2way / df_2w) / mse), fp(S.f_sf((ss_2way / df_2w) / mse, df_2w, df_err)),
            ])
        anova_rows.append(["Error", str(int(df_err)), f4(sse), f4(mse), "", ""])
        anova_rows.append(["Total", str(n - 1), f4(sst), "", "", ""])

        out.append(Stats([
            ("S", f4(math.sqrt(mse))),
            ("R-sq", f"{100 * fit.r2:.2f}%"),
            ("R-sq(adj)", f"{100 * fit.r2_adj:.2f}%"),
            ("R-sq(pred)", f"{100 * max(fit.r2_pred, 0.0):.2f}%" if math.isfinite(fit.r2_pred) else "*"),
        ]))
        out.append(Heading("Coded Coefficients"))
        out.append(table(["Term", "Effect", "Coef", "SE Coef", "T-Value", "P-Value"], coef_rows))
        out.append(Heading("Analysis of Variance"))
        out.append(table(["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], anova_rows))
        ref_label = f"t({fa(alpha)}, df={int(df_err)}) = {f4(t_crit)}"
        fitted_vals, resid_vals = fit.fitted, fit.resid
    else:
        # Unreplicated saturated design -> Lenth's Pseudo Standard Error (PSE), exact Minitab method!
        beta, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
        effects = [2.0 * float(beta[idx_t]) for idx_t in range(1, len(terms))]
        s0 = 1.5 * S.median([abs(e) for e in effects])
        trimmed = [abs(e) for e in effects if abs(e) < 2.5 * s0] or [abs(e) for e in effects]
        pse = 1.5 * S.median(trimmed)
        m_eff = len(effects)
        df_lenth = max(m_eff / 3.0, 1.0)
        t_crit = abs(S.t_ppf(1.0 - alpha / 2.0, df_lenth))
        coef_rows = [["Constant", "", f4(float(beta[0])), "*", "*", "*"]]
        abs_t_effects = []
        for (tname, _, _), b, eff in zip(terms[1:], beta[1:], effects):
            tv = eff / pse if pse > 0 else math.nan
            pv = S.t_p2(tv, df_lenth) if math.isfinite(tv) else math.nan
            coef_rows.append([tname, f4(eff), f4(float(b)), f4(0.5 * pse), f4(tv), fp(pv)])
            if math.isfinite(tv):
                abs_t_effects.append((tname, abs(tv)))
        out.append(Note(f"Unreplicated / saturated design: using Lenth's Pseudo Standard Error (PSE = {f4(pse)})"))
        out.append(Heading("Coded Coefficients (Lenth's Method)"))
        out.append(table(["Term", "Effect", "Coef", "SE Coef", "T-Ratio", "P-Value"], coef_rows))
        ref_label = f"Lenth ME = {f4(t_crit)}"
        fitted_vals = X @ beta
        resid_vals = y - fitted_vals

    # Pareto Chart of the Standardized Effects (horizontal bars sorted ascending so largest is at top)
    if abs_t_effects:
        abs_t_effects.sort(key=lambda item: item[1])
        sp = PlotSpec(
            f"Pareto Chart of the Standardized Effects (response is {resp_name}, α = {fa(alpha)})",
            "Standardized Effect (|T|)", "Term",
        )
        bars = [(float(i + 1), val, 0.62) for i, (_, val) in enumerate(abs_t_effects)]
        sp.items.append(HBars("|T|", bars, series(0)))
        sp.items.append(VLine(ref_label, t_crit, DANGER, True))
        sp.y_ticks = [(float(i + 1), nm_t) for i, (nm_t, _) in enumerate(abs_t_effects)]
        sp.legend = True
        sp.height = max(280.0, 42.0 * len(abs_t_effects) + 110.0)
        out.append(sp)

    # Main Effects Plot (means at -1 vs +1 for each factor)
    me = PlotSpec(f"Main Effects Plot for {resp_name}", "Factor Level (Coded)", f"Mean of {resp_name}")
    pos = 1.0
    xticks = []
    for j in range(k):
        cvec = coded_cols[j]
        lo_m = float(np.mean(y[cvec <= 0])) if np.any(cvec <= 0) else float(np.mean(y))
        hi_m = float(np.mean(y[cvec > 0])) if np.any(cvec > 0) else float(np.mean(y))
        pts = [[pos, lo_m], [pos + 0.8, hi_m]]
        me.items.append(Line(fac_names[j], pts, series(j), False, 2.0))
        me.items.append(Points("", pts, series(j), 4.0))
        xticks.extend([(pos, f"{fac_names[j]}(−)"), (pos + 0.8, f"{fac_names[j]}(+)")])
        pos += 1.8
    me.items.append(HLine("Grand mean", float(np.mean(y)), MUTED, True))
    me.x_ticks = xticks
    me.legend = True
    out.append(me)

    if np.max(np.abs(resid_vals)) > 1e-12:
        rp = PlotSpec("Residuals Versus Fits", "Fitted Value", "Residual")
        rp.items.append(Points("Residual", [[float(f), float(r)] for f, r in zip(fitted_vals, resid_vals)], series(0), 3.8))
        rp.items.append(HLine("0", 0.0, MUTED, True))
        out.append(rp)
    return out


# ---------------------------------------------------------------------------- 4. Principal Components Analysis (PCA)
def _pca(ws: Worksheet, p: Params) -> list:
    need(len(p.a) >= 2, "Select at least 2 numeric variables for Principal Components Analysis.")
    cols_opt = [ws.num_opt(c) for c in p.a]
    n_rows = min(len(col) for col in cols_opt)
    rows = [[float(col[r]) for col in cols_opt] for r in range(n_rows) if all(col[r] is not None for col in cols_opt)]
    need(len(rows) >= 3, "Need at least 3 complete rows across the selected variables.")
    X = np.asarray(rows, dtype=float)
    use_corr = p.flag1  # True = Correlation matrix (default), False = Covariance matrix
    col_names = names(ws, p.a)
    means = X.mean(axis=0)
    sds = X.std(axis=0, ddof=1)
    if use_corr:
        need(bool(np.all(sds > 0)), "Cannot use Correlation matrix when a variable has zero variance.")
        Z = (X - means) / sds
        mat = np.corrcoef(X, rowvar=False)
        mtype = "Correlation Matrix"
    else:
        Z = X - means
        mat = np.cov(X, rowvar=False, ddof=1)
        mtype = "Covariance Matrix"

    eigvals, eigvecs = np.linalg.eigh(mat)
    idx = np.argsort(eigvals)[::-1]
    eigvals = np.maximum(eigvals[idx], 0.0)
    eigvecs = eigvecs[:, idx]
    # Deterministic sign convention: largest-magnitude loading in each PC is positive
    for j in range(eigvecs.shape[1]):
        mx_i = int(np.argmax(np.abs(eigvecs[:, j])))
        if eigvecs[mx_i, j] < 0:
            eigvecs[:, j] *= -1.0

    tot_var = float(np.sum(eigvals)) or 1.0
    props = eigvals / tot_var
    cums = np.cumsum(props)
    k = len(col_names)
    pc_names = [f"PC{j + 1}" for j in range(k)]

    out = [
        Heading(f"Principal Component Analysis: {', '.join(col_names)}"),
        Note(f"Eigenanalysis of the {mtype}   ·   N = {len(rows)} complete observations"),
        table(
            ["Component", "Eigenvalue", "Proportion", "Cumulative"],
            [[pc_names[j], f4(float(eigvals[j])), f"{100 * props[j]:.2f}%", f"{100 * cums[j]:.2f}%"] for j in range(k)],
        ),
        Heading("Eigenvectors (Loadings)"),
        table(
            ["Variable"] + pc_names,
            [[col_names[i]] + [f"{eigvecs[i, j]:.4f}" for j in range(k)] for i in range(k)],
        ),
    ]

    # Scree Plot
    scree = PlotSpec("Scree Plot", "Component Number", "Eigenvalue")
    pts = [[float(j + 1), float(eigvals[j])] for j in range(k)]
    scree.items.append(Line("Eigenvalue", pts, series(0), False, 2.0))
    scree.items.append(Points("Eigenvalue", pts, series(0), 4.2))
    if use_corr:
        scree.items.append(HLine("Kaiser criterion (1.0)", 1.0, MUTED, True))
    scree.x_ticks = [(float(j + 1), pc_names[j]) for j in range(k)]
    out.append(scree)

    # Score Plot (PC2 vs PC1)
    scores = Z @ eigvecs
    score_plot = PlotSpec(
        f"Score Plot ({pc_names[0]}: {100 * props[0]:.1f}%, {pc_names[1]}: {100 * props[1]:.1f}%)",
        f"First Component ({pc_names[0]})", f"Second Component ({pc_names[1]})",
    )
    score_plot.items.append(Points("Observation", [[float(s[0]), float(s[1])] for s in scores], series(1), 3.8))
    score_plot.items.append(HLine("", 0.0, MUTED, True))
    score_plot.items.append(VLine("", 0.0, MUTED, True))
    out.append(score_plot)
    return out


# ---------------------------------------------------------------------------- 5. NP Chart & 6. U Chart
def _np_chart(ws: Worksheet, p: Params) -> list:
    d = ws.num_opt(first(p.a, "Number of defectives"))
    sizes = ws.num_opt(p.b[0]) if p.b else [float(p.subgroup)] * len(d)
    pairs = [(a, b) for a, b in zip(d, sizes) if a is not None and b is not None]
    need(len(pairs) >= 2, "Need at least two subgroups.")
    need(all(n > 0 and 0 <= x <= n for x, n in pairs), "Defectives must be between 0 and the subgroup size.")
    pbar = sum(a for a, _ in pairs) / sum(b for _, b in pairs)
    xs = [float(x) for x, _ in pairs]
    nbar = S.mean([n for _, n in pairs])
    npbar = nbar * pbar
    ucl = [min(n * pbar + 3.0 * math.sqrt(max(n * pbar * (1.0 - pbar), 0.0)), n) for _, n in pairs]
    lcl = [max(n * pbar - 3.0 * math.sqrt(max(n * pbar * (1.0 - pbar), 0.0)), 0.0) for _, n in pairs]
    flags = [[1] if xs[i] > ucl[i] or xs[i] < lcl[i] else [] for i in range(len(xs))]
    out = [
        Heading("NP Chart"),
        Stats([("np̄", f4(npbar)), ("p̄", f4(pbar)), ("Subgroups", str(len(xs))), ("UCL", f4(ucl[-1])), ("LCL", f4(lcl[-1]))]),
        control_plot("NP Chart", "Sample Count (NP)", xs, npbar, lcl, ucl, flags, "Sample"),
    ]
    t = flag_table(flags, "Sample")
    out.append(t if t else Note("✓ No points beyond 3σ control limits on the NP chart."))
    return out


def _u_chart(ws: Worksheet, p: Params) -> list:
    d = ws.num_opt(first(p.a, "Number of defects"))
    units = ws.num_opt(p.b[0]) if p.b else [float(max(p.subgroup, 1))] * len(d)
    pairs = [(a, b) for a, b in zip(d, units) if a is not None and b is not None]
    need(len(pairs) >= 2, "Need at least two subgroups.")
    need(all(n > 0 and c >= 0 for c, n in pairs), "Defects must be ≥ 0 and inspection units > 0.")
    ubar = sum(c for c, _ in pairs) / sum(n for _, n in pairs)
    us = [c / n for c, n in pairs]
    ucl = [ubar + 3.0 * math.sqrt(max(ubar / n, 0.0)) for _, n in pairs]
    lcl = [max(ubar - 3.0 * math.sqrt(max(ubar / n, 0.0)), 0.0) for _, n in pairs]
    flags = [[1] if us[i] > ucl[i] or us[i] < lcl[i] else [] for i in range(len(us))]
    out = [
        Heading("U Chart"),
        Stats([("ū (Defects / Unit)", f4(ubar)), ("Subgroups", str(len(us))), ("UCL", f4(ucl[-1])), ("LCL", f4(lcl[-1]))]),
        control_plot("U Chart", "Sample Count per Unit (U)", us, ubar, lcl, ucl, flags, "Sample"),
    ]
    t = flag_table(flags, "Sample")
    out.append(t if t else Note("✓ No points beyond 3σ control limits on the U chart."))
    return out


# ---------------------------------------------------------------------------- 7. Capability Sixpack (Normal)
def _capability_sixpack(ws: Worksheet, p: Params) -> list:
    c = first(p.a, "Variable")
    x = ws.nums(c)
    nm = ws.col_label(c)
    need(len(x) >= 4, "Capability Sixpack needs at least 4 observations.")
    lsl, usl, target = p.lim(p.lsl), p.lim(p.usl), p.lim(p.target)
    need(lsl is not None or usl is not None, "Enter at least one specification limit (LSL or USL).")
    if lsl is not None and usl is not None:
        need(usl > lsl, "USL must be greater than LSL.")

    m, sd_overall = S.mean(x), S.sd(x)
    need(sd_overall > 0, "Standard deviation is zero.")
    sub_n = max(1, int(p.subgroup))
    if sub_n <= 1:
        mrs = [abs(x[i] - x[i - 1]) for i in range(1, len(x))]
        mrbar = S.mean(mrs)
        sd_within = mrbar / 1.128 if mrbar > 0 else sd_overall
        flags_i = special_causes(x, m, sd_within, list(range(1, 9)))
        p1 = control_plot(f"I Chart of {nm}", "Individual Value", x, m, [m - 3 * sd_within], [m + 3 * sd_within], flags_i, "Observation")
        mr_ucl = 3.267 * mrbar
        flags_mr = [[1] if v > mr_ucl else [] for v in mrs]
        p2 = control_plot(f"Moving Range Chart of {nm}", "Moving Range", [math.nan] + mrs, mrbar, [0.0], [mr_ucl], [[]] + flags_mr, "Observation")
    else:
        groups = [x[i:i + sub_n] for i in range(0, len(x) - sub_n + 1, sub_n)]
        need(len(groups) >= 2, "Need at least 2 complete subgroups.")
        means = [S.mean(g) for g in groups]
        ranges = [max(g) - min(g) for g in groups]
        xbb, rbar = S.mean(means), S.mean(ranges)
        sd_within = rbar / d2(sub_n) if rbar > 0 else sd_overall
        se_sub = sd_within / math.sqrt(sub_n)
        flags_i = special_causes(means, xbb, se_sub, list(range(1, 9)))
        p1 = control_plot(f"Xbar Chart of {nm}", "Subgroup Mean", means, xbb, [xbb - 3 * se_sub], [xbb + 3 * se_sub], flags_i, "Subgroup")
        du = rbar * (1 + 3 * d3(sub_n) / d2(sub_n))
        dl = max(rbar * (1 - 3 * d3(sub_n) / d2(sub_n)), 0.0)
        p2 = control_plot(f"R Chart of {nm}", "Subgroup Range", ranges, rbar, [dl], [du], [[1] if r > du or r < dl else [] for r in ranges], "Subgroup")

    p1.height = 260.0
    p2.height = 260.0

    # Chart 3: Last 25 Observations Run Plot
    tail_x = x[-25:]
    offset = len(x) - len(tail_x)
    p3 = PlotSpec(f"Last {len(tail_x)} Observations", "Observation", nm)
    pts_last = [[float(offset + i + 1), v] for i, v in enumerate(tail_x)]
    p3.items.append(Line("", pts_last, series(2), False, 1.5))
    p3.items.append(Points("Value", pts_last, series(2), 3.8))
    p3.items.append(HLine(f"Mean = {f4(m)}", m, GOOD, True))
    p3.height = 260.0

    # Chart 4: Capability Histogram (Within + Overall curves + LSL/USL/Target)
    nbins = max(6, min(20, int(round(math.sqrt(len(x)) * 1.5))))
    counts, edges = np.histogram(x, bins=nbins, density=True)
    w_bin = float(edges[1] - edges[0])
    p4 = PlotSpec("Capability Histogram", nm, "Density")
    p4.items.append(Bars("Data", [(float(0.5 * (edges[i] + edges[i + 1])), float(counts[i]), w_bin * 0.92) for i in range(len(counts))], series(0)))
    lo_x = min(min(x), lsl if lsl is not None else min(x)) - 0.5 * sd_overall
    hi_x = max(max(x), usl if usl is not None else max(x)) + 0.5 * sd_overall
    grid_x = np.linspace(lo_x, hi_x, 140)
    p4.items.append(Line("Within", [[float(gx), S.norm_pdf((gx - m) / sd_within) / sd_within] for gx in grid_x], DANGER, False, 2.0))
    p4.items.append(Line("Overall", [[float(gx), S.norm_pdf((gx - m) / sd_overall) / sd_overall] for gx in grid_x], ACCENT, True, 1.8))
    if lsl is not None:
        p4.items.append(VLine(f"LSL = {f4(lsl)}", lsl, DANGER, True))
    if target is not None:
        p4.items.append(VLine(f"Target = {f4(target)}", target, GOOD, False))
    if usl is not None:
        p4.items.append(VLine(f"USL = {f4(usl)}", usl, DANGER, True))
    p4.legend = True
    p4.height = 260.0

    # Chart 5: Normal Probability Plot with AD test
    sx = sorted(x)
    z_scores = [S.norm_ppf(pp) for pp in S.plotting_positions(len(sx))]
    a2, ad_p = S.anderson_darling(sx)
    p5 = PlotSpec(f"Normal Prob Plot (AD = {f4(a2)}, P = {fp(ad_p)})", nm, "Normal Score (Z)")
    p5.items.append(Points("Data", [[v, z] for v, z in zip(sx, z_scores)], series(0), 3.4))
    p5.items.append(Line("Fit", [[m - 3 * sd_overall, -3.0], [m + 3 * sd_overall, 3.0]], DANGER, False, 1.8))
    p5.height = 260.0

    # Capability indices
    def _cap(sig):
        cp = (usl - lsl) / (6.0 * sig) if (lsl is not None and usl is not None) else math.nan
        cpl = (m - lsl) / (3.0 * sig) if lsl is not None else math.nan
        cpu = (usl - m) / (3.0 * sig) if usl is not None else math.nan
        vals = [v for v in (cpl, cpu) if math.isfinite(v)]
        cpk = min(vals) if vals else math.nan
        ppm_lo = 1e6 * S.norm_cdf((lsl - m) / sig) if lsl is not None else 0.0
        ppm_hi = 1e6 * (1.0 - S.norm_cdf((usl - m) / sig)) if usl is not None else 0.0
        return cp, cpl, cpu, cpk, ppm_lo + ppm_hi

    cp, cpl, cpu, cpk, ppm_w = _cap(sd_within)
    pp, ppl, ppu, ppk, ppm_o = _cap(sd_overall)

    # Chart 6: Capability Plot (Within vs Overall Intervals vs Specs)
    p6 = PlotSpec(f"Capability Plot (Cpk = {f4(cpk)}, Ppk = {f4(ppk)})", nm, "")
    p6.items.append(Line("Within (±3σ)", [[m - 3 * sd_within, 3.0], [m + 3 * sd_within, 3.0]], DANGER, False, 3.0))
    p6.items.append(Points("", [[m - 3 * sd_within, 3.0], [m, 3.0], [m + 3 * sd_within, 3.0]], DANGER, 4.5))
    p6.items.append(Line("Overall (±3s)", [[m - 3 * sd_overall, 2.0], [m + 3 * sd_overall, 2.0]], ACCENT, False, 3.0))
    p6.items.append(Points("", [[m - 3 * sd_overall, 2.0], [m, 2.0], [m + 3 * sd_overall, 2.0]], ACCENT, 4.5))
    if lsl is not None and usl is not None:
        p6.items.append(Line("Specs", [[lsl, 1.0], [usl, 1.0]], GOOD, False, 3.0))
        p6.items.append(Points("", [[lsl, 1.0], [usl, 1.0]], GOOD, 4.5))
    p6.y_ticks = [(1.0, "Specs"), (2.0, "Overall"), (3.0, "Within")]
    p6.height = 260.0

    return [
        Heading(f"Process Capability Sixpack Report for {nm}"),
        Stats([
            ("N", str(len(x))), ("Mean", f4(m)), ("StDev (Within)", f4(sd_within)), ("StDev (Overall)", f4(sd_overall)),
            ("Cp", f4(cp)), ("Cpk", f4(cpk)), ("Pp", f4(pp)), ("Ppk", f4(ppk)), ("PPM Total (Overall)", f"{ppm_o:.1f}"),
        ]),
        table(
            ["Metric", "Within (Potential)", "Overall (Performance)"],
            [
                ["StDev", f4(sd_within), f4(sd_overall)],
                ["Cp / Pp", f4(cp), f4(pp)],
                ["CPL / PPL", f4(cpl), f4(ppl)],
                ["CPU / PPU", f4(cpu), f4(ppu)],
                ["Cpk / Ppk", f4(cpk), f4(ppk)],
                ["Expected PPM Total", f"{ppm_w:.1f}", f"{ppm_o:.1f}"],
            ],
        ),
        p1, p2, p3, p4, p5, p6,
    ]


# ---------------------------------------------------------------------------- 8. Gage R&R Study (Crossed)
def _gage_rr(ws: Worksheet, p: Params) -> list:
    mc = first(p.a, "Measurement data")
    pc = opt(p.c, "Select a column for “Part numbers”.")
    oc = opt(p.d, "Select a column for “Operators”.")
    need(len({mc, pc, oc}) == 3, "Measurement, Part, and Operator must be three distinct columns.")

    y_raw = ws.num_opt(mc)
    part_raw = ws.cats(pc)
    op_raw = ws.cats(oc)
    n_rows = min(len(y_raw), len(part_raw), len(op_raw))
    triples = [
        (part_raw[r], op_raw[r], float(y_raw[r]))
        for r in range(n_rows)
        if y_raw[r] is not None and part_raw[r] is not None and op_raw[r] is not None
    ]
    need(len(triples) >= 6, "Not enough complete (Part, Operator, Measurement) rows for Gage R&R.")

    parts = level_sort([t[0] for t in triples])
    ops = level_sort([t[1] for t in triples])
    a_parts, b_ops = len(parts), len(ops)
    need(a_parts >= 2 and b_ops >= 2, "Gage R&R Crossed requires at least 2 parts and 2 operators.")

    cells: dict[tuple[str, str], list[float]] = {(pt, op): [] for pt in parts for op in ops}
    for pt, op, val in triples:
        cells[(pt, op)].append(val)
    counts = [len(v) for v in cells.values()]
    need(min(counts) >= 1, "Every Part × Operator combination must have at least 1 measurement (crossed design).")
    n_rep = min(counts)
    need(max(counts) == n_rep, "Balanced crossed Gage R&R requires an equal number of replicates per Part × Operator cell.")
    need(n_rep >= 2 or (a_parts - 1) * (b_ops - 1) >= 1, "Insufficient degrees of freedom to estimate repeatability.")

    N = a_parts * b_ops * n_rep
    arr = np.array([[[cells[(pt, op)][r] for r in range(n_rep)] for op in ops] for pt in parts], dtype=float)
    grand = float(arr.mean())
    part_means = arr.mean(axis=(1, 2))
    op_means = arr.mean(axis=(0, 2))
    cell_means = arr.mean(axis=2)

    ss_part = float(b_ops * n_rep * np.sum((part_means - grand) ** 2))
    ss_op = float(a_parts * n_rep * np.sum((op_means - grand) ** 2))
    ss_sub = float(n_rep * np.sum((cell_means - grand) ** 2))
    ss_int = max(0.0, ss_sub - ss_part - ss_op)
    ss_rep = float(np.sum((arr - cell_means[:, :, None]) ** 2)) if n_rep >= 2 else 0.0
    ss_tot = ss_part + ss_op + ss_int + ss_rep

    df_part = a_parts - 1
    df_op = b_ops - 1
    df_int = df_part * df_op
    df_rep = a_parts * b_ops * (n_rep - 1)

    ms_part = ss_part / df_part
    ms_op = ss_op / df_op
    ms_int = ss_int / df_int if df_int > 0 else 0.0

    # Minitab standard: if n_rep >= 2, test Part*Operator at α = 0.25; pool into Repeatability if p > 0.25 (unless p.flag2 disabled)
    anova_tables = []
    if n_rep >= 2:
        ms_rep = ss_rep / df_rep
        f_int = ms_int / ms_rep if ms_rep > 0 else math.nan
        p_int = S.f_sf(f_int, df_int, df_rep) if math.isfinite(f_int) else 1.0
        f_part_w = ms_part / ms_int if ms_int > 0 else math.nan
        f_op_w = ms_op / ms_int if ms_int > 0 else math.nan
        anova_tables.append((
            "Two-Way ANOVA Table With Interaction",
            [
                ["Part", str(df_part), f4(ss_part), f4(ms_part), f4(f_part_w), fp(S.f_sf(f_part_w, df_part, df_int))],
                ["Operator", str(df_op), f4(ss_op), f4(ms_op), f4(f_op_w), fp(S.f_sf(f_op_w, df_op, df_int))],
                ["Part * Operator", str(df_int), f4(ss_int), f4(ms_int), f4(f_int), fp(p_int)],
                ["Repeatability", str(df_rep), f4(ss_rep), f4(ms_rep), "", ""],
                ["Total", str(N - 1), f4(ss_tot), "", "", ""],
            ],
        ))
        pool_interaction = p_int > 0.25
    else:
        pool_interaction = True

    if pool_interaction:
        df_err = df_int + df_rep
        ss_err = ss_int + ss_rep
        ms_err = ss_err / df_err
        f_p2 = ms_part / ms_err if ms_err > 0 else math.nan
        f_o2 = ms_op / ms_err if ms_err > 0 else math.nan
        anova_tables.append((
            "Two-Way ANOVA Table Without Interaction (Pooled, α = 0.25)",
            [
                ["Part", str(df_part), f4(ss_part), f4(ms_part), f4(f_p2), fp(S.f_sf(f_p2, df_part, df_err))],
                ["Operator", str(df_op), f4(ss_op), f4(ms_op), f4(f_o2), fp(S.f_sf(f_o2, df_op, df_err))],
                ["Repeatability", str(df_err), f4(ss_err), f4(ms_err), "", ""],
                ["Total", str(N - 1), f4(ss_tot), "", "", ""],
            ],
        ))
        var_repeat = max(0.0, ms_err)
        var_int = 0.0
        var_op = max(0.0, (ms_op - ms_err) / (a_parts * n_rep))
        var_part = max(0.0, (ms_part - ms_err) / (b_ops * n_rep))
    else:
        ms_rep = ss_rep / df_rep
        var_repeat = max(0.0, ms_rep)
        var_int = max(0.0, (ms_int - ms_rep) / n_rep)
        var_op = max(0.0, (ms_op - ms_int) / (a_parts * n_rep))
        var_part = max(0.0, (ms_part - ms_int) / (b_ops * n_rep))

    var_reprod = var_op + var_int
    var_grr = var_repeat + var_reprod
    var_tot = var_grr + var_part
    tol = p.lim(p.tolerance)
    if tol is not None and tol <= 0:
        tol = None

    sources = [
        ("Total Gage R&R", var_grr),
        ("  Repeatability", var_repeat),
        ("  Reproducibility", var_reprod),
        ("    Operator", var_op),
    ]
    if not pool_interaction:
        sources.append(("    Operator*Part", var_int))
    sources.extend([
        ("Part-to-Part", var_part),
        ("Total Variation", var_tot),
    ])

    vc_rows = []
    eval_rows = []
    eval_hdr = ["Source", "StdDev (SD)", "Study Var (6 × SD)", "%Study Var (%SV)"]
    if tol is not None:
        eval_hdr.append("%Tolerance (SV / Tol)")

    sd_tot = math.sqrt(var_tot) if var_tot > 0 else 0.0
    for sname, vc in sources:
        pct_c = (100.0 * vc / var_tot) if var_tot > 0 else 0.0
        vc_rows.append([sname, f"{vc:.6g}", f"{pct_c:.2f}%"])
        sd_i = math.sqrt(vc)
        sv_i = 6.0 * sd_i
        pct_sv = (100.0 * sd_i / sd_tot) if sd_tot > 0 else 0.0
        erow = [sname, f4(sd_i), f4(sv_i), f"{pct_sv:.2f}%"]
        if tol is not None:
            erow.append(f"{100.0 * sv_i / tol:.2f}%")
        eval_rows.append(erow)

    pct_grr_sv = (100.0 * math.sqrt(var_grr) / sd_tot) if sd_tot > 0 else 100.0
    ndc = max(1, int(math.floor(math.sqrt(2.0) * (math.sqrt(var_part) / math.sqrt(var_grr))))) if var_grr > 0 else 999
    if pct_grr_sv < 10.0:
        verdict = "Acceptable (< 10% StudyVar — AIAG)"
    elif pct_grr_sv <= 30.0:
        verdict = "Marginal (10%–30% StudyVar — AIAG)"
    else:
        verdict = "Unacceptable (> 30% StudyVar — AIAG)"

    mname = ws.col_label(mc)
    out = [
        Heading(f"Gage R&R Study — ANOVA Method ({mname})"),
        Stats([
            ("%StudyVar (Gage R&R)", f"{pct_grr_sv:.2f}%"),
            ("%Contribution (Gage R&R)", f"{(100 * var_grr / var_tot if var_tot > 0 else 0):.2f}%"),
            ("Distinct Categories (ndc)", str(ndc)),
            ("AIAG Assessment", verdict.split(" (")[0]),
        ]),
        Note(f"AIAG MSA Verdict: {verdict}   ·   ndc = {ndc} ({'Adequate ≥ 5' if ndc >= 5 else 'Inadequate < 5'})"),
    ]
    for t_title, t_rows in anova_tables:
        out.append(Heading(t_title))
        out.append(table(["Source", "DF", "SS", "MS", "F", "P"], t_rows))

    out.append(Heading("Gage R&R Variance Components"))
    out.append(table(["Source", "VarComp", "%Contribution"], vc_rows))
    out.append(Heading("Gage Evaluation"))
    out.append(table(eval_hdr, eval_rows))

    # Plot 1: Components of Variation (%Contribution vs %StudyVar)
    comp_cats = [
        ("Gage R&R", var_grr),
        ("Repeat", var_repeat),
        ("Reprod", var_reprod),
        ("Part-to-Part", var_part),
    ]
    p_comp = PlotSpec("Components of Variation", "Component", "Percent")
    p_comp.items.append(Bars("%Contribution", [(i + 1 - 0.17, 100 * v / var_tot if var_tot > 0 else 0, 0.32) for i, (_, v) in enumerate(comp_cats)], series(0)))
    p_comp.items.append(Bars("%Study Var", [(i + 1 + 0.17, 100 * math.sqrt(v) / sd_tot if sd_tot > 0 else 0, 0.32) for i, (_, v) in enumerate(comp_cats)], series(1)))
    p_comp.x_ticks = [(float(i + 1), lbl) for i, (lbl, _) in enumerate(comp_cats)]
    p_comp.legend = True
    p_comp.height = 280.0
    out.append(p_comp)

    # Plot 2 & 3: R Chart and Xbar Chart by Operator
    cell_ranges = []
    cell_xbar = []
    for oi in range(b_ops):
        for pi in range(a_parts):
            vals = arr[pi, oi, :]
            cell_ranges.append(float(vals.max() - vals.min()))
            cell_xbar.append(float(vals.mean()))
    rbar = S.mean(cell_ranges)
    n_sub = max(n_rep, 2)
    du_r = rbar * (1 + 3 * d3(n_sub) / d2(n_sub))
    dl_r = max(0.0, rbar * (1 - 3 * d3(n_sub) / d2(n_sub)))
    p_r = control_plot(f"R Chart by {ws.col_label(oc)}", "Sample Range", cell_ranges, rbar, [dl_r], [du_r], [[1] if r > du_r else [] for r in cell_ranges], "Operator × Part Cell")
    p_r.height = 270.0

    a2_const = 3.0 / (d2(n_sub) * math.sqrt(n_sub))
    ucl_x = grand + a2_const * rbar
    lcl_x = grand - a2_const * rbar
    p_x = control_plot(f"Xbar Chart by {ws.col_label(oc)} (out-of-limits = good part discrimination!)", "Sample Mean", cell_xbar, grand, [lcl_x], [ucl_x], [[1] if v > ucl_x or v < lcl_x else [] for v in cell_xbar], "Operator × Part Cell")
    p_x.height = 270.0
    out.extend([p_r, p_x])

    # Plot 4: Operator * Part Interaction Plot
    p_int_plot = PlotSpec(f"{ws.col_label(pc)} * {ws.col_label(oc)} Interaction", ws.col_label(pc), f"Average {mname}")
    for oi, op in enumerate(ops):
        pts = [[float(pi + 1), float(cell_means[pi, oi])] for pi in range(a_parts)]
        p_int_plot.items.append(Line(op, pts, series(oi), False, 2.0))
        p_int_plot.items.append(Points("", pts, series(oi), 3.8))
    p_int_plot.x_ticks = [(float(pi + 1), pt) for pi, pt in enumerate(parts)]
    p_int_plot.legend = True
    p_int_plot.height = 280.0
    out.append(p_int_plot)
    return out


# ---------------------------------------------------------------------------- 9. Weibull Distribution / Reliability Analysis
def _weibull_analysis(ws: Worksheet, p: Params) -> list:
    need(bool(p.a), "Select at least one lifetime / failure-time column.")
    out = [Heading("Distribution Analysis (Right-Uncensored 2-Parameter Weibull)")]
    param_rows = []
    pct_rows = []
    plots = []

    for idx_c, c in enumerate(p.a):
        nm = ws.col_label(c)
        x = sorted(ws.nums(c))
        need(len(x) >= 3, f"“{nm}” needs at least 3 failure observations.")
        need(all(v > 0 for v in x), f"Weibull lifetime analysis requires strictly positive values in “{nm}”.")
        n = len(x)
        F_med = S.median_ranks(n)
        ln_t = np.log(np.asarray(x, dtype=float))
        weib_y = np.log(-np.log(1.0 - np.asarray(F_med, dtype=float)))

        # Rank-regression initial estimate + Newton-Raphson MLE refinement (exact Minitab MLE!)
        slope, intercept = np.polyfit(ln_t, weib_y, 1)
        beta = max(float(slope), 0.1)
        arr_x = np.asarray(x, dtype=float)
        for _ in range(35):
            xk = arr_x ** beta
            s_xk = float(np.sum(xk))
            if s_xk <= 0 or not math.isfinite(s_xk):
                break
            s_xk_ln = float(np.sum(xk * ln_t))
            s_xk_ln2 = float(np.sum(xk * ln_t * ln_t))
            g = 1.0 / beta + float(np.mean(ln_t)) - s_xk_ln / s_xk
            dg = -1.0 / (beta * beta) - (s_xk_ln2 * s_xk - s_xk_ln * s_xk_ln) / (s_xk * s_xk)
            if abs(dg) < 1e-14:
                break
            step = g / dg
            beta_new = beta - step
            if beta_new <= 0.02:
                beta *= 0.5
            else:
                beta = beta_new
            if abs(step) < 1e-10:
                break
        eta = float((np.mean(arr_x ** beta)) ** (1.0 / beta))
        mttf = eta * math.exp(S.ln_gamma(1.0 + 1.0 / beta))
        var_w = eta * eta * (math.exp(S.ln_gamma(1.0 + 2.0 / beta)) - math.exp(2.0 * S.ln_gamma(1.0 + 1.0 / beta)))
        sd_w = math.sqrt(max(var_w, 0.0))
        corr_r = S.pearson(list(ln_t), list(weib_y))
        b10 = eta * ((-math.log(0.90)) ** (1.0 / beta))
        b50 = eta * ((-math.log(0.50)) ** (1.0 / beta))
        b90 = eta * ((-math.log(0.10)) ** (1.0 / beta))

        param_rows.append([nm, str(n), f4(beta), f4(eta), f4(mttf), f4(sd_w), f"{corr_r:.4f}"])
        pct_rows.append([nm, f4(b10), f4(b50), f4(eta), f4(b90)])

        # Weibull Probability Plot (Linearized ln(t) vs ln(-ln(1-F)))
        prob_p = PlotSpec(f"Weibull Probability Plot for {nm} (β = {f4(beta)}, η = {f4(eta)})", f"ln({nm})", "ln(-ln(1 - F))")
        prob_p.items.append(Points("Median Rank", [[float(lt), float(wy)] for lt, wy in zip(ln_t, weib_y)], series(idx_c), 3.8))
        lo_lt, hi_lt = float(ln_t[0]) - 0.15, float(ln_t[-1]) + 0.15
        prob_p.items.append(Line("MLE Fit", [[lo_lt, beta * (lo_lt - math.log(eta))], [hi_lt, beta * (hi_lt - math.log(eta))]], DANGER, False, 2.0))
        prob_p.legend = True
        prob_p.height = 290.0
        plots.append(prob_p)

        # Survival / Reliability Curve R(t) = exp(-(t/eta)^beta)
        ts = np.linspace(0.0, max(x) * 1.15, 140)
        surv_p = PlotSpec(f"Survival (Reliability) Function for {nm}", nm, "Survival Probability R(t)")
        surv_p.items.append(Line("R(t)", [[float(ti), math.exp(-((ti / eta) ** beta)) if ti > 0 else 1.0] for ti in ts], series(idx_c), False, 2.2))
        surv_p.items.append(Points("Empirical 1 - F", [[float(xi), 1.0 - fi] for xi, fi in zip(x, F_med)], series(idx_c), 3.4))
        surv_p.items.append(HLine("B10 (90% survival)", 0.90, MUTED, True))
        surv_p.items.append(HLine("Median (50% survival)", 0.50, MUTED, True))
        surv_p.legend = True
        surv_p.height = 290.0
        plots.append(surv_p)

    out.append(table(["Variable", "N", "Shape (β)", "Scale (η)", "MTTF (Mean)", "StDev", "Plot Corr (r)"], param_rows))
    out.append(Heading("Percentiles (B-Life)"))
    out.append(table(["Variable", "B10 (10%)", "B50 (Median)", "B63.2 (η)", "B90 (90%)"], pct_rows))
    out.extend(plots)
    return out


# ---------------------------------------------------------------------------- 10. Before/After Helpers & Analyses
def _extract_before_after(ws: Worksheet, p: Params) -> tuple[str, list[float], str, list[float]]:
    if p.stacked:
        need(bool(p.a), "Select a stacked measurement column.")
        need(p.c is not None, "Select a Stage / Condition column (Before vs After).")
        yc, gc = p.a[0], p.c
        ys = ws.num_opt(yc)
        gs = ws.cats(gc)
        n = min(len(ys), len(gs))
        order: list[str] = []
        buckets: dict[str, list[float]] = {}
        for i in range(n):
            v, g = ys[i], gs[i]
            if v is None or g is None:
                continue
            lbl = str(g).strip()
            if not lbl:
                continue
            if lbl not in buckets:
                order.append(lbl)
                buckets[lbl] = []
            buckets[lbl].append(float(v))
        need(len(order) >= 2, f"Stage column “{ws.col_label(gc)}” must contain at least 2 stages (e.g. Before and After).")
        # Prefer explicit Before/Baseline first if the two stages appear in reverse order
        s1, s2 = order[0], order[1]
        if s2.lower().startswith(("before", "base", "old", "pre", "stage 1")) and not s1.lower().startswith(("before", "base", "old", "pre", "stage 1")):
            s1, s2 = s2, s1
        return s1, buckets[s1], s2, buckets[s2]
    need(bool(p.a) and bool(p.b), "Select both Baseline (Before) and Improved (After) columns.")
    c1, c2 = p.a[0], p.b[0]
    return ws.col_label(c1), ws.nums(c1), ws.col_label(c2), ws.nums(c2)


def _within_sigma(x: list[float], m: int) -> float:
    n = len(x)
    if n < 2:
        return float("nan")
    if m <= 1:
        mrs = [abs(x[i] - x[i - 1]) for i in range(1, n)]
        return (S.mean(mrs) / d2(2)) if mrs else S.sd(x)
    k = n // m
    if k < 1:
        return S.sd(x)
    ranges = [max(x[i * m:(i + 1) * m]) - min(x[i * m:(i + 1) * m]) for i in range(k)]
    return S.mean(ranges) / d2(m)


def _cap_metrics(x: list[float], m: int, lsl: float | None, usl: float | None) -> dict:
    mu = S.mean(x)
    sw = _within_sigma(x, m)
    so = S.sd(x)
    if not (sw > 0):
        sw = so

    def idx(sig: float):
        if not (sig > 0):
            return None, None, None, None
        cpl = (mu - lsl) / (3.0 * sig) if lsl is not None else None
        cpu = (usl - mu) / (3.0 * sig) if usl is not None else None
        cp = (usl - lsl) / (6.0 * sig) if (lsl is not None and usl is not None) else None
        vals = [v for v in (cpl, cpu) if v is not None]
        cpk = min(vals) if vals else None
        return cp, cpl, cpu, cpk

    cp, cpl, cpu, cpk = idx(sw)
    pp, ppl, ppu, ppk = idx(so)

    p_lo = S.norm_cdf((lsl - mu) / so) if (lsl is not None and so > 0) else 0.0
    p_hi = (1.0 - S.norm_cdf((usl - mu) / so)) if (usl is not None and so > 0) else 0.0
    exp_ppm = 1e6 * max(0.0, min(1.0, p_lo + p_hi))
    obs_out = sum(1 for v in x if (lsl is not None and v < lsl) or (usl is not None and v > usl))
    obs_ppm = 1e6 * obs_out / max(len(x), 1)
    ad_stat, ad_p = S.anderson_darling(x)
    return {
        "n": len(x), "mean": mu, "sw": sw, "so": so,
        "cp": cp, "cpl": cpl, "cpu": cpu, "cpk": cpk,
        "pp": pp, "ppl": ppl, "ppu": ppu, "ppk": ppk,
        "exp_ppm": exp_ppm, "obs_ppm": obs_ppm,
        "ad": ad_stat, "ad_p": ad_p,
    }


def _welch_and_f(x1: list[float], x2: list[float]) -> tuple[float, float, float, float, float]:
    """Return (diff = mean2 - mean1, t_stat, t_p, sd_pct_change, f_two_sided_p)."""
    m1, m2 = S.mean(x1), S.mean(x2)
    s1, s2 = S.sd(x1), S.sd(x2)
    n1, n2 = len(x1), len(x2)
    diff = m2 - m1
    se2 = (s1 * s1) / n1 + (s2 * s2) / n2
    if se2 > 0:
        t_stat = diff / math.sqrt(se2)
        num = se2 * se2
        den = ((s1 * s1 / n1) ** 2) / max(n1 - 1, 1) + ((s2 * s2 / n2) ** 2) / max(n2 - 1, 1)
        df = max(1.0, num / max(den, 1e-15))
        t_p = S.t_p2(abs(t_stat), df)
    else:
        t_stat, t_p = 0.0, 1.0

    sd_pct = 100.0 * (s2 - s1) / s1 if s1 > 0 else 0.0
    if s1 > 0 and s2 > 0 and n1 > 1 and n2 > 1:
        f_ratio = (s1 * s1) / (s2 * s2)
        p_hi = S.f_sf(f_ratio, n1 - 1, n2 - 1)
        p_lo = S.f_cdf(f_ratio, n1 - 1, n2 - 1)
        f_p = min(1.0, 2.0 * min(p_hi, p_lo))
    else:
        f_p = 1.0
    return diff, t_stat, t_p, sd_pct, f_p


def _before_after_capability(ws: Worksheet, p: Params) -> list:
    s1_name, x1, s2_name, x2 = _extract_before_after(ws, p)
    need(len(x1) >= 2 and len(x2) >= 2, "Both Before and After stages require at least 2 numeric observations.")
    lsl = Params.lim(p.lsl)
    usl = Params.lim(p.usl)
    target = Params.lim(p.target)
    need(lsl is not None or usl is not None, "Enter at least one specification limit (LSL or USL).")
    if lsl is not None and usl is not None:
        need(usl > lsl, "Upper specification limit (USL) must be greater than lower specification limit (LSL).")

    m = max(1, int(p.subgroup))
    c1 = _cap_metrics(x1, m, lsl, usl)
    c2 = _cap_metrics(x2, m, lsl, usl)
    alpha = 1.0 - p.conf / 100.0
    diff, t_stat, t_p, sd_pct, f_p = _welch_and_f(x1, x2)

    fmt_opt = lambda v: "*" if v is None or not math.isfinite(v) else f4(v)
    d_cpk = (c2["cpk"] - c1["cpk"]) if (c1["cpk"] is not None and c2["cpk"] is not None) else None
    d_ppk = (c2["ppk"] - c1["ppk"]) if (c1["ppk"] is not None and c2["ppk"] is not None) else None

    out = [
        Heading(f"Before/After Capability Analysis: {s1_name} vs {s2_name}"),
        Note(
            f"Specifications: LSL = {fmt_opt(lsl)}   ·   Target = {fmt_opt(target)}   ·   USL = {fmt_opt(usl)}   ·   Subgroup = {m}"
        ),
        Stats([
            ("Before Cpk", fmt_opt(c1["cpk"])),
            ("After Cpk", fmt_opt(c2["cpk"])),
            ("ΔCpk", (f"{d_cpk:+.3f}" if d_cpk is not None else "*")),
            ("StDev Change", f"{sd_pct:+.1f}% (p={fp(f_p)})"),
            ("Mean Shift", f"{diff:+.4g} (p={fp(t_p)})"),
            ("After PPM", f"{c2['exp_ppm']:.1f}"),
        ]),
    ]

    comp_rows = [
        ["Sample Size (N)", str(c1["n"]), str(c2["n"]), f"Total N = {c1['n'] + c2['n']}"],
        ["Mean", f4(c1["mean"]), f4(c2["mean"]), f"Δ = {diff:+.4g} (Welch t = {f4(t_stat)}, p = {fp(t_p)})"],
        ["StDev (Within)", f4(c1["sw"]), f4(c2["sw"]), f"{100.0 * (c2['sw'] - c1['sw']) / max(c1['sw'], 1e-15):+.1f}%"],
        ["StDev (Overall)", f4(c1["so"]), f4(c2["so"]), f"{sd_pct:+.1f}% (F-test p = {fp(f_p)})"],
        ["Cp (Potential)", fmt_opt(c1["cp"]), fmt_opt(c2["cp"]), "Meets ≥ 1.33" if (c2["cp"] or 0) >= 1.33 else "—"],
        ["Cpk (Within Capability)", fmt_opt(c1["cpk"]), fmt_opt(c2["cpk"]), (f"{d_cpk:+.3f}" if d_cpk is not None else "*")],
        ["Pp (Overall Potential)", fmt_opt(c1["pp"]), fmt_opt(c2["pp"]), "—"],
        ["Ppk (Overall Capability)", fmt_opt(c1["ppk"]), fmt_opt(c2["ppk"]), (f"{d_ppk:+.3f}" if d_ppk is not None else "*")],
        ["Expected Out-of-Spec (PPM)", f"{c1['exp_ppm']:.1f}", f"{c2['exp_ppm']:.1f}", f"{c2['exp_ppm'] - c1['exp_ppm']:+.1f} PPM"],
        ["Observed Out-of-Spec (PPM)", f"{c1['obs_ppm']:.1f}", f"{c2['obs_ppm']:.1f}", f"{c2['obs_ppm'] - c1['obs_ppm']:+.1f} PPM"],
        ["Normality (Anderson-Darling p)", fp(c1["ad_p"]), fp(c2["ad_p"]), "Normal (p ≥ 0.05)" if min(c1["ad_p"], c2["ad_p"]) >= 0.05 else "Non-normal tail risk"],
    ]
    out.append(table(["Metric", f"Before ({s1_name})", f"After ({s2_name})", "Change / Test"], comp_rows))

    # Assistant Diagnostic Report Card
    rc_rows = [
        [
            "Standard Deviation",
            "IMPROVED" if (sd_pct < 0 and f_p < alpha) else ("WORSENED" if (sd_pct > 0 and f_p < alpha) else "NO CHANGE"),
            f"Process StDev changed by {sd_pct:+.1f}% (F-test p = {fp(f_p)} at α = {fa(alpha)}).",
        ],
        [
            "Process Mean Shift",
            "SHIFTED" if t_p < alpha else "STABLE",
            f"Mean moved from {f4(c1['mean'])} to {f4(c2['mean'])} (p = {fp(t_p)})."
            + (f" Distance to Target = {f4(abs(c2['mean'] - target))}." if target is not None else ""),
        ],
        [
            "Final Capability (Cpk ≥ 1.33)",
            "CAPABLE" if (c2["cpk"] or 0) >= 1.33 else ("MARGINAL" if (c2["cpk"] or 0) >= 1.0 else "INCAPABLE"),
            f"After Cpk = {fmt_opt(c2['cpk'])} (Before = {fmt_opt(c1['cpk'])}), expected defects = {c2['exp_ppm']:.1f} PPM.",
        ],
        [
            "Normality & Sample Size",
            "OK" if (min(c1["n"], c2["n"]) >= 25 and min(c1["ad_p"], c2["ad_p"]) >= 0.05) else "CHECK",
            f"Sample sizes ({c1['n']}, {c2['n']}); AD normality p-values ({fp(c1['ad_p'])}, {fp(c2['ad_p'])}).",
        ],
    ]
    out.append(Heading("Assistant Report Card"))
    out.append(table(["Diagnostic Check", "Status", "Engineering Summary"], rc_rows))

    # Plot 1: Overlaid Before vs After Fitted Normal Curves + Histograms + Specs
    all_v = x1 + x2 + [v for v in (lsl, usl, target) if v is not None]
    lo_v, hi_v = min(all_v), max(all_v)
    span = max(hi_v - lo_v, 1e-6)
    xs_grid = np.linspace(lo_v - 0.12 * span, hi_v + 0.12 * span, 160)
    nbins = p.bins if p.bins > 0 else max(8, min(20, int(round(math.sqrt(len(x1) + len(x2)) * 1.4))))
    edges = np.linspace(min(x1 + x2), max(x1 + x2) + 1e-9, nbins + 1)
    bw = float(edges[1] - edges[0])

    dist_plot = PlotSpec(f"Before vs After Capability Distribution ({s1_name} → {s2_name})", "Measurement", "Density")
    for idx_s, (lbl, xv, st_d) in enumerate([(f"Before ({s1_name})", x1, c1), (f"After ({s2_name})", x2, c2)]):
        cnts, _ = np.histogram(xv, bins=edges, density=True)
        offset = (-0.20 if idx_s == 0 else 0.20) * bw
        bars = [(float(0.5 * (edges[i] + edges[i + 1]) + offset), float(cnts[i]), bw * 0.38) for i in range(len(cnts)) if cnts[i] > 0]
        dist_plot.items.append(Bars(f"{lbl} Hist", bars, series(idx_s)))
        if st_d["so"] > 0:
            curve = [[float(xg), S.norm_pdf((float(xg) - st_d["mean"]) / st_d["so"]) / st_d["so"]] for xg in xs_grid]
            dist_plot.items.append(Line(f"{lbl} Normal Fit", curve, series(idx_s), idx_s == 0, 2.2))
    if lsl is not None:
        dist_plot.items.append(VLine("LSL", lsl, DANGER, True))
    if target is not None:
        dist_plot.items.append(VLine("Target", target, GOOD, True))
    if usl is not None:
        dist_plot.items.append(VLine("USL", usl, DANGER, True))
    dist_plot.legend = True
    dist_plot.height = 320.0
    out.append(dist_plot)

    # Plot 2: Staged Observations Over Time (Before | After)
    seq_plot = PlotSpec("Process Observations Across Stage Change", "Observation Order", "Measurement")
    n1, n2 = len(x1), len(x2)
    pts1 = [[float(i + 1), x1[i]] for i in range(n1)]
    pts2 = [[float(n1 + i + 1), x2[i]] for i in range(n2)]
    seq_plot.items.append(Line(f"Before ({s1_name})", pts1, series(0), False, 1.6))
    seq_plot.items.append(Points(f"Before pts", pts1, series(0), 3.3))
    seq_plot.items.append(Line(f"After ({s2_name})", pts2, series(1), False, 1.8))
    seq_plot.items.append(Points(f"After pts", pts2, series(1), 3.5))
    seq_plot.items.append(Line("Stage Mean", [[1.0, c1["mean"]], [float(n1), c1["mean"]]], GOOD, False, 1.8))
    seq_plot.items.append(Line("After Mean", [[float(n1 + 1), c2["mean"]], [float(n1 + n2), c2["mean"]]], GOOD, False, 1.8))
    seq_plot.items.append(VLine("Stage Change", n1 + 0.5, WARN, True))
    if lsl is not None:
        seq_plot.items.append(HLine("LSL", lsl, DANGER, True))
    if usl is not None:
        seq_plot.items.append(HLine("USL", usl, DANGER, True))
    seq_plot.legend = True
    seq_plot.height = 290.0
    out.append(seq_plot)
    return out


def _stage_spc_series(x: list[float], m: int) -> dict:
    if m <= 1:
        mrs = [abs(x[i] - x[i - 1]) for i in range(1, len(x))]
        mr_bar = S.mean(mrs) if mrs else 0.0
        sig = mr_bar / d2(2) if mr_bar > 0 else S.sd(x)
        cl = S.mean(x)
        return {
            "kind": "I-MR",
            "top_y": list(x),
            "top_cl": cl,
            "top_sig": sig,
            "top_lcl": cl - 3.0 * sig,
            "top_ucl": cl + 3.0 * sig,
            "bot_y": mrs,
            "bot_cl": mr_bar,
            "bot_lcl": 0.0,
            "bot_ucl": 3.267 * mr_bar,
        }
    k = len(x) // m
    need(k >= 2, f"Each stage needs at least {2 * m} observations for subgroup size {m} (2 subgroups minimum).")
    xbars = [S.mean(x[i * m:(i + 1) * m]) for i in range(k)]
    ranges = [max(x[i * m:(i + 1) * m]) - min(x[i * m:(i + 1) * m]) for i in range(k)]
    xbar_bar = S.mean(xbars)
    r_bar = S.mean(ranges)
    sig_within = r_bar / d2(m) if r_bar > 0 else S.sd(x)
    sig_xbar = sig_within / math.sqrt(m)
    d3_v, d4_v = max(0.0, 1.0 - 3.0 * d3(m) / d2(m)), 1.0 + 3.0 * d3(m) / d2(m)
    return {
        "kind": f"Xbar-R (n={m})",
        "top_y": xbars,
        "top_cl": xbar_bar,
        "top_sig": sig_xbar,
        "top_lcl": xbar_bar - 3.0 * sig_xbar,
        "top_ucl": xbar_bar + 3.0 * sig_xbar,
        "bot_y": ranges,
        "bot_cl": r_bar,
        "bot_lcl": d3_v * r_bar,
        "bot_ucl": d4_v * r_bar,
        "sigma_indiv": sig_within,
    }


def _before_after_spc(ws: Worksheet, p: Params) -> list:
    s1_name, x1, s2_name, x2 = _extract_before_after(ws, p)
    m = max(1, int(p.subgroup))
    min_obs = 3 if m <= 1 else 2 * m
    need(len(x1) >= min_obs and len(x2) >= min_obs, f"Each stage requires at least {min_obs} numeric observations.")

    st1 = _stage_spc_series(x1, m)
    st2 = _stage_spc_series(x2, m)
    tests_to_run = list(range(1, 9)) if p.flag2 else [1]
    fl1 = special_causes(st1["top_y"], st1["top_cl"], st1["top_sig"], tests_to_run)
    fl2 = special_causes(st2["top_y"], st2["top_cl"], st2["top_sig"], tests_to_run)
    ooc1 = sum(1 for f in fl1 if f)
    ooc2 = sum(1 for f in fl2 if f)

    alpha = 1.0 - p.conf / 100.0
    diff, t_stat, t_p, sd_pct, f_p = _welch_and_f(x1, x2)
    sig1 = st1.get("sigma_indiv", st1["top_sig"])
    sig2 = st2.get("sigma_indiv", st2["top_sig"])
    sig_within_pct = 100.0 * (sig2 - sig1) / sig1 if sig1 > 0 else 0.0

    chart_label = "I-MR" if m <= 1 else f"Xbar-R (Subgroup {m})"
    out = [
        Heading(f"Before/After Control Charts ({chart_label}): {s1_name} → {s2_name}"),
        Stats([
            ("Chart", chart_label),
            ("Before CL", f4(st1["top_cl"])),
            ("After CL", f4(st2["top_cl"])),
            ("Mean Shift p", fp(t_p)),
            ("Within σ Change", f"{sig_within_pct:+.1f}%"),
            ("After OOC Pts", str(ooc2)),
        ]),
    ]

    stage_rows = [
        [f"Before ({s1_name})", str(len(st1["top_y"])), f4(st1["top_cl"]), f4(sig1), f4(st1["top_lcl"]), f4(st1["top_ucl"]), str(ooc1)],
        [f"After ({s2_name})", str(len(st2["top_y"])), f4(st2["top_cl"]), f4(sig2), f4(st2["top_lcl"]), f4(st2["top_ucl"]), str(ooc2)],
    ]
    out.append(table(["Stage", "Points", "Center Line", "Within σ", "LCL", "UCL", "OOC Points"], stage_rows))

    # Plot 1: Staged Top Chart (Individuals or Xbar) with Stepped Control Limits
    k1, k2 = len(st1["top_y"]), len(st2["top_y"])
    top_title = ("Individuals (I) Chart" if m <= 1 else "Sample Mean (Xbar) Chart") + f": {s1_name} vs {s2_name}"
    p_top = PlotSpec(top_title, "Observation" if m <= 1 else "Subgroup", "Individual Value" if m <= 1 else "Subgroup Mean")
    pts_b = [[float(i + 1), st1["top_y"][i]] for i in range(k1)]
    pts_a = [[float(k1 + i + 1), st2["top_y"][i]] for i in range(k2)]

    # Stepped UCL / CL / LCL
    p_top.items.append(Line("UCL", [[1.0, st1["top_ucl"]], [float(k1), st1["top_ucl"]]], DANGER, True, 1.5))
    p_top.items.append(Line("UCL (After)", [[float(k1 + 1), st2["top_ucl"]], [float(k1 + k2), st2["top_ucl"]]], DANGER, True, 1.5))
    p_top.items.append(Line("CL", [[1.0, st1["top_cl"]], [float(k1), st1["top_cl"]]], GOOD, False, 1.6))
    p_top.items.append(Line("CL (After)", [[float(k1 + 1), st2["top_cl"]], [float(k1 + k2), st2["top_cl"]]], GOOD, False, 1.6))
    p_top.items.append(Line("LCL", [[1.0, st1["top_lcl"]], [float(k1), st1["top_lcl"]]], DANGER, True, 1.5))
    p_top.items.append(Line("LCL (After)", [[float(k1 + 1), st2["top_lcl"]], [float(k1 + k2), st2["top_lcl"]]], DANGER, True, 1.5))
    p_top.items.append(VLine("Stage Change", k1 + 0.5, WARN, True))

    p_top.items.append(Line(f"Before ({s1_name})", pts_b, series(0), False, 1.8))
    p_top.items.append(Points("Before", pts_b, series(0), 3.5))
    p_top.items.append(Line(f"After ({s2_name})", pts_a, series(1), False, 1.8))
    p_top.items.append(Points("After", pts_a, series(1), 3.5))

    bad_pts = (
        [[float(i + 1), st1["top_y"][i]] for i in range(k1) if fl1[i]]
        + [[float(k1 + i + 1), st2["top_y"][i]] for i in range(k2) if fl2[i]]
    )
    if bad_pts:
        p_top.items.append(Points("Special Cause", bad_pts, DANGER, 5.2))
    p_top.legend = True
    p_top.height = 300.0
    out.append(p_top)

    # Plot 2: Staged Variation Chart (Moving Range or R Chart)
    b1, b2 = len(st1["bot_y"]), len(st2["bot_y"])
    if b1 >= 1 and b2 >= 1:
        bot_title = ("Moving Range (MR) Chart" if m <= 1 else "Subgroup Range (R) Chart") + f": {s1_name} vs {s2_name}"
        p_bot = PlotSpec(bot_title, "Index", "Moving Range" if m <= 1 else "Subgroup Range")
        off1 = 2 if m <= 1 else 1
        off2 = (k1 + 2) if m <= 1 else (k1 + 1)
        bpts1 = [[float(off1 + i), st1["bot_y"][i]] for i in range(b1)]
        bpts2 = [[float(off2 + i), st2["bot_y"][i]] for i in range(b2)]
        p_bot.items.append(Line("UCL", [[bpts1[0][0], st1["bot_ucl"]], [bpts1[-1][0], st1["bot_ucl"]]], DANGER, True, 1.5))
        p_bot.items.append(Line("UCL (After)", [[bpts2[0][0], st2["bot_ucl"]], [bpts2[-1][0], st2["bot_ucl"]]], DANGER, True, 1.5))
        p_bot.items.append(Line("CL", [[bpts1[0][0], st1["bot_cl"]], [bpts1[-1][0], st1["bot_cl"]]], GOOD, False, 1.6))
        p_bot.items.append(Line("CL (After)", [[bpts2[0][0], st2["bot_cl"]], [bpts2[-1][0], st2["bot_cl"]]], GOOD, False, 1.6))
        p_bot.items.append(Line("LCL", [[bpts1[0][0], st1["bot_lcl"]], [bpts1[-1][0], st1["bot_lcl"]]], DANGER, True, 1.4))
        p_bot.items.append(Line("LCL (After)", [[bpts2[0][0], st2["bot_lcl"]], [bpts2[-1][0], st2["bot_lcl"]]], DANGER, True, 1.4))
        p_bot.items.append(VLine("Stage Change", k1 + 0.5, WARN, True))
        p_bot.items.append(Line(f"Before ({s1_name})", bpts1, series(0), False, 1.7))
        p_bot.items.append(Points("Before", bpts1, series(0), 3.3))
        p_bot.items.append(Line(f"After ({s2_name})", bpts2, series(1), False, 1.7))
        p_bot.items.append(Points("After", bpts2, series(1), 3.3))
        bad_bot = (
            [[bpts1[i][0], st1["bot_y"][i]] for i in range(b1) if st1["bot_y"][i] > st1["bot_ucl"] or st1["bot_y"][i] < st1["bot_lcl"]]
            + [[bpts2[i][0], st2["bot_y"][i]] for i in range(b2) if st2["bot_y"][i] > st2["bot_ucl"] or st2["bot_y"][i] < st2["bot_lcl"]]
        )
        if bad_bot:
            p_bot.items.append(Points("Above UCL", bad_bot, DANGER, 5.0))
        p_bot.height = 250.0
        out.append(p_bot)

    # Assistant Diagnostic Report Card
    rc_rows = [
        [
            "After-Stage Stability",
            "STABLE" if ooc2 == 0 else "OUT OF CONTROL",
            f"After stage has {ooc2} special-cause point(s) out of {k2} (Before had {ooc1} / {k1}).",
        ],
        [
            "Process Mean Change",
            "CHANGED" if t_p < alpha else "NO SHIFT",
            f"Center line moved from {f4(st1['top_cl'])} to {f4(st2['top_cl'])} (Δ = {diff:+.4g}, Welch t = {f4(t_stat)}, p = {fp(t_p)}).",
        ],
        [
            "Process Variation Change",
            "REDUCED" if (sd_pct < 0 and f_p < alpha) else ("INCREASED" if (sd_pct > 0 and f_p < alpha) else "UNCHANGED"),
            f"Overall StDev changed by {sd_pct:+.1f}% (F-test p = {fp(f_p)}); Within σ changed by {sig_within_pct:+.1f}%.",
        ],
    ]
    out.append(Heading("Assistant Report Card"))
    out.append(table(["Diagnostic Check", "Status", "Engineering Summary"], rc_rows))
    return out
