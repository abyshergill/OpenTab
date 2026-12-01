//! Small dense linear-algebra helpers: least squares and symmetric eigen-decomposition.
use super::ols::{invert, Matrix};

/// Least-squares coefficients via the normal equations. None if X'X is singular.
pub fn lstsq(x: &Matrix, y: &[f64]) -> Option<Vec<f64>> {
    let p = x.first()?.len();
    let mut xtx = vec![vec![0.0; p]; p];
    let mut xty = vec![0.0; p];
    for (row, yi) in x.iter().zip(y) {
        for a in 0..p {
            xty[a] += row[a] * yi;
            for b in 0..p { xtx[a][b] += row[a] * row[b]; }
        }
    }
    let inv = invert(&xtx)?;
    Some((0..p).map(|a| (0..p).map(|b| inv[a][b] * xty[b]).sum()).collect())
}

pub fn matvec(x: &Matrix, b: &[f64]) -> Vec<f64> {
    x.iter().map(|r| r.iter().zip(b).map(|(a, c)| a * c).sum()).collect()
}

/// Cyclic Jacobi eigen-decomposition of a symmetric matrix.
/// Returns (eigenvalues, eigenvectors as columns: vecs[i][j] = component i of vector j).
pub fn sym_eigen(a: &Matrix) -> (Vec<f64>, Matrix) {
    let n = a.len();
    let mut m = a.clone();
    let mut v: Matrix = (0..n).map(|i| (0..n).map(|j| if i == j { 1.0 } else { 0.0 }).collect()).collect();
    for _ in 0..100 {
        let off: f64 = (0..n).flat_map(|i| (0..n).filter(move |&j| j != i).map(move |j| (i, j))).map(|(i, j)| m[i][j] * m[i][j]).sum();
        if off < 1e-22 { break; }
        for p in 0..n {
            for q in p + 1..n {
                if m[p][q].abs() < 1e-300 { continue; }
                let theta = (m[q][q] - m[p][p]) / (2.0 * m[p][q]);
                let t = theta.signum() / (theta.abs() + (theta * theta + 1.0).sqrt());
                let t = if theta == 0.0 { 1.0 } else { t };
                let c = 1.0 / (t * t + 1.0).sqrt();
                let s = t * c;
                for k in 0..n {
                    let (mkp, mkq) = (m[k][p], m[k][q]);
                    m[k][p] = c * mkp - s * mkq;
                    m[k][q] = s * mkp + c * mkq;
                }
                for k in 0..n {
                    let (mpk, mqk) = (m[p][k], m[q][k]);
                    m[p][k] = c * mpk - s * mqk;
                    m[q][k] = s * mpk + c * mqk;
                }
                for k in 0..n {
                    let (vkp, vkq) = (v[k][p], v[k][q]);
                    v[k][p] = c * vkp - s * vkq;
                    v[k][q] = s * vkp + c * vkq;
                }
            }
        }
    }
    ((0..n).map(|i| m[i][i]).collect(), v)
}
