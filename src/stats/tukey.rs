//! Studentized range distribution (for Tukey HSD) via numerical integration.
use super::dist::*;

fn simpson<F: Fn(f64) -> f64>(f: F, a: f64, b: f64, n: usize) -> f64 {
    let n = if n % 2 == 1 { n + 1 } else { n };
    let h = (b - a) / n as f64;
    let mut s = f(a) + f(b);
    for i in 1..n {
        s += f(a + i as f64 * h) * if i % 2 == 1 { 4.0 } else { 2.0 };
    }
    s * h / 3.0
}

/// P(range of k std normals <= w)
fn range_cdf(w: f64, k: f64) -> f64 {
    if w <= 0.0 { return 0.0; }
    let g = |z: f64| norm_pdf(z) * (norm_cdf(z) - norm_cdf(z - w)).max(0.0).powf(k - 1.0);
    (k * simpson(g, -8.0, 8.0 + w.min(8.0), 160)).clamp(0.0, 1.0)
}

/// CDF of the studentized range with k groups and nu degrees of freedom.
pub fn ptukey(q: f64, k: f64, nu: f64) -> f64 {
    if q <= 0.0 { return 0.0; }
    if nu > 5000.0 { return range_cdf(q, k); }
    // s = sqrt(chi2_nu / nu); density in log space
    let lc = (nu / 2.0) * nu.ln() - ((nu / 2.0 - 1.0) * 2f64.ln() + ln_gamma(nu / 2.0));
    let dens = |s: f64| (lc + (nu - 1.0) * s.ln() - nu * s * s / 2.0).exp();
    let hi = 1.0 + 8.0 / nu.sqrt();
    let lo = (1.0 - 6.0 / nu.sqrt()).max(1e-4);
    let f = |s: f64| dens(s) * range_cdf(q * s, k);
    let total = simpson(f, lo, hi.max(2.0), 80);
    total.clamp(0.0, 1.0)
}

pub fn qtukey(p: f64, k: f64, nu: f64) -> f64 {
    let (mut lo, mut hi) = (0.0, 60.0);
    for _ in 0..40 {
        let mid = 0.5 * (lo + hi);
        if ptukey(mid, k, nu) < p { lo = mid } else { hi = mid }
    }
    0.5 * (lo + hi)
}
