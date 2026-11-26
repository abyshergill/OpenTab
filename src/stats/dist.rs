use statrs::distribution::*;

pub fn norm_cdf(x: f64) -> f64 {
    Normal::new(0.0, 1.0).unwrap().cdf(x)
}
pub fn norm_pdf(x: f64) -> f64 {
    (-(x * x) / 2.0).exp() / (2.0 * std::f64::consts::PI).sqrt()
}
pub fn norm_ppf(p: f64) -> f64 {
    Normal::new(0.0, 1.0).unwrap().inverse_cdf(p.clamp(1e-300, 1.0 - 1e-16))
}
pub fn t_cdf(x: f64, df: f64) -> f64 {
    if df.is_infinite() || df > 1e7 { return norm_cdf(x); }
    StudentsT::new(0.0, 1.0, df).unwrap().cdf(x)
}
/// Two-sided p-value for a t statistic.
pub fn t_p2(t: f64, df: f64) -> f64 {
    (2.0 * t_cdf(-t.abs(), df)).min(1.0)
}
pub fn t_ppf(p: f64, df: f64) -> f64 {
    if df.is_infinite() || df > 1e7 { return norm_ppf(p); }
    StudentsT::new(0.0, 1.0, df).unwrap().inverse_cdf(p)
}
pub fn chi2_sf(x: f64, df: f64) -> f64 {
    if x <= 0.0 { return 1.0; }
    ChiSquared::new(df).unwrap().sf(x)
}
pub fn chi2_ppf(p: f64, df: f64) -> f64 {
    ChiSquared::new(df).unwrap().inverse_cdf(p)
}
pub fn f_cdf(x: f64, d1: f64, d2: f64) -> f64 {
    if x <= 0.0 { return 0.0; }
    FisherSnedecor::new(d1, d2).unwrap().cdf(x)
}
pub fn f_sf(x: f64, d1: f64, d2: f64) -> f64 {
    if x <= 0.0 { return 1.0; }
    FisherSnedecor::new(d1, d2).unwrap().sf(x)
}
pub fn beta_ppf(p: f64, a: f64, b: f64) -> f64 {
    if p <= 0.0 { return 0.0; }
    if p >= 1.0 { return 1.0; }
    Beta::new(a, b).unwrap().inverse_cdf(p)
}
pub fn ln_gamma(x: f64) -> f64 {
    statrs::function::gamma::ln_gamma(x)
}
pub fn binom_cdf(k: f64, n: u64, p: f64) -> f64 {
    if k < 0.0 { return 0.0; }
    Binomial::new(p, n).unwrap().cdf(k as u64)
}
pub fn binom_sf_ge(k: u64, n: u64, p: f64) -> f64 {
    // P(X >= k)
    if k == 0 { return 1.0; }
    1.0 - Binomial::new(p, n).unwrap().cdf(k - 1)
}

/// A named distribution used by the Probability Distributions tool.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum DistKind { Normal, T, ChiSq, F, Exponential, Uniform, Binomial, Poisson }
impl DistKind {
    pub const ALL: [DistKind; 8] = [Self::Normal, Self::T, Self::ChiSq, Self::F, Self::Exponential, Self::Uniform, Self::Binomial, Self::Poisson];
    pub fn name(&self) -> &'static str {
        match self {
            Self::Normal => "Normal", Self::T => "Student's t", Self::ChiSq => "Chi-Square", Self::F => "F",
            Self::Exponential => "Exponential", Self::Uniform => "Uniform", Self::Binomial => "Binomial", Self::Poisson => "Poisson",
        }
    }
    /// Parameter labels (up to 2) with defaults.
    pub fn params(&self) -> Vec<(&'static str, f64)> {
        match self {
            Self::Normal => vec![("Mean", 0.0), ("Std dev", 1.0)],
            Self::T => vec![("Degrees of freedom", 10.0)],
            Self::ChiSq => vec![("Degrees of freedom", 5.0)],
            Self::F => vec![("Numerator df", 5.0), ("Denominator df", 10.0)],
            Self::Exponential => vec![("Mean", 1.0)],
            Self::Uniform => vec![("Lower", 0.0), ("Upper", 1.0)],
            Self::Binomial => vec![("Trials", 10.0), ("Event probability", 0.5)],
            Self::Poisson => vec![("Mean", 3.0)],
        }
    }
    pub fn is_discrete(&self) -> bool { matches!(self, Self::Binomial | Self::Poisson) }
    pub fn pdf(&self, p: &[f64], x: f64) -> f64 {
        match self {
            Self::Normal => Normal::new(p[0], p[1]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::T => StudentsT::new(0.0, 1.0, p[0]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::ChiSq => ChiSquared::new(p[0]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::F => FisherSnedecor::new(p[0], p[1]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::Exponential => Exp::new(1.0 / p[0]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::Uniform => Uniform::new(p[0], p[1]).map(|d| d.pdf(x)).unwrap_or(f64::NAN),
            Self::Binomial => Binomial::new(p[1], p[0] as u64).map(|d| d.pmf(x.round().max(0.0) as u64)).unwrap_or(f64::NAN),
            Self::Poisson => Poisson::new(p[0]).map(|d| d.pmf(x.round().max(0.0) as u64)).unwrap_or(f64::NAN),
        }
    }
    pub fn cdf(&self, p: &[f64], x: f64) -> f64 {
        match self {
            Self::Normal => Normal::new(p[0], p[1]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::T => StudentsT::new(0.0, 1.0, p[0]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::ChiSq => ChiSquared::new(p[0]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::F => FisherSnedecor::new(p[0], p[1]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::Exponential => Exp::new(1.0 / p[0]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::Uniform => Uniform::new(p[0], p[1]).map(|d| d.cdf(x)).unwrap_or(f64::NAN),
            Self::Binomial => if x < 0.0 { 0.0 } else { Binomial::new(p[1], p[0] as u64).map(|d| d.cdf(x.floor() as u64)).unwrap_or(f64::NAN) },
            Self::Poisson => if x < 0.0 { 0.0 } else { Poisson::new(p[0]).map(|d| d.cdf(x.floor() as u64)).unwrap_or(f64::NAN) },
        }
    }
    pub fn inv(&self, p: &[f64], q: f64) -> f64 {
        match self {
            Self::Normal => Normal::new(p[0], p[1]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::T => StudentsT::new(0.0, 1.0, p[0]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::ChiSq => ChiSquared::new(p[0]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::F => FisherSnedecor::new(p[0], p[1]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::Exponential => Exp::new(1.0 / p[0]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::Uniform => Uniform::new(p[0], p[1]).map(|d| d.inverse_cdf(q)).unwrap_or(f64::NAN),
            Self::Binomial => Binomial::new(p[1], p[0] as u64).map(|d| d.inverse_cdf(q) as f64).unwrap_or(f64::NAN),
            Self::Poisson => Poisson::new(p[0]).map(|d| d.inverse_cdf(q) as f64).unwrap_or(f64::NAN),
        }
    }
    /// Reasonable x-range for plotting.
    pub fn plot_range(&self, p: &[f64]) -> (f64, f64) {
        if self.is_discrete() {
            return (0.0, self.inv(p, 0.9995).max(1.0));
        }
        let lo = match self { Self::ChiSq | Self::F | Self::Exponential => 0.0, _ => self.inv(p, 0.0005) };
        let hi = self.inv(p, 0.9995);
        (lo, hi)
    }
}
