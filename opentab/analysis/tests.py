"""Basic statistics, hypothesis tests and non-parametric tests."""
from __future__ import annotations

import math

from .. import stats as S
from ..output import DANGER, GOOD, Heading, Note, Points, PlotSpec, Stats, Text, VLine, series, table
from .common import (AnalysisError, K, alt_sym, ci_str, ci_title, f4, fa, first, fmt_num, fp, group_data, level_sort,
                     names, need, opt, t_inference)
from .graphs import box_plot, hist_plot, normal_prob_plot


def hypothesis_block(h0, h1, alpha):
    return Text(f"Null hypothesis       {h0}\nAlternative hypothesis  {h1}\nSignificance level      α = {fa(alpha)}")


def _z_p(z, alt):
    if alt == "two":
        return 2.0 * S.norm_cdf(-abs(z))
    if alt == "less":
        return S.norm_cdf(z)
    return 1.0 - S.norm_cdf(z)


def _rank_p(w, mu, var, alt):
    """Normal approximation with continuity correction."""
    sd = math.sqrt(var)
    if alt == "two":
        return min(2.0 * S.norm_cdf(-max(abs(w - mu) - 0.5, 0.0) / sd), 1.0)
    if alt == "less":
        return S.norm_cdf((w - mu + 0.5) / sd)
    return 1.0 - S.norm_cdf((w - mu - 0.5) / sd)


def run(kind, ws, p):
    out = []
    alpha = 1.0 - p.conf / 100.0
    pc = fmt_num(p.conf)

    if kind == K.Descriptive:
        need(bool(p.a), "Select at least one variable.")
        jobs = []
        used = ws.used_rows()
        miss = {}
        for c in p.a:
            nm = ws.col_label(c)
            if p.c is not None:
                y_opt = ws.num_opt(c)
                f_cat = ws.cats(p.c)
                for lvl, v in group_data(ws, c, p.c):
                    n_miss_lvl = sum(1 for yy, ff in zip(y_opt, f_cat) if yy is None and ff == lvl)
                    jobs.append((f"{nm} [{ws.col_label(p.c)}={lvl}]", v, n_miss_lvl))
            else:
                v = ws.nums(c)
                jobs.append((nm, v, used - len(v)))
        r1, r2 = [], []
        for nm, v, nmiss in jobs:
            if not v:
                continue
            d = S.describe(v)
            r1.append([nm, d.n, nmiss or 0, f4(d.mean), f4(d.sem), f4(d.sd), f4(d.min), f4(d.q1), f4(d.median), f4(d.q3), f4(d.max)])
            r2.append([nm, f4(d.var), f4(d.cv), f4(d.range), f4(d.iqr), f4(d.sum), f4(d.skew), f4(d.kurt)])
        out.append(Heading("Descriptive Statistics"))
        out.append(table(["Variable", "N", "N*", "Mean", "SE Mean", "StDev", "Minimum", "Q1", "Median", "Q3", "Maximum"], r1))
        out.append(table(["Variable", "Variance", "CoefVar", "Range", "IQR", "Sum", "Skewness", "Kurtosis"], r2))
        if p.flag1:
            for nm, v, _ in [j for j in jobs if len(j[1]) > 1][:8]:
                out.append(hist_plot(f"Histogram of {nm}", nm, v, 0, True, 0))

    elif kind == K.Tally:
        need(bool(p.a), "Select at least one variable.")
        for c in p.a:
            cats = ws.cats(c)
            present = [x for x in cats if x is not None]
            n = float(len(present))
            cum = 0.0
            rows = []
            for l in level_sort(present):
                k = float(present.count(l))
                cum += k
                rows.append([l, f4(k), f"{100 * k / n:.2f}", f4(cum), f"{100 * cum / n:.2f}"])
            out.append(Heading(f"Tally for {ws.col_label(c)}"))
            out.append(table([ws.col_label(c), "Count", "Percent", "CumCnt", "CumPct"], rows))

    elif kind == K.OneSampleT:
        need(bool(p.a), "Select at least one column.")
        rows, trows, plots = [], [], []
        for c in p.a:
            x = ws.nums(c)
            nm = ws.col_label(c)
            need(len(x) >= 2, f"“{nm}” needs at least 2 observations.")
            n, m, sdv = float(len(x)), S.mean(x), S.sd(x)
            se = sdv / math.sqrt(n)
            t, pv, lo, hi = t_inference(m, p.mu0, se, n - 1.0, p.conf, p.alt)
            rows.append([nm, len(x), f4(m), f4(sdv), f4(se), ci_str(lo, hi)])
            trows.append([nm, f4(t), fp(pv)])
            h = hist_plot(f"Histogram of {nm}  (H₀ and {pc}% CI for the mean)", nm, x, 0, False, 0)
            h.items.append(VLine(f"H₀: μ = {f4(p.mu0)}", p.mu0, DANGER, True))
            h.items.append(VLine(f"Mean {f4(m)}", m, GOOD, False))
            if math.isfinite(lo):
                h.items.append(VLine("CI", lo, GOOD, True))
            if math.isfinite(hi):
                h.items.append(VLine("CI", hi, GOOD, True))
            h.legend = True
            plots.append(h)
        out.append(Heading("One-Sample T"))
        out.append(hypothesis_block(f"μ = {f4(p.mu0)}", f"μ {alt_sym(p.alt)} {f4(p.mu0)}", alpha))
        out.append(table(["Variable", "N", "Mean", "StDev", "SE Mean", ci_title(p.conf, p.alt)], rows))
        out.append(table(["Variable", "T-Value", "P-Value"], trows))
        out.extend(plots)

    elif kind in (K.TwoSampleT, K.MannWhitney):
        if p.stacked:
            r = first(p.a, "Response")
            g = opt(p.c, "Select the subscripts column.")
            groups = group_data(ws, r, g)
            need(len(groups) == 2, f"The subscripts column must have exactly 2 levels (found {len(groups)}).")
        else:
            a, b = first(p.a, "Sample 1"), first(p.b, "Sample 2")
            groups = [(ws.col_label(a), ws.nums(a)), (ws.col_label(b), ws.nums(b))]
        g1, g2 = groups
        need(len(g1[1]) >= 2 and len(g2[1]) >= 2, "Each sample needs at least 2 observations.")
        n1, n2 = float(len(g1[1])), float(len(g2[1]))
        if kind == K.TwoSampleT:
            m1, m2, s1, s2 = S.mean(g1[1]), S.mean(g2[1]), S.sd(g1[1]), S.sd(g2[1])
            v1, v2 = s1 * s1 / n1, s2 * s2 / n2
            if p.equal_var:
                sp2 = ((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / (n1 + n2 - 2)
                se, df = math.sqrt(sp2) * math.sqrt(1 / n1 + 1 / n2), n1 + n2 - 2
            else:
                se, df = math.sqrt(v1 + v2), (v1 + v2) ** 2 / (v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1))
            t, pv, lo, hi = t_inference(m1 - m2, p.mu0, se, df, p.conf, p.alt)
            out.append(Heading("Two-Sample T"))
            out.append(hypothesis_block(f"μ₁ − μ₂ = {f4(p.mu0)}", f"μ₁ − μ₂ {alt_sym(p.alt)} {f4(p.mu0)}", alpha))
            out.append(Note(f"μ₁: mean of {g1[0]}, μ₂: mean of {g2[0]}.  "
                            + ("Equal variances assumed (pooled)." if p.equal_var else "Equal variances not assumed (Welch).")))
            out.append(table(["Sample", "N", "Mean", "StDev", "SE Mean"], [
                [g1[0], len(g1[1]), f4(m1), f4(s1), f4(s1 / math.sqrt(n1))],
                [g2[0], len(g2[1]), f4(m2), f4(s2), f4(s2 / math.sqrt(n2))]]))
            out.append(table(["Difference", ci_title(p.conf, p.alt), "T-Value", "DF", "P-Value"],
                             [[f4(m1 - m2), ci_str(lo, hi), f4(t), f4(df), fp(pv)]]))
            out.append(box_plot("Boxplot of Samples", "", "Value", groups, True))
        else:
            allv = g1[1] + g2[1]
            rk, ties = S.ranks(allv)
            w = sum(rk[:len(g1[1])])
            nn = n1 + n2
            mu = n1 * (nn + 1) / 2
            tie_adj = sum(t ** 3 - t for t in ties)
            var = n1 * n2 / 12 * ((nn + 1) - tie_adj / (nn * (nn - 1)))
            pv = _rank_p(w, mu, var, p.alt)
            diffs = sorted(a - b for a in g1[1] for b in g2[1])
            hl = S.quantile_sorted(diffs, 0.5)
            out.append(Heading("Mann-Whitney Test and CI"))
            out.append(hypothesis_block("η₁ − η₂ = 0", f"η₁ − η₂ {alt_sym(p.alt)} 0", alpha))
            out.append(table(["Sample", "N", "Median"], [[g1[0], len(g1[1]), f4(S.median(g1[1]))], [g2[0], len(g2[1]), f4(S.median(g2[1]))]]))
            out.append(Stats([("Point estimate for η₁ − η₂ (Hodges–Lehmann)", f4(hl)), ("W statistic (rank sum of sample 1)", f4(w)),
                              ("Z (normal approx., tie-adjusted)", f4((w - mu) / math.sqrt(var))), ("P-Value", fp(pv))]))
            out.append(box_plot("Boxplot of Samples", "", "Value", groups, False))

    elif kind == K.PairedT:
        a, b = first(p.a, "Sample 1"), first(p.b, "Sample 2")
        xa, xb = ws.num_opt(a), ws.num_opt(b)
        pairs = [(x, y) for x, y in zip(xa, xb) if x is not None and y is not None]
        need(len(pairs) >= 2, "Need at least 2 complete pairs.")
        d = [x - y for x, y in pairs]
        v1, v2 = [x for x, _ in pairs], [y for _, y in pairs]
        n = float(len(d))
        md, sdd = S.mean(d), S.sd(d)
        t, pv, lo, hi = t_inference(md, p.mu0, sdd / math.sqrt(n), n - 1, p.conf, p.alt)
        out.append(Heading("Paired T"))
        out.append(hypothesis_block(f"μ_difference = {f4(p.mu0)}", f"μ_difference {alt_sym(p.alt)} {f4(p.mu0)}", alpha))
        row = lambda nm, v: [nm, len(v), f4(S.mean(v)), f4(S.sd(v)), f4(S.sd(v) / math.sqrt(len(v)))]
        out.append(table(["Sample", "N", "Mean", "StDev", "SE Mean"], [row(ws.col_label(a), v1), row(ws.col_label(b), v2), row("Difference", d)]))
        out.append(table(["Estimate for paired difference", ci_title(p.conf, p.alt), "T-Value", "P-Value"], [[f4(md), ci_str(lo, hi), f4(t), fp(pv)]]))
        h = hist_plot("Histogram of Differences  (H₀ and CI)", "Difference", d, 0, False, 0)
        h.items.append(VLine("H₀", p.mu0, DANGER, True))
        h.items.append(VLine("Mean", md, GOOD, False))
        h.legend = True
        out.append(h)

    elif kind == K.OneProp:
        x, n, p0 = p.events1, p.trials1, p.p0
        need(n >= 1 and 0 <= x <= n and float(x).is_integer() and float(n).is_integer(),
             "Events must be a whole number between 0 and the number of trials.")
        need(0 < p0 < 1, "The hypothesized proportion must be between 0 and 1.")
        phat = x / n
        c = p.conf / 100.0
        if p.alt == "two":
            xl = 0.0 if x == 0 else S.beta_ppf((1 - c) / 2, x, n - x + 1)
            xu = 1.0 if x == n else S.beta_ppf(1 - (1 - c) / 2, x + 1, n - x)
        elif p.alt == "less":
            xl, xu = 0.0, (1.0 if x == n else S.beta_ppf(c, x + 1, n - x))
        else:
            xl, xu = (0.0 if x == 0 else S.beta_ppf(1 - c, x, n - x + 1)), 1.0
        ni = int(n)
        if p.alt == "less":
            pe = S.binom_cdf(x, ni, p0)
        elif p.alt == "greater":
            pe = S.binom_sf_ge(int(x), ni, p0)
        else:
            px = S.binom_pmf(int(x), ni, p0)
            pe = min(sum(q for q in (S.binom_pmf(k, ni, p0) for k in range(ni + 1)) if q <= px * (1 + 1e-7)), 1.0)
        z = (phat - p0) / math.sqrt(p0 * (1 - p0) / n)
        pz = _z_p(z, p.alt)
        sep = math.sqrt(phat * (1 - phat) / n)
        if p.alt == "two":
            zc = S.norm_ppf(1 - (1 - c) / 2)
            nl, nu = max(phat - zc * sep, 0.0), min(phat + zc * sep, 1.0)
        elif p.alt == "less":
            zc = S.norm_ppf(c)
            nl, nu = 0.0, min(phat + zc * sep, 1.0)
        else:
            zc = S.norm_ppf(c)
            nl, nu = max(phat - zc * sep, 0.0), 1.0
        out.append(Heading("Test and CI for One Proportion"))
        out.append(hypothesis_block(f"p = {f4(p0)}", f"p {alt_sym(p.alt)} {f4(p0)}", alpha))
        out.append(table(["X", "N", "Sample p", f"{ci_title(p.conf, p.alt)} (exact)", f"{ci_title(p.conf, p.alt)} (normal)"],
                         [[f4(x), f4(n), f4(phat), ci_str(xl, xu), ci_str(nl, nu)]]))
        out.append(table(["Method", "Z-Value", "P-Value"], [["Normal approximation", f4(z), fp(pz)], ["Exact", "", fp(pe)]]))

    elif kind == K.TwoProp:
        x1, n1, x2, n2 = p.events1, p.trials1, p.events2, p.trials2
        need(n1 >= 1 and n2 >= 1 and 0 <= x1 <= n1 and 0 <= x2 <= n2, "Events must be between 0 and the number of trials.")
        p1, p2 = x1 / n1, x2 / n2
        d = p1 - p2
        c = p.conf / 100.0
        se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        pool = (x1 + x2) / (n1 + n2)
        sep = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
        den = sep if p.mu0 == 0 else se
        need(den > 0, "The proportions are degenerate (all events or no events); the test is undefined.")
        z = (d - p.mu0) / den
        pv = _z_p(z, p.alt)
        if p.alt == "two":
            zc = S.norm_ppf(1 - (1 - c) / 2)
            lo, hi = d - zc * se, d + zc * se
        elif p.alt == "less":
            lo, hi = -math.inf, d + S.norm_ppf(c) * se
        else:
            lo, hi = d - S.norm_ppf(c) * se, math.inf
        out.append(Heading("Test and CI for Two Proportions"))
        out.append(hypothesis_block(f"p₁ − p₂ = {f4(p.mu0)}", f"p₁ − p₂ {alt_sym(p.alt)} {f4(p.mu0)}", alpha))
        out.append(table(["Sample", "X", "N", "Sample p"], [["1", f4(x1), f4(n1), f4(p1)], ["2", f4(x2), f4(n2), f4(p2)]]))
        out.append(table(["Difference", ci_title(p.conf, p.alt), "Z-Value", "P-Value"], [[f4(d), ci_str(lo, hi), f4(z), fp(pv)]]))

    elif kind in (K.Correlation, K.Covariance):
        need(len(p.a) >= 2, "Select at least two columns.")
        cols = [ws.num_opt(c) for c in p.a]
        nm = names(ws, p.a)
        k = len(cols)

        def pair(i, j):
            pr = [(a, b) for a, b in zip(cols[i], cols[j]) if a is not None and b is not None]
            return [a for a, _ in pr], [b for _, b in pr]

        corr = (S.spearman if p.flag1 else S.pearson)
        rows, prow = [], []
        for i in range(k):
            r = [nm[i]]
            for j in range(k):
                x, y = pair(i, j)
                if len(x) < 2:
                    r.append("*")
                    continue
                r.append(f4(corr(x, y) if kind == K.Correlation else S.covariance(x, y)))
            rows.append(r)
        if kind == K.Correlation:
            for i in range(k):
                for j in range(i):
                    x, y = pair(i, j)
                    if len(x) < 3:
                        continue
                    rr = corr(x, y)
                    n = float(len(x))
                    if abs(rr) < 1 and n > 3:
                        z = math.atanh(rr)
                        zc = S.norm_ppf(1 - alpha / 2) / math.sqrt(n - 3)
                        lo, hi = math.tanh(z - zc), math.tanh(z + zc)
                    else:
                        lo, hi = rr, rr
                    prow.append([nm[i], nm[j], f4(rr), ci_str(lo, hi), fp(S.corr_p(rr, len(x))), len(x)])
        out.append(Heading(("Spearman Correlation" if p.flag1 else "Pearson Correlation") if kind == K.Correlation else "Covariance Matrix"))
        out.append(table([""] + nm, rows))
        if prow:
            out.append(table(["Sample 1", "Sample 2", "Correlation", f"{pc}% CI (Fisher z)", "P-Value", "N"], prow))
        if kind == K.Correlation and k == 2:
            x, y = pair(0, 1)
            out.append(PlotSpec(f"{nm[1]} vs {nm[0]}", nm[0], nm[1], [Points("", [[a, b] for a, b in zip(x, y)], series(0), 4.0)]))

    elif kind == K.Normality:
        need(bool(p.a), "Select at least one column.")
        for c in p.a:
            x = ws.nums(c)
            nm = ws.col_label(c)
            need(len(x) >= 7, f"“{nm}” needs at least 7 observations.")
            need(S.sd(x) > 0, f"“{nm}” is constant.")
            a2, pa = S.anderson_darling(x)
            jb, pj = S.jarque_bera(x)
            d = S.describe(x)
            concl = lambda pv: "Not normal" if pv < alpha else "Cannot reject normality"
            out.append(Heading(f"Normality Test: {nm}"))
            out.append(hypothesis_block("Data follow a normal distribution", "Data do not follow a normal distribution", alpha))
            out.append(table(["Test", "Statistic", "P-Value", "Conclusion"], [
                ["Anderson-Darling", f4(a2), fp(pa), concl(pa)], ["Jarque-Bera", f4(jb), fp(pj), concl(pj)]]))
            out.append(Stats([("N", str(d.n)), ("Mean", f4(d.mean)), ("StDev", f4(d.sd)), ("Skewness", f4(d.skew)), ("Kurtosis", f4(d.kurt))]))
            out.append(normal_prob_plot(f"Normal Probability Plot of {nm}", nm, x))

    elif kind == K.ChiSquare:
        if p.flag1:
            need(len(p.a) >= 2, "Select at least two columns of counts.")
            n = ws.used_rows()
            colv = [ws.num_opt(c) for c in p.a]
            obs = [[(cv[r] if r < len(cv) and cv[r] is not None else 0.0) for cv in colv] for r in range(n)]
            labels_r, labels_c = [f"Row {r + 1}" for r in range(n)], names(ws, p.a)
        else:
            a, b = first(p.a, "Rows"), opt(p.c, "Select the Columns variable.")
            ca, cb = ws.cats(a), ws.cats(b)
            la = level_sort([x for x in ca if x is not None])
            lb = level_sort([x for x in cb if x is not None])
            obs = [[float(sum(1 for u, v in zip(ca, cb) if u == x and v == y)) for y in lb] for x in la]
            labels_r, labels_c = la, lb
        r = len(obs)
        c = len(obs[0]) if obs else 0
        need(r >= 2 and c >= 2, "Need at least a 2×2 table.")
        rt = [sum(row) for row in obs]
        ct = [sum(row[j] for row in obs) for j in range(c)]
        tot = sum(rt)
        need(all(v > 0 for v in rt) and all(v > 0 for v in ct), "Every row and column of the table needs a non-zero total.")
        chi = g = 0.0
        low = 0
        rows = []
        for i in range(r):
            row = [labels_r[i]]
            for j in range(c):
                e = rt[i] * ct[j] / tot
                if e < 5:
                    low += 1
                chi += (obs[i][j] - e) ** 2 / e
                if obs[i][j] > 0:
                    g += 2 * obs[i][j] * math.log(obs[i][j] / e)
                row.append(f"{f4(obs[i][j])}  ({e:.2f})")
            row.append(f4(rt[i]))
            rows.append(row)
        rows.append(["Total"] + [f4(v) for v in ct] + [f4(tot)])
        df = float((r - 1) * (c - 1))
        out.append(Heading("Chi-Square Test for Association"))
        out.append(Note("Cell contents: Observed count (Expected count)"))
        out.append(table([""] + labels_c + ["Total"], rows))
        out.append(table(["Test", "Chi-Square", "DF", "P-Value"], [["Pearson", f4(chi), f4(df), fp(S.chi2_sf(chi, df))],
                                                                    ["Likelihood Ratio", f4(g), f4(df), fp(S.chi2_sf(g, df))]]))
        if low:
            out.append(Note(f"⚠ {low} cell(s) have expected counts less than 5; the chi-square approximation may be inaccurate."))
        out.append(Stats([("Cramér's V", f4(math.sqrt(chi / (tot * (min(r, c) - 1)))))]))

    elif kind == K.Variances:
        r, f = first(p.a, "Response"), opt(p.c, "Select the Factor column.")
        groups = group_data(ws, r, f)
        need(len(groups) >= 2, "Need at least two groups.")
        need(all(len(v) >= 2 for _, v in groups), "Every group needs at least 2 observations.")
        k = float(len(groups))
        n = float(sum(len(v) for _, v in groups))
        rows = []
        for g, v in groups:
            sdv = S.sd(v)
            dfv = len(v) - 1.0
            lo = sdv * math.sqrt(dfv / S.chi2_ppf(1 - alpha / 2, dfv))
            hi = sdv * math.sqrt(dfv / S.chi2_ppf(alpha / 2, dfv))
            rows.append([g, len(v), f4(sdv), ci_str(lo, hi)])
        # Levene (median-based; Brown-Forsythe)
        zs = [[abs(x - S.median(v)) for x in v] for _, v in groups]
        zbar = [S.mean(z) for z in zs]
        zall = sum(sum(z) for z in zs) / n
        num = sum(len(z) * (zb - zall) ** 2 for z, zb in zip(zs, zbar)) / (k - 1)
        den = sum(sum((x - zb) ** 2 for x in z) for z, zb in zip(zs, zbar)) / (n - k)
        wl = num / den if den > 0 else math.nan
        pl = S.f_sf(wl, k - 1, n - k)
        # Bartlett
        sp2 = sum((len(v) - 1) * S.var(v) for _, v in groups) / (n - k)
        num_b = (n - k) * math.log(sp2) - sum((len(v) - 1) * math.log(S.var(v)) for _, v in groups)
        cc = 1 + (sum(1 / (len(v) - 1) for _, v in groups) - 1 / (n - k)) / (3 * (k - 1))
        bt = num_b / cc
        out.append(Heading("Test for Equal Variances"))
        out.append(hypothesis_block("All variances are equal", "At least one variance is different", alpha))
        out.append(table(["Level", "N", "StDev", f"{pc}% CI for StDev"], rows))
        trows = [["Bartlett (normal data)", f4(bt), fp(S.chi2_sf(bt, k - 1))], ["Levene (any continuous)", f4(wl), fp(pl)]]
        if len(groups) == 2:
            v1, v2 = S.var(groups[0][1]), S.var(groups[1][1])
            fr = v1 / v2
            d1, d2 = len(groups[0][1]) - 1.0, len(groups[1][1]) - 1.0
            pf = 2 * min(S.f_cdf(fr, d1, d2), S.f_sf(fr, d1, d2))
            trows.append(["F test (variance ratio)", f4(fr), fp(min(pf, 1.0))])
        out.append(table(["Method", "Test Statistic", "P-Value"], trows))
        out.append(box_plot("Boxplot by group", ws.col_label(f), ws.col_label(r), groups, True))

    elif kind == K.KruskalWallis:
        r, f = first(p.a, "Response"), opt(p.c, "Select the Factor column.")
        groups = group_data(ws, r, f)
        need(len(groups) >= 2, "Need at least two groups.")
        allv = [x for _, v in groups for x in v]
        n = float(len(allv))
        rk, ties = S.ranks(allv)
        pos = 0
        h = 0.0
        rows = []
        rbar = (n + 1) / 2
        for g, v in groups:
            rs = rk[pos:pos + len(v)]
            pos += len(v)
            ni = float(len(v))
            avg = S.mean(rs)
            h += ni * (avg - rbar) ** 2
            z = (avg - rbar) / math.sqrt((n + 1) * (n - ni) / (12 * ni)) if n > ni else math.nan
            rows.append([g, len(v), f4(S.median(v)), f4(avg), f4(z)])
        h *= 12 / (n * (n + 1))
        adj = 1 - sum(t ** 3 - t for t in ties) / (n ** 3 - n)
        hadj = h / adj if adj > 0 else math.nan
        df = len(groups) - 1.0
        out.append(Heading("Kruskal-Wallis Test"))
        out.append(hypothesis_block("All medians are equal", "At least one median is different", alpha))
        out.append(table(["Group", "N", "Median", "Ave Rank", "Z-Value"], rows))
        out.append(table(["Method", "DF", "H", "P-Value"], [["Not adjusted for ties", f4(df), f4(h), fp(S.chi2_sf(h, df))],
                                                           ["Adjusted for ties", f4(df), f4(hadj), fp(S.chi2_sf(hadj, df))]]))
        out.append(box_plot("Boxplot by group", ws.col_label(f), ws.col_label(r), groups, False))

    elif kind == K.Wilcoxon:
        need(bool(p.a), "Select at least one column.")
        out.append(Heading("Wilcoxon Signed Rank Test"))
        out.append(hypothesis_block(f"median = {f4(p.mu0)}", f"median {alt_sym(p.alt)} {f4(p.mu0)}", alpha))
        rows = []
        for c in p.a:
            x = ws.nums(c)
            d = [v - p.mu0 for v in x if v - p.mu0 != 0]
            need(len(d) >= 5, f"“{ws.col_label(c)}” needs at least 5 non-zero differences.")
            rk, ties = S.ranks([abs(v) for v in d])
            wp = sum(r for r, v in zip(rk, d) if v > 0)
            n = float(len(d))
            mu = n * (n + 1) / 4
            var = n * (n + 1) * (2 * n + 1) / 24 - sum(t ** 3 - t for t in ties) / 48
            pv = _rank_p(wp, mu, var, p.alt)
            walsh = [(x[i] + x[j]) / 2 for i in range(len(x)) for j in range(i, len(x))]
            rows.append([ws.col_label(c), len(x), len(d), f4(wp), fp(pv), f4(S.median(walsh))])
        out.append(table(["Variable", "N", "N for Test", "Wilcoxon Statistic", "P-Value", "Estimated Median"], rows))
    else:
        raise AnalysisError("Unsupported")
    return out
