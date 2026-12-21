"""Graph gallery: scatter, line, histogram, box / individual-value / interval, probability, bar, pie, matrix, time series."""
from __future__ import annotations

import math
import weakref

from .. import stats as S
from ..output import (DANGER, MUTED, WARN, Bars, Boxes, Line, PlotSpec, Points, StackBars, reference_values, series)
from .common import (AnalysisError, K, f4, first, fmt_num, has_groups, level_sort, names, need)


def nice_bins(data, k: int = 0):
    """'Nice' histogram binning. Returns (start, step, count)."""
    mn, mx = min(data), max(data)
    if k == 0:
        k = max(5, min(30, math.ceil(math.log2(len(data))) + 1))
    if mx <= mn:
        return mn - 0.5, 1.0, 1
    raw = (mx - mn) / k
    mag = 10.0 ** math.floor(math.log10(raw))
    step = next((m * mag for m in (1.0, 2.0, 2.5, 5.0, 10.0) if m * mag >= raw * 0.999), 10.0 * mag)
    start = math.floor(mn / step) * step
    n = math.ceil((mx - start) / step)
    if start + n * step <= mx:
        n += 1
    return start, step, max(n, 1)


def _bin_index(v, start, step, n):
    return min(max(int(math.floor((v - start) / step)), 0), n - 1)


def normal_curve(m, s, lo, hi, scale, steps=120):
    return [[lo + (hi - lo) * i / steps, S.norm_pdf((lo + (hi - lo) * i / steps - m) / s) / s * scale] for i in range(steps + 1)]


def hist_plot(title, xlabel, data, bins=0, fit=False, tone=0) -> PlotSpec:
    start, step, n = nice_bins(data, bins)
    counts = [0.0] * n
    for v in data:
        counts[_bin_index(v, start, step, n)] += 1.0
    bars = [(start + (i + 0.5) * step, c, step * 0.96) for i, c in enumerate(counts)]
    p = PlotSpec(title, xlabel, "Frequency", [Bars("", bars, series(tone))])
    if fit and len(data) > 2:
        m, s = S.mean(data), S.sd(data)
        if s > 0:
            p.items.append(Line(f"Normal (μ={f4(m)}, σ={f4(s)})", normal_curve(m, s, start, start + n * step, len(data) * step),
                                DANGER, False, 2.5))
            p.legend = True
    return p


def box_stats(v):
    s = sorted(v)
    q1, med, q3 = S.quantile_sorted(s, 0.25), S.quantile_sorted(s, 0.5), S.quantile_sorted(s, 0.75)
    iqr = q3 - q1
    lf, uf = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    lo = next((x for x in s if x >= lf), q1)
    hi = next((x for x in reversed(s) if x <= uf), q3)
    out = [x for x in s if x < lf or x > uf]
    return [lo, q1, med, q3, hi], out


def box_plot(title, xlabel, ylabel, groups, show_mean) -> PlotSpec:
    p = PlotSpec(title, xlabel, ylabel)
    means, outs = [], []
    for i, (name, v) in enumerate(groups):
        if not v:
            continue
        x = i + 1.0
        b, o = box_stats(v)
        p.items.append(Boxes(name, [(x, b)], series(i), 0.55))
        p.x_ticks.append((x, name))
        means.append([x, S.mean(v)])
        outs.extend([x, y] for y in o)
    if outs:
        p.items.append(Points("Outliers", outs, DANGER, 3.0))
    if means:
        p.box_mean = Points("Mean", means, WARN, 5.0)
        p.show_mean = show_mean
    return p


def normal_prob_plot(title, xlabel, data) -> PlotSpec:
    """Normal probability plot of a sample: x = data, y = z-score."""
    s = sorted(data)
    pp = S.plotting_positions(len(s))
    pts = [[x, S.norm_ppf(q)] for x, q in zip(s, pp)]
    m, sdv = S.mean(s), S.sd(s)
    lo, hi = s[0], s[-1]
    if lo == hi or not (sdv > 0):
        return PlotSpec(title, xlabel, "Normal score (z)", [Points("Data", pts, series(0), 3.5)])
    line = [[lo, (lo - m) / sdv], [hi, (hi - m) / sdv]]
    return PlotSpec(title, xlabel, "Normal score (z)", [Line("Fit", line, DANGER, False, 2.0), Points("Data", pts, series(0), 3.5)])


# ------------------------------------------------------------------------------------------- helpers
def group_labels(ws, cols):
    """One label per row built from one or more categorical columns ("A / B"); None if any is blank."""
    parts = [ws.cats(c) for c in cols]
    n = min((len(p) for p in parts), default=0)
    out = []
    for r in range(n):
        v = [p[r] for p in parts]
        out.append(None if any(x is None for x in v) else " / ".join(v))
    return out


def levels_of(g):
    return level_sort([x for x in g if x is not None])


def join_names(ws, cols):
    return ", ".join(names(ws, cols))


def _cells(ws, ys, gcols):
    m = len(ys)
    cells, ticks = [], []
    w = 0.55 / m if gcols else 0.55
    if not gcols:
        for j, c in enumerate(ys):
            d = ws.nums(c)
            if not d:
                continue
            cells.append((j + 1.0, j, ws.col_label(c), d))
            ticks.append((j + 1.0, ws.col_label(c)))
    else:
        g = group_labels(ws, gcols)
        levels = levels_of(g)
        step = 0.8 / m
        for i, l in enumerate(levels):
            ticks.append((i + 1.0, l))
            for j, c in enumerate(ys):
                y = ws.num_opt(c)
                d = [yy for yy, gl in zip(y, g) if yy is not None and gl == l]
                if not d:
                    continue
                x = i + 1.0 + (j - (m - 1.0) / 2.0) * step
                cells.append((x, i if m == 1 else j, l if m == 1 else ws.col_label(c), d))
    need(bool(cells), "No numeric data found for the selected columns.")
    return cells, ticks, m > 1, w


def _ols_line(pts):
    if len(pts) < 3:
        return None
    xv = [p[0] for p in pts]
    yv = [p[1] for p in pts]
    f = S.ols_fit([[1.0, x] for x in xv], yv, True)
    if f is None:
        return None
    lo, hi = min(xv), max(xv)
    if not hi > lo:
        return None
    return float(f.beta[0]), float(f.beta[1]), f.r2, lo, hi


def _scatter_plot(title, xl, yl, sers, reg, conn) -> PlotSpec:
    sp = PlotSpec(title, xl, yl)
    for name, pts, tone in sers:
        if not pts:
            continue
        sp.items.append(Points(name, pts, series(tone), 4.0))
        if conn:
            sp.items.append(Line("", pts, series(tone), False, 1.8))
        if reg:
            r = _ols_line(pts)
            if r:
                a, b, r2, lo, hi = r
                nm = f"y = {f4(a)} + {f4(b)}x   (R² = {f4(r2 * 100)}%)" if len(sers) == 1 else f"{name} fit (R² = {f4(r2 * 100)}%)"
                sp.items.append(Line(nm, [[lo, a + b * lo], [hi, a + b * hi]], series(tone), len(sers) > 1, 2.2))
    sp.legend = len(sers) > 1 or reg
    return sp


def agg(stat, v):
    if stat == "Mean": return S.mean(v)
    if stat == "Sum": return float(sum(v))
    if stat == "Minimum": return min(v)
    if stat == "Maximum": return max(v)
    if stat == "Median": return S.median(v)
    if stat == "Standard deviation": return S.sd(v) if len(v) > 1 else 0.0
    if stat == "N total": return float(len(v))
    return float(sum(x * x for x in v))


def _prob_series(dist, nm, data):
    d = list(data)
    need(len(d) >= 3, f"“{nm}” needs at least 3 values.")
    if dist != "Normal":
        need(all(v > 0 for v in d), f"{dist} fit requires positive values.")
    if dist == "Lognormal":
        d = [math.log(v) for v in d]
    s = sorted(d)
    pp = S.plotting_positions(len(s))
    if dist == "Exponential":
        m = S.mean(s)
        pts = [[x, -math.log(1.0 - q)] for x, q in zip(s, pp)]
        return nm, "−ln(1−F)", pts, [[0.0, 0.0], [s[-1], s[-1] / m]]
    m, sdv = S.mean(s), S.sd(s)
    pts = [[x, S.norm_ppf(q)] for x, q in zip(s, pp)]
    need(s[0] != s[-1] and sdv > 0, f"“{nm}” needs variation to fit a {dist} probability plot.")
    return (f"ln({nm})" if dist == "Lognormal" else nm), "Normal score (z)", pts, [[s[0], (s[0] - m) / sdv], [s[-1], (s[-1] - m) / sdv]]


def _ser_name(seen, name):
    if name in seen:
        return ""
    seen.append(name)
    return name


# ------------------------------------------------------------------------------------------- run
def column_limit(ws, plot, index, ordered=False):
    """Resolve numbers once so subsequent worksheet edits cannot change a saved graph."""
    if not 0 <= index < len(ws.cols) or not ws.cols[index].numeric:
        raise ValueError('Select a valid numeric limit column.')
    name = ws.col_label(index) or f'C{index + 1}'
    values = ws.num_opt(index)
    used = [v for v in values if v is not None]
    if not used or any(not math.isfinite(v) for v in used):
        raise ValueError(f'{name}: select a column with finite numeric limits.')
    groups = getattr(plot, '_limit_groups', ())
    if groups and not ordered:
        if any(not 0 <= c < len(ws.cols) for c in groups):
            raise ValueError('Grouping column unavailable. Recreate the graph.')
        labels = group_labels(ws, groups)
        by_group = {}
        for label, value in zip(labels, values):
            if label is not None and value is not None:
                by_group.setdefault(label, set()).add(value)
        result = []
        for _, label in plot.x_ticks:
            found = by_group.get(label, set())
            if len(found) != 1:
                reason = 'conflicting' if found else 'missing'
                raise ValueError(f'{name}: {reason} limits for group {label}. Use one value per group or select display order.')
            result.append(str(next(iter(found))))
        return ', '.join(result)
    if len(set(used)) == 1:
        return str(used[0])
    if not plot.x_ticks:
        raise ValueError(f'{name}: this graph requires one common value per limit.')
    while values and values[-1] is None:
        values.pop()
    if None in values:
        raise ValueError(f'{name}: supply a compact list without blanks in display order.')
    return ', '.join(map(str, values))


def run(kind, ws, p):
    out = []
    v = p.variant
    pc = fmt_num(p.conf)
    if kind == K.Histogram:
        need(bool(p.a), "Select at least one graph variable.")
        grouped = has_groups(kind, v)
        fit = v in (1, 3)
        if grouped:
            need(p.c is not None, "Select a categorical variable for grouping.")
        for k, c in enumerate(p.a):
            nm = ws.col_label(c)
            d = ws.nums(c)
            need(len(d) >= 2, f"“{nm}” needs at least 2 numeric values.")
            if not grouped:
                out.append(hist_plot(f"Histogram of {nm}", nm, d, p.bins, fit, k))
                continue
            gname = ws.col_label(p.c)
            y = ws.num_opt(c)
            g = ws.cats(p.c)
            start, step, n = nice_bins(d, p.bins)
            sp = PlotSpec(f"Histogram of {nm}  by {gname}", nm, "Frequency")
            for i, l in enumerate(levels_of(g)):
                vals = [yy for yy, gl in zip(y, g) if yy is not None and gl == l]
                if not vals:
                    continue
                counts = [0.0] * n
                for x in vals:
                    counts[_bin_index(x, start, step, n)] += 1.0
                pts = [[start, 0.0]]
                for b, ct in enumerate(counts):
                    pts += [[start + b * step, ct], [start + (b + 1) * step, ct]]
                pts.append([start + n * step, 0.0])
                sp.items.append(Line(l, pts, series(i), False, 2.4))
                if fit and len(vals) > 2:
                    m, s = S.mean(vals), S.sd(vals)
                    if s > 0:
                        sp.items.append(Line("", normal_curve(m, s, start, start + n * step, len(vals) * step), series(i), True, 1.6))
            need(bool(sp.items), "No complete data found for the selected columns.")
            sp.legend = True
            out.append(sp)

    elif kind in (K.Boxplot, K.IndividualValue, K.IntervalPlot):
        need(bool(p.a), "Select at least one Y variable.")
        ys = [p.a[0]] if v < 2 else list(p.a)
        gcols = []
        if has_groups(kind, v):
            need(bool(p.b), "Select at least one categorical variable for grouping.")
            gcols = list(p.b)
        cells, ticks, legend, w = _cells(ws, ys, gcols)
        what = {K.Boxplot: "Boxplot", K.IndividualValue: "Individual Value Plot"}.get(kind, "Interval Plot")
        title = f"{what} of {f'{len(ys)} Y variables' if len(ys) > 3 else join_names(ws, ys)}"
        if gcols:
            title += f"  by {join_names(ws, gcols)}"
        if kind == K.IntervalPlot:
            title += f"   ({pc}% CI for the mean)"
        yl = ws.col_label(ys[0]) if len(ys) == 1 else "Data"
        sp = PlotSpec(title, join_names(ws, gcols), yl)
        sp.x_ticks = ticks
        tick_index = {int(pos): i for i, (pos, _) in enumerate(ticks)}
        sp.limit_cells = [(x, w if gcols else .55, tick_index[round(x)]) for x, *_ in cells]
        sp.legend = legend
        seen, outs, means, ser_means = [], [], [], {}
        for x, ser, name, data in cells:
            nm = _ser_name(seen, name) if legend else name
            m = S.mean(data)
            if kind == K.Boxplot:
                b, o = box_stats(data)
                sp.items.append(Boxes(nm, [(x, b)], series(ser), w))
                outs.extend([x, yy] for yy in o)
                means.append([x, m])
            elif kind == K.IndividualValue:
                spread = w / 0.55
                pts = [[x + (((j * 37) % 11) - 5.0) * 0.025 * spread, yy] for j, yy in enumerate(data)]
                sp.items.append(Points(nm, pts, series(ser), 3.5))
                ser_means.setdefault(ser, []).append([x, m])
            else:
                n = len(data)
                se = S.sd(data) / math.sqrt(n) if n > 1 else 0.0
                tc = S.t_ppf(1.0 - (1.0 - p.conf / 100.0) / 2.0, n - 1.0) if n > 1 else 0.0
                lo, hi, cap = m - tc * se, m + tc * se, w * 0.25
                sp.items.append(Line(nm, [[x, lo], [x, hi]], series(ser), False, 3.0))
                for e in (lo, hi):
                    sp.items.append(Line("", [[x - cap, e], [x + cap, e]], series(ser), False, 3.0))
                means.append([x, m])
        if kind == K.IndividualValue:
            for s, pts in ser_means.items():
                if len(pts) > 1:
                    sp.items.append(Line("", pts, series(s), True, 1.5))
        else:
            if outs:
                sp.items.append(Points("Outliers", outs, DANGER, 3.0))
            if kind == K.Boxplot:
                sp.box_mean = Points("Mean", means, WARN, 5.0)
                sp.show_mean = p.show_mean
            else:
                sp.items.append(Points("Mean", means, WARN, 6.0))
            sp.legend = True
        out.append(sp)

    elif kind == K.Scatter:
        need(bool(p.a), "Select at least one Y variable.")
        x = first(p.b, "X variable")
        xn = ws.col_label(x)
        xs = ws.num_opt(x)
        grouped, reg, conn = has_groups(kind, v), v in (2, 3), v in (4, 5)
        if grouped:
            need(p.c is not None, "Select a categorical variable for grouping.")

        def pairs(yc):
            ys = ws.num_opt(yc)
            return [(r, xs[r], ys[r]) for r in range(min(len(xs), len(ys))) if xs[r] is not None and ys[r] is not None]

        if p.overlay and not grouped and len(p.a) > 1:
            sers = [(ws.col_label(yc), [[a, b] for _, a, b in pairs(yc)], i) for i, yc in enumerate(p.a)]
            need(any(len(s[1]) >= 2 for s in sers), "Not enough paired data.")
            out.append(_scatter_plot(f"Scatterplot of {join_names(ws, p.a)} vs {xn}", xn, "Y", sers, reg, conn))
        else:
            for yc in p.a:
                yn = ws.col_label(yc)
                allp = pairs(yc)
                need(len(allp) >= 2, "Not enough paired data.")
                if grouped:
                    gl = ws.cats(p.c)
                    sers = [(l, [[a, b] for r, a, b in allp if r < len(gl) and gl[r] == l], i) for i, l in enumerate(levels_of(gl))]
                    by = f"  by {ws.col_label(p.c)}"
                else:
                    sers = [("Data", [[a, b] for _, a, b in allp], 0)]
                    by = ""
                out.append(_scatter_plot(f"Scatterplot of {yn} vs {xn}{by}", xn, yn, sers, reg, conn))

    elif kind == K.LinePlot:
        need(bool(p.a), "Select at least one Y variable.")
        xs = ws.num_opt(p.b[0]) if p.b else None
        xn = ws.col_label(p.b[0]) if p.b else "Index"

        def xat(r):
            if xs is None:
                return r + 1.0
            return xs[r] if r < len(xs) else None

        def mk(yc, keep):
            y = ws.num_opt(yc)
            pts = [[xat(r), y[r]] for r in range(len(y)) if keep(r) and xat(r) is not None and y[r] is not None]
            return sorted(pts, key=lambda q: q[0])

        def add(sp, name, pts, tone):
            sp.items.append(Line(name, pts, series(tone), False, 2.2))
            sp.items.append(Points("", pts, series(tone), 3.0))

        if has_groups(kind, v):
            g = p.c
            need(g is not None, "Select a categorical variable for grouping.")
            gl = ws.cats(g)
            yc = p.a[0]
            sp = PlotSpec(f"Line Plot of {ws.col_label(yc)}  by {ws.col_label(g)}", xn, ws.col_label(yc))
            for i, l in enumerate(levels_of(gl)):
                add(sp, l, mk(yc, lambda r, l=l: r < len(gl) and gl[r] == l), i)
            sp.legend = True
            out.append(sp)
        else:
            cols = list(p.a) if v == 1 else [p.a[0]]
            sp = PlotSpec(f"Line Plot of {join_names(ws, cols)}", xn, ws.col_label(cols[0]) if len(cols) == 1 else "Y")
            for i, c in enumerate(cols):
                add(sp, ws.col_label(c), mk(c, lambda r: True), i)
            sp.legend = len(cols) > 1
            out.append(sp)

    elif kind == K.MatrixPlot:
        need(len(p.a) >= 2, "Select at least two variables.")
        grouped = has_groups(kind, v)
        if grouped:
            need(p.c is not None, "Select a categorical variable for grouping.")
        gl = ws.cats(p.c) if grouped else None
        for i in range(1, len(p.a)):
            for j in range(i):
                xc, yc = p.a[j], p.a[i]
                xs, ys = ws.num_opt(xc), ws.num_opt(yc)
                n = min(len(xs), len(ys))
                sp = PlotSpec(f"{ws.col_label(yc)} vs {ws.col_label(xc)}", ws.col_label(xc), ws.col_label(yc))
                if gl is not None:
                    for k, l in enumerate(levels_of(gl)):
                        pts = [[xs[r], ys[r]] for r in range(n) if r < len(gl) and gl[r] == l and xs[r] is not None and ys[r] is not None]
                        sp.items.append(Points(l, pts, series(k), 3.0))
                    sp.legend = True
                else:
                    sp.items.append(Points("", [[xs[r], ys[r]] for r in range(n) if xs[r] is not None and ys[r] is not None], series(0), 3.0))
                sp.height = 260.0
                out.append(sp)

    elif kind == K.TimeSeriesPlot:
        need(bool(p.a), "Select at least one series.")
        stamp = ws.num_opt(p.b[0]) if p.b else None
        xl = ws.col_label(p.b[0]) if p.b else "Index"

        def xat(r):
            if stamp is None:
                return r + 1.0
            return stamp[r] if r < len(stamp) else None

        def line(sp, name, pts, tone):
            sp.items.append(Line(name, pts, series(tone), False, 2.0))
            sp.items.append(Points(name, pts, series(tone), 3.0))

        if has_groups(kind, v):
            c = p.a[0]
            g = p.c
            need(g is not None, "Select a column for “Categorical variable for grouping”.")
            gl, y = ws.cats(g), ws.num_opt(c)
            sp = PlotSpec(f"Time Series Plot of {ws.col_label(c)}  by {ws.col_label(g)}", xl, ws.col_label(c))
            for i, l in enumerate(levels_of(gl)):
                pts = [[xat(r), y[r]] for r in range(len(y)) if r < len(gl) and gl[r] == l and xat(r) is not None and y[r] is not None]
                line(sp, l, pts, i)
            sp.legend = True
            out.append(sp)
        else:
            cols = list(p.a) if v == 1 else [p.a[0]]
            sp = PlotSpec(f"Time Series Plot of {join_names(ws, cols)}", xl, ws.col_label(cols[0]) if len(cols) == 1 else "")
            for i, c in enumerate(cols):
                y = ws.num_opt(c)
                line(sp, ws.col_label(c), [[xat(r), y[r]] for r in range(len(y)) if xat(r) is not None and y[r] is not None], i)
            sp.legend = len(cols) > 1
            out.append(sp)

    elif kind == K.ProbPlot:
        need(bool(p.a), "Select at least one variable.")
        dist = ["Normal", "Lognormal", "Exponential"][min(p.dist, 2)]
        cols = [p.a[0]] if v == 0 else list(p.a)
        if len(cols) == 1:
            nm = ws.col_label(cols[0])
            xl, yl, pts, ln = _prob_series(dist, nm, ws.nums(cols[0]))
            out.append(PlotSpec(f"{dist} Probability Plot of {nm}", xl, yl,
                                [Line("Fit", ln, DANGER, False, 2.0), Points("Data", pts, series(0), 3.5)]))
        else:
            sp = PlotSpec(f"{dist} Probability Plot of {join_names(ws, cols)}", "ln(Data)" if dist == "Lognormal" else "Data", "")
            for i, c in enumerate(cols):
                nm = ws.col_label(c)
                _, yl, pts, ln = _prob_series(dist, nm, ws.nums(c))
                sp.y_label = yl
                sp.items.append(Line("", ln, series(i), True, 1.6))
                sp.items.append(Points(nm, pts, series(i), 3.5))
            sp.legend = True
            out.append(sp)

    elif kind == K.PieChart:
        c = first(p.a, "Categories")
        cats = ws.cats(c)
        vals = ws.num_opt(p.b[0]) if p.b else None
        if not p.b:
            levels = levels_of(cats)
        else:
            levels = []
            for x in cats:
                if x is not None and x not in levels:
                    levels.append(x)
        totals = []
        for l in levels:
            t = 0.0
            for r, cc in enumerate(cats):
                if cc == l:
                    t += ((vals[r] if r < len(vals) and vals[r] is not None else 0.0) if vals is not None else 1.0)
            totals.append((l, t))
        need(any(t > 0 for _, t in totals), "Nothing to plot (all values are zero or missing).")
        sp = PlotSpec(f"Pie Chart of {ws.col_label(c)}")
        sp.pie = totals
        sp.height = 380.0
        out.append(sp)

    elif kind == K.BarChart:
        c = first(p.a, "Categorical variable")
        nm = ws.col_label(c)
        cats = ws.cats(c)
        second = None
        if v > 0:
            need(p.c is not None, "Select a second categorical variable for clusters / stacks.")
            second = p.c
        fcol = first(p.b, "Function variable") if p.bars_fn else None
        fv = ws.num_opt(fcol) if fcol is not None else None
        cats2 = ws.cats(second) if second is not None else None
        l1 = levels_of(cats)
        l2 = levels_of(cats2) if cats2 is not None else [""]

        def value(a, b):
            rows = [r for r in range(len(cats)) if cats[r] == a and (cats2 is None or (r < len(cats2) and cats2[r] == b))]
            if fv is None:
                return float(len(rows))
            vals = [fv[r] for r in rows if r < len(fv) and fv[r] is not None]
            return agg(p.stat, vals) if vals else 0.0

        ylab = f"{p.stat} of {ws.col_label(fcol)}" if fcol is not None else "Count"
        title = f"Bar Chart of {nm}" + (f"  by {ws.col_label(second)}" if second is not None else "")
        sp = PlotSpec(title, nm, ylab)
        sp.x_ticks = [(i + 1.0, l) for i, l in enumerate(l1)]
        if v == 0:
            for i, l in enumerate(l1):
                sp.items.append(Bars(l, [(i + 1.0, value(l, ""), 0.7)], series(i)))
        elif v == 1:
            m = float(len(l2))
            w = 0.8 / m
            for j, b in enumerate(l2):
                bars = [(i + 1.0 + (j - (m - 1.0) / 2.0) * w, value(a, b), w * 0.92) for i, a in enumerate(l1)]
                sp.items.append(Bars(b, bars, series(j)))
            sp.legend = True
        else:
            base = [0.0] * len(l1)
            for j, b in enumerate(l2):
                bars = []
                for i, a in enumerate(l1):
                    t = value(a, b)
                    bars.append((i + 1.0, base[i], base[i] + t, 0.7))
                    base[i] += t
                sp.items.append(StackBars(b, bars, series(j)))
            sp.legend = True
        out.append(sp)
    else:
        raise AnalysisError("Not a graph")
    if kind != K.PieChart:
        try:
            xs = reference_values(p.ref_x, "X")
            ys = reference_values(p.ref_y, "Y")
        except ValueError as exc:
            raise AnalysisError(str(exc)) from exc
        for plot in out:
            if isinstance(plot, PlotSpec):
                if not plot.x_ticks:
                    plot.ref_x = xs
                if not plot.y_ticks:
                    plot.ref_y = ys
                plot.limits_on_x = kind == K.Histogram
                plot._limit_sheet = weakref.ref(ws)
                plot._limit_groups = (tuple(gcols) if kind in (K.Boxplot, K.IndividualValue, K.IntervalPlot)
                                      else (p.a[0],) if kind == K.BarChart else ())
                try:
                    for key in ('lower_limit', 'upper_limit'):
                        col = getattr(p, key + '_col')
                        value = (getattr(p, key) if col is None else
                                 column_limit(ws, plot, col, getattr(p, key + '_ordered')))
                        setattr(plot, key, value)
                    plot.limit_segments()
                except ValueError as exc:
                    raise AnalysisError(str(exc)) from exc
    return out
