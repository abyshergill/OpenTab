//! Extended Minitab analyses: 1-Sample Z, Grubbs outlier test, 2^k factorial DOE, PCA, NP / U charts,
//! Capability Sixpack, crossed Gage R&R (MSA) and Weibull reliability.
use super::spc::{c4, control_plot, d2, d3, flag_table, special_causes, ALL_TESTS};
use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*, linalg, ols};

fn s(x: impl ToString) -> String { x.to_string() }
fn line(name: &str, pts: Vec<[f64; 2]>, tone: Tone, dashed: bool, width: f32) -> Item { Item::Line { name: name.into(), pts, tone, dashed, width } }
fn points(name: &str, pts: Vec<[f64; 2]>, tone: Tone, radius: f32) -> Item { Item::Points { name: name.into(), pts, tone, radius } }
fn vline(name: &str, x: f64, tone: Tone, dashed: bool) -> Item { Item::VLine { name: name.into(), x, tone, dashed } }
fn hline(name: &str, y: f64, tone: Tone, dashed: bool) -> Item { Item::HLine { name: name.into(), y, tone, dashed } }
fn linspace(a: f64, b: f64, n: usize) -> Vec<f64> { (0..n).map(|i| a + (b - a) * i as f64 / (n - 1) as f64).collect() }
fn max_of(x: &[f64]) -> f64 { x.iter().cloned().fold(f64::NEG_INFINITY, f64::max) }
fn min_of(x: &[f64]) -> f64 { x.iter().cloned().fold(f64::INFINITY, f64::min) }

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    match kind {
        Kind::OneSampleZ => one_sample_z(ws, p),
        Kind::OutlierTest => outlier_test(ws, p),
        Kind::FactorialAnova => factorial_anova(ws, p),
        Kind::PCA => pca(ws, p),
        Kind::NPChart => np_chart(ws, p),
        Kind::UChart => u_chart(ws, p),
        Kind::CapabilitySixpack => capability_sixpack(ws, p),
        Kind::GageRR => gage_rr(ws, p),
        Kind::WeibullAnalysis => weibull(ws, p),
        _ => Err("Unsupported analysis".into()),
    }
}

// ------------------------------------------------------------------------------------------- 1-Sample Z
fn one_sample_z(ws: &Worksheet, p: &Params) -> Res {
    need(!p.a.is_empty(), "Select at least one sample column.")?;
    need(p.sigma > 0.0, "Known standard deviation (σ) must be positive.")?;
    let alpha = 1.0 - p.conf / 100.0;
    let mut out = vec![
        Block::Heading("One-Sample Z".into()),
        Block::Note(format!("The assumed standard deviation = {}", f4(p.sigma))),
        Block::Note(format!("Null hypothesis H₀: μ = {}   ·   Alternative H₁: μ {} {}   (α = {})", f4(p.mu0), p.alt.sym(), f4(p.mu0), fa(alpha))),
    ];
    let (mut desc, mut inf) = (vec![], vec![]);
    let mut first_fit: Option<(String, f64, f64, f64, f64)> = None;
    for &c in &p.a {
        let x = ws.nums(c);
        let nm = ws.col_label(c);
        need(!x.is_empty(), &format!("Column “{nm}” has no numeric values."))?;
        let n = x.len();
        let m = mean(&x);
        let se = p.sigma / (n as f64).sqrt();
        let (z, pv, lo, hi) = z_inference(m, p.mu0, se, p.conf, p.alt);
        desc.push(vec![nm.clone(), s(n), f4(m), f4(if n >= 2 { sd(&x) } else { f64::NAN }), f4(se), ci_str(lo, hi)]);
        inf.push(vec![nm.clone(), f4(z), fp(pv), if pv < alpha { "Reject H₀".into() } else { "Fail to reject H₀".into() }]);
        if first_fit.is_none() { first_fit = Some((nm, m, se, lo, hi)); }
    }
    out.push(table(&["Variable", "N", "Mean", "StDev", "SE Mean", &ci_title(p.conf, p.alt)], desc));
    out.push(table(&["Variable", "Z-Value", "P-Value", "Decision"], inf));
    if let Some((nm, m, se, lo, hi)) = first_fit {
        let span = (4.0 * se).max((m - p.mu0).abs() * 1.4).max(1e-6);
        let xs = linspace(m.min(p.mu0) - span, m.max(p.mu0) + span, 160);
        let mut sp = PlotSpec::new(&format!("Sampling Distribution for {nm}"), &nm, "Density");
        sp.items.push(line("Normal(x̄, σ/√n)", xs.iter().map(|x| [*x, norm_pdf((x - m) / se) / se]).collect(), Tone::Series(0), false, 2.0));
        sp.items.push(vline(&format!("x̄ = {}", f4(m)), m, Tone::Accent, false));
        sp.items.push(vline(&format!("μ₀ = {}", f4(p.mu0)), p.mu0, Tone::Danger, true));
        if lo.is_finite() { sp.items.push(vline("CI", lo, Tone::Good, true)); }
        if hi.is_finite() { sp.items.push(vline("CI", hi, Tone::Good, true)); }
        sp.legend = true;
        sp.height = 280.0;
        out.push(Block::Plot(sp));
    }
    Ok(out)
}

// ------------------------------------------------------------------------------------------- Grubbs outlier test
fn outlier_test(ws: &Worksheet, p: &Params) -> Res {
    need(!p.a.is_empty(), "Select at least one numeric column.")?;
    let alpha = (if p.alpha > 0.0 && p.alpha < 1.0 { p.alpha } else { 1.0 - p.conf / 100.0 }).clamp(0.001, 0.5);
    let two = p.alt == Alt::TwoSided;
    let alt_desc = match p.alt { Alt::TwoSided => "Smallest or largest data value is an outlier", Alt::Less => "Smallest data value is an outlier", Alt::Greater => "Largest data value is an outlier" };
    let mut out = vec![
        Block::Heading("Outlier Test (Grubbs' Test)".into()),
        Block::Note(format!("Null hypothesis: All data values come from the same normal population   ·   Alternative: {alt_desc} (α = {})", fa(alpha))),
    ];
    let (mut rows, mut plots) = (vec![], vec![]);
    for &c in &p.a {
        let nm = ws.col_label(c);
        let indexed: Vec<(usize, f64)> = ws.num_opt(c).iter().enumerate().filter_map(|(r, v)| v.map(|v| (r + 1, v))).collect();
        need(indexed.len() >= 3, &format!("“{nm}” needs at least 3 non-missing observations for Grubbs' test."))?;
        let vals: Vec<f64> = indexed.iter().map(|x| x.1).collect();
        let n = vals.len();
        let (m, sdv) = (mean(&vals), sd(&vals));
        need(sdv > 0.0, &format!("“{nm}” has zero standard deviation."))?;
        // first extreme value (ties keep the earliest row, like Python's max/min)
        let score = |v: f64| match p.alt { Alt::Less => m - v, Alt::Greater => v - m, Alt::TwoSided => (v - m).abs() };
        let (row_idx, ext) = indexed.iter().fold(indexed[0], |best, cur| if score(cur.1) > score(best.1) { *cur } else { best });
        let g = score(ext) / sdv;
        let g_crit = grubbs_crit(n, alpha, two);
        let nf = n as f64;
        let g_max = (nf - 1.0) / nf.sqrt();
        let pv = if g >= g_max - 1e-14 { 0.0 } else {
            let t2 = (nf - 2.0) * g * g / (g_max * g_max - g * g).max(1e-30);
            let tail = 1.0 - t_cdf(t2.sqrt(), nf - 2.0);
            ((if two { 2.0 * nf } else { nf }) * tail).min(1.0)
        };
        let flagged = pv < alpha;
        rows.push(vec![nm.clone(), s(n), f4(m), f4(sdv), f4(min_of(&vals)), f4(max_of(&vals)), f4(g), f4(g_crit), fp(pv),
            if flagged { format!("Row {row_idx} ({})", f4(ext)) } else { "None".into() }]);
        let mut sp = PlotSpec::new(&format!("Outlier Plot of {nm}"), &nm, "");
        sp.items.push(points("Observation", indexed.iter().filter(|(r, _)| !(flagged && *r == row_idx)).map(|(_, v)| [*v, 1.0]).collect(), Tone::Series(0), 4.0));
        if flagged { sp.items.push(points(&format!("Outlier (Row {row_idx})"), vec![[ext, 1.0]], Tone::Danger, 6.0)); }
        sp.items.push(vline(&format!("Mean = {}", f4(m)), m, Tone::Good, false));
        if p.alt != Alt::Greater { sp.items.push(vline(&format!("Lower crit = {}", f4(m - g_crit * sdv)), m - g_crit * sdv, Tone::Danger, true)); }
        if p.alt != Alt::Less { sp.items.push(vline(&format!("Upper crit = {}", f4(m + g_crit * sdv)), m + g_crit * sdv, Tone::Danger, true)); }
        sp.y_ticks = vec![(1.0, nm.clone())];
        sp.legend = true;
        sp.height = 240.0;
        plots.push(Block::Plot(sp));
    }
    out.push(table(&["Variable", "N", "Mean", "StDev", "Min", "Max", "G", "G Crit", "P-Value", "Smallest/Largest Outlier"], rows));
    out.extend(plots);
    Ok(out)
}

// ------------------------------------------------------------------------------------------- Analyze Factorial Design
fn factorial_anova(ws: &Worksheet, p: &Params) -> Res {
    let yc = first(&p.a, "Response (Y)")?;
    need(p.b.len() >= 2, "Select at least 2 factor columns for Analyze Factorial Design.")?;
    need(!p.b.contains(&yc), "The response column cannot also be a factor.")?;
    let y_opt = ws.num_opt(yc);
    let fac: Vec<Vec<Option<String>>> = p.b.iter().map(|&c| ws.cats(c)).collect();
    let n_rows = fac.iter().map(|f| f.len()).chain(std::iter::once(y_opt.len())).min().unwrap_or(0);
    let valid: Vec<usize> = (0..n_rows).filter(|&r| y_opt[r].is_some() && fac.iter().all(|f| f[r].is_some())).collect();
    need(valid.len() >= 4, "Not enough complete runs to analyze factorial design.")?;
    let y: Vec<f64> = valid.iter().map(|&r| y_opt[r].unwrap()).collect();
    let k = p.b.len();
    let fac_names = names(ws, &p.b);

    // code each factor onto [-1, +1] (numeric or text; multi-level text spread across [-1, +1])
    let mut coded: Vec<Vec<f64>> = vec![];
    let mut level_rows = vec![];
    for j in 0..k {
        let raw: Vec<String> = valid.iter().map(|&r| fac[j][r].clone().unwrap()).collect();
        let lvls = level_sort(raw.clone());
        need(lvls.len() >= 2, &format!("Factor “{}” must have at least 2 levels.", fac_names[j]))?;
        let nums: Option<Vec<f64>> = raw.iter().map(|v| v.trim().parse::<f64>().ok()).collect();
        let cv: Vec<f64> = match nums {
            Some(v) => {
                let (lo, hi) = (min_of(&v), max_of(&v));
                let (mid, half) = (0.5 * (lo + hi), 0.5 * (hi - lo));
                level_rows.push(vec![fac_names[j].clone(), s(lvls.len()), f4(lo), f4(hi)]);
                v.iter().map(|x| if half > 0.0 { (x - mid) / half } else { 0.0 }).collect()
            }
            None => {
                level_rows.push(vec![fac_names[j].clone(), s(lvls.len()), lvls[0].clone(), lvls[lvls.len() - 1].clone()]);
                let step = 2.0 / (lvls.len() - 1) as f64;
                raw.iter().map(|v| -1.0 + step * lvls.iter().position(|l| l == v).unwrap() as f64).collect()
            }
        };
        coded.push(cv);
    }
    let include_2way = p.flag1;
    let mut terms: Vec<(String, Vec<f64>, u8)> = vec![("Constant".into(), vec![1.0; y.len()], 0)];
    for j in 0..k { terms.push((fac_names[j].clone(), coded[j].clone(), 1)); }
    if include_2way {
        for i in 0..k { for j in i + 1..k {
            terms.push((format!("{}*{}", fac_names[i], fac_names[j]), coded[i].iter().zip(&coded[j]).map(|(a, b)| a * b).collect(), 2));
        } }
    }
    let n = y.len();
    let pt = terms.len();
    let x: ols::Matrix = (0..n).map(|r| terms.iter().map(|t| t.1[r]).collect()).collect();
    let alpha = 1.0 - p.conf / 100.0;
    let resp = ws.col_label(yc);
    let mut out = vec![
        Block::Heading(format!("Factorial Regression: {resp} versus {}", fac_names.join(", "))),
        table(&["Factor", "Levels", "Low (-1)", "High (+1)"], level_rows),
    ];
    let mut abs_t: Vec<(String, f64)> = vec![];
    let (t_crit, ref_label, fitted, resid);
    if let Some(fit) = ols::fit(&x, &y, true) {
        let df_err = fit.df_resid;
        t_crit = t_ppf(1.0 - alpha / 2.0, df_err).abs();
        let mut coef_rows = vec![];
        for (i, (tname, _, kind)) in terms.iter().enumerate() {
            let (b, se) = (fit.beta[i], fit.se[i]);
            let (tv, pv) = ols::coef_p(b, se, df_err);
            coef_rows.push(vec![tname.clone(), if *kind == 0 { String::new() } else { f4(2.0 * b) }, f4(b), f4(se), f4(tv), fp(pv)]);
            if *kind != 0 && tv.is_finite() { abs_t.push((tname.clone(), tv.abs())); }
        }
        let ym = mean(&y);
        let sst: f64 = y.iter().map(|v| (v - ym).powi(2)).sum();
        let (sse, mse) = (fit.sse, fit.mse);
        let ssm = (sst - sse).max(0.0);
        let df_m = (pt - 1) as f64;
        let x_main: ols::Matrix = x.iter().map(|r| r[..=k].to_vec()).collect();
        let b_main = linalg::lstsq(&x_main, &y).ok_or("Design matrix is collinear; check duplicate factors or missing combinations.")?;
        let sse_main: f64 = y.iter().zip(linalg::matvec(&x_main, &b_main)).map(|(a, b)| (a - b).powi(2)).sum();
        let (ss_lin, ss_2w) = ((sst - sse_main).max(0.0), (sse_main - sse).max(0.0));
        let (df_lin, df_2w) = (k as f64, df_m - k as f64);
        let frow = |name: &str, ss: f64, df: f64| vec![name.into(), f4(df), f4(ss), f4(ss / df), f4(ss / df / mse), fp(f_sf(ss / df / mse, df, df_err))];
        let mut anova = vec![frow("Model", ssm, df_m), frow("  Linear", ss_lin, df_lin)];
        if include_2way && df_2w > 0.0 { anova.push(frow("  2-Way Interactions", ss_2w, df_2w)); }
        anova.push(vec!["Error".into(), f4(df_err), f4(sse), f4(mse), String::new(), String::new()]);
        anova.push(vec!["Total".into(), s(n - 1), f4(sst), String::new(), String::new(), String::new()]);
        out.push(Block::Stats(vec![
            ("S".into(), f4(mse.sqrt())), ("R-sq".into(), format!("{:.2}%", 100.0 * fit.r2)), ("R-sq(adj)".into(), format!("{:.2}%", 100.0 * fit.r2_adj)),
            ("R-sq(pred)".into(), if fit.r2_pred.is_finite() { format!("{:.2}%", 100.0 * fit.r2_pred.max(0.0)) } else { "*".into() }),
        ]));
        out.push(Block::Heading("Coded Coefficients".into()));
        out.push(table(&["Term", "Effect", "Coef", "SE Coef", "T-Value", "P-Value"], coef_rows));
        out.push(Block::Heading("Analysis of Variance".into()));
        out.push(table(&["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], anova));
        ref_label = format!("t({}, df={}) = {}", fa(alpha), df_err, f4(t_crit));
        fitted = fit.fitted.clone();
        resid = fit.resid.clone();
    } else {
        // unreplicated / saturated design → Lenth's pseudo standard error (Minitab's method)
        let beta = linalg::lstsq(&x, &y).ok_or("Design matrix is collinear; check duplicate factors or missing combinations.")?;
        let effects: Vec<f64> = beta[1..].iter().map(|b| 2.0 * b).collect();
        let abs_e: Vec<f64> = effects.iter().map(|e| e.abs()).collect();
        let s0 = 1.5 * median(&abs_e);
        let trimmed: Vec<f64> = abs_e.iter().cloned().filter(|e| *e < 2.5 * s0).collect();
        let pse = 1.5 * median(if trimmed.is_empty() { &abs_e } else { &trimmed });
        let df_l = (effects.len() as f64 / 3.0).max(1.0);
        t_crit = t_ppf(1.0 - alpha / 2.0, df_l).abs();
        let mut coef_rows = vec![vec!["Constant".into(), String::new(), f4(beta[0]), "*".into(), "*".into(), "*".into()]];
        for (i, (tname, _, _)) in terms.iter().enumerate().skip(1) {
            let eff = effects[i - 1];
            let tv = if pse > 0.0 { eff / pse } else { f64::NAN };
            let pv = if tv.is_finite() { t_p2(tv, df_l) } else { f64::NAN };
            coef_rows.push(vec![tname.clone(), f4(eff), f4(beta[i]), f4(0.5 * pse), f4(tv), fp(pv)]);
            if tv.is_finite() { abs_t.push((tname.clone(), tv.abs())); }
        }
        out.push(Block::Note(format!("Unreplicated / saturated design: using Lenth's Pseudo Standard Error (PSE = {})", f4(pse))));
        out.push(Block::Heading("Coded Coefficients (Lenth's Method)".into()));
        out.push(table(&["Term", "Effect", "Coef", "SE Coef", "T-Ratio", "P-Value"], coef_rows));
        ref_label = format!("Lenth ME = {}", f4(t_crit));
        fitted = linalg::matvec(&x, &beta);
        resid = y.iter().zip(&fitted).map(|(a, b)| a - b).collect();
    }

    if !abs_t.is_empty() {
        abs_t.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
        let mut sp = PlotSpec::new(&format!("Pareto Chart of the Standardized Effects (response is {resp}, α = {})", fa(alpha)), "Standardized Effect (|T|)", "Term");
        sp.items.push(Item::HBars { name: "|T|".into(), bars: abs_t.iter().enumerate().map(|(i, (_, v))| (i as f64 + 1.0, *v, 0.62)).collect(), tone: Tone::Series(0) });
        sp.items.push(vline(&ref_label, t_crit, Tone::Danger, true));
        sp.y_ticks = abs_t.iter().enumerate().map(|(i, (n, _))| (i as f64 + 1.0, n.clone())).collect();
        sp.legend = true;
        sp.height = (42.0 * abs_t.len() as f32 + 110.0).max(280.0);
        out.push(Block::Plot(sp));
    }
    // main effects plot: mean response at the low and high coded level of every factor
    let grand = mean(&y);
    let mut me = PlotSpec::new(&format!("Main Effects Plot for {resp}"), "Factor Level (Coded)", &format!("Mean of {resp}"));
    let mut pos = 1.0;
    for j in 0..k {
        let side = |hi: bool| { let v: Vec<f64> = y.iter().zip(&coded[j]).filter(|(_, c)| (**c > 0.0) == hi).map(|(y, _)| *y).collect(); if v.is_empty() { grand } else { mean(&v) } };
        let pts = vec![[pos, side(false)], [pos + 0.8, side(true)]];
        me.items.push(line(&fac_names[j], pts.clone(), Tone::Series(j), false, 2.0));
        me.items.push(points("", pts, Tone::Series(j), 4.0));
        me.x_ticks.push((pos, format!("{}(−)", fac_names[j])));
        me.x_ticks.push((pos + 0.8, format!("{}(+)", fac_names[j])));
        pos += 1.8;
    }
    me.items.push(hline("Grand mean", grand, Tone::Muted, true));
    me.legend = true;
    out.push(Block::Plot(me));
    if resid.iter().any(|r| r.abs() > 1e-12) {
        let mut rp = PlotSpec::new("Residuals Versus Fits", "Fitted Value", "Residual");
        rp.items.push(points("Residual", fitted.iter().zip(&resid).map(|(f, r)| [*f, *r]).collect(), Tone::Series(0), 3.8));
        rp.items.push(hline("0", 0.0, Tone::Muted, true));
        out.push(Block::Plot(rp));
    }
    Ok(out)
}

// ------------------------------------------------------------------------------------------- PCA
fn pca(ws: &Worksheet, p: &Params) -> Res {
    need(p.a.len() >= 2, "Select at least 2 numeric variables for Principal Components Analysis.")?;
    let cols: Vec<Vec<Option<f64>>> = p.a.iter().map(|&c| ws.num_opt(c)).collect();
    let n_rows = cols.iter().map(|c| c.len()).min().unwrap_or(0);
    let rows: Vec<Vec<f64>> = (0..n_rows).filter(|&r| cols.iter().all(|c| c[r].is_some())).map(|r| cols.iter().map(|c| c[r].unwrap()).collect()).collect();
    need(rows.len() >= 3, "Need at least 3 complete rows across the selected variables.")?;
    let k = p.a.len();
    let n = rows.len();
    let col = |j: usize| rows.iter().map(|r| r[j]).collect::<Vec<f64>>();
    let means: Vec<f64> = (0..k).map(|j| mean(&col(j))).collect();
    let sds: Vec<f64> = (0..k).map(|j| sd(&col(j))).collect();
    let use_corr = p.flag1;
    if use_corr { need(sds.iter().all(|s| *s > 0.0), "Cannot use Correlation matrix when a variable has zero variance.")?; }
    let z: Vec<Vec<f64>> = rows.iter().map(|r| (0..k).map(|j| if use_corr { (r[j] - means[j]) / sds[j] } else { r[j] - means[j] }).collect()).collect();
    let mat: ols::Matrix = (0..k).map(|a| (0..k).map(|b| z.iter().map(|r| r[a] * r[b]).sum::<f64>() / (n as f64 - 1.0)).collect()).collect();
    let (vals, vecs) = linalg::sym_eigen(&mat);
    let mut order: Vec<usize> = (0..k).collect();
    order.sort_by(|&a, &b| vals[b].partial_cmp(&vals[a]).unwrap_or(std::cmp::Ordering::Equal));
    let eig: Vec<f64> = order.iter().map(|&i| vals[i].max(0.0)).collect();
    // eigenvector columns in order; sign convention: largest-magnitude loading positive
    let mut ev: Vec<Vec<f64>> = order.iter().map(|&j| (0..k).map(|i| vecs[i][j]).collect()).collect();
    for v in ev.iter_mut() {
        let mi = (0..k).max_by(|&a, &b| v[a].abs().partial_cmp(&v[b].abs()).unwrap()).unwrap();
        if v[mi] < 0.0 { for x in v.iter_mut() { *x = -*x; } }
    }
    let tot: f64 = { let t: f64 = eig.iter().sum(); if t > 0.0 { t } else { 1.0 } };
    let props: Vec<f64> = eig.iter().map(|e| e / tot).collect();
    let pc: Vec<String> = (1..=k).map(|j| format!("PC{j}")).collect();
    let names = names(ws, &p.a);
    let mut cum = 0.0;
    let eig_rows = (0..k).map(|j| { cum += props[j]; vec![pc[j].clone(), f4(eig[j]), format!("{:.2}%", 100.0 * props[j]), format!("{:.2}%", 100.0 * cum)] }).collect();
    let mut hdr: Vec<&str> = vec!["Variable"];
    hdr.extend(pc.iter().map(|s| s.as_str()));
    let load_rows = (0..k).map(|i| { let mut r = vec![names[i].clone()]; r.extend((0..k).map(|j| format!("{:.4}", ev[j][i]))); r }).collect();
    let mut out = vec![
        Block::Heading(format!("Principal Component Analysis: {}", names.join(", "))),
        Block::Note(format!("Eigenanalysis of the {}   ·   N = {n} complete observations", if use_corr { "Correlation Matrix" } else { "Covariance Matrix" })),
        table(&["Component", "Eigenvalue", "Proportion", "Cumulative"], eig_rows),
        Block::Heading("Eigenvectors (Loadings)".into()),
        table(&hdr, load_rows),
    ];
    let mut scree = PlotSpec::new("Scree Plot", "Component Number", "Eigenvalue");
    let pts: Vec<[f64; 2]> = (0..k).map(|j| [j as f64 + 1.0, eig[j]]).collect();
    scree.items.push(line("Eigenvalue", pts.clone(), Tone::Series(0), false, 2.0));
    scree.items.push(points("Eigenvalue", pts, Tone::Series(0), 4.2));
    if use_corr { scree.items.push(hline("Kaiser criterion (1.0)", 1.0, Tone::Muted, true)); }
    scree.x_ticks = (0..k).map(|j| (j as f64 + 1.0, pc[j].clone())).collect();
    out.push(Block::Plot(scree));
    let scores: Vec<[f64; 2]> = z.iter().map(|r| [(0..k).map(|i| r[i] * ev[0][i]).sum(), (0..k).map(|i| r[i] * ev[1][i]).sum()]).collect();
    let mut sc = PlotSpec::new(&format!("Score Plot (PC1: {:.1}%, PC2: {:.1}%)", 100.0 * props[0], 100.0 * props[1]), "First Component (PC1)", "Second Component (PC2)");
    sc.items.push(points("Observation", scores, Tone::Series(1), 3.8));
    sc.items.push(hline("", 0.0, Tone::Muted, true));
    sc.items.push(vline("", 0.0, Tone::Muted, true));
    out.push(Block::Plot(sc));
    Ok(out)
}

// ------------------------------------------------------------------------------------------- NP & U charts
fn pairs(ws: &Worksheet, p: &Params, what: &str, default: f64) -> Result<Vec<(f64, f64)>, String> {
    let d = ws.num_opt(first(&p.a, what)?);
    let sizes: Vec<Option<f64>> = match p.b.first() { Some(&b) => ws.num_opt(b), None => vec![Some(default); d.len()] };
    let v: Vec<(f64, f64)> = d.iter().zip(&sizes).filter_map(|(a, b)| Some(((*a)?, (*b)?))).collect();
    need(v.len() >= 2, "Need at least two subgroups.")?;
    Ok(v)
}

fn np_chart(ws: &Worksheet, p: &Params) -> Res {
    let pr = pairs(ws, p, "Number of defectives", p.subgroup as f64)?;
    need(pr.iter().all(|(x, n)| *n > 0.0 && *x >= 0.0 && x <= n), "Defectives must be between 0 and the subgroup size.")?;
    let pbar = pr.iter().map(|a| a.0).sum::<f64>() / pr.iter().map(|a| a.1).sum::<f64>();
    let xs: Vec<f64> = pr.iter().map(|a| a.0).collect();
    let npbar = mean(&pr.iter().map(|a| a.1).collect::<Vec<_>>()) * pbar;
    let sd_n = |n: f64| (n * pbar * (1.0 - pbar)).max(0.0).sqrt();
    let ucl: Vec<f64> = pr.iter().map(|(_, n)| (n * pbar + 3.0 * sd_n(*n)).min(*n)).collect();
    let lcl: Vec<f64> = pr.iter().map(|(_, n)| (n * pbar - 3.0 * sd_n(*n)).max(0.0)).collect();
    let flags: Vec<Vec<u8>> = xs.iter().enumerate().map(|(i, v)| if *v > ucl[i] || *v < lcl[i] { vec![1] } else { vec![] }).collect();
    let mut out = vec![
        Block::Heading("NP Chart".into()),
        Block::Stats(vec![("np̄".into(), f4(npbar)), ("p̄".into(), f4(pbar)), ("Subgroups".into(), s(xs.len())), ("UCL".into(), f4(*ucl.last().unwrap())), ("LCL".into(), f4(*lcl.last().unwrap()))]),
        Block::Plot(control_plot("NP Chart", "Sample Count (NP)", &xs, npbar, &lcl, &ucl, &flags, "Sample")),
    ];
    out.push(flag_table(&flags, "Sample").unwrap_or(Block::Note("✓ No points beyond 3σ control limits on the NP chart.".into())));
    Ok(out)
}

fn u_chart(ws: &Worksheet, p: &Params) -> Res {
    let pr = pairs(ws, p, "Number of defects", p.subgroup.max(1) as f64)?;
    need(pr.iter().all(|(c, n)| *n > 0.0 && *c >= 0.0), "Defects must be ≥ 0 and inspection units > 0.")?;
    let ubar = pr.iter().map(|a| a.0).sum::<f64>() / pr.iter().map(|a| a.1).sum::<f64>();
    let us: Vec<f64> = pr.iter().map(|(c, n)| c / n).collect();
    let ucl: Vec<f64> = pr.iter().map(|(_, n)| ubar + 3.0 * (ubar / n).max(0.0).sqrt()).collect();
    let lcl: Vec<f64> = pr.iter().map(|(_, n)| (ubar - 3.0 * (ubar / n).max(0.0).sqrt()).max(0.0)).collect();
    let flags: Vec<Vec<u8>> = us.iter().enumerate().map(|(i, v)| if *v > ucl[i] || *v < lcl[i] { vec![1] } else { vec![] }).collect();
    let mut out = vec![
        Block::Heading("U Chart".into()),
        Block::Stats(vec![("ū (Defects / Unit)".into(), f4(ubar)), ("Subgroups".into(), s(us.len())), ("UCL".into(), f4(*ucl.last().unwrap())), ("LCL".into(), f4(*lcl.last().unwrap()))]),
        Block::Plot(control_plot("U Chart", "Sample Count per Unit (U)", &us, ubar, &lcl, &ucl, &flags, "Sample")),
    ];
    out.push(flag_table(&flags, "Sample").unwrap_or(Block::Note("✓ No points beyond 3σ control limits on the U chart.".into())));
    Ok(out)
}

// ------------------------------------------------------------------------------------------- Capability Sixpack
fn capability_sixpack(ws: &Worksheet, p: &Params) -> Res {
    let c = first(&p.a, "Variable")?;
    let x = ws.nums(c);
    let nm = ws.col_label(c);
    need(x.len() >= 4, "Capability Sixpack needs at least 4 observations.")?;
    let (lsl, usl, target) = (Params::lim(&p.lsl), Params::lim(&p.usl), Params::lim(&p.target));
    need(lsl.is_some() || usl.is_some(), "Enter at least one specification limit (LSL or USL).")?;
    if let (Some(l), Some(u)) = (lsl, usl) { need(u > l, "USL must be greater than LSL.")?; }
    let (m, sd_o) = (mean(&x), sd(&x));
    need(sd_o > 0.0, "Standard deviation is zero.")?;
    let sub_n = p.subgroup.max(1);
    let (sd_w, mut p1, mut p2);
    if sub_n <= 1 {
        let mrs: Vec<f64> = x.windows(2).map(|w| (w[1] - w[0]).abs()).collect();
        let mrbar = mean(&mrs);
        sd_w = if mrbar > 0.0 { mrbar / 1.128 } else { sd_o };
        let fl = special_causes(&x, m, sd_w, &ALL_TESTS);
        p1 = control_plot(&format!("I Chart of {nm}"), "Individual Value", &x, m, &[m - 3.0 * sd_w], &[m + 3.0 * sd_w], &fl, "Observation");
        let mr_ucl = 3.267 * mrbar;
        let mut mr_x = vec![f64::NAN]; mr_x.extend(&mrs);
        let mut mr_f: Vec<Vec<u8>> = vec![vec![]]; mr_f.extend(mrs.iter().map(|v| if *v > mr_ucl { vec![1] } else { vec![] }));
        p2 = control_plot(&format!("Moving Range Chart of {nm}"), "Moving Range", &mr_x, mrbar, &[0.0], &[mr_ucl], &mr_f, "Observation");
    } else {
        let groups: Vec<&[f64]> = x.chunks(sub_n).filter(|g| g.len() == sub_n).collect();
        need(groups.len() >= 2, "Need at least 2 complete subgroups.")?;
        let means: Vec<f64> = groups.iter().map(|g| mean(g)).collect();
        let ranges: Vec<f64> = groups.iter().map(|g| max_of(g) - min_of(g)).collect();
        let (xbb, rbar) = (mean(&means), mean(&ranges));
        sd_w = if rbar > 0.0 { rbar / d2(sub_n) } else { sd_o };
        let se = sd_w / (sub_n as f64).sqrt();
        let fl = special_causes(&means, xbb, se, &ALL_TESTS);
        p1 = control_plot(&format!("Xbar Chart of {nm}"), "Subgroup Mean", &means, xbb, &[xbb - 3.0 * se], &[xbb + 3.0 * se], &fl, "Subgroup");
        let du = rbar * (1.0 + 3.0 * d3(sub_n) / d2(sub_n));
        let dl = (rbar * (1.0 - 3.0 * d3(sub_n) / d2(sub_n))).max(0.0);
        let rf: Vec<Vec<u8>> = ranges.iter().map(|r| if *r > du || *r < dl { vec![1] } else { vec![] }).collect();
        p2 = control_plot(&format!("R Chart of {nm}"), "Subgroup Range", &ranges, rbar, &[dl], &[du], &rf, "Subgroup");
    }
    p1.height = 260.0;
    p2.height = 260.0;
    // last 25 observations
    let tail = &x[x.len().saturating_sub(25)..];
    let off = x.len() - tail.len();
    let mut p3 = PlotSpec::new(&format!("Last {} Observations", tail.len()), "Observation", &nm);
    let pts: Vec<[f64; 2]> = tail.iter().enumerate().map(|(i, v)| [(off + i + 1) as f64, *v]).collect();
    p3.items.push(line("", pts.clone(), Tone::Series(2), false, 1.5));
    p3.items.push(points("Value", pts, Tone::Series(2), 3.8));
    p3.items.push(hline(&format!("Mean = {}", f4(m)), m, Tone::Good, true));
    p3.height = 260.0;
    // capability histogram (density) with within / overall normal curves
    let nb = ((x.len() as f64).sqrt() * 1.5).round().clamp(6.0, 20.0) as usize;
    let (lo, hi) = (min_of(&x), max_of(&x));
    let wb = if hi > lo { (hi - lo) / nb as f64 } else { 1.0 };
    let mut counts = vec![0usize; nb];
    for v in &x { counts[(((v - lo) / wb) as usize).min(nb - 1)] += 1; }
    let mut p4 = PlotSpec::new("Capability Histogram", &nm, "Density");
    p4.items.push(Item::Bars { name: "Data".into(), bars: counts.iter().enumerate().map(|(i, c)| (lo + (i as f64 + 0.5) * wb, *c as f64 / (x.len() as f64 * wb), wb * 0.92)).collect(), tone: Tone::Series(0) });
    let gx = linspace(lo.min(lsl.unwrap_or(lo)) - 0.5 * sd_o, hi.max(usl.unwrap_or(hi)) + 0.5 * sd_o, 140);
    p4.items.push(line("Within", gx.iter().map(|g| [*g, norm_pdf((g - m) / sd_w) / sd_w]).collect(), Tone::Danger, false, 2.0));
    p4.items.push(line("Overall", gx.iter().map(|g| [*g, norm_pdf((g - m) / sd_o) / sd_o]).collect(), Tone::Accent, true, 1.8));
    if let Some(l) = lsl { p4.items.push(vline(&format!("LSL = {}", f4(l)), l, Tone::Danger, true)); }
    if let Some(t) = target { p4.items.push(vline(&format!("Target = {}", f4(t)), t, Tone::Good, false)); }
    if let Some(u) = usl { p4.items.push(vline(&format!("USL = {}", f4(u)), u, Tone::Danger, true)); }
    p4.legend = true;
    p4.height = 260.0;
    // normal probability plot
    let sx = sorted(&x);
    let zs: Vec<f64> = plotting_positions(sx.len()).into_iter().map(norm_ppf).collect();
    let (a2, ad_p) = anderson_darling(&sx);
    let mut p5 = PlotSpec::new(&format!("Normal Prob Plot (AD = {}, P = {})", f4(a2), fp(ad_p)), &nm, "Normal Score (Z)");
    p5.items.push(points("Data", sx.iter().zip(&zs).map(|(v, z)| [*v, *z]).collect(), Tone::Series(0), 3.4));
    p5.items.push(line("Fit", vec![[m - 3.0 * sd_o, -3.0], [m + 3.0 * sd_o, 3.0]], Tone::Danger, false, 1.8));
    p5.height = 260.0;
    let cap = |sig: f64| {
        let cp = match (lsl, usl) { (Some(l), Some(u)) => (u - l) / (6.0 * sig), _ => f64::NAN };
        let cpl = lsl.map_or(f64::NAN, |l| (m - l) / (3.0 * sig));
        let cpu = usl.map_or(f64::NAN, |u| (u - m) / (3.0 * sig));
        let cpk = [cpl, cpu].into_iter().filter(|v| v.is_finite()).fold(f64::NAN, f64::min);
        let ppm = lsl.map_or(0.0, |l| 1e6 * norm_cdf((l - m) / sig)) + usl.map_or(0.0, |u| 1e6 * (1.0 - norm_cdf((u - m) / sig)));
        (cp, cpl, cpu, cpk, ppm)
    };
    let (cp, cpl, cpu, cpk, ppm_w) = cap(sd_w);
    let (pp, ppl, ppu, ppk, ppm_o) = cap(sd_o);
    let mut p6 = PlotSpec::new(&format!("Capability Plot (Cpk = {}, Ppk = {})", f4(cpk), f4(ppk)), &nm, "");
    p6.items.push(line("Within (±3σ)", vec![[m - 3.0 * sd_w, 3.0], [m + 3.0 * sd_w, 3.0]], Tone::Danger, false, 3.0));
    p6.items.push(points("", vec![[m - 3.0 * sd_w, 3.0], [m, 3.0], [m + 3.0 * sd_w, 3.0]], Tone::Danger, 4.5));
    p6.items.push(line("Overall (±3s)", vec![[m - 3.0 * sd_o, 2.0], [m + 3.0 * sd_o, 2.0]], Tone::Accent, false, 3.0));
    p6.items.push(points("", vec![[m - 3.0 * sd_o, 2.0], [m, 2.0], [m + 3.0 * sd_o, 2.0]], Tone::Accent, 4.5));
    if let (Some(l), Some(u)) = (lsl, usl) {
        p6.items.push(line("Specs", vec![[l, 1.0], [u, 1.0]], Tone::Good, false, 3.0));
        p6.items.push(points("", vec![[l, 1.0], [u, 1.0]], Tone::Good, 4.5));
    }
    p6.y_ticks = vec![(1.0, "Specs".into()), (2.0, "Overall".into()), (3.0, "Within".into())];
    p6.height = 260.0;
    let _ = c4;
    Ok(vec![
        Block::Heading(format!("Process Capability Sixpack Report for {nm}")),
        Block::Stats(vec![
            ("N".into(), s(x.len())), ("Mean".into(), f4(m)), ("StDev (Within)".into(), f4(sd_w)), ("StDev (Overall)".into(), f4(sd_o)),
            ("Cp".into(), f4(cp)), ("Cpk".into(), f4(cpk)), ("Pp".into(), f4(pp)), ("Ppk".into(), f4(ppk)), ("PPM Total (Overall)".into(), format!("{ppm_o:.1}")),
        ]),
        table(&["Metric", "Within (Potential)", "Overall (Performance)"], vec![
            vec!["StDev".into(), f4(sd_w), f4(sd_o)], vec!["Cp / Pp".into(), f4(cp), f4(pp)], vec!["CPL / PPL".into(), f4(cpl), f4(ppl)],
            vec!["CPU / PPU".into(), f4(cpu), f4(ppu)], vec!["Cpk / Ppk".into(), f4(cpk), f4(ppk)], vec!["Expected PPM Total".into(), format!("{ppm_w:.1}"), format!("{ppm_o:.1}")],
        ]),
        Block::Plot(p1), Block::Plot(p2), Block::Plot(p3), Block::Plot(p4), Block::Plot(p5), Block::Plot(p6),
    ])
}

// ------------------------------------------------------------------------------------------- Gage R&R (crossed, ANOVA method)
fn gage_rr(ws: &Worksheet, p: &Params) -> Res {
    let mc = first(&p.a, "Measurement data")?;
    let pc = opt(p.c, "Select a column for “Part numbers”.")?;
    let oc = opt(p.d, "Select a column for “Operators”.")?;
    need(mc != pc && mc != oc && pc != oc, "Measurement, Part, and Operator must be three distinct columns.")?;
    let (y, parts_raw, ops_raw) = (ws.num_opt(mc), ws.cats(pc), ws.cats(oc));
    let n_rows = y.len().min(parts_raw.len()).min(ops_raw.len());
    let triples: Vec<(String, String, f64)> = (0..n_rows).filter_map(|r| Some((parts_raw[r].clone()?, ops_raw[r].clone()?, y[r]?))).collect();
    need(triples.len() >= 6, "Not enough complete (Part, Operator, Measurement) rows for Gage R&R.")?;
    let parts = level_sort(triples.iter().map(|t| t.0.clone()).collect());
    let ops = level_sort(triples.iter().map(|t| t.1.clone()).collect());
    let (a, b) = (parts.len(), ops.len());
    need(a >= 2 && b >= 2, "Gage R&R Crossed requires at least 2 parts and 2 operators.")?;
    let mut cells: Vec<Vec<Vec<f64>>> = vec![vec![vec![]; b]; a];
    for (pt, op, v) in &triples {
        let (i, j) = (parts.iter().position(|x| x == pt).unwrap(), ops.iter().position(|x| x == op).unwrap());
        cells[i][j].push(*v);
    }
    let counts: Vec<usize> = cells.iter().flatten().map(|c| c.len()).collect();
    let r = *counts.iter().min().unwrap();
    need(r >= 1, "Every Part × Operator combination must have at least 1 measurement (crossed design).")?;
    need(*counts.iter().max().unwrap() == r, "Balanced crossed Gage R&R requires an equal number of replicates per Part × Operator cell.")?;
    let (af, bf, rf) = (a as f64, b as f64, r as f64);
    let all: Vec<f64> = cells.iter().flatten().flatten().copied().collect();
    let grand = mean(&all);
    let part_m: Vec<f64> = cells.iter().map(|row| mean(&row.iter().flatten().copied().collect::<Vec<_>>())).collect();
    let op_m: Vec<f64> = (0..b).map(|j| mean(&cells.iter().flat_map(|row| row[j].iter().copied()).collect::<Vec<_>>())).collect();
    let cell_m: Vec<Vec<f64>> = cells.iter().map(|row| row.iter().map(|c| mean(c)).collect()).collect();
    let ss_part = bf * rf * part_m.iter().map(|m| (m - grand).powi(2)).sum::<f64>();
    let ss_op = af * rf * op_m.iter().map(|m| (m - grand).powi(2)).sum::<f64>();
    let ss_sub = rf * cell_m.iter().flatten().map(|m| (m - grand).powi(2)).sum::<f64>();
    let ss_int = (ss_sub - ss_part - ss_op).max(0.0);
    let ss_rep: f64 = if r >= 2 { cells.iter().zip(&cell_m).map(|(row, mrow)| row.iter().zip(mrow).map(|(c, m)| c.iter().map(|v| (v - m).powi(2)).sum::<f64>()).sum::<f64>()).sum() } else { 0.0 };
    let ss_tot = ss_part + ss_op + ss_int + ss_rep;
    let (df_p, df_o) = (af - 1.0, bf - 1.0);
    let df_i = df_p * df_o;
    let df_r = af * bf * (rf - 1.0);
    let (ms_p, ms_o) = (ss_part / df_p, ss_op / df_o);
    let ms_i = if df_i > 0.0 { ss_int / df_i } else { 0.0 };
    let total_n = s(a * b * r - 1);
    let blank = || String::new();
    let mut anova: Vec<(String, Vec<Vec<String>>)> = vec![];
    let pool = if r >= 2 {
        let ms_r = ss_rep / df_r;
        let f_i = if ms_r > 0.0 { ms_i / ms_r } else { f64::NAN };
        let p_i = if f_i.is_finite() { f_sf(f_i, df_i, df_r) } else { 1.0 };
        let (fp_w, fo_w) = (if ms_i > 0.0 { ms_p / ms_i } else { f64::NAN }, if ms_i > 0.0 { ms_o / ms_i } else { f64::NAN });
        anova.push(("Two-Way ANOVA Table With Interaction".into(), vec![
            vec!["Part".into(), f4(df_p), f4(ss_part), f4(ms_p), f4(fp_w), fp(f_sf(fp_w, df_p, df_i))],
            vec!["Operator".into(), f4(df_o), f4(ss_op), f4(ms_o), f4(fo_w), fp(f_sf(fo_w, df_o, df_i))],
            vec!["Part * Operator".into(), f4(df_i), f4(ss_int), f4(ms_i), f4(f_i), fp(p_i)],
            vec!["Repeatability".into(), f4(df_r), f4(ss_rep), f4(ms_r), blank(), blank()],
            vec!["Total".into(), total_n.clone(), f4(ss_tot), blank(), blank(), blank()],
        ]));
        // Minitab: drop the interaction (pool it into repeatability) when its p-value exceeds 0.25
        p_i > 0.25 && p.flag2
    } else { true };
    let (var_rep, var_int, var_op, var_part);
    if pool {
        let (df_e, ss_e) = (df_i + df_r, ss_int + ss_rep);
        let ms_e = ss_e / df_e;
        let (f_p, f_o) = (if ms_e > 0.0 { ms_p / ms_e } else { f64::NAN }, if ms_e > 0.0 { ms_o / ms_e } else { f64::NAN });
        anova.push(("Two-Way ANOVA Table Without Interaction (Pooled, α = 0.25)".into(), vec![
            vec!["Part".into(), f4(df_p), f4(ss_part), f4(ms_p), f4(f_p), fp(f_sf(f_p, df_p, df_e))],
            vec!["Operator".into(), f4(df_o), f4(ss_op), f4(ms_o), f4(f_o), fp(f_sf(f_o, df_o, df_e))],
            vec!["Repeatability".into(), f4(df_e), f4(ss_e), f4(ms_e), blank(), blank()],
            vec!["Total".into(), total_n, f4(ss_tot), blank(), blank(), blank()],
        ]));
        var_rep = ms_e.max(0.0);
        var_int = 0.0;
        var_op = ((ms_o - ms_e) / (af * rf)).max(0.0);
        var_part = ((ms_p - ms_e) / (bf * rf)).max(0.0);
    } else {
        let ms_r = ss_rep / df_r;
        var_rep = ms_r.max(0.0);
        var_int = ((ms_i - ms_r) / rf).max(0.0);
        var_op = ((ms_o - ms_i) / (af * rf)).max(0.0);
        var_part = ((ms_p - ms_i) / (bf * rf)).max(0.0);
    }
    let var_repro = var_op + var_int;
    let var_grr = var_rep + var_repro;
    let var_tot = var_grr + var_part;
    let tol = Params::lim(&p.tolerance).filter(|t| *t > 0.0);
    let mut sources = vec![("Total Gage R&R", var_grr), ("  Repeatability", var_rep), ("  Reproducibility", var_repro), ("    Operator", var_op)];
    if !pool { sources.push(("    Operator*Part", var_int)); }
    sources.push(("Part-to-Part", var_part));
    sources.push(("Total Variation", var_tot));
    let sd_tot = if var_tot > 0.0 { var_tot.sqrt() } else { 0.0 };
    let mut eval_hdr = vec!["Source", "StdDev (SD)", "Study Var (6 × SD)", "%Study Var (%SV)"];
    if tol.is_some() { eval_hdr.push("%Tolerance (SV / Tol)"); }
    let (mut vc_rows, mut ev_rows) = (vec![], vec![]);
    for (name, vc) in &sources {
        vc_rows.push(vec![name.to_string(), f4(*vc), format!("{:.2}%", if var_tot > 0.0 { 100.0 * vc / var_tot } else { 0.0 })]);
        let sdi = vc.sqrt();
        let mut row = vec![name.to_string(), f4(sdi), f4(6.0 * sdi), format!("{:.2}%", if sd_tot > 0.0 { 100.0 * sdi / sd_tot } else { 0.0 })];
        if let Some(t) = tol { row.push(format!("{:.2}%", 100.0 * 6.0 * sdi / t)); }
        ev_rows.push(row);
    }
    let pct_sv = if sd_tot > 0.0 { 100.0 * var_grr.sqrt() / sd_tot } else { 100.0 };
    let ndc = if var_grr > 0.0 { ((2f64.sqrt() * var_part.sqrt() / var_grr.sqrt()).floor() as i64).max(1) } else { 999 };
    let verdict = if pct_sv < 10.0 { "Acceptable (< 10% StudyVar — AIAG)" } else if pct_sv <= 30.0 { "Marginal (10%–30% StudyVar — AIAG)" } else { "Unacceptable (> 30% StudyVar — AIAG)" };
    let mname = ws.col_label(mc);
    let mut out = vec![
        Block::Heading(format!("Gage R&R Study — ANOVA Method ({mname})")),
        Block::Stats(vec![
            ("%StudyVar (Gage R&R)".into(), format!("{pct_sv:.2}%")),
            ("%Contribution (Gage R&R)".into(), format!("{:.2}%", if var_tot > 0.0 { 100.0 * var_grr / var_tot } else { 0.0 })),
            ("Distinct Categories (ndc)".into(), s(ndc)),
            ("AIAG Assessment".into(), verdict.split(" (").next().unwrap().into()),
        ]),
        Block::Note(format!("AIAG MSA Verdict: {verdict}   ·   ndc = {ndc} ({})", if ndc >= 5 { "Adequate ≥ 5" } else { "Inadequate < 5" })),
    ];
    for (t, rows) in anova {
        out.push(Block::Heading(t));
        out.push(table(&["Source", "DF", "SS", "MS", "F", "P"], rows));
    }
    out.push(Block::Heading("Gage R&R Variance Components".into()));
    out.push(table(&["Source", "VarComp", "%Contribution"], vc_rows));
    out.push(Block::Heading("Gage Evaluation".into()));
    out.push(table(&eval_hdr, ev_rows));
    // components of variation
    let comp = [("Gage R&R", var_grr), ("Repeat", var_rep), ("Reprod", var_repro), ("Part-to-Part", var_part)];
    let mut pcomp = PlotSpec::new("Components of Variation", "Component", "Percent");
    pcomp.items.push(Item::Bars { name: "%Contribution".into(), bars: comp.iter().enumerate().map(|(i, (_, v))| (i as f64 + 1.0 - 0.17, if var_tot > 0.0 { 100.0 * v / var_tot } else { 0.0 }, 0.32)).collect(), tone: Tone::Series(0) });
    pcomp.items.push(Item::Bars { name: "%Study Var".into(), bars: comp.iter().enumerate().map(|(i, (_, v))| (i as f64 + 1.0 + 0.17, if sd_tot > 0.0 { 100.0 * v.sqrt() / sd_tot } else { 0.0 }, 0.32)).collect(), tone: Tone::Series(1) });
    pcomp.x_ticks = comp.iter().enumerate().map(|(i, (l, _))| (i as f64 + 1.0, l.to_string())).collect();
    pcomp.legend = true;
    pcomp.height = 280.0;
    out.push(Block::Plot(pcomp));
    // R and Xbar charts by operator (one point per operator × part cell)
    let (mut cr, mut cx) = (vec![], vec![]);
    for j in 0..b { for i in 0..a { cr.push(max_of(&cells[i][j]) - min_of(&cells[i][j])); cx.push(cell_m[i][j]); } }
    let rbar = mean(&cr);
    let ns = r.max(2);
    let du = rbar * (1.0 + 3.0 * d3(ns) / d2(ns));
    let dl = (rbar * (1.0 - 3.0 * d3(ns) / d2(ns))).max(0.0);
    let olab = ws.col_label(oc);
    let mut pr = control_plot(&format!("R Chart by {olab}"), "Sample Range", &cr, rbar, &[dl], &[du], &cr.iter().map(|v| if *v > du { vec![1] } else { vec![] }).collect::<Vec<_>>(), "Operator × Part Cell");
    pr.height = 270.0;
    let a2 = 3.0 / (d2(ns) * (ns as f64).sqrt());
    let (ucl, lcl) = (grand + a2 * rbar, grand - a2 * rbar);
    let mut px = control_plot(&format!("Xbar Chart by {olab} (out-of-limits = good part discrimination!)"), "Sample Mean", &cx, grand, &[lcl], &[ucl], &cx.iter().map(|v| if *v > ucl || *v < lcl { vec![1] } else { vec![] }).collect::<Vec<_>>(), "Operator × Part Cell");
    px.height = 270.0;
    out.push(Block::Plot(pr));
    out.push(Block::Plot(px));
    // part × operator interaction plot
    let mut pi = PlotSpec::new(&format!("{} * {olab} Interaction", ws.col_label(pc)), &ws.col_label(pc), &format!("Average {mname}"));
    for (j, op) in ops.iter().enumerate() {
        let pts: Vec<[f64; 2]> = (0..a).map(|i| [i as f64 + 1.0, cell_m[i][j]]).collect();
        pi.items.push(line(op, pts.clone(), Tone::Series(j), false, 2.0));
        pi.items.push(points("", pts, Tone::Series(j), 3.8));
    }
    pi.x_ticks = parts.iter().enumerate().map(|(i, p)| (i as f64 + 1.0, p.clone())).collect();
    pi.legend = true;
    pi.height = 280.0;
    out.push(Block::Plot(pi));
    Ok(out)
}

// ------------------------------------------------------------------------------------------- Weibull reliability
fn weibull(ws: &Worksheet, p: &Params) -> Res {
    need(!p.a.is_empty(), "Select at least one lifetime / failure-time column.")?;
    let mut out = vec![Block::Heading("Distribution Analysis (Right-Uncensored 2-Parameter Weibull)".into())];
    let (mut prm, mut pct, mut plots) = (vec![], vec![], vec![]);
    for (ci, &c) in p.a.iter().enumerate() {
        let nm = ws.col_label(c);
        let x = sorted(&ws.nums(c));
        need(x.len() >= 3, &format!("“{nm}” needs at least 3 failure observations."))?;
        need(x.iter().all(|v| *v > 0.0), &format!("Weibull lifetime analysis requires strictly positive values in “{nm}”."))?;
        let n = x.len();
        let f_med = median_ranks(n);
        let lt: Vec<f64> = x.iter().map(|v| v.ln()).collect();
        let wy: Vec<f64> = f_med.iter().map(|f| (-(1.0 - f).ln()).ln()).collect();
        // rank-regression start, then Newton–Raphson on the MLE shape equation
        let (ml, mw) = (mean(&lt), mean(&wy));
        let slope = lt.iter().zip(&wy).map(|(a, b)| (a - ml) * (b - mw)).sum::<f64>() / lt.iter().map(|a| (a - ml).powi(2)).sum::<f64>();
        let mut beta = slope.max(0.1);
        for _ in 0..35 {
            let xk: Vec<f64> = x.iter().map(|v| v.powf(beta)).collect();
            let s0: f64 = xk.iter().sum();
            if !(s0 > 0.0 && s0.is_finite()) { break; }
            let s1: f64 = xk.iter().zip(&lt).map(|(a, l)| a * l).sum();
            let s2: f64 = xk.iter().zip(&lt).map(|(a, l)| a * l * l).sum();
            let g = 1.0 / beta + ml - s1 / s0;
            let dg = -1.0 / (beta * beta) - (s2 * s0 - s1 * s1) / (s0 * s0);
            if dg.abs() < 1e-14 { break; }
            let step = g / dg;
            let nb = beta - step;
            if nb <= 0.02 { beta *= 0.5 } else { beta = nb }
            if step.abs() < 1e-10 { break; }
        }
        let eta = mean(&x.iter().map(|v| v.powf(beta)).collect::<Vec<_>>()).powf(1.0 / beta);
        let mttf = eta * ln_gamma(1.0 + 1.0 / beta).exp();
        let var_w = eta * eta * (ln_gamma(1.0 + 2.0 / beta).exp() - (2.0 * ln_gamma(1.0 + 1.0 / beta)).exp());
        let r = pearson(&lt, &wy);
        let bq = |q: f64| eta * (-(q).ln()).powf(1.0 / beta);
        prm.push(vec![nm.clone(), s(n), f4(beta), f4(eta), f4(mttf), f4(var_w.max(0.0).sqrt()), format!("{r:.4}")]);
        pct.push(vec![nm.clone(), f4(bq(0.90)), f4(bq(0.50)), f4(eta), f4(bq(0.10))]);
        let mut pp = PlotSpec::new(&format!("Weibull Probability Plot for {nm} (β = {}, η = {})", f4(beta), f4(eta)), &format!("ln({nm})"), "ln(-ln(1 - F))");
        pp.items.push(points("Median Rank", lt.iter().zip(&wy).map(|(a, b)| [*a, *b]).collect(), Tone::Series(ci), 3.8));
        let (l0, l1) = (lt[0] - 0.15, lt[n - 1] + 0.15);
        pp.items.push(line("MLE Fit", vec![[l0, beta * (l0 - eta.ln())], [l1, beta * (l1 - eta.ln())]], Tone::Danger, false, 2.0));
        pp.legend = true;
        pp.height = 290.0;
        plots.push(Block::Plot(pp));
        let mut sv = PlotSpec::new(&format!("Survival (Reliability) Function for {nm}"), &nm, "Survival Probability R(t)");
        sv.items.push(line("R(t)", linspace(0.0, x[n - 1] * 1.15, 140).into_iter().map(|t| [t, if t > 0.0 { (-(t / eta).powf(beta)).exp() } else { 1.0 }]).collect(), Tone::Series(ci), false, 2.2));
        sv.items.push(points("Empirical 1 - F", x.iter().zip(&f_med).map(|(a, f)| [*a, 1.0 - f]).collect(), Tone::Series(ci), 3.4));
        sv.items.push(hline("B10 (90% survival)", 0.90, Tone::Muted, true));
        sv.items.push(hline("Median (50% survival)", 0.50, Tone::Muted, true));
        sv.legend = true;
        sv.height = 290.0;
        plots.push(Block::Plot(sv));
    }
    out.push(table(&["Variable", "N", "Shape (β)", "Scale (η)", "MTTF (Mean)", "StDev", "Plot Corr (r)"], prm));
    out.push(Block::Heading("Percentiles (B-Life)".into()));
    out.push(table(&["Variable", "B10 (10%)", "B50 (Median)", "B63.2 (η)", "B90 (90%)"], pct));
    out.extend(plots);
    Ok(out)
}
