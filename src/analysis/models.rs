use super::graphs::*;
use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*, ols, tukey};

fn s(x: impl ToString) -> String { x.to_string() }

fn equation(resp: &str, terms: &[String], beta: &[f64]) -> String {
    let mut e = format!("{resp} = {}", f4(beta[0]));
    for (t, b) in terms.iter().zip(&beta[1..]) {
        e.push_str(&format!(" {} {} {}", if *b < 0.0 { "−" } else { "+" }, f4(b.abs()), t));
    }
    e
}

pub fn residual_plots(fit: &ols::Ols, fits_label: &str) -> Vec<Block> {
    let sd_e = fit.mse.sqrt();
    let std: Vec<f64> = fit.resid.iter().zip(&fit.leverage).map(|(e, h)| e / (sd_e * (1.0 - h).max(1e-9).sqrt())).collect();
    let mut a = normal_prob_plot("Normal Probability Plot of Residuals", "Standardized residual", &std);
    a.height = 280.0;
    let mut b = PlotSpec::new("Residuals vs Fitted Values", fits_label, "Standardized residual")
        .with(Item::Points { name: "".into(), pts: fit.fitted.iter().zip(&std).map(|(x, y)| [*x, *y]).collect(), tone: Tone::Series(0), radius: 3.5 })
        .with(Item::HLine { name: "0".into(), y: 0.0, tone: Tone::Muted, dashed: true });
    b.height = 280.0;
    let mut c = hist_plot("Histogram of Residuals", "Standardized residual", &std, 0, true, 2);
    c.height = 280.0;
    let mut d = PlotSpec::new("Residuals vs Order", "Observation order", "Standardized residual")
        .with(Item::Line { name: "".into(), pts: std.iter().enumerate().map(|(i, v)| [i as f64 + 1.0, *v]).collect(), tone: Tone::Series(0), dashed: false, width: 1.5 })
        .with(Item::Points { name: "".into(), pts: std.iter().enumerate().map(|(i, v)| [i as f64 + 1.0, *v]).collect(), tone: Tone::Series(0), radius: 3.0 })
        .with(Item::HLine { name: "0".into(), y: 0.0, tone: Tone::Muted, dashed: true });
    d.height = 280.0;
    vec![Block::Heading("Residual Plots".into()), Block::Plot(a), Block::Plot(b), Block::Plot(c), Block::Plot(d)]
}

fn unusual(fit: &ols::Ols, rows: &[usize], y: &[f64]) -> Option<Block> {
    let sd_e = fit.mse.sqrt();
    let mut out = vec![];
    for i in 0..fit.n {
        let sr = fit.resid[i] / (sd_e * (1.0 - fit.leverage[i]).max(1e-9).sqrt());
        let high_lev = fit.leverage[i] > 3.0 * fit.p as f64 / fit.n as f64;
        if sr.abs() > 2.0 || high_lev {
            out.push(vec![s(rows[i] + 1), f4(y[i]), f4(fit.fitted[i]), f4(fit.resid[i]), f4(sr), (if sr.abs() > 2.0 { "R" } else { "" }.to_string() + if high_lev { "X" } else { "" })]);
        }
        if out.len() >= 15 { break; }
    }
    if out.is_empty() { None } else { Some(table(&["Obs", "Y", "Fit", "Resid", "Std Resid", ""], out)) }
}

/// Build indicator (sum-to-zero) columns for a categorical factor.
fn effect_coding(cats: &[Option<String>], levels: &[String]) -> Vec<Vec<f64>> {
    let l = levels.len();
    (0..l - 1).map(|k| cats.iter().map(|c| match c {
        Some(v) => { let i = levels.iter().position(|x| x == v).unwrap(); if i == k { 1.0 } else if i == l - 1 { -1.0 } else { 0.0 } }
        None => 0.0,
    }).collect()).collect()
}

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    let mut out = vec![];
    let alpha = 1.0 - p.conf / 100.0;
    match kind {
        Regression | FittedLine => {
            let yc = first(&p.a, "Response")?;
            let xcs: Vec<usize> = if kind == FittedLine { vec![first(&p.b, "Predictor")?] } else { p.b.clone() };
            need(!xcs.is_empty(), "Select at least one predictor.")?;
            let ycol = ws.num_opt(yc);
            let xcol: Vec<Vec<Option<f64>>> = xcs.iter().map(|&c| ws.num_opt(c)).collect();
            let degree = if kind == FittedLine { p.degree.clamp(1, 5) } else { 1 };
            let rows: Vec<usize> = (0..ycol.len()).filter(|&r| ycol[r].is_some() && xcol.iter().all(|c| c.get(r).copied().flatten().is_some())).collect();
            let y: Vec<f64> = rows.iter().map(|&r| ycol[r].unwrap()).collect();
            let xn: Vec<String> = xcs.iter().map(|&c| ws.col_label(c)).collect();
            let mut term_names: Vec<String> = vec![];
            let mut design: Vec<Vec<f64>> = vec![vec![]; rows.len()];
            if p.flag1 { for r in design.iter_mut() { r.push(1.0); } }
            let xmean0 = if kind == FittedLine { rows.iter().map(|&r| xcol[0][r].unwrap()).sum::<f64>() / rows.len().max(1) as f64 } else { 0.0 };
            for (k, col) in xcol.iter().enumerate() {
                for d in 1..=degree {
                    term_names.push(if d == 1 { xn[k].clone() } else { format!("{}^{}", xn[k], d) });
                    for (i, &r) in rows.iter().enumerate() {
                        let v = col[r].unwrap();
                        design[i].push(if kind == FittedLine { (v - xmean0).powi(d as i32) } else { v });
                    }
                }
            }
            let pcount = design[0].len();
            need(rows.len() > pcount, &format!("Not enough observations ({}) for {} parameters.", rows.len(), pcount))?;
            let fit = ols::fit(&design, &y, p.flag1).ok_or("The design matrix is singular (predictors are perfectly correlated or constant).")?;
            let off = if p.flag1 { 1 } else { 0 };
            // For polynomial fits, present coefficients on the centered scale.
            let all_terms: Vec<String> = if kind == FittedLine {
                term_names.iter().map(|t| if degree == 1 || !t.contains('^') && degree == 1 { t.clone() } else { t.clone() }).collect()
            } else { term_names.clone() };
            let mut coef_names: Vec<String> = vec![];
            if p.flag1 { coef_names.push("Constant".into()); }
            coef_names.extend(all_terms.iter().map(|t| if kind == FittedLine && degree > 1 { format!("({}−{})", t.split('^').next().unwrap(), f4(xmean0)) + &t.chars().skip_while(|c| *c != '^').collect::<String>() } else { t.clone() }));
            let tcrit = t_ppf(1.0 - alpha / 2.0, fit.df_resid);
            // VIF
            let vifs: Vec<String> = if kind == Regression && xcs.len() > 1 {
                (0..xcs.len()).map(|k| {
                    let target: Vec<f64> = rows.iter().map(|&r| xcol[k][r].unwrap()).collect();
                    let des: Vec<Vec<f64>> = rows.iter().map(|&r| { let mut v = vec![1.0]; for (j, c) in xcol.iter().enumerate() { if j != k { v.push(c[r].unwrap()); } } v }).collect();
                    ols::fit(&des, &target, true).map(|f| f4(1.0 / (1.0 - f.r2).max(1e-12))).unwrap_or("*".into())
                }).collect()
            } else { vec![] };
            let mut crow = vec![];
            for i in 0..fit.p {
                let (t, pv) = ols::coef_p(fit.beta[i], fit.se[i], fit.df_resid);
                let mut r = vec![coef_names[i].clone(), f4(fit.beta[i]), f4(fit.se[i]), ci_str(fit.beta[i] - tcrit * fit.se[i], fit.beta[i] + tcrit * fit.se[i]), f4(t), fp(pv)];
                if !vifs.is_empty() { r.push(if i >= off { vifs[i - off].clone() } else { String::new() }); }
                crow.push(r);
            }
            let ynm = ws.col_label(yc);
            out.push(Block::Heading(if kind == Regression { format!("Regression Analysis: {ynm} versus {}", xn.join(", ")) } else { format!("Fitted Line: {ynm} versus {}", xn[0]) }));
            // Equation (non-centered for poly: report in centered form clearly)
            let eq = if p.flag1 { equation(&ynm, &coef_names[1..], &fit.beta) } else { let mut e = format!("{ynm} = "); for (t, b) in coef_names.iter().zip(&fit.beta) { e.push_str(&format!("{}{} {} ", if *b < 0.0 { "−" } else { "+" }, f4(b.abs()), t)); } e };
            out.push(Block::Heading("Regression Equation".into()));
            out.push(Block::Text(eq));
            let ci_hdr = format!("{}% CI", p.conf);
            let mut hdr = vec!["Term", "Coef", "SE Coef", ci_hdr.as_str(), "T-Value", "P-Value"];
            if !vifs.is_empty() { hdr.push("VIF"); }
            out.push(Block::Heading("Coefficients".into()));
            out.push(table(&hdr, crow));
            out.push(Block::Heading("Model Summary".into()));
            out.push(table(&["S", "R-sq", "R-sq(adj)", "R-sq(pred)"], vec![vec![f4(fit.mse.sqrt()), format!("{:.2}%", fit.r2 * 100.0), format!("{:.2}%", fit.r2_adj * 100.0), format!("{:.2}%", fit.r2_pred * 100.0)]]));
            // ANOVA
            let dfm = (fit.p - off) as f64;
            let ssr = fit.sst - fit.sse;
            let fstat = (ssr / dfm) / fit.mse;
            let mut arows = vec![vec!["Regression".into(), f4(dfm), f4(ssr), f4(ssr / dfm), f4(fstat), fp(f_sf(fstat, dfm, fit.df_resid))]];
            if kind == Regression && xcs.len() > 1 {
                for k in 0..xcs.len() {
                    let (t, pv) = ols::coef_p(fit.beta[k + off], fit.se[k + off], fit.df_resid);
                    let ss = t * t * fit.mse;
                    arows.push(vec![format!("  {}", xn[k]), "1".into(), f4(ss), f4(ss), f4(t * t), fp(pv)]);
                }
            }
            arows.push(vec!["Error".into(), f4(fit.df_resid), f4(fit.sse), f4(fit.mse), "".into(), "".into()]);
            arows.push(vec!["Total".into(), f4(fit.n as f64 - off as f64), f4(fit.sst), "".into(), "".into(), "".into()]);
            out.push(Block::Heading("Analysis of Variance".into()));
            out.push(table(&["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], arows));
            if let Some(u) = unusual(&fit, &rows, &y) {
                out.push(Block::Heading("Unusual Observations".into()));
                out.push(u);
                out.push(Block::Note("R: large standardized residual (|r| > 2).  X: high leverage (h > 3p/n).".into()));
            }
            if kind == FittedLine {
                let xs: Vec<f64> = rows.iter().map(|&r| xcol[0][r].unwrap()).collect();
                let (lo, hi) = (xs.iter().cloned().fold(f64::INFINITY, f64::min), xs.iter().cloned().fold(f64::NEG_INFINITY, f64::max));
                let grid: Vec<f64> = (0..=80).map(|i| lo + (hi - lo) * i as f64 / 80.0).collect();
                let mut yhat = vec![]; let (mut cl, mut ch, mut pl, mut ph) = (vec![], vec![], vec![], vec![]);
                for &g in &grid {
                    let mut row = vec![];
                    if p.flag1 { row.push(1.0); }
                    for d in 1..=degree { row.push((g - xmean0).powi(d as i32)); }
                    let yh: f64 = row.iter().zip(&fit.beta).map(|(a, b)| a * b).sum();
                    let h = ols::quad_form(&fit.xtx_inv, &row);
                    let sec = (fit.mse * h).sqrt() * tcrit;
                    let sep = (fit.mse * (1.0 + h)).sqrt() * tcrit;
                    yhat.push(yh); cl.push(yh - sec); ch.push(yh + sec); pl.push(yh - sep); ph.push(yh + sep);
                }
                let mut sp = PlotSpec::new(&format!("Fitted Line Plot: {ynm} vs {}", xn[0]), &xn[0], &ynm);
                sp.items.push(Item::Band { name: format!("{}% PI", p.conf), xs: grid.clone(), lo: pl, hi: ph, tone: Tone::Muted });
                sp.items.push(Item::Band { name: format!("{}% CI", p.conf), xs: grid.clone(), lo: cl, hi: ch, tone: Tone::Accent });
                sp.items.push(Item::Line { name: "Fit".into(), pts: grid.iter().zip(&yhat).map(|(a, b)| [*a, *b]).collect(), tone: Tone::Danger, dashed: false, width: 2.5 });
                sp.items.push(Item::Points { name: "Data".into(), pts: xs.iter().zip(&y).map(|(a, b)| [*a, *b]).collect(), tone: Tone::Series(0), radius: 4.0 });
                sp.legend = true;
                sp.height = 400.0;
                out.push(Block::Plot(sp));
            }
            if p.flag2 { out.extend(residual_plots(&fit, "Fitted value")); }
        }
        OneWayAnova => {
            let (r, f) = (first(&p.a, "Response")?, p.c.ok_or("Select the Factor column.")?);
            let groups = group_data(ws, r, f)?;
            need(groups.len() >= 2, "The factor needs at least two levels with data.")?;
            let k = groups.len() as f64;
            let n: f64 = groups.iter().map(|g| g.1.len() as f64).sum();
            need(n > k, "Not enough observations.")?;
            let all: Vec<f64> = groups.iter().flat_map(|g| g.1.iter().cloned()).collect();
            let gm = mean(&all);
            let ssb: f64 = groups.iter().map(|(_, v)| v.len() as f64 * (mean(v) - gm).powi(2)).sum();
            let ssw: f64 = groups.iter().map(|(_, v)| v.iter().map(|x| (x - mean(v)).powi(2)).sum::<f64>()).sum();
            let (dfb, dfw) = (k - 1.0, n - k);
            let (msb, msw) = (ssb / dfb, ssw / dfw);
            let fs = msb / msw;
            let pv = f_sf(fs, dfb, dfw);
            let sst = ssb + ssw;
            let rn = ws.col_label(r);
            let fnm = ws.col_label(f);
            out.push(Block::Heading(format!("One-Way ANOVA: {rn} versus {fnm}")));
            out.push(Block::Text(format!("Null hypothesis: all means are equal\nAlternative:     at least one mean is different\nα = {}", fa(alpha))));
            out.push(table(&["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], vec![
                vec![fnm.clone(), f4(dfb), f4(ssb), f4(msb), f4(fs), fp(pv)], vec!["Error".into(), f4(dfw), f4(ssw), f4(msw), "".into(), "".into()], vec!["Total".into(), f4(n - 1.0), f4(sst), "".into(), "".into(), "".into()]]));
            // press for pred r2
            let press: f64 = groups.iter().map(|(_, v)| { let ni = v.len() as f64; v.iter().map(|x| ((x - mean(v)) * ni / (ni - 1.0).max(1.0)).powi(2)).sum::<f64>() }).sum();
            out.push(table(&["S", "R-sq", "R-sq(adj)", "R-sq(pred)"], vec![vec![f4(msw.sqrt()), format!("{:.2}%", 100.0 * ssb / sst), format!("{:.2}%", 100.0 * (1.0 - msw / (sst / (n - 1.0)))), format!("{:.2}%", 100.0 * (1.0 - press / sst))]]));
            let tc = t_ppf(1.0 - alpha / 2.0, dfw);
            out.push(Block::Heading("Means".into()));
            out.push(table(&[&fnm, "N", "Mean", "StDev", &format!("{}% CI (pooled StDev)", p.conf)], groups.iter().map(|(g, v)| {
                let m = mean(v); let se = (msw / v.len() as f64).sqrt();
                vec![g.clone(), s(v.len()), f4(m), f4(sd(v)), ci_str(m - tc * se, m + tc * se)] }).collect()));
            if p.comparison != Comparison::None && groups.len() >= 2 {
                let m = k * (k - 1.0) / 2.0;
                let (mname, crit) = match p.comparison {
                    Comparison::Tukey => ("Tukey", tukey::qtukey(1.0 - alpha, k, dfw) / 2f64.sqrt()),
                    Comparison::Fisher => ("Fisher LSD", tc),
                    _ => ("Bonferroni", t_ppf(1.0 - alpha / (2.0 * m), dfw)),
                };
                let mut rows = vec![];
                for i in 0..groups.len() { for j in (i + 1)..groups.len() {
                    let (a, b) = (&groups[i], &groups[j]);
                    let d = mean(&b.1) - mean(&a.1);
                    let se = (msw * (1.0 / a.1.len() as f64 + 1.0 / b.1.len() as f64)).sqrt();
                    let t = d / se;
                    let pa = match p.comparison {
                        Comparison::Tukey => 1.0 - tukey::ptukey(t.abs() * 2f64.sqrt(), k, dfw),
                        Comparison::Fisher => t_p2(t, dfw),
                        _ => (t_p2(t, dfw) * m).min(1.0),
                    };
                    rows.push(vec![format!("{} − {}", b.0, a.0), f4(d), f4(se), ci_str(d - crit * se, d + crit * se), f4(t), fp(pa.max(0.0)), (if pa < alpha { "Yes" } else { "No" }).into()]);
                } }
                out.push(Block::Heading(format!("{mname} Pairwise Comparisons")));
                out.push(table(&["Difference of Levels", "Difference of Means", "SE of Difference", &format!("{}% CI", p.conf), "T-Value", "Adjusted P-Value", "Significant"], rows));
            }
            let mut ip = PlotSpec::new(&format!("Interval Plot of {rn} ({}% CI, pooled StDev)", p.conf), &fnm, &rn);
            let mut ms = vec![];
            for (i, (g, v)) in groups.iter().enumerate() {
                let x = i as f64 + 1.0; let m = mean(v); let se = (msw / v.len() as f64).sqrt();
                ip.items.push(Item::Line { name: g.clone(), pts: vec![[x, m - tc * se], [x, m + tc * se]], tone: Tone::Series(i), dashed: false, width: 3.5 });
                for e in [m - tc * se, m + tc * se] { ip.items.push(Item::Line { name: g.clone(), pts: vec![[x - 0.08, e], [x + 0.08, e]], tone: Tone::Series(i), dashed: false, width: 3.5 }); }
                ms.push([x, m]); ip.x_ticks.push((x, g.clone()));
            }
            ip.items.push(Item::Line { name: "Means".into(), pts: ms.clone(), tone: Tone::Muted, dashed: true, width: 1.0 });
            ip.items.push(Item::Points { name: "Mean".into(), pts: ms, tone: Tone::Warn, radius: 6.0 });
            out.push(Block::Plot(ip));
            out.push(Block::Plot(box_plot(&format!("Boxplot of {rn}"), &fnm, &rn, &groups, true)));
        }
        TwoWayAnova => {
            let r = first(&p.a, "Response")?;
            let (f1, f2) = (p.c.ok_or("Select Factor 1.")?, p.d.ok_or("Select Factor 2.")?);
            need(f1 != f2, "Choose two different factors.")?;
            let y = ws.num_opt(r);
            let (c1, c2) = (ws.cats(f1), ws.cats(f2));
            let rows: Vec<usize> = (0..y.len()).filter(|&i| y[i].is_some() && c1.get(i).map_or(false, |v| v.is_some()) && c2.get(i).map_or(false, |v| v.is_some())).collect();
            let yv: Vec<f64> = rows.iter().map(|&i| y[i].unwrap()).collect();
            let a: Vec<Option<String>> = rows.iter().map(|&i| c1[i].clone()).collect();
            let b: Vec<Option<String>> = rows.iter().map(|&i| c2[i].clone()).collect();
            let la = level_sort(a.iter().flatten().cloned().collect());
            let lb = level_sort(b.iter().flatten().cloned().collect());
            need(la.len() >= 2 && lb.len() >= 2, "Each factor needs at least two levels.")?;
            let ea = effect_coding(&a, &la);
            let eb = effect_coding(&b, &lb);
            let mut ia = vec![];
            for x in &ea { for z in &eb { ia.push(x.iter().zip(z).map(|(u, v)| u * v).collect::<Vec<f64>>()); } }
            // term columns
            let mut terms: Vec<(String, Vec<Vec<f64>>)> = vec![(ws.col_label(f1), ea), (ws.col_label(f2), eb)];
            if p.flag1 { terms.push((format!("{}*{}", ws.col_label(f1), ws.col_label(f2)), ia)); }
            let build = |skip: Option<usize>| -> Vec<Vec<f64>> {
                (0..yv.len()).map(|i| {
                    let mut row = vec![1.0];
                    for (t, (_, cols)) in terms.iter().enumerate() { if Some(t) != skip { for c in cols { row.push(c[i]); } } }
                    row
                }).collect()
            };
            let full = ols::fit(&build(None), &yv, true).ok_or("Model could not be fit (empty cells or too few observations). Try removing the interaction.")?;
            let mut arows = vec![];
            let dfm: f64 = terms.iter().map(|t| t.1.len() as f64).sum();
            let ssm = full.sst - full.sse;
            arows.push(vec!["Model".into(), f4(dfm), f4(ssm), f4(ssm / dfm), f4(ssm / dfm / full.mse), fp(f_sf(ssm / dfm / full.mse, dfm, full.df_resid))]);
            let mut ps = vec![];
            for (t, (nm, cols)) in terms.iter().enumerate() {
                let red = ols::fit(&build(Some(t)), &yv, true).ok_or("Reduced model singular.")?;
                let ss = red.sse - full.sse;
                let df = cols.len() as f64;
                let f = ss / df / full.mse;
                let pv = f_sf(f, df, full.df_resid);
                ps.push((nm.clone(), pv));
                arows.push(vec![format!("  {nm}"), f4(df), f4(ss), f4(ss / df), f4(f), fp(pv)]);
            }
            arows.push(vec!["Error".into(), f4(full.df_resid), f4(full.sse), f4(full.mse), "".into(), "".into()]);
            arows.push(vec!["Total".into(), f4(full.n as f64 - 1.0), f4(full.sst), "".into(), "".into(), "".into()]);
            out.push(Block::Heading(format!("Two-Way ANOVA: {} versus {}, {}", ws.col_label(r), ws.col_label(f1), ws.col_label(f2))));
            out.push(Block::Note("Adjusted (Type III) sums of squares with sum-to-zero coding.".into()));
            out.push(table(&["Source", "DF", "Adj SS", "Adj MS", "F-Value", "P-Value"], arows));
            out.push(table(&["S", "R-sq", "R-sq(adj)", "R-sq(pred)"], vec![vec![f4(full.mse.sqrt()), format!("{:.2}%", full.r2 * 100.0), format!("{:.2}%", full.r2_adj * 100.0), format!("{:.2}%", full.r2_pred * 100.0)]]));
            // Main effects & interaction plots
            let mean_of = |ai: Option<&String>, bi: Option<&String>| -> Option<f64> {
                let v: Vec<f64> = (0..yv.len()).filter(|&i| ai.map_or(true, |x| a[i].as_ref() == Some(x)) && bi.map_or(true, |x| b[i].as_ref() == Some(x))).map(|i| yv[i]).collect();
                if v.is_empty() { None } else { Some(mean(&v)) }
            };
            let mut me = PlotSpec::new("Main Effects Plot (data means)", "Factor level", &ws.col_label(r));
            let gm = mean(&yv);
            let mut x = 1.0;
            let mut ticks = vec![];
            for (fi, (lv, is_a)) in [(&la, true), (&lb, false)].iter().enumerate() {
                let mut pts = vec![];
                for l in lv.iter() {
                    let m = if *is_a { mean_of(Some(l), None) } else { mean_of(None, Some(l)) };
                    if let Some(m) = m { pts.push([x, m]); ticks.push((x, l.clone())); x += 1.0; }
                }
                me.items.push(Item::Line { name: if fi == 0 { ws.col_label(f1) } else { ws.col_label(f2) }, pts: pts.clone(), tone: Tone::Series(fi), dashed: false, width: 2.5 });
                me.items.push(Item::Points { name: if fi == 0 { ws.col_label(f1) } else { ws.col_label(f2) }, pts, tone: Tone::Series(fi), radius: 5.0 });
                x += 1.0;
            }
            me.items.push(Item::HLine { name: "Grand mean".into(), y: gm, tone: Tone::Muted, dashed: true });
            me.x_ticks = ticks; me.legend = true;
            out.push(Block::Plot(me));
            let mut ip = PlotSpec::new("Interaction Plot (data means)", &ws.col_label(f1), &ws.col_label(r));
            for (j, lbl) in lb.iter().enumerate() {
                let pts: Vec<[f64; 2]> = la.iter().enumerate().filter_map(|(i, l)| mean_of(Some(l), Some(lbl)).map(|m| [i as f64 + 1.0, m])).collect();
                ip.items.push(Item::Line { name: format!("{} = {}", ws.col_label(f2), lbl), pts: pts.clone(), tone: Tone::Series(j), dashed: false, width: 2.5 });
                ip.items.push(Item::Points { name: format!("{} = {}", ws.col_label(f2), lbl), pts, tone: Tone::Series(j), radius: 5.0 });
            }
            ip.x_ticks = la.iter().enumerate().map(|(i, l)| (i as f64 + 1.0, l.clone())).collect();
            ip.legend = true;
            out.push(Block::Plot(ip));
            if p.flag2 { out.extend(residual_plots(&full, "Fitted value")); }
        }
        _ => return Err("Unsupported".into()),
    }
    Ok(out)
}
