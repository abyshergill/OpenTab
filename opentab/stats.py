"""Statistical building blocks: descriptive stats, ranks, distributions, OLS."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import stats as st
from scipy import special

nan = float("nan")


# ---------------------------------------------------------------------------- distributions
def norm_cdf(x): return float(st.norm.cdf(x))
def norm_pdf(x): return float(st.norm.pdf(x))
def norm_ppf(p): return float(st.norm.ppf(p))
def t_cdf(t, df): return float(st.t.cdf(t, df))
def t_ppf(p, df): return float(st.t.ppf(p, df))
def t_p2(t, df): return float(2.0 * st.t.sf(abs(t), df))
def chi2_sf(x, df): return float(st.chi2.sf(x, df))
def chi2_ppf(p, df): return float(st.chi2.ppf(p, df))
def f_sf(x, a, b): return float(st.f.sf(x, a, b))
def f_cdf(x, a, b): return float(st.f.cdf(x, a, b))
def beta_ppf(p, a, b): return float(st.beta.ppf(p, a, b))
def ln_gamma(x): return float(special.gammaln(x))
def binom_pmf(k, n, p): return float(st.binom.pmf(k, n, p))
def binom_cdf(k, n, p): return float(st.binom.cdf(k, n, p))
def binom_sf_ge(k, n, p): return float(st.binom.sf(k - 1, n, p))


def ptukey(q, k, df):
    """CDF of the studentized range distribution."""
    return float(st.studentized_range.cdf(q, k, df))


def qtukey(p, k, df):
    return float(st.studentized_range.ppf(p, k, df))


# ---------------------------------------------------------------------------- descriptive
def mean(x):
    return float(np.mean(x)) if len(x) else nan


def var(x):
    return float(np.var(x, ddof=1)) if len(x) >= 2 else nan


def sd(x):
    v = var(x)
    return math.sqrt(v) if not math.isnan(v) else nan


def sorted_(x):
    return sorted(x)


def quantile_sorted(s, p):
    """Quantile with the (n+1)p interpolation convention (same as Minitab)."""
    n = len(s)
    if n == 0:
        return nan
    pos = p * (n + 1.0)
    if pos <= 1.0:
        return s[0]
    if pos >= n:
        return s[n - 1]
    lo = int(math.floor(pos))
    frac = pos - lo
    return s[lo - 1] + frac * (s[lo] - s[lo - 1])


def median(x):
    return quantile_sorted(sorted(x), 0.5)


def skewness(x):
    n = len(x)
    if n < 3:
        return nan
    m, s = mean(x), sd(x)
    if s == 0:
        return nan
    return n / ((n - 1.0) * (n - 2.0)) * sum(((v - m) / s) ** 3 for v in x)


def kurtosis(x):
    n = len(x)
    if n < 4:
        return nan
    m, s = mean(x), sd(x)
    if s == 0:
        return nan
    t = sum(((v - m) / s) ** 4 for v in x)
    return n * (n + 1.0) / ((n - 1.0) * (n - 2.0) * (n - 3.0)) * t - 3.0 * (n - 1.0) ** 2 / ((n - 2.0) * (n - 3.0))


@dataclass
class Desc:
    n: int
    mean: float
    sem: float
    sd: float
    var: float
    cv: float
    min: float
    q1: float
    median: float
    q3: float
    max: float
    range: float
    iqr: float
    sum: float
    skew: float
    kurt: float


def describe(x) -> Desc:
    s = sorted(x)
    n = len(x)
    m = mean(x)
    sdv = sd(x)
    q1, q3 = quantile_sorted(s, 0.25), quantile_sorted(s, 0.75)
    mn = s[0] if s else nan
    mx = s[-1] if s else nan
    return Desc(n, m, sdv / math.sqrt(n) if n else nan, sdv, sdv * sdv, 100.0 * sdv / m if m else nan,
                mn, q1, quantile_sorted(s, 0.5), q3, mx, mx - mn, q3 - q1, float(sum(x)), skewness(x), kurtosis(x))


def ranks(x):
    """Average ranks (ties share the mean rank) plus tie-group sizes."""
    x = list(x)
    idx = sorted(range(len(x)), key=lambda i: x[i])
    r = [0.0] * len(x)
    ties = []
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and x[idx[j + 1]] == x[idx[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            r[idx[k]] = avg
        ties.append(j - i + 1)
        i = j + 1
    return r, ties


def pearson(x, y):
    mx, my = mean(x), mean(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    d = math.sqrt(sxx * syy)
    return sxy / d if d > 0 else nan


def covariance(x, y):
    mx, my = mean(x), mean(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (len(x) - 1.0)


def spearman(x, y):
    return pearson(ranks(x)[0], ranks(y)[0])


def corr_p(r, n):
    if n < 3 or math.isnan(r):
        return nan
    if abs(r) >= 1.0:
        return 0.0
    t = r * math.sqrt((n - 2.0) / (1.0 - r * r))
    return t_p2(t, n - 2.0)


def anderson_darling(x):
    """Anderson-Darling statistic and p-value for normality (adjusted A* used for the p-value)."""
    s = sorted(x)
    n = len(s)
    m, sdv = mean(s), sd(s)
    a2 = -float(n)
    for i in range(n):
        fi = min(max(norm_cdf((s[i] - m) / sdv), 1e-15), 1 - 1e-15)
        fj = min(max(norm_cdf((s[n - 1 - i] - m) / sdv), 1e-15), 1 - 1e-15)
        a2 -= (2.0 * i + 1.0) / n * (math.log(fi) + math.log(1.0 - fj))
    a = a2 * (1.0 + 0.75 / n + 2.25 / (n * n))
    if a >= 0.6:
        p = math.exp(1.2937 - 5.709 * a + 0.0186 * a * a)
    elif a > 0.34:
        p = math.exp(0.9177 - 4.279 * a - 1.38 * a * a)
    elif a > 0.2:
        p = 1.0 - math.exp(-8.318 + 42.796 * a - 59.938 * a * a)
    else:
        p = 1.0 - math.exp(-13.436 + 101.14 * a - 223.73 * a * a)
    return a2, min(max(p, 0.0), 1.0)


def jarque_bera(x):
    n = len(x)
    m = mean(x)
    m2 = sum((v - m) ** 2 for v in x) / n
    m3 = sum((v - m) ** 3 for v in x) / n
    m4 = sum((v - m) ** 4 for v in x) / n
    s = m3 / m2 ** 1.5
    k = m4 / (m2 * m2)
    jb = n / 6.0 * (s * s + (k - 3.0) ** 2 / 4.0)
    return jb, chi2_sf(jb, 2.0)


def plotting_positions(n):
    """Blom plotting positions for probability plots."""
    return [(i - 0.375) / (n + 0.25) for i in range(1, n + 1)]


# ---------------------------------------------------------------------------- OLS
@dataclass
class Ols:
    beta: np.ndarray
    se: np.ndarray
    fitted: np.ndarray
    resid: np.ndarray
    leverage: np.ndarray
    xtx_inv: np.ndarray
    sse: float
    sst: float
    mse: float
    r2: float
    r2_adj: float
    r2_pred: float
    df_resid: float
    n: int
    p: int


def ols_fit(design, y, intercept: bool) -> Ols | None:
    X = np.asarray(design, dtype=float)
    y = np.asarray(y, dtype=float)
    n, p = X.shape
    if n <= p:
        return None
    xtx = X.T @ X
    if np.linalg.matrix_rank(X) < p:
        return None
    try:
        inv = np.linalg.inv(xtx)
    except np.linalg.LinAlgError:
        return None
    beta = inv @ X.T @ y
    fitted = X @ beta
    resid = y - fitted
    sse = float(resid @ resid)
    sst = float(((y - y.mean()) ** 2).sum()) if intercept else float((y ** 2).sum())
    df = n - p
    mse = sse / df
    se = np.sqrt(np.maximum(np.diag(inv) * mse, 0.0))
    lev = np.einsum("ij,jk,ik->i", X, inv, X)
    r2 = 1.0 - sse / sst if sst > 0 else nan
    dft = n - 1 if intercept else n
    r2_adj = 1.0 - (sse / df) / (sst / dft) if sst > 0 else nan
    press = float((((resid) / np.maximum(1.0 - lev, 1e-12)) ** 2).sum())
    r2_pred = 1.0 - press / sst if sst > 0 else nan
    return Ols(beta, se, fitted, resid, lev, inv, sse, sst, mse, r2, r2_adj, r2_pred, float(df), n, p)


def coef_p(b, se, df):
    t = b / se if se > 0 else nan
    return t, t_p2(t, df) if not math.isnan(t) else nan


def quad_form(m, v):
    v = np.asarray(v, dtype=float)
    return float(v @ m @ v)


# ---------------------------------------------------------------------------- distribution catalogue (Calc > Probability Distributions)
class DistKind:
    def __init__(self, name, params, discrete, make):
        self.name, self._params, self.discrete, self._make = name, params, discrete, make

    def params(self):
        return list(self._params)

    def frozen(self, p):
        return self._make(p)

    def pdf(self, p, x):
        try:
            d = self._make(p)
            if self.discrete:
                return float(d.pmf(round(x)) if x >= 0 else 0.0)
            return float(d.pdf(x))
        except Exception:
            return nan

    def cdf(self, p, x):
        try:
            d = self._make(p)
            return float(d.cdf(math.floor(x)) if self.discrete else d.cdf(x))
        except Exception:
            return nan

    def inv(self, p, q):
        try:
            return float(self._make(p).ppf(q))
        except Exception:
            return nan

    def plot_range(self, p):
        if self.name in ("Chi-Square", "F", "Exponential"):
            lo = 0.0
        else:
            lo = self.inv(p, 0.0005)
        hi = self.inv(p, 0.9995)
        if self.name == "Uniform":
            w = p[1] - p[0]
            lo, hi = p[0] - 0.1 * w, p[1] + 0.1 * w
        if self.discrete:
            lo, hi = max(0.0, math.floor(lo)), math.ceil(hi)
        if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
            lo, hi = -1.0, 1.0
        return lo, hi


DISTS = [
    DistKind("Normal", [("Mean", 0.0), ("Std dev", 1.0)], False, lambda p: st.norm(p[0], p[1])),
    DistKind("Student's t", [("Degrees of freedom", 10.0)], False, lambda p: st.t(p[0])),
    DistKind("Chi-Square", [("Degrees of freedom", 5.0)], False, lambda p: st.chi2(p[0])),
    DistKind("F", [("Numerator df", 5.0), ("Denominator df", 10.0)], False, lambda p: st.f(p[0], p[1])),
    DistKind("Exponential", [("Mean", 1.0)], False, lambda p: st.expon(scale=p[0])),
    DistKind("Uniform", [("Lower", 0.0), ("Upper", 1.0)], False, lambda p: st.uniform(p[0], p[1] - p[0])),
    DistKind("Binomial", [("Trials", 10.0), ("Event probability", 0.5)], True, lambda p: st.binom(int(p[0]), p[1])),
    DistKind("Poisson", [("Mean", 3.0)], True, lambda p: st.poisson(p[0])),
]
