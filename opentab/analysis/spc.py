"""Quality tools: run chart, control charts, capability, Pareto."""
from __future__ import annotations

import math

from .. import stats as S
from ..output import (DANGER, GOOD, MUTED, WARN, Bars, Heading, HLine, Line, Note, PlotSpec, Points, Stats, TextItem,
                      VLine, series, table)
from .common import AnalysisError, K, Params, f4, first, fp, names, need
from .graphs import hist_plot, nice_bins

D2 = [1.128, 1.693, 2.059, 2.326, 2.534, 2.704, 2.847, 2.970, 3.078, 3.173, 3.258, 3.336, 3.407, 3.472, 3.532, 3.588,
      3.640, 3.689, 3.735, 3.778, 3.819, 3.858, 3.895, 3.931]
D3 = [0.853, 0.888, 0.880, 0.864, 0.848, 0.833, 0.820, 0.808, 0.797, 0.787, 0.778, 0.770, 0.763, 0.756, 0.750, 0.744,
      0.739, 0.734, 0.729, 0.724, 0.720, 0.716, 0.712, 0.708]

TEST_NOTE = (
    "Minitab Special-Cause Tests — 1: >3σ; 2: 9 same side; 3: 6 trending; 4: 14 alternating; "
    "5: 2/3 >2σ; 6: 4/5 >1σ; 7: 15 within 1σ; 8: 8 >1σ either side."
)


def d2(n): return D2[min(max(n, 2), 25) - 2]
def d3(n): return D3[min(max(n, 2), 25) - 2]
def c4(n): return math.sqrt(2.0 / (n - 1.0)) * math.exp(S.ln_gamma(n / 2.0) - S.ln_gamma((n - 1.0) / 2.0))


def special_causes(x, cl, sigma, tests):
    """All 8 Minitab / Nelson special-cause tests. Returns per-point lists of failed test numbers."""
    n = len(x)
    flags = [[] for _ in range(n)]
    if not (sigma > 0):
        return flags
    for t in tests:
        if t == 1:  # 1 point > 3 sigma
            for i in range(n):
                if math.isfinite(x[i]) and abs(x[i] - cl) > 3 * sigma:
                    flags[i].append(1)
        elif t == 2:  # 9 in a row on same side of CL
            run, side = 0, 0.0
            for i in range(n):
                if not math.isfinite(x[i]) or x[i] == cl:
                    run, side = 0, 0.0
                    continue
                sg = math.copysign(1.0, x[i] - cl)
                if sg == side:
                    run += 1
                else:
                    run, side = 1, sg
                if run >= 9:
                    flags[i].append(2)
        elif t == 3:  # 6 points in a row steadily increasing or decreasing
            for i in range(5, n):
                w = x[i - 5:i + 1]
                if all(math.isfinite(v) for v in w) and (
                    all(b > a for a, b in zip(w, w[1:])) or all(b < a for a, b in zip(w, w[1:]))
                ):
                    flags[i].append(3)
        elif t == 4:  # 14 points in a row alternating up and down
            for i in range(13, n):
                w = x[i - 13:i + 1]
                if not all(math.isfinite(v) for v in w):
                    continue
                diffs = [b - a for a, b in zip(w, w[1:])]
                if all(d != 0 for d in diffs) and all(a * b < 0 for a, b in zip(diffs, diffs[1:])):
                    flags[i].append(4)
        elif t == 5:  # 2 out of 3 > 2 sigma (same side)
            for i in range(2, n):
                w = x[i - 2:i + 1]
                if not all(math.isfinite(v) for v in w):
                    continue
                up = sum(1 for v in w if v - cl > 2 * sigma)
                dn = sum(1 for v in w if cl - v > 2 * sigma)
                if (up >= 2 and x[i] - cl > 2 * sigma) or (dn >= 2 and cl - x[i] > 2 * sigma):
                    flags[i].append(5)
        elif t == 6:  # 4 out of 5 > 1 sigma (same side)
            for i in range(4, n):
                w = x[i - 4:i + 1]
                if not all(math.isfinite(v) for v in w):
                    continue
                up = sum(1 for v in w if v - cl > sigma)
                dn = sum(1 for v in w if cl - v > sigma)
                if (up >= 4 and x[i] - cl > sigma) or (dn >= 4 and cl - x[i] > sigma):
                    flags[i].append(6)
        elif t == 7:  # 15 in a row within 1 sigma (either side)
            for i in range(14, n):
                w = x[i - 14:i + 1]
                if all(math.isfinite(v) and abs(v - cl) < sigma for v in w):
                    flags[i].append(7)
        elif t == 8:  # 8 in a row > 1 sigma from CL (either side)
            for i in range(7, n):
                w = x[i - 7:i + 1]
                if all(math.isfinite(v) and abs(v - cl) > sigma for v in w):
                    flags[i].append(8)
    return flags


def control_plot(title, ylabel, xs, cl, lcl, ucl, flags, xlabel) -> PlotSpec:
    idx = [i + 1.0 for i in range(len(xs))]
    sp = PlotSpec(title, xlabel, ylabel)
    sp.items.append(Line("", [[a, b] for a, b in zip(idx, xs)], series(0), False, 1.8))
    ok = [[a, b] for a, b, f in zip(idx, xs, flags) if not f]
    bad = [[a, b] for a, b, f in zip(idx, xs, flags) if f]
    sp.items.append(Points("In control", ok, series(0), 3.5))
    if bad:
        sp.items.append(Points("Out of control", bad, DANGER, 5.5))
    n = len(xs)

    def lim(v):  # step line for variable limits
        pts = []
        for i in range(n):
            y = v[min(i, len(v) - 1)]
            pts += [[i + 0.5, y], [i + 1.5, y]]
        return pts

    sp.items.append(Line(f"UCL = {f4(ucl[-1])}", lim(ucl), DANGER, True, 1.8))
    sp.items.append(Line(f"CL = {f4(cl)}", [[0.5, cl], [n + 0.5, cl]], GOOD, False, 1.8))
    sp.items.append(Line(f"LCL = {f4(lcl[-1])}", lim(lcl), DANGER, True, 1.8))
    sp.legend = True
    sp.height = 300.0
    return sp


def flag_table(flags, what):
    rows = [[i + 1, ", ".join(str(t) for t in f)] for i, f in enumerate(flags) if f]
    return table([what, "Failed test(s)"], rows) if rows else None


def subgroups(ws, p):
    need(bool(p.a), "Select the observation column(s).")
    if len(p.a) > 1:
        cols = [ws.num_opt(c) for c in p.a]
        n = max(len(c) for c in cols)
        groups = [[c[r] for c in cols if r < len(c) and c[r] is not None] for r in range(n)]
        return [g for g in groups if len(g) >= 2]
    x = ws.nums(p.a[0])
    m = max(p.subgroup, 2)
    need(len(x) >= 2 * m, f"Need at least {2 * m} observations for subgroups of size {m}.")
    return [x[i:i + m] for i in range(0, len(x) - m + 1, m)]


def run(kind, ws, p):
    out = []
    if kind == K.RunChart:
        c = first(p.a, "Variable")
        x = ws.nums(c)
        need(len(x) >= 8, "Need at least 8 observations.")
        med = S.median(x)
        nm = ws.col_label(c)
        signs = [1 if v > med else -1 for v in x if v != med]
        runs = 1 + sum(1 for a, b in zip(signs, signs[1:]) if a != b)
        n1, n2 = float(signs.count(1)), float(signs.count(-1))
        nn = n1 + n2
        need(n1 > 0 and n2 > 0, "All observations are on one side of the median.")
        er = 2 * n1 * n2 / nn + 1
        vr = 2 * n1 * n2 * (2 * n1 * n2 - nn) / (nn * nn * (nn - 1))
        z = (runs - er) / math.sqrt(vr)
        ud = [1 if b > a else -1 for a, b in zip(x, x[1:]) if a != b]
        udruns = 1 + sum(1 for a, b in zip(ud, ud[1:]) if a != b)
        nu = float(len(ud))
        eu = (2 * nu - 1) / 3
        vu = (16 * nu - 29) / 90
        zu = (udruns - eu) / math.sqrt(vu) if vu > 0 else math.nan
        out.append(Heading(f"Run Chart of {nm}"))
        out.append(table(["Test", "Observed runs", "Expected runs", "P-value (clustering)", "P-value (mixtures)"], [
            ["Runs about median", runs, f"{er:.2f}", fp(S.norm_cdf(z)), fp(1 - S.norm_cdf(z))],
            ["Runs up and down", udruns, f"{eu:.2f}", fp(S.norm_cdf(zu)), fp(1 - S.norm_cdf(zu))]]))
        pts = [[i + 1.0, v] for i, v in enumerate(x)]
        sp = PlotSpec(f"Run Chart of {nm}", "Observation", nm,
                      [Line("", pts, series(0), False, 1.8), Points("", pts, series(0), 3.5), HLine(f"Median = {f4(med)}", med, GOOD, True)])
        sp.legend = True
        sp.height = 300.0
        out.append(sp)

    elif kind == K.IMR:
        c = first(p.a, "Variable")
        x = ws.nums(c)
        need(len(x) >= 5, "Need at least 5 observations.")
        nm = ws.col_label(c)
        mr = [abs(b - a) for a, b in zip(x, x[1:])]
        xbar, mrbar = S.mean(x), S.mean(mr)
        sigma = mrbar / 1.128
        ucl, lcl = xbar + 3 * sigma, xbar - 3 * sigma
        flags = special_causes(x, xbar, sigma, [1, 2, 3, 4, 5, 6, 7, 8] if p.flag2 else [1])
        mr_ucl = mrbar * (1 + 3 * d3(2) / d2(2))
        mflags = [[1] if v > mr_ucl else [] for v in mr]
        out.append(Heading(f"I-MR Chart of {nm}"))
        out.append(Stats([("Mean (CL)", f4(xbar)), ("UCL", f4(ucl)), ("LCL", f4(lcl)), ("Avg moving range", f4(mrbar)),
                          ("Estimated σ (MR̄/1.128)", f4(sigma))]))
        out.append(control_plot(f"I Chart of {nm}", "Individual value", x, xbar, [lcl], [ucl], flags, "Observation"))
        out.append(control_plot(f"MR Chart of {nm}", "Moving range", mr, mrbar, [0.0], [mr_ucl], mflags, "Observation"))
        t = flag_table(flags, "Observation")
        if t:
            out.append(Note(TEST_NOTE))
            out.append(t)
        else:
            out.append(Note("✓ No special-cause signals found on the I chart."))

    elif kind in (K.XbarR, K.XbarS):
        groups = subgroups(ws, p)
        need(len(groups) >= 2, "Need at least two subgroups.")
        nn = min(len(groups[0]), max(len(g) for g in groups))
        means = [S.mean(g) for g in groups]
        ranges = [max(g) - min(g) for g in groups]
        sds = [S.sd(g) for g in groups]
        xbb = S.mean(means)
        nm = ", ".join(names(ws, p.a))
        if kind == K.XbarR:
            rbar = S.mean(ranges)
            sigma_hat = rbar / d2(nn)
            k = 3 / (d2(nn) * math.sqrt(nn))
            lcl_x, ucl_x, disp, dcl = xbb - k * rbar, xbb + k * rbar, ranges, rbar
            dl, du, dname = max(rbar * (1 - 3 * d3(nn) / d2(nn)), 0.0), rbar * (1 + 3 * d3(nn) / d2(nn)), "R"
        else:
            sbar = S.mean(sds)
            sigma_hat = sbar / c4(nn)
            k = 3 / (c4(nn) * math.sqrt(nn))
            w = 3 * math.sqrt(1 - c4(nn) ** 2) / c4(nn)
            lcl_x, ucl_x, disp, dcl = xbb - k * sbar, xbb + k * sbar, sds, sbar
            dl, du, dname = max(sbar * (1 - w), 0.0), sbar * (1 + w), "S"
        flags = special_causes(means, xbb, sigma_hat / math.sqrt(nn), [1, 2, 3, 4, 5, 6, 7, 8] if p.flag2 else [1])
        dflags = [[1] if v > du or v < dl else [] for v in disp]
        out.append(Heading(f"Xbar-{dname} Chart of {nm}"))
        out.append(Stats([("Subgroup size", str(nn)), ("Subgroups", str(len(groups))), ("Grand mean", f4(xbb)), ("Xbar UCL", f4(ucl_x)),
                          ("Xbar LCL", f4(lcl_x)), (f"{dname}bar", f4(dcl)), ("Estimated σ", f4(sigma_hat))]))
        out.append(control_plot(f"Xbar Chart of {nm}", "Sample mean", means, xbb, [lcl_x], [ucl_x], flags, "Subgroup"))
        out.append(control_plot(f"{dname} Chart of {nm}", "Sample range" if kind == K.XbarR else "Sample StDev", disp, dcl, [dl], [du], dflags, "Subgroup"))
        t = flag_table(flags, "Subgroup")
        out.append(t if t else Note("✓ No special-cause signals found on the Xbar chart."))

    elif kind == K.PChart:
        d = ws.num_opt(first(p.a, "Number of defectives"))
        sizes = ws.num_opt(p.b[0]) if p.b else [float(p.subgroup)] * len(d)
        pairs = [(a, b) for a, b in zip(d, sizes) if a is not None and b is not None]
        need(len(pairs) >= 2, "Need at least two subgroups.")
        need(all(n > 0 and 0 <= x <= n for x, n in pairs), "Defectives must be between 0 and the subgroup size.")
        pbar = sum(a for a, _ in pairs) / sum(b for _, b in pairs)
        ps = [x / n for x, n in pairs]
        ucl = [min(pbar + 3 * math.sqrt(pbar * (1 - pbar) / n), 1.0) for _, n in pairs]
        lcl = [max(pbar - 3 * math.sqrt(pbar * (1 - pbar) / n), 0.0) for _, n in pairs]
        flags = [[1] if v > ucl[i] or v < lcl[i] else [] for i, v in enumerate(ps)]
        out.append(Heading("P Chart"))
        out.append(Stats([("Average proportion (p̄)", f4(pbar)), ("Subgroups", str(len(ps)))]))
        out.append(control_plot("P Chart", "Proportion", ps, pbar, lcl, ucl, flags, "Sample"))
        t = flag_table(flags, "Sample")
        if t:
            out.append(t)

    elif kind == K.CChart:
        x = ws.nums(first(p.a, "Number of defects"))
        need(len(x) >= 2, "Need at least two observations.")
        cbar = S.mean(x)
        ucl, lcl = cbar + 3 * math.sqrt(cbar), max(cbar - 3 * math.sqrt(cbar), 0.0)
        flags = special_causes(x, cbar, math.sqrt(cbar), [1, 2, 3])
        out.append(Heading("C Chart"))
        out.append(Stats([("Mean defects (c̄)", f4(cbar)), ("UCL", f4(ucl)), ("LCL", f4(lcl))]))
        out.append(control_plot("C Chart", "Sample count", x, cbar, [lcl], [ucl], flags, "Sample"))
        t = flag_table(flags, "Sample")
        if t:
            out.append(t)

    elif kind == K.Capability:
        c = first(p.a, "Variable")
        x = ws.nums(c)
        need(len(x) >= 10, "Need at least 10 observations.")
        lsl, usl = Params.lim(p.lsl), Params.lim(p.usl)
        need(lsl is not None or usl is not None, "Enter at least one specification limit (LSL or USL).")
        if lsl is not None and usl is not None:
            need(lsl < usl, "LSL must be smaller than USL.")
        m, so = S.mean(x), S.sd(x)
        n = len(x)
        if p.subgroup <= 1:
            sw = S.mean([abs(b - a) for a, b in zip(x, x[1:])]) / 1.128
        else:
            sg = min(p.subgroup, 25)
            gs = [x[i:i + sg] for i in range(0, n - sg + 1, sg)]
            need(len(gs) >= 2, "Not enough data for the chosen subgroup size.")
            sw = math.sqrt(sum(S.var(g) for g in gs) / len(gs))  # pooled within-subgroup sigma
        need(sw > 0 and so > 0, "The data have no variation; capability is undefined.")
        nm = ws.col_label(c)

        def idx(sig):
            cpu = (usl - m) / (3 * sig) if usl is not None else None
            cpl = (m - lsl) / (3 * sig) if lsl is not None else None
            cp = (usl - lsl) / (6 * sig) if lsl is not None and usl is not None else None
            vals = [v for v in (cpu, cpl) if v is not None]
            return cp, cpu, cpl, (min(vals) if vals else None)

        cp, cpu, cpl, cpk = idx(sw)
        pp, ppu, ppl, ppk = idx(so)
        o = lambda v: "*" if v is None else f4(v)
        tgt = Params.lim(p.target)
        out.append(Heading(f"Process Capability of {nm}"))
        out.append(table(["Process data", ""], [["LSL", o(lsl)], ["Target", o(tgt)], ["USL", o(usl)], ["Sample mean", f4(m)],
                                                ["Sample N", n], ["StDev (within)", f4(sw)], ["StDev (overall)", f4(so)]]))
        out.append(table(["Index", "Potential (within)", "Overall"], [["Cp / Pp", o(cp), o(pp)], ["CPU / PPU", o(cpu), o(ppu)],
                                                                     ["CPL / PPL", o(cpl), o(ppl)], ["Cpk / Ppk", o(cpk), o(ppk)]]))
        obs_lo = 1e6 * sum(1 for v in x if v < lsl) / n if lsl is not None else None
        obs_hi = 1e6 * sum(1 for v in x if v > usl) / n if usl is not None else None

        def exp(sig):
            return (1e6 * S.norm_cdf((lsl - m) / sig) if lsl is not None else None,
                    1e6 * (1 - S.norm_cdf((usl - m) / sig)) if usl is not None else None)

        ew_lo, ew_hi = exp(sw)
        eo_lo, eo_hi = exp(so)
        tot = lambda a, b: (a or 0.0) + (b or 0.0)
        pm = lambda v: "*" if v is None else f"{v:.2f}"
        out.append(table(["PPM", "Observed", "Expected within", "Expected overall"], [
            ["< LSL", pm(obs_lo), pm(ew_lo), pm(eo_lo)], ["> USL", pm(obs_hi), pm(ew_hi), pm(eo_hi)],
            ["Total", pm(tot(obs_lo, obs_hi)), pm(tot(ew_lo, ew_hi)), pm(tot(eo_lo, eo_hi))]]))
        if cpk is not None:
            verdict = ("excellent — capable process" if cpk >= 1.67 else "capable process" if cpk >= 1.33
                       else "marginally capable — improvement recommended" if cpk >= 1.0 else "not capable — the process produces defects")
            out.append(Note(f"Cpk = {cpk:.3f}: {verdict}"))
        h = hist_plot(f"Process Capability of {nm}", nm, x, p.bins, False, 0)
        start, step, nb = nice_bins(x, p.bins)
        lo = min(start, lsl if lsl is not None else math.inf)
        hi = max(start + nb * step, usl if usl is not None else -math.inf)
        curve = lambda sig: [[lo + (hi - lo) * i / 160, S.norm_pdf((lo + (hi - lo) * i / 160 - m) / sig) / sig * n * step] for i in range(161)]
        h.items.append(Line("Overall", curve(so), MUTED, True, 2.0))
        h.items.append(Line("Within", curve(sw), DANGER, False, 2.5))
        if lsl is not None:
            h.items.append(VLine("LSL", lsl, WARN, False))
        if usl is not None:
            h.items.append(VLine("USL", usl, WARN, False))
        if tgt is not None:
            h.items.append(VLine("Target", tgt, GOOD, True))
        h.legend = True
        h.height = 380.0
        out.append(h)

    elif kind == K.Pareto:
        c = first(p.a, "Categories")
        cats = ws.cats(c)
        vals = ws.num_opt(p.b[0]) if p.b else None
        order = []
        for x in cats:
            if x is not None and x not in order:
                order.append(x)
        totals = []
        for l in order:
            t = 0.0
            for r, cc in enumerate(cats):
                if cc == l:
                    t += ((vals[r] if r < len(vals) and vals[r] is not None else 0.0) if vals is not None else 1.0)
            totals.append((l, t))
        totals.sort(key=lambda t: -t[1])
        tot = sum(t for _, t in totals)
        need(tot > 0, "Total count is zero.")
        cum = 0.0
        rows = []
        sp = PlotSpec(f"Pareto Chart of {ws.col_label(c)}", ws.col_label(c), "Count")
        cum_pts = []
        for i, (l, v) in enumerate(totals):
            cum += v
            rows.append([l, f4(v), f"{100 * v / tot:.1f}", f"{100 * cum / tot:.1f}"])
            sp.items.append(Bars(l, [(i + 1.0, v, 0.7)], series(0)))
            sp.x_ticks.append((i + 1.0, l))
            cum_pts.append([i + 1.0, cum])
            sp.items.append(TextItem(i + 1.0, cum, f"{100 * cum / tot:.0f}%", MUTED))
        sp.items.append(Line("Cumulative (count)", cum_pts, DANGER, False, 2.5))
        sp.items.append(Points("Cumulative (count)", cum_pts, DANGER, 4.0))
        sp.pareto_total = tot
        sp.height = 380.0
        out.append(Heading("Pareto Analysis"))
        out.append(table(["Category", "Count", "Percent", "Cumulative %"], rows))
        out.append(sp)
    else:
        raise AnalysisError("Unsupported")
    return out
