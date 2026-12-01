"""Time-series smoothing, autocorrelation, column statistics, power & sample size."""
from __future__ import annotations

import math

from .. import stats as S
from ..output import DANGER, MUTED, Bars, Heading, HLine, Line, Note, PlotSpec, Points, Stats, Text, series, table
from .common import AnalysisError, K, alt_label, f4, fa, first, need
from .graphs import agg


def t_power(n, effect, sigma, alpha, two_sample, alt):
    """Approximate power of a t test (noncentral-t normal approximation, Abramowitz & Stegun 26.7.10)."""
    if two_sample:
        df, se = 2 * (n - 1), sigma * math.sqrt(2 / n)
    else:
        df, se = n - 1, sigma / math.sqrt(n)
    if df < 1:
        return math.nan
    d = abs(effect) / se
    cdf_nct = lambda t: S.norm_cdf((t * (1 - 1 / (4 * df)) - d) / math.sqrt(1 + t * t / (2 * df)))
    if alt == "two":
        tc = S.t_ppf(1 - alpha / 2, df)
        return 1 - cdf_nct(tc) + cdf_nct(-tc)
    return 1 - cdf_nct(S.t_ppf(1 - alpha, df))


def run(kind, ws, p):
    out = []
    if kind == K.ColumnStats:
        c = first(p.a, "Variable")
        x = ws.nums(c)
        need(bool(x), "The column has no numeric data.")
        v = agg(p.stat, x) if p.stat != "Standard deviation" else S.sd(x)
        out.append(Heading("Column Statistics"))
        out.append(Stats([(f"{p.stat} of {ws.col_label(c)}", f4(v))]))

    elif kind in (K.MovingAverage, K.ExpSmooth):
        c = first(p.a, "Variable")
        x = ws.nums(c)
        need(len(x) >= 4, "Need at least 4 observations.")
        nm = ws.col_label(c)
        n = len(x)
        smooth = [math.nan] * n
        fc = [math.nan] * n  # one-step-ahead forecasts
        if kind == K.MovingAverage:
            w = min(max(p.window, 2), n - 1)
            title = f"Moving Average (length {w}) of {nm}"
            for i in range(n):
                if i + 1 >= w:
                    smooth[i] = S.mean(x[i + 1 - w:i + 1])
                if i + 1 < n and i + 1 >= w:
                    fc[i + 1] = smooth[i]
            if p.flag1:  # centered
                cm = [math.nan] * n
                for i in range(n):
                    lo = i - w // 2
                    hi = lo + w - 1
                    if lo >= 0 and hi < n:
                        cm[i] = S.mean(x[lo:hi + 1])
                smooth = cm
        else:
            a = min(max(p.alpha, 0.01), 1.0)
            title = f"Single Exponential Smoothing (α = {f4(a)}) of {nm}"
            l = x[0]
            smooth[0] = l
            for i in range(1, n):
                fc[i] = l
                l = a * x[i] + (1 - a) * l
                smooth[i] = l
        errs = [(x[i], fc[i]) for i in range(n) if not math.isnan(fc[i])]
        out.append(Heading(title))
        if errs:
            k = float(len(errs))
            nz = [abs((a - f) / a) for a, f in errs if a != 0]
            mape = (sum(nz) / len(nz) * 100) if nz else math.nan
            mad = sum(abs(a - f) for a, f in errs) / k
            msd = sum((a - f) ** 2 for a, f in errs) / k
            out.append(table(["Accuracy measure", "Value"], [["MAPE", "*" if math.isnan(mape) else f"{mape:.3f}"], ["MAD", f4(mad)], ["MSD", f4(msd)]]))
            if kind == K.ExpSmooth:
                out.append(Stats([("Next-period forecast", f4(smooth[n - 1]))]))
        actual = [[i + 1.0, v] for i, v in enumerate(x)]
        sp = PlotSpec(title, "Index", nm, [Line("Actual", actual, series(0), False, 1.8), Points("Actual", actual, series(0), 3.0),
                                           Line("Smoothed", [[i + 1.0, v] for i, v in enumerate(smooth) if not math.isnan(v)], DANGER, False, 2.8)])
        sp.legend = True
        out.append(sp)

    elif kind == K.Acf:
        c = first(p.a, "Variable")
        x = ws.nums(c)
        n = len(x)
        need(n >= 6, "Need at least 6 observations.")
        m = S.mean(x)
        denom = sum((v - m) ** 2 for v in x)
        need(denom > 0, "The series is constant.")
        maxlag = min(max(p.lags, 1), n - 2, n // 2 + 5)
        r = [sum((x[i] - m) * (x[i + k] - m) for i in range(n - k)) / denom for k in range(1, maxlag + 1)]
        bound = lambda k: S.norm_ppf(0.975) * math.sqrt(1 + 2 * sum(v * v for v in r[:k - 1])) / math.sqrt(n)
        nm = ws.col_label(c)
        rows = []
        q = 0.0
        for k in range(1, maxlag + 1):
            q += r[k - 1] ** 2 / (n - k)
            lbq = n * (n + 2) * q
            t = r[k - 1] / math.sqrt((1 + 2 * sum(v * v for v in r[:k - 1])) / n)
            rows.append([k, f4(r[k - 1]), f4(t), f4(lbq)])
        out.append(Heading(f"Autocorrelation Function: {nm}"))
        out.append(table(["Lag", "ACF", "T", "LBQ"], rows))
        sp = PlotSpec(f"Autocorrelation Function for {nm} (95% limits)", "Lag", "Autocorrelation")
        for k in range(1, maxlag + 1):
            sig = abs(r[k - 1]) > bound(k)
            sp.items.append(Bars("", [(float(k), r[k - 1], 0.25)], DANGER if sig else series(0)))
        sp.items.append(Line("Upper limit", [[float(k), bound(k)] for k in range(1, maxlag + 1)], MUTED, True, 1.5))
        sp.items.append(Line("Lower limit", [[float(k), -bound(k)] for k in range(1, maxlag + 1)], MUTED, True, 1.5))
        sp.items.append(HLine("", 0.0, MUTED, False))
        out.append(sp)

    elif kind == K.SampleSize:
        alpha = 1 - p.conf / 100
        two = p.flag1
        label = "2-Sample t" if two else "1-Sample t"
        need(p.sigma > 0 and p.effect != 0, "Standard deviation must be positive and the difference non-zero.")
        out.append(Heading(f"Power and Sample Size: {label} Test"))
        out.append(Note("Powers are computed with a noncentral-t normal approximation (accurate to about ±0.5%)."))
        out.append(Text(f"Difference = {f4(p.effect)}   StDev = {f4(p.sigma)}   α = {fa(alpha)}   Alternative: {alt_label(p.alt)}"))
        if p.ss_mode == 0:
            need(0 < p.power < 1, "Target power must be between 0 and 1.")
            n = 2.0
            while n < 100000 and t_power(n, p.effect, p.sigma, alpha, two, p.alt) < p.power:
                n += 1
            ach = t_power(n, p.effect, p.sigma, alpha, two, p.alt)
            out.append(table(["Difference", "Sample Size (per group)", "Target Power", "Actual Power"],
                             [[f4(p.effect), f4(n), f4(p.power), f"{ach:.4f}"]]))
            top = 150
        else:
            need(p.nsample >= 2, "Sample size must be at least 2.")
            out.append(table(["Difference", "Sample Size (per group)", "Power"],
                             [[f4(p.effect), f4(p.nsample), f"{t_power(p.nsample, p.effect, p.sigma, alpha, two, p.alt):.4f}"]]))
            top = int(p.nsample * 3) + 10
        pts = [[float(n), t_power(n, p.effect, p.sigma, alpha, two, p.alt)] for n in range(2, top + 1)]
        sp = PlotSpec("Power Curve", "Sample size (per group)", "Power", [Line("Power", pts, series(0), False, 2.5)])
        if p.ss_mode == 0:
            sp.items.append(HLine("Target power", p.power, DANGER, True))
        sp.legend = True
        out.append(sp)
    else:
        raise AnalysisError("Unsupported")
    return out
