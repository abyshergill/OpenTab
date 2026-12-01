use super::dist::*;

pub fn sum(x: &[f64]) -> f64 { x.iter().sum() }
pub fn mean(x: &[f64]) -> f64 { if x.is_empty() { f64::NAN } else { sum(x) / x.len() as f64 } }
pub fn var(x: &[f64]) -> f64 {
    let n = x.len();
    if n < 2 { return f64::NAN; }
    let m = mean(x);
    x.iter().map(|v| (v - m).powi(2)).sum::<f64>() / (n as f64 - 1.0)
}
pub fn sd(x: &[f64]) -> f64 { var(x).sqrt() }
pub fn sorted(x: &[f64]) -> Vec<f64> {
    let mut v = x.to_vec();
    v.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    v
}
/// Quantile with the (n+1)p interpolation convention (same as Minitab).
pub fn quantile_sorted(s: &[f64], p: f64) -> f64 {
    let n = s.len();
    if n == 0 { return f64::NAN; }
    let pos = p * (n as f64 + 1.0);
    if pos <= 1.0 { return s[0]; }
    if pos >= n as f64 { return s[n - 1]; }
    let lo = pos.floor() as usize;
    let frac = pos - lo as f64;
    s[lo - 1] + frac * (s[lo] - s[lo - 1])
}
pub fn median(x: &[f64]) -> f64 { quantile_sorted(&sorted(x), 0.5) }
pub fn skewness(x: &[f64]) -> f64 {
    let n = x.len() as f64;
    if n < 3.0 { return f64::NAN; }
    let (m, s) = (mean(x), sd(x));
    if s == 0.0 { return f64::NAN; }
    n / ((n - 1.0) * (n - 2.0)) * x.iter().map(|v| ((v - m) / s).powi(3)).sum::<f64>()
}
pub fn kurtosis(x: &[f64]) -> f64 {
    let n = x.len() as f64;
    if n < 4.0 { return f64::NAN; }
    let (m, s) = (mean(x), sd(x));
    if s == 0.0 { return f64::NAN; }
    let t = x.iter().map(|v| ((v - m) / s).powi(4)).sum::<f64>();
    n * (n + 1.0) / ((n - 1.0) * (n - 2.0) * (n - 3.0)) * t - 3.0 * (n - 1.0).powi(2) / ((n - 2.0) * (n - 3.0))
}

#[derive(Clone, Debug, Default)]
pub struct Desc {
    pub n: usize, pub mean: f64, pub sem: f64, pub sd: f64, pub var: f64, pub cv: f64,
    pub min: f64, pub q1: f64, pub median: f64, pub q3: f64, pub max: f64,
    pub range: f64, pub iqr: f64, pub sum: f64, pub skew: f64, pub kurt: f64,
}
pub fn describe(x: &[f64]) -> Desc {
    let s = sorted(x);
    let n = x.len();
    let m = mean(x);
    let sdv = sd(x);
    let (q1, q3) = (quantile_sorted(&s, 0.25), quantile_sorted(&s, 0.75));
    Desc {
        n, mean: m, sem: sdv / (n as f64).sqrt(), sd: sdv, var: sdv * sdv, cv: 100.0 * sdv / m,
        min: s.first().copied().unwrap_or(f64::NAN), q1, median: quantile_sorted(&s, 0.5), q3,
        max: s.last().copied().unwrap_or(f64::NAN),
        range: s.last().copied().unwrap_or(f64::NAN) - s.first().copied().unwrap_or(f64::NAN),
        iqr: q3 - q1, sum: sum(x), skew: skewness(x), kurt: kurtosis(x),
    }
}

/// Average ranks (ties share the mean rank) plus tie-group sizes.
pub fn ranks(x: &[f64]) -> (Vec<f64>, Vec<usize>) {
    let mut idx: Vec<usize> = (0..x.len()).collect();
    idx.sort_by(|&a, &b| x[a].partial_cmp(&x[b]).unwrap_or(std::cmp::Ordering::Equal));
    let mut r = vec![0.0; x.len()];
    let mut ties = vec![];
    let mut i = 0;
    while i < idx.len() {
        let mut j = i;
        while j + 1 < idx.len() && x[idx[j + 1]] == x[idx[i]] { j += 1; }
        let avg = (i + j) as f64 / 2.0 + 1.0;
        for k in i..=j { r[idx[k]] = avg; }
        ties.push(j - i + 1);
        i = j + 1;
    }
    (r, ties)
}

pub fn pearson(x: &[f64], y: &[f64]) -> f64 {
    let (mx, my) = (mean(x), mean(y));
    let (mut sxy, mut sxx, mut syy) = (0.0, 0.0, 0.0);
    for (a, b) in x.iter().zip(y) {
        sxy += (a - mx) * (b - my);
        sxx += (a - mx).powi(2);
        syy += (b - my).powi(2);
    }
    sxy / (sxx * syy).sqrt()
}
pub fn covariance(x: &[f64], y: &[f64]) -> f64 {
    let (mx, my) = (mean(x), mean(y));
    x.iter().zip(y).map(|(a, b)| (a - mx) * (b - my)).sum::<f64>() / (x.len() as f64 - 1.0)
}
pub fn spearman(x: &[f64], y: &[f64]) -> f64 { pearson(&ranks(x).0, &ranks(y).0) }
pub fn corr_p(r: f64, n: usize) -> f64 {
    if n < 3 { return f64::NAN; }
    if r.abs() >= 1.0 { return 0.0; }
    let t = r * ((n as f64 - 2.0) / (1.0 - r * r)).sqrt();
    t_p2(t, n as f64 - 2.0)
}

/// Anderson-Darling statistic (adjusted A*) and p-value for normality.
pub fn anderson_darling(x: &[f64]) -> (f64, f64) {
    let s = sorted(x);
    let n = s.len();
    let (m, sdv) = (mean(&s), sd(&s));
    if n < 3 || !(sdv > 0.0) { return (f64::NAN, f64::NAN); }
    let nf = n as f64;
    let mut a2 = -nf;
    for i in 0..n {
        let fi = norm_cdf((s[i] - m) / sdv).clamp(1e-15, 1.0 - 1e-15);
        let fj = norm_cdf((s[n - 1 - i] - m) / sdv).clamp(1e-15, 1.0 - 1e-15);
        a2 -= (2.0 * (i as f64) + 1.0) / nf * (fi.ln() + (1.0 - fj).ln());
    }
    let a = a2 * (1.0 + 0.75 / nf + 2.25 / (nf * nf));
    let p = if a >= 0.6 { (1.2937 - 5.709 * a + 0.0186 * a * a).exp() }
        else if a >= 0.34 { (0.9177 - 4.279 * a - 1.38 * a * a).exp() }
        else if a > 0.2 { 1.0 - (-8.318 + 42.796 * a - 59.938 * a * a).exp() }
        else { 1.0 - (-13.436 + 101.14 * a - 223.73 * a * a).exp() };
    (a2, p.clamp(0.0, 1.0))
}

/// Jarque–Bera test.
pub fn jarque_bera(x: &[f64]) -> (f64, f64) {
    let n = x.len() as f64;
    let m = mean(x);
    let m2 = x.iter().map(|v| (v - m).powi(2)).sum::<f64>() / n;
    if !(m2 > 0.0) { return (f64::NAN, f64::NAN); }
    let m3 = x.iter().map(|v| (v - m).powi(3)).sum::<f64>() / n;
    let m4 = x.iter().map(|v| (v - m).powi(4)).sum::<f64>() / n;
    let s = m3 / m2.powf(1.5);
    let k = m4 / (m2 * m2);
    let jb = n / 6.0 * (s * s + (k - 3.0).powi(2) / 4.0);
    (jb, chi2_sf(jb, 2.0))
}

/// Normal-scores for probability plots (Blom plotting positions).
pub fn plotting_positions(n: usize) -> Vec<f64> {
    (1..=n).map(|i| (i as f64 - 0.375) / (n as f64 + 0.25)).collect()
}

/// Benard median-rank plotting positions (i − 0.3) / (n + 0.4), used for Weibull plots.
pub fn median_ranks(n: usize) -> Vec<f64> {
    (1..=n).map(|i| (i as f64 - 0.3) / (n as f64 + 0.4)).collect()
}
