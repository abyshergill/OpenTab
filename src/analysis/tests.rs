use super::graphs::*;
use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*};

fn s(x: impl ToString) -> String { x.to_string() }

fn hypothesis_block(h0: &str, h1: &str, alpha: f64) -> Block {
    Block::Text(format!("Null hypothesis       {h0}\nAlternative hypothesis  {h1}\nSignificance level      α = {}", fa(alpha)))
}

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    let mut out = vec![];
    let alpha = 1.0 - p.conf / 100.0;
    match kind {
        Descriptive => {
            need(!p.a.is_empty(), "Select at least one variable.")?;
            let mut jobs: Vec<(String, Vec<f64>, usize)> = vec![];
            for &c in &p.a {
                let nm = ws.col_label(c);
                match p.c {
                    Some(g) => {
                        let (y, f) = (ws.num_opt(c), ws.cats(g));
                        for (lvl, v) in group_data(ws, c, g)? {
                            let miss = y.iter().zip(&f).filter(|(y, f)| y.is_none() && f.as_deref() == Some(lvl.as_str())).count();
                            jobs.push((format!("{nm} [{}={lvl}]", ws.col_label(g)), v, miss));
                        }
                    }
                    None => { let v = ws.nums(c); let miss = ws.used_rows() - v.len(); jobs.push((nm, v, miss)); }
                }
            }
            let (mut r1, mut r2) = (vec![], vec![]);
            for (nm, v, nmiss) in jobs.iter() {
                if v.is_empty() { continue; }
                let d = describe(v);
                r1.push(vec![nm.clone(), s(d.n), s(nmiss), f4(d.mean), f4(d.sem), f4(d.sd), f4(d.min), f4(d.q1), f4(d.median), f4(d.q3), f4(d.max)]);
                r2.push(vec![nm.clone(), f4(d.var), f4(d.cv), f4(d.range), f4(d.iqr), f4(d.sum), f4(d.skew), f4(d.kurt)]);
            }
            out.push(Block::Heading("Descriptive Statistics".into()));
            out.push(table(&["Variable", "N", "N*", "Mean", "SE Mean", "StDev", "Minimum", "Q1", "Median", "Q3", "Maximum"], r1));
            out.push(table(&["Variable", "Variance", "CoefVar", "Range", "IQR", "Sum", "Skewness", "Kurtosis"], r2));
            if p.flag1 {
                for (nm, v, _) in jobs.iter().filter(|j| j.1.len() > 1).take(8) {
                    out.push(Block::Plot(hist_plot(&format!("Histogram of {nm}"), nm, v, 0, true, 0)));
                }
            }
        }
        Tally => {
            need(!p.a.is_empty(), "Select at least one variable.")?;
            for &c in &p.a {
                let cats = ws.cats(c);
                let lv = level_sort(cats.iter().flatten().cloned().collect());
                let n = cats.iter().flatten().count() as f64;
                let mut cum = 0.0;
                let rows = lv.iter().map(|l| {
                    let k = cats.iter().filter(|x| x.as_ref() == Some(l)).count() as f64;
                    cum += k;
                    vec![l.clone(), f4(k), format!("{:.2}", 100.0 * k / n), f4(cum), format!("{:.2}", 100.0 * cum / n)]
                }).collect();
                out.push(Block::Heading(format!("Tally for {}", ws.col_label(c))));
                out.push(table(&[&ws.col_label(c), "Count", "Percent", "CumCnt", "CumPct"], rows));
            }
        }
        OneSampleT => {
            need(!p.a.is_empty(), "Select at least one column.")?;
            let mut rows = vec![];
            let mut trows = vec![];
            let mut plots = vec![];
            for &c in &p.a {
                let x = ws.nums(c);
                need(x.len() >= 2, &format!("“{}” needs at least 2 observations.", ws.col_label(c)))?;
                let (n, m, sdv) = (x.len() as f64, mean(&x), sd(&x));
                let se = sdv / n.sqrt();
                let (t, pv, lo, hi) = t_inference(m, p.mu0, se, n - 1.0, p.conf, p.alt);
                rows.push(vec![ws.col_label(c), s(x.len()), f4(m), f4(sdv), f4(se), ci_str(lo, hi)]);
                trows.push(vec![ws.col_label(c), f4(t), fp(pv)]);
                let nm = ws.col_label(c);
                let mut h = hist_plot(&format!("Histogram of {nm}  (H₀ and {}% CI for the mean)", p.conf), &nm, &x, 0, false, 0);
                h.items.push(Item::VLine { name: format!("H₀: μ = {}", f4(p.mu0)), x: p.mu0, tone: Tone::Danger, dashed: true });
                h.items.push(Item::VLine { name: format!("Mean {}", f4(m)), x: m, tone: Tone::Good, dashed: false });
                if lo.is_finite() { h.items.push(Item::VLine { name: "CI".into(), x: lo, tone: Tone::Good, dashed: true }); }
                if hi.is_finite() { h.items.push(Item::VLine { name: "CI".into(), x: hi, tone: Tone::Good, dashed: true }); }
                h.legend = true;
                plots.push(Block::Plot(h));
            }
            out.push(Block::Heading("One-Sample T".into()));
            out.push(hypothesis_block(&format!("μ = {}", f4(p.mu0)), &format!("μ {} {}", p.alt.sym(), f4(p.mu0)), alpha));
            out.push(table(&["Variable", "N", "Mean", "StDev", "SE Mean", &ci_title(p.conf, p.alt)], rows));
            out.push(table(&["Variable", "T-Value", "P-Value"], trows));
            out.extend(plots);
        }
        TwoSampleT | MannWhitney => {
            let groups: Vec<(String, Vec<f64>)> = if p.stacked {
                let r = first(&p.a, "Response")?;
                let g = p.c.ok_or("Select the subscripts column.")?;
                let gd = group_data(ws, r, g)?;
                need(gd.len() == 2, &format!("The subscripts column must have exactly 2 levels (found {}).", gd.len()))?;
                gd
            } else {
                let (a, b) = (first(&p.a, "Sample 1")?, first(&p.b, "Sample 2")?);
                vec![(ws.col_label(a), ws.nums(a)), (ws.col_label(b), ws.nums(b))]
            };
            let (g1, g2) = (&groups[0], &groups[1]);
            need(g1.1.len() >= 2 && g2.1.len() >= 2, "Each sample needs at least 2 observations.")?;
            let (n1, n2) = (g1.1.len() as f64, g2.1.len() as f64);
            if kind == TwoSampleT {
                let (m1, m2, s1, s2) = (mean(&g1.1), mean(&g2.1), sd(&g1.1), sd(&g2.1));
                let (v1, v2) = (s1 * s1 / n1, s2 * s2 / n2);
                let (se, df) = if p.equal_var {
                    let sp2 = ((n1 - 1.0) * s1 * s1 + (n2 - 1.0) * s2 * s2) / (n1 + n2 - 2.0);
                    (sp2.sqrt() * (1.0 / n1 + 1.0 / n2).sqrt(), n1 + n2 - 2.0)
                } else { ((v1 + v2).sqrt(), (v1 + v2).powi(2) / (v1 * v1 / (n1 - 1.0) + v2 * v2 / (n2 - 1.0))) };
                let (t, pv, lo, hi) = t_inference(m1 - m2, p.mu0, se, df, p.conf, p.alt);
                out.push(Block::Heading("Two-Sample T".into()));
                out.push(hypothesis_block(&format!("μ₁ − μ₂ = {}", f4(p.mu0)), &format!("μ₁ − μ₂ {} {}", p.alt.sym(), f4(p.mu0)), alpha));
                out.push(Block::Note(format!("μ₁: mean of {}, μ₂: mean of {}.  {}", g1.0, g2.0, if p.equal_var { "Equal variances assumed (pooled)." } else { "Equal variances not assumed (Welch)." })));
                out.push(table(&["Sample", "N", "Mean", "StDev", "SE Mean"], vec![
                    vec![g1.0.clone(), s(g1.1.len()), f4(m1), f4(s1), f4(s1 / n1.sqrt())],
                    vec![g2.0.clone(), s(g2.1.len()), f4(m2), f4(s2), f4(s2 / n2.sqrt())]]));
                out.push(table(&["Difference", &ci_title(p.conf, p.alt), "T-Value", "DF", "P-Value"], vec![vec![f4(m1 - m2), ci_str(lo, hi), f4(t), f4(df), fp(pv)]]));
                out.push(Block::Plot(box_plot("Boxplot of Samples", "", "Value", &groups, true)));
            } else {
                // Mann-Whitney U (normal approximation with tie + continuity correction)
                let all: Vec<f64> = g1.1.iter().chain(&g2.1).cloned().collect();
                let (rk, ties) = ranks(&all);
                let w: f64 = rk[..g1.1.len()].iter().sum();
                let nn = n1 + n2;
                let mu = n1 * (nn + 1.0) / 2.0;
                let tie_adj: f64 = ties.iter().map(|&t| (t as f64).powi(3) - t as f64).sum::<f64>();
                let var = n1 * n2 / 12.0 * ((nn + 1.0) - tie_adj / (nn * (nn - 1.0)));
                let z = |c: f64| (w - mu - c) / var.sqrt();
                let pv = match p.alt {
                    Alt::TwoSided => (2.0 * norm_cdf(-(((w - mu).abs() - 0.5).max(0.0)) / var.sqrt())).min(1.0),
                    Alt::Less => norm_cdf(z(-0.5)),
                    Alt::Greater => 1.0 - norm_cdf(z(0.5)),
                };
                // Hodges-Lehmann estimate
                let mut diffs: Vec<f64> = g1.1.iter().flat_map(|a| g2.1.iter().map(move |b| a - b)).collect();
                diffs.sort_by(|a, b| a.partial_cmp(b).unwrap());
                let hl = quantile_sorted(&diffs, 0.5);
                out.push(Block::Heading("Mann-Whitney Test and CI".into()));
                out.push(hypothesis_block("η₁ − η₂ = 0", &format!("η₁ − η₂ {} 0", p.alt.sym()), alpha));
                out.push(table(&["Sample", "N", "Median"], vec![
                    vec![g1.0.clone(), s(g1.1.len()), f4(median(&g1.1))], vec![g2.0.clone(), s(g2.1.len()), f4(median(&g2.1))]]));
                out.push(Block::Stats(vec![("Point estimate for η₁ − η₂ (Hodges–Lehmann)".into(), f4(hl)), ("W statistic (rank sum of sample 1)".into(), f4(w)), ("Z (normal approx., tie-adjusted)".into(), f4(z(0.0))), ("P-Value".into(), fp(pv))]));
                out.push(Block::Plot(box_plot("Boxplot of Samples", "", "Value", &groups, false)));
            }
        }
        PairedT => {
            let (a, b) = (first(&p.a, "Sample 1")?, first(&p.b, "Sample 2")?);
            let (xa, xb) = (ws.num_opt(a), ws.num_opt(b));
            let pairs: Vec<(f64, f64)> = xa.iter().zip(&xb).filter_map(|(x, y)| Some(((*x)?, (*y)?))).collect();
            need(pairs.len() >= 2, "Need at least 2 complete pairs.")?;
            let d: Vec<f64> = pairs.iter().map(|(x, y)| x - y).collect();
            let (v1, v2): (Vec<f64>, Vec<f64>) = pairs.iter().cloned().unzip();
            let n = d.len() as f64;
            let (md, sdd) = (mean(&d), sd(&d));
            let se = sdd / n.sqrt();
            let (t, pv, lo, hi) = t_inference(md, p.mu0, se, n - 1.0, p.conf, p.alt);
            out.push(Block::Heading("Paired T".into()));
            out.push(hypothesis_block(&format!("μ_difference = {}", f4(p.mu0)), &format!("μ_difference {} {}", p.alt.sym(), f4(p.mu0)), alpha));
            let row = |nm: String, v: &[f64]| vec![nm, s(v.len()), f4(mean(v)), f4(sd(v)), f4(sd(v) / (v.len() as f64).sqrt())];
            out.push(table(&["Sample", "N", "Mean", "StDev", "SE Mean"], vec![row(ws.col_label(a), &v1), row(ws.col_label(b), &v2), row("Difference".into(), &d)]));
            out.push(table(&[&format!("Estimate for paired difference"), &ci_title(p.conf, p.alt), "T-Value", "P-Value"], vec![vec![f4(md), ci_str(lo, hi), f4(t), fp(pv)]]));
            let mut h = hist_plot("Histogram of Differences  (H₀ and CI)", "Difference", &d, 0, false, 0);
            h.items.push(Item::VLine { name: "H₀".into(), x: p.mu0, tone: Tone::Danger, dashed: true });
            h.items.push(Item::VLine { name: "Mean".into(), x: md, tone: Tone::Good, dashed: false });
            h.legend = true;
            out.push(Block::Plot(h));
        }
        OneProp => {
            let (x, n, p0) = (p.events1, p.trials1, p.p0);
            need(n >= 1.0 && x >= 0.0 && x <= n && x.fract() == 0.0 && n.fract() == 0.0, "Events must be a whole number between 0 and the number of trials.")?;
            let phat = x / n;
            let c = p.conf / 100.0;
            // Exact (Clopper-Pearson)
            let (xl, xu) = match p.alt {
                Alt::TwoSided => (if x == 0.0 { 0.0 } else { beta_ppf((1.0 - c) / 2.0, x, n - x + 1.0) }, if x == n { 1.0 } else { beta_ppf(1.0 - (1.0 - c) / 2.0, x + 1.0, n - x) }),
                Alt::Less => (0.0, if x == n { 1.0 } else { beta_ppf(c, x + 1.0, n - x) }),
                Alt::Greater => (if x == 0.0 { 0.0 } else { beta_ppf(1.0 - c, x, n - x + 1.0) }, 1.0),
            };
            let pmf = |k: u64| Binomial_pmf(n as u64, p0, k);
            let pe = match p.alt {
                Alt::Less => binom_cdf(x, n as u64, p0),
                Alt::Greater => binom_sf_ge(x as u64, n as u64, p0),
                Alt::TwoSided => { let px = pmf(x as u64); (0..=n as u64).map(pmf).filter(|q| *q <= px * (1.0 + 1e-7)).sum::<f64>().min(1.0) }
            };
            let se0 = (p0 * (1.0 - p0) / n).sqrt();
            let z = (phat - p0) / se0;
            let pz = match p.alt { Alt::TwoSided => 2.0 * norm_cdf(-z.abs()), Alt::Less => norm_cdf(z), Alt::Greater => 1.0 - norm_cdf(z) };
            let sep = (phat * (1.0 - phat) / n).sqrt();
            let (nl, nu) = match p.alt {
                Alt::TwoSided => { let zc = norm_ppf(1.0 - (1.0 - c) / 2.0); ((phat - zc * sep).max(0.0), (phat + zc * sep).min(1.0)) }
                Alt::Less => (0.0, (phat + norm_ppf(c) * sep).min(1.0)),
                Alt::Greater => ((phat - norm_ppf(c) * sep).max(0.0), 1.0),
            };
            out.push(Block::Heading("Test and CI for One Proportion".into()));
            out.push(hypothesis_block(&format!("p = {}", f4(p0)), &format!("p {} {}", p.alt.sym(), f4(p0)), alpha));
            out.push(table(&["X", "N", "Sample p", &format!("{} (exact)", ci_title(p.conf, p.alt)), &format!("{} (normal)", ci_title(p.conf, p.alt))], vec![vec![f4(x), f4(n), f4(phat), ci_str(xl, xu), ci_str(nl, nu)]]));
            out.push(table(&["Method", "Z-Value", "P-Value"], vec![vec!["Normal approximation".into(), f4(z), fp(pz)], vec!["Exact".into(), "".into(), fp(pe)]]));
        }
        TwoProp => {
            let (x1, n1, x2, n2) = (p.events1, p.trials1, p.events2, p.trials2);
            need(n1 >= 1.0 && n2 >= 1.0 && x1 <= n1 && x2 <= n2 && x1 >= 0.0 && x2 >= 0.0, "Events must be between 0 and the number of trials.")?;
            let (p1, p2) = (x1 / n1, x2 / n2);
            let d = p1 - p2;
            let c = p.conf / 100.0;
            let se = (p1 * (1.0 - p1) / n1 + p2 * (1.0 - p2) / n2).sqrt();
            let pool = (x1 + x2) / (n1 + n2);
            let sep = (pool * (1.0 - pool) * (1.0 / n1 + 1.0 / n2)).sqrt();
            let z = (d - p.mu0) / if p.mu0 == 0.0 { sep } else { se };
            let pv = match p.alt { Alt::TwoSided => 2.0 * norm_cdf(-z.abs()), Alt::Less => norm_cdf(z), Alt::Greater => 1.0 - norm_cdf(z) };
            let (lo, hi) = match p.alt {
                Alt::TwoSided => { let zc = norm_ppf(1.0 - (1.0 - c) / 2.0); (d - zc * se, d + zc * se) }
                Alt::Less => (f64::NEG_INFINITY, d + norm_ppf(c) * se),
                Alt::Greater => (d - norm_ppf(c) * se, f64::INFINITY),
            };
            out.push(Block::Heading("Test and CI for Two Proportions".into()));
            out.push(hypothesis_block(&format!("p₁ − p₂ = {}", f4(p.mu0)), &format!("p₁ − p₂ {} {}", p.alt.sym(), f4(p.mu0)), alpha));
            out.push(table(&["Sample", "X", "N", "Sample p"], vec![vec!["1".into(), f4(x1), f4(n1), f4(p1)], vec!["2".into(), f4(x2), f4(n2), f4(p2)]]));
            out.push(table(&["Difference", &ci_title(p.conf, p.alt), "Z-Value", "P-Value"], vec![vec![f4(d), ci_str(lo, hi), f4(z), fp(pv)]]));
        }
        Correlation | Covariance => {
            need(p.a.len() >= 2, "Select at least two columns.")?;
            let cols: Vec<Vec<Option<f64>>> = p.a.iter().map(|&c| ws.num_opt(c)).collect();
            let nm = names(ws, &p.a);
            let k = cols.len();
            let pair = |i: usize, j: usize| -> (Vec<f64>, Vec<f64>) {
                cols[i].iter().zip(&cols[j]).filter_map(|(a, b)| Some(((*a)?, (*b)?))).unzip()
            };
            let mut hdr = vec![String::new()];
            hdr.extend(nm.iter().cloned());
            let mut rows = vec![];
            let mut prow = vec![];
            for i in 0..k {
                let mut r = vec![nm[i].clone()];
                for j in 0..k {
                    let (x, y) = pair(i, j);
                    if x.len() < 2 { r.push("*".into()); continue; }
                    r.push(f4(if kind == Correlation { if p.flag1 { spearman(&x, &y) } else { pearson(&x, &y) } } else { covariance(&x, &y) }));
                }
                rows.push(r);
            }
            if kind == Correlation {
                for i in 0..k { for j in 0..i {
                    let (x, y) = pair(i, j);
                    if x.len() < 3 { continue; }
                    let r = if p.flag1 { spearman(&x, &y) } else { pearson(&x, &y) };
                    let n = x.len() as f64;
                    let (lo, hi) = if r.abs() < 1.0 && n > 3.0 {
                        let z = r.atanh(); let zc = norm_ppf(1.0 - alpha / 2.0) / (n - 3.0).sqrt();
                        ((z - zc).tanh(), (z + zc).tanh())
                    } else { (r, r) };
                    prow.push(vec![nm[i].clone(), nm[j].clone(), f4(r), ci_str(lo, hi), fp(corr_p(r, x.len())), s(x.len())]);
                } }
            }
            let hr: Vec<&str> = hdr.iter().map(|x| x.as_str()).collect();
            out.push(Block::Heading(if kind == Correlation { if p.flag1 { "Spearman Correlation".into() } else { "Pearson Correlation".into() } } else { "Covariance Matrix".into() }));
            out.push(table(&hr, rows));
            if !prow.is_empty() {
                out.push(table(&["Sample 1", "Sample 2", "Correlation", &format!("{}% CI (Fisher z)", p.conf), "P-Value", "N"], prow));
            }
            if kind == Correlation && k == 2 {
                let (x, y) = pair(0, 1);
                out.push(Block::Plot(PlotSpec::new(&format!("{} vs {}", nm[1], nm[0]), &nm[0], &nm[1]).with(Item::Points { name: "".into(), pts: x.iter().zip(&y).map(|(a, b)| [*a, *b]).collect(), tone: Tone::Series(0), radius: 4.0 })));
            }
        }
        Normality => {
            need(!p.a.is_empty(), "Select at least one column.")?;
            for &c in &p.a {
                let x = ws.nums(c);
                need(x.len() >= 7, &format!("“{}” needs at least 7 observations.", ws.col_label(c)))?;
                let (a2, pa) = anderson_darling(&x);
                let (jb, pj) = jarque_bera(&x);
                let d = describe(&x);
                let nm = ws.col_label(c);
                out.push(Block::Heading(format!("Normality Test: {nm}")));
                out.push(hypothesis_block("Data follow a normal distribution", "Data do not follow a normal distribution", alpha));
                out.push(table(&["Test", "Statistic", "P-Value", "Conclusion"], vec![
                    vec!["Anderson-Darling".into(), f4(a2), fp(pa), (if pa < alpha { "Not normal" } else { "Cannot reject normality" }).into()],
                    vec!["Jarque-Bera".into(), f4(jb), fp(pj), (if pj < alpha { "Not normal" } else { "Cannot reject normality" }).into()]]));
                out.push(Block::Stats(vec![("N".into(), s(d.n)), ("Mean".into(), f4(d.mean)), ("StDev".into(), f4(d.sd)), ("Skewness".into(), f4(d.skew)), ("Kurtosis".into(), f4(d.kurt))]));
                out.push(Block::Plot(normal_prob_plot(&format!("Normal Probability Plot of {nm}"), &nm, &x)));
            }
        }
        ChiSquare => {
            let (labels_r, labels_c, obs): (Vec<String>, Vec<String>, Vec<Vec<f64>>) = if p.flag1 {
                need(p.a.len() >= 2, "Select at least two columns of counts.")?;
                let n = ws.used_rows();
                let obs: Vec<Vec<f64>> = (0..n).map(|r| p.a.iter().map(|&c| ws.num_opt(c).get(r).copied().flatten().unwrap_or(0.0)).collect()).collect();
                ((1..=n).map(|r| format!("Row {r}")).collect(), names(ws, &p.a), obs)
            } else {
                let (a, b) = (first(&p.a, "Rows")?, p.c.ok_or("Select the Columns variable.")?);
                let (ca, cb) = (ws.cats(a), ws.cats(b));
                let la = level_sort(ca.iter().flatten().cloned().collect());
                let lb = level_sort(cb.iter().flatten().cloned().collect());
                let obs = la.iter().map(|x| lb.iter().map(|y| ca.iter().zip(&cb).filter(|(u, v)| u.as_ref() == Some(x) && v.as_ref() == Some(y)).count() as f64).collect()).collect();
                (la, lb, obs)
            };
            let (r, c) = (obs.len(), obs[0].len());
            need(r >= 2 && c >= 2, "Need at least a 2×2 table.")?;
            let rt: Vec<f64> = obs.iter().map(|x| x.iter().sum()).collect();
            let ct: Vec<f64> = (0..c).map(|j| obs.iter().map(|x| x[j]).sum()).collect();
            let tot: f64 = rt.iter().sum();
            let (mut chi, mut g) = (0.0, 0.0);
            let mut low = 0;
            let mut rows = vec![];
            for i in 0..r {
                let mut row = vec![labels_r[i].clone()];
                for j in 0..c {
                    let e = rt[i] * ct[j] / tot;
                    if e < 5.0 { low += 1; }
                    chi += (obs[i][j] - e).powi(2) / e;
                    if obs[i][j] > 0.0 { g += 2.0 * obs[i][j] * (obs[i][j] / e).ln(); }
                    row.push(format!("{}  ({:.2})", f4(obs[i][j]), e));
                }
                row.push(f4(rt[i]));
                rows.push(row);
            }
            let mut tr = vec!["Total".to_string()];
            tr.extend(ct.iter().map(|v| f4(*v)));
            tr.push(f4(tot));
            rows.push(tr);
            let df = ((r - 1) * (c - 1)) as f64;
            let mut hdr = vec![String::new()];
            hdr.extend(labels_c);
            hdr.push("Total".into());
            let hr: Vec<&str> = hdr.iter().map(|x| x.as_str()).collect();
            out.push(Block::Heading("Chi-Square Test for Association".into()));
            out.push(Block::Note("Cell contents: Observed count (Expected count)".into()));
            out.push(table(&hr, rows));
            out.push(table(&["Test", "Chi-Square", "DF", "P-Value"], vec![vec!["Pearson".into(), f4(chi), f4(df), fp(chi2_sf(chi, df))], vec!["Likelihood Ratio".into(), f4(g), f4(df), fp(chi2_sf(g, df))]]));
            if low > 0 { out.push(Block::Note(format!("⚠ {low} cell(s) have expected counts less than 5; the chi-square approximation may be inaccurate."))); }
            let v = (chi / (tot * ((r.min(c) - 1) as f64))).sqrt();
            out.push(Block::Stats(vec![("Cramér's V".into(), f4(v))]));
        }
        Variances => {
            let (r, f) = (first(&p.a, "Response")?, p.c.ok_or("Select the Factor column.")?);
            let groups = group_data(ws, r, f)?;
            need(groups.len() >= 2, "Need at least two groups.")?;
            let k = groups.len() as f64;
            let n: f64 = groups.iter().map(|g| g.1.len() as f64).sum();
            let mut rows = vec![];
            for (g, v) in &groups {
                let sdv = sd(v);
                let (lo, hi) = (sdv * ((v.len() as f64 - 1.0) / chi2_ppf(1.0 - alpha / 2.0, v.len() as f64 - 1.0)).sqrt(), sdv * ((v.len() as f64 - 1.0) / chi2_ppf(alpha / 2.0, v.len() as f64 - 1.0)).sqrt());
                rows.push(vec![g.clone(), s(v.len()), f4(sdv), ci_str(lo, hi)]);
            }
            // Levene (median-based; Brown-Forsythe)
            let zs: Vec<Vec<f64>> = groups.iter().map(|(_, v)| { let m = median(v); v.iter().map(|x| (x - m).abs()).collect() }).collect();
            let zbar: Vec<f64> = zs.iter().map(|z| mean(z)).collect();
            let zall = zs.iter().flatten().sum::<f64>() / n;
            let num: f64 = zs.iter().zip(&zbar).map(|(z, zb)| z.len() as f64 * (zb - zall).powi(2)).sum::<f64>() / (k - 1.0);
            let den: f64 = zs.iter().zip(&zbar).map(|(z, zb)| z.iter().map(|x| (x - zb).powi(2)).sum::<f64>()).sum::<f64>() / (n - k);
            let wl = num / den;
            let pl = f_sf(wl, k - 1.0, n - k);
            // Bartlett
            let sp2: f64 = groups.iter().map(|(_, v)| (v.len() as f64 - 1.0) * var(v)).sum::<f64>() / (n - k);
            let num_b = (n - k) * sp2.ln() - groups.iter().map(|(_, v)| (v.len() as f64 - 1.0) * var(v).ln()).sum::<f64>();
            let c = 1.0 + (groups.iter().map(|(_, v)| 1.0 / (v.len() as f64 - 1.0)).sum::<f64>() - 1.0 / (n - k)) / (3.0 * (k - 1.0));
            let bt = num_b / c;
            out.push(Block::Heading("Test for Equal Variances".into()));
            out.push(hypothesis_block("All variances are equal", "At least one variance is different", alpha));
            out.push(table(&["Level", "N", "StDev", &format!("{}% CI for StDev", p.conf)], rows));
            let mut trows = vec![vec!["Bartlett (normal data)".into(), f4(bt), fp(chi2_sf(bt, k - 1.0))], vec!["Levene (any continuous)".into(), f4(wl), fp(pl)]];
            if groups.len() == 2 {
                let (v1, v2) = (var(&groups[0].1), var(&groups[1].1));
                let fr = v1 / v2;
                let pf = 2.0 * f_cdf(fr, groups[0].1.len() as f64 - 1.0, groups[1].1.len() as f64 - 1.0).min(f_sf(fr, groups[0].1.len() as f64 - 1.0, groups[1].1.len() as f64 - 1.0));
                trows.push(vec!["F test (variance ratio)".into(), f4(fr), fp(pf.min(1.0))]);
            }
            out.push(table(&["Method", "Test Statistic", "P-Value"], trows));
            out.push(Block::Plot(box_plot("Boxplot by group", &ws.col_label(f), &ws.col_label(r), &groups, true)));
        }
        KruskalWallis => {
            let (r, f) = (first(&p.a, "Response")?, p.c.ok_or("Select the Factor column.")?);
            let groups = group_data(ws, r, f)?;
            need(groups.len() >= 2, "Need at least two groups.")?;
            let all: Vec<f64> = groups.iter().flat_map(|g| g.1.iter().cloned()).collect();
            let n = all.len() as f64;
            let (rk, ties) = ranks(&all);
            let mut pos = 0;
            let mut h = 0.0;
            let mut rows = vec![];
            let rbar = (n + 1.0) / 2.0;
            for (g, v) in &groups {
                let rs = &rk[pos..pos + v.len()];
                pos += v.len();
                let ni = v.len() as f64;
                let avg = mean(rs);
                h += ni * (avg - rbar).powi(2);
                let z = (avg - rbar) / ((n + 1.0) * (n - ni) / (12.0 * ni)).sqrt();
                rows.push(vec![g.clone(), s(v.len()), f4(median(v)), f4(avg), f4(z)]);
            }
            h *= 12.0 / (n * (n + 1.0));
            let adj = 1.0 - ties.iter().map(|&t| (t as f64).powi(3) - t as f64).sum::<f64>() / (n.powi(3) - n);
            let hadj = h / adj;
            let df = groups.len() as f64 - 1.0;
            out.push(Block::Heading("Kruskal-Wallis Test".into()));
            out.push(hypothesis_block("All medians are equal", "At least one median is different", alpha));
            out.push(table(&["Group", "N", "Median", "Ave Rank", "Z-Value"], rows));
            out.push(table(&["Method", "DF", "H", "P-Value"], vec![vec!["Not adjusted for ties".into(), f4(df), f4(h), fp(chi2_sf(h, df))], vec!["Adjusted for ties".into(), f4(df), f4(hadj), fp(chi2_sf(hadj, df))]]));
            out.push(Block::Plot(box_plot("Boxplot by group", &ws.col_label(f), &ws.col_label(r), &groups, false)));
        }
        Wilcoxon => {
            need(!p.a.is_empty(), "Select at least one column.")?;
            out.push(Block::Heading("Wilcoxon Signed Rank Test".into()));
            out.push(hypothesis_block(&format!("median = {}", f4(p.mu0)), &format!("median {} {}", p.alt.sym(), f4(p.mu0)), alpha));
            let mut rows = vec![];
            for &c in &p.a {
                let x = ws.nums(c);
                let d: Vec<f64> = x.iter().map(|v| v - p.mu0).filter(|v| *v != 0.0).collect();
                need(d.len() >= 5, &format!("“{}” needs at least 5 non-zero differences.", ws.col_label(c)))?;
                let ab: Vec<f64> = d.iter().map(|v| v.abs()).collect();
                let (rk, ties) = ranks(&ab);
                let wp: f64 = rk.iter().zip(&d).filter(|(_, v)| **v > 0.0).map(|(r, _)| *r).sum();
                let n = d.len() as f64;
                let mu = n * (n + 1.0) / 4.0;
                let var_ = n * (n + 1.0) * (2.0 * n + 1.0) / 24.0 - ties.iter().map(|&t| (t as f64).powi(3) - t as f64).sum::<f64>() / 48.0;
                let zc = |c: f64| (wp - mu - c) / var_.sqrt();
                let pv = match p.alt { Alt::TwoSided => (2.0 * norm_cdf(-(((wp - mu).abs() - 0.5).max(0.0)) / var_.sqrt())).min(1.0), Alt::Less => norm_cdf(zc(-0.5)), Alt::Greater => 1.0 - norm_cdf(zc(0.5)) };
                let mut walsh = vec![];
                for i in 0..x.len() { for j in i..x.len() { walsh.push((x[i] + x[j]) / 2.0); } }
                let est = median(&walsh);
                rows.push(vec![ws.col_label(c), s(x.len()), s(d.len()), f4(wp), fp(pv), f4(est)]);
            }
            out.push(table(&["Variable", "N", "N for Test", "Wilcoxon Statistic", "P-Value", "Estimated Median"], rows));
        }
        _ => return Err("Unsupported".into()),
    }
    Ok(out)
}

#[allow(non_snake_case)]
fn Binomial_pmf(n: u64, p: f64, k: u64) -> f64 {
    use statrs::distribution::{Binomial, Discrete};
    Binomial::new(p, n).map(|d| d.pmf(k)).unwrap_or(0.0)
}
