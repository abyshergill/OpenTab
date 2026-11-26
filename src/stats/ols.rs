use super::dist::*;

pub type Matrix = Vec<Vec<f64>>;

/// Gauss–Jordan inverse with partial pivoting. Returns None if singular.
pub fn invert(a: &Matrix) -> Option<Matrix> {
    let n = a.len();
    let mut m: Matrix = a.iter().enumerate().map(|(i, r)| {
        let mut row = r.clone();
        row.extend((0..n).map(|j| if i == j { 1.0 } else { 0.0 }));
        row
    }).collect();
    for c in 0..n {
        let piv = (c..n).max_by(|&i, &j| m[i][c].abs().partial_cmp(&m[j][c].abs()).unwrap())?;
        if m[piv][c].abs() < 1e-12 { return None; }
        m.swap(c, piv);
        let d = m[c][c];
        for v in m[c].iter_mut() { *v /= d; }
        for r in 0..n {
            if r != c {
                let f = m[r][c];
                if f != 0.0 {
                    for k in 0..2 * n { let t = m[c][k]; m[r][k] -= f * t; }
                }
            }
        }
    }
    Some(m.into_iter().map(|r| r[n..].to_vec()).collect())
}

pub struct Ols {
    pub beta: Vec<f64>,
    pub se: Vec<f64>,
    pub xtx_inv: Matrix,
    pub fitted: Vec<f64>,
    pub resid: Vec<f64>,
    pub leverage: Vec<f64>,
    pub sse: f64,
    pub sst: f64,
    pub n: usize,
    pub p: usize,
    pub df_resid: f64,
    pub mse: f64,
    pub r2: f64,
    pub r2_adj: f64,
    pub r2_pred: f64,
}

/// Ordinary least squares. `x` is row-major design matrix (rows = observations).
/// `has_intercept` controls how SST is computed (corrected vs. uncorrected).
pub fn fit(x: &Matrix, y: &[f64], has_intercept: bool) -> Option<Ols> {
    let n = y.len();
    let p = x.first()?.len();
    if n <= p { return None; }
    let mut xtx = vec![vec![0.0; p]; p];
    let mut xty = vec![0.0; p];
    for i in 0..n {
        for a in 0..p {
            xty[a] += x[i][a] * y[i];
            for b in a..p { xtx[a][b] += x[i][a] * x[i][b]; }
        }
    }
    for a in 0..p { for b in 0..a { xtx[a][b] = xtx[b][a]; } }
    let inv = invert(&xtx)?;
    let beta: Vec<f64> = (0..p).map(|a| (0..p).map(|b| inv[a][b] * xty[b]).sum()).collect();
    let fitted: Vec<f64> = (0..n).map(|i| (0..p).map(|a| x[i][a] * beta[a]).sum()).collect();
    let resid: Vec<f64> = y.iter().zip(&fitted).map(|(a, b)| a - b).collect();
    let sse: f64 = resid.iter().map(|r| r * r).sum();
    let ybar = if has_intercept { y.iter().sum::<f64>() / n as f64 } else { 0.0 };
    let sst: f64 = y.iter().map(|v| (v - ybar).powi(2)).sum();
    let df_resid = (n - p) as f64;
    let mse = sse / df_resid;
    let leverage: Vec<f64> = (0..n).map(|i| {
        let mut h = 0.0;
        for a in 0..p { for b in 0..p { h += x[i][a] * inv[a][b] * x[i][b]; } }
        h
    }).collect();
    let press: f64 = resid.iter().zip(&leverage).map(|(e, h)| (e / (1.0 - h).max(1e-12)).powi(2)).sum();
    let dft = if has_intercept { n as f64 - 1.0 } else { n as f64 };
    let r2 = if sst > 0.0 { 1.0 - sse / sst } else { f64::NAN };
    Some(Ols {
        se: (0..p).map(|a| (mse * inv[a][a]).sqrt()).collect(),
        beta, xtx_inv: inv, fitted, resid, leverage, sse, sst, n, p, df_resid, mse, r2,
        r2_adj: 1.0 - (sse / df_resid) / (sst / dft),
        r2_pred: 1.0 - press / sst,
    })
}

/// Prediction-variance multiplier x' (X'X)^-1 x
pub fn quad_form(inv: &Matrix, x: &[f64]) -> f64 {
    let p = x.len();
    let mut h = 0.0;
    for a in 0..p { for b in 0..p { h += x[a] * inv[a][b] * x[b]; } }
    h
}

pub fn coef_p(beta: f64, se: f64, df: f64) -> (f64, f64) {
    let t = beta / se;
    (t, t_p2(t, df))
}
