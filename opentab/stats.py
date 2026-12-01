"""Statistical building blocks: descriptive stats, ranks, distributions, OLS."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

try:
    from scipy import special as _sp_special
    from scipy import stats as st
    _HAS_SCIPY = True
except ImportError:  # pragma: no cover - IEEE-754 fallback when scipy is absent
    _sp_special = None
    st = None
    _HAS_SCIPY = False

nan = float("nan")


# ---------------------------------------------------------------------------- special-function fallbacks
def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, 250):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if _HAS_SCIPY:
        return float(_sp_special.betainc(a, b, x))
    bt = math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + a * math.log(x) + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _gammaincc(a: float, x: float) -> float:
    if x <= 0.0:
        return 1.0
    if _HAS_SCIPY:
        return float(_sp_special.gammaincc(a, x))
    if x < a + 1.0:
        ap = a
        s = del_ = 1.0 / a
        for _ in range(250):
            ap += 1.0
            del_ *= x / ap
            s += del_
            if abs(del_) < abs(s) * 1e-15:
                break
        return max(0.0, 1.0 - s * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    b = x + 1.0 - a
    c = 1.0 / 1e-30
    d = 1.0 / b
    h = d
    for i in range(1, 250):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-30:
            d = 1e-30
        c = b + an / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        del_ = d * c
        h *= del_
        if abs(del_ - 1.0) < 1e-15:
            break
    return max(0.0, math.exp(-x + a * math.log(x) - math.lgamma(a)) * h)


def _invert_monotone(cdf_fn, p: float, lo: float, hi: float, tol: float = 1e-12) -> float:
    for _ in range(90):
        mid = 0.5 * (lo + hi)
        if hi - lo <= tol * max(1.0, abs(mid)):
            return mid
        if cdf_fn(mid) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------- distributions
def norm_cdf(x):
    if math.isnan(x):
        return nan
    return float(st.norm.cdf(x)) if _HAS_SCIPY else 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x):
    if math.isnan(x):
        return nan
    return float(st.norm.pdf(x)) if _HAS_SCIPY else math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def norm_ppf(p):
    if not (0.0 < p < 1.0):
        if p == 0.0:
            return -math.inf
        if p == 1.0:
            return math.inf
        return nan
    if _HAS_SCIPY:
        return float(st.norm.ppf(p))
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00)
    plow = 0.02425
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    elif p <= 1.0 - plow:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    e = norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(0.5 * x * x)
    return x - u / (1.0 + 0.5 * x * u)


def t_cdf(t, df):
    if not (df > 0) or math.isnan(t):
        return nan
    if _HAS_SCIPY:
        return float(st.t.cdf(t, df))
    if math.isinf(t):
        return 1.0 if t > 0 else 0.0
    ib = 0.5 * _betainc(0.5 * df, 0.5, df / (df + t * t))
    return 1.0 - ib if t >= 0 else ib


def t_ppf(p, df):
    if not (df > 0) or not (0.0 < p < 1.0):
        return nan
    if _HAS_SCIPY:
        return float(st.t.ppf(p, df))
    if abs(p - 0.5) < 1e-15:
        return 0.0
    z = abs(norm_ppf(p))
    hi = max(10.0, z * math.exp(2.0 / max(df, 0.5)) + 8.0)
    target = p if p > 0.5 else 1.0 - p
    while t_cdf(hi, df) < target:
        hi *= 2.0
    val = _invert_monotone(lambda u: t_cdf(u, df), target, 0.0, hi)
    return val if p > 0.5 else -val


def t_p2(t, df):
    if not (df > 0) or math.isnan(t):
        return nan
    if _HAS_SCIPY:
        return float(2.0 * st.t.sf(abs(t), df))
    if math.isinf(t):
        return 0.0
    return _betainc(0.5 * df, 0.5, df / (df + t * t))


def chi2_sf(x, df):
    if not (df > 0) or math.isnan(x):
        return nan
    if x <= 0:
        return 1.0
    return float(st.chi2.sf(x, df)) if _HAS_SCIPY else _gammaincc(0.5 * df, 0.5 * x)


def chi2_ppf(p, df):
    if not (df > 0) or not (0.0 < p < 1.0):
        return nan
    if _HAS_SCIPY:
        return float(st.chi2.ppf(p, df))
    hi = max(df + 10.0, 4.0)
    while 1.0 - chi2_sf(hi, df) < p:
        hi *= 2.0
    return _invert_monotone(lambda u: 1.0 - chi2_sf(u, df), p, 0.0, hi)


def f_sf(x, a, b):
    if not (a > 0 and b > 0) or math.isnan(x):
        return nan
    if x <= 0:
        return 1.0
    return float(st.f.sf(x, a, b)) if _HAS_SCIPY else _betainc(0.5 * b, 0.5 * a, b / (b + a * x))


def f_cdf(x, a, b):
    if not (a > 0 and b > 0) or math.isnan(x):
        return nan
    if x <= 0:
        return 0.0
    return float(st.f.cdf(x, a, b)) if _HAS_SCIPY else 1.0 - f_sf(x, a, b)


def f_ppf(p, a, b):
    if not (a > 0 and b > 0) or not (0.0 < p < 1.0):
        return nan
    if _HAS_SCIPY:
        return float(st.f.ppf(p, a, b))
    hi = 4.0
    while f_cdf(hi, a, b) < p:
        hi *= 2.0
    return _invert_monotone(lambda u: f_cdf(u, a, b), p, 0.0, hi)


def beta_ppf(p, a, b):
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    if _HAS_SCIPY:
        return float(st.beta.ppf(p, a, b))
    return _invert_monotone(lambda u: _betainc(a, b, u), p, 0.0, 1.0)


def ln_gamma(x):
    return float(_sp_special.gammaln(x)) if _HAS_SCIPY else math.lgamma(x)


def binom_pmf(k, n, p):
    k, n = int(k), int(n)
    if k < 0 or k > n:
        return 0.0
    if p <= 0.0:
        return 1.0 if k == 0 else 0.0
    if p >= 1.0:
        return 1.0 if k == n else 0.0
    if _HAS_SCIPY:
        return float(st.binom.pmf(k, n, p))
    return math.exp(
        math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
        + k * math.log(p) + (n - k) * math.log(1.0 - p)
    )


def binom_cdf(k, n, p):
    k, n = int(math.floor(k)), int(n)
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    return float(st.binom.cdf(k, n, p)) if _HAS_SCIPY else _betainc(n - k, k + 1, 1.0 - p)


def binom_sf_ge(k, n, p):
    k, n = int(math.ceil(k)), int(n)
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    return float(st.binom.sf(k - 1, n, p)) if _HAS_SCIPY else 1.0 - binom_cdf(k - 1, n, p)


def ptukey(q, k, df):
    """CDF of the studentized range distribution."""
    if q <= 0:
        return 0.0
    if _HAS_SCIPY:
        return float(st.studentized_range.cdf(q, k, df))
    u_nodes, u_w = np.polynomial.legendre.leggauss(24)
    z = 5.5 * u_nodes
    zw = 5.5 * u_w
    phi_z = np.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)
    Phi_z = 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))

    def range_prob(w: float) -> float:
        if w <= 0:
            return 0.0
        Phi_zw = 0.5 * (1.0 + np.vectorize(math.erf)((z + w) / math.sqrt(2.0)))
        diff = np.clip(Phi_zw - Phi_z, 0.0, 1.0)
        return float(k * np.sum(zw * phi_z * (diff ** (k - 1))))

    if df > 240:
        return min(1.0, max(0.0, range_prob(q)))
    sd_s = 1.0 / math.sqrt(2.0 * df)
    lo_s = max(1e-5, 1.0 - 7.0 * sd_s)
    hi_s = 1.0 + 8.0 * sd_s
    s_nodes, s_w = np.polynomial.legendre.leggauss(20)
    s = 0.5 * (hi_s - lo_s) * s_nodes + 0.5 * (hi_s + lo_s)
    sw = 0.5 * (hi_s - lo_s) * s_w
    log_pdf = (
        0.5 * df * math.log(0.5 * df) - math.lgamma(0.5 * df)
        + math.log(2.0) + (df - 1.0) * np.log(s) - 0.5 * df * s * s
    )
    pdf_s = np.exp(log_pdf)
    probs = np.array([range_prob(q * float(si)) for si in s])
    return float(np.clip(np.sum(sw * pdf_s * probs), 0.0, 1.0))


def qtukey(p, k, df):
    if k < 2 or not (df > 0) or not (0.0 < p < 1.0):
        return nan
    if _HAS_SCIPY:
        return float(st.studentized_range.ppf(p, k, df))
    hi = 6.0
    while ptukey(hi, k, df) < p:
        hi *= 1.8
    return _invert_monotone(lambda q: ptukey(q, k, df), p, 0.5, hi, tol=1e-6)


def grubbs_crit(n: int, alpha: float = 0.05, two_sided: bool = True) -> float:
    if n < 3:
        return nan
    p = alpha / (2.0 * n) if two_sided else alpha / n
    tc = abs(t_ppf(p, n - 2))
    return ((n - 1) / math.sqrt(n)) * math.sqrt(tc * tc / (n - 2 + tc * tc))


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
    if n < 3 or not (sdv > 0):
        return nan, nan
    a2 = -float(n)
    for i in range(n):
        fi = min(max(norm_cdf((s[i] - m) / sdv), 1e-15), 1 - 1e-15)
        fj = min(max(norm_cdf((s[n - 1 - i] - m) / sdv), 1e-15), 1 - 1e-15)
        a2 -= (2.0 * i + 1.0) / n * (math.log(fi) + math.log(1.0 - fj))
    a = a2 * (1.0 + 0.75 / n + 2.25 / (n * n))
    if a >= 0.6:
        p = math.exp(1.2937 - 5.709 * a + 0.0186 * a * a)
    elif a >= 0.34:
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
    if m2 <= 0:
        return nan, nan
    m3 = sum((v - m) ** 3 for v in x) / n
    m4 = sum((v - m) ** 4 for v in x) / n
    s = m3 / m2 ** 1.5
    k = m4 / (m2 * m2)
    jb = n / 6.0 * (s * s + (k - 3.0) ** 2 / 4.0)
    return jb, chi2_sf(jb, 2.0)


def plotting_positions(n):
    """Blom plotting positions for probability plots."""
    return [(i - 0.375) / (n + 0.25) for i in range(1, n + 1)]


def median_ranks(n):
    """Benard median rank plotting positions (i - 0.3) / (n + 0.4) used by Minitab for Weibull."""
    return [(i - 0.3) / (n + 0.4) for i in range(1, n + 1)]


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
    press = float(((resid / np.maximum(1.0 - lev, 1e-12)) ** 2).sum())
    r2_pred = 1.0 - press / sst if sst > 0 else nan
    return Ols(beta, se, fitted, resid, lev, inv, sse, sst, mse, r2, r2_adj, r2_pred, float(df), n, p)


def coef_p(b, se, df):
    t = b / se if se > 0 else nan
    return t, t_p2(t, df) if not math.isnan(t) else nan


def quad_form(m, v):
    v = np.asarray(v, dtype=float)
    return float(v @ m @ v)


# ---------------------------------------------------------------------------- distribution catalogue (Calc > Probability Distributions)
class _FallbackDist:
    def __init__(self, pdf_fn=None, cdf_fn=None, ppf_fn=None, pmf_fn=None):
        self._pdf = pdf_fn
        self._cdf = cdf_fn
        self._ppf = ppf_fn
        self._pmf = pmf_fn

    def pdf(self, x): return self._pdf(x)
    def pmf(self, k): return self._pmf(int(k))
    def cdf(self, x): return self._cdf(x)
    def ppf(self, q): return self._ppf(q)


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
        if self.name in ("Chi-Square", "F", "Exponential", "Weibull", "Lognormal"):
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


def _make_norm(p):
    if _HAS_SCIPY:
        return st.norm(p[0], p[1])
    mu, s = p[0], p[1]
    return _FallbackDist(
        pdf_fn=lambda x: norm_pdf((x - mu) / s) / s if s > 0 else nan,
        cdf_fn=lambda x: norm_cdf((x - mu) / s) if s > 0 else nan,
        ppf_fn=lambda q: mu + s * norm_ppf(q) if s > 0 else nan,
    )


def _make_t(p):
    if _HAS_SCIPY:
        return st.t(p[0])
    df = p[0]
    return _FallbackDist(
        pdf_fn=lambda x: math.exp(ln_gamma((df + 1) / 2) - ln_gamma(df / 2)) / math.sqrt(df * math.pi) * (1 + x * x / df) ** (-(df + 1) / 2),
        cdf_fn=lambda x: t_cdf(x, df),
        ppf_fn=lambda q: t_ppf(q, df),
    )


def _make_chi2(p):
    if _HAS_SCIPY:
        return st.chi2(p[0])
    df = p[0]
    return _FallbackDist(
        pdf_fn=lambda x: 0.0 if x <= 0 else math.exp((df / 2 - 1) * math.log(x) - x / 2 - (df / 2) * math.log(2) - ln_gamma(df / 2)),
        cdf_fn=lambda x: 0.0 if x <= 0 else 1.0 - chi2_sf(x, df),
        ppf_fn=lambda q: chi2_ppf(q, df),
    )


def _make_f(p):
    if _HAS_SCIPY:
        return st.f(p[0], p[1])
    a, b = p[0], p[1]
    return _FallbackDist(
        pdf_fn=lambda x: 0.0 if x <= 0 else math.exp(
            ln_gamma((a + b) / 2) - ln_gamma(a / 2) - ln_gamma(b / 2)
            + (a / 2) * math.log(a / b) + (a / 2 - 1) * math.log(x) - ((a + b) / 2) * math.log(1 + a * x / b)
        ),
        cdf_fn=lambda x: f_cdf(x, a, b),
        ppf_fn=lambda q: f_ppf(q, a, b),
    )


def _make_expon(p):
    if _HAS_SCIPY:
        return st.expon(scale=p[0])
    sc = p[0]
    return _FallbackDist(
        pdf_fn=lambda x: 0.0 if x < 0 or sc <= 0 else math.exp(-x / sc) / sc,
        cdf_fn=lambda x: 0.0 if x < 0 or sc <= 0 else 1.0 - math.exp(-x / sc),
        ppf_fn=lambda q: -sc * math.log(1.0 - q) if sc > 0 and 0 < q < 1 else nan,
    )


def _make_weibull(p):
    if _HAS_SCIPY:
        return st.weibull_min(p[0], scale=p[1])
    k, eta = p[0], p[1]
    return _FallbackDist(
        pdf_fn=lambda x: 0.0 if x <= 0 or k <= 0 or eta <= 0 else (k / eta) * ((x / eta) ** (k - 1)) * math.exp(-((x / eta) ** k)),
        cdf_fn=lambda x: 0.0 if x <= 0 or k <= 0 or eta <= 0 else 1.0 - math.exp(-((x / eta) ** k)),
        ppf_fn=lambda q: eta * ((-math.log(1.0 - q)) ** (1.0 / k)) if k > 0 and eta > 0 and 0 < q < 1 else nan,
    )


def _make_lognorm(p):
    if _HAS_SCIPY:
        return st.lognorm(s=p[1], scale=math.exp(p[0]))
    mu, sig = p[0], p[1]
    return _FallbackDist(
        pdf_fn=lambda x: 0.0 if x <= 0 or sig <= 0 else norm_pdf((math.log(x) - mu) / sig) / (x * sig),
        cdf_fn=lambda x: 0.0 if x <= 0 or sig <= 0 else norm_cdf((math.log(x) - mu) / sig),
        ppf_fn=lambda q: math.exp(mu + sig * norm_ppf(q)) if sig > 0 and 0 < q < 1 else nan,
    )


def _make_uniform(p):
    if _HAS_SCIPY:
        return st.uniform(p[0], p[1] - p[0])
    lo, hi = p[0], p[1]
    return _FallbackDist(
        pdf_fn=lambda x: 1.0 / (hi - lo) if hi > lo and lo <= x <= hi else 0.0,
        cdf_fn=lambda x: 0.0 if x <= lo else (1.0 if x >= hi else (x - lo) / (hi - lo)),
        ppf_fn=lambda q: lo + q * (hi - lo) if hi > lo and 0 <= q <= 1 else nan,
    )


def _make_binom(p):
    if _HAS_SCIPY:
        return st.binom(int(p[0]), p[1])
    n, pr = int(p[0]), p[1]
    return _FallbackDist(
        pmf_fn=lambda k: binom_pmf(k, n, pr),
        cdf_fn=lambda k: binom_cdf(k, n, pr),
        ppf_fn=lambda q: float(next((k for k in range(n + 1) if binom_cdf(k, n, pr) >= q), n)),
    )


def _make_poisson(p):
    if _HAS_SCIPY:
        return st.poisson(p[0])
    lam = p[0]

    def pmf(k):
        return 0.0 if k < 0 or lam < 0 else (1.0 if k == 0 else 0.0) if lam == 0 else math.exp(k * math.log(lam) - lam - math.lgamma(k + 1))

    def cdf(k):
        return 0.0 if k < 0 else (1.0 if lam <= 0 else _gammaincc(math.floor(k) + 1.0, lam))

    def ppf(q):
        if not (0 < q < 1) or lam <= 0:
            return 0.0
        k = max(0, int(lam + norm_ppf(q) * math.sqrt(lam) - 3))
        while cdf(k) < q:
            k += 1
        return float(k)

    return _FallbackDist(pmf_fn=pmf, cdf_fn=cdf, ppf_fn=ppf)


DISTS = [
    DistKind("Normal", [("Mean", 0.0), ("Std dev", 1.0)], False, _make_norm),
    DistKind("Student's t", [("Degrees of freedom", 10.0)], False, _make_t),
    DistKind("Chi-Square", [("Degrees of freedom", 5.0)], False, _make_chi2),
    DistKind("F", [("Numerator df", 5.0), ("Denominator df", 10.0)], False, _make_f),
    DistKind("Exponential", [("Mean", 1.0)], False, _make_expon),
    DistKind("Weibull", [("Shape (β)", 2.0), ("Scale (η)", 100.0)], False, _make_weibull),
    DistKind("Lognormal", [("Location (μ)", 0.0), ("Scale (σ)", 0.5)], False, _make_lognorm),
    DistKind("Uniform", [("Lower", 0.0), ("Upper", 1.0)], False, _make_uniform),
    DistKind("Binomial", [("Trials", 10.0), ("Event probability", 0.5)], True, _make_binom),
    DistKind("Poisson", [("Mean", 3.0)], True, _make_poisson),
]
