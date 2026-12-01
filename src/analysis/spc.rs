use super::graphs::*;
use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*};

fn s(x: impl ToString) -> String { x.to_string() }

const D2: [f64; 24] = [1.128, 1.693, 2.059, 2.326, 2.534, 2.704, 2.847, 2.970, 3.078, 3.173, 3.258, 3.336, 3.407, 3.472, 3.532, 3.588, 3.640, 3.689, 3.735, 3.778, 3.819, 3.858, 3.895, 3.931];
const D3: [f64; 24] = [0.853, 0.888, 0.880, 0.864, 0.848, 0.833, 0.820, 0.808, 0.797, 0.787, 0.778, 0.770, 0.763, 0.756, 0.750, 0.744, 0.739, 0.734, 0.729, 0.724, 0.720, 0.716, 0.712, 0.708];
pub(crate) const TEST_NOTE: &str = "Minitab Special-Cause Tests — 1: >3σ; 2: 9 same side; 3: 6 trending; 4: 14 alternating; 5: 2/3 >2σ; 6: 4/5 >1σ; 7: 15 within 1σ; 8: 8 >1σ either side.";
pub(crate) const ALL_TESTS: [u8; 8] = [1, 2, 3, 4, 5, 6, 7, 8];

pub(crate) fn d2(n: usize) -> f64 { D2[(n.clamp(2, 25)) - 2] }
pub(crate) fn d3(n: usize) -> f64 { D3[(n.clamp(2, 25)) - 2] }
pub(crate) fn c4(n: usize) -> f64 {
    let n = n as f64;
    (2.0 / (n - 1.0)).sqrt() * (ln_gamma(n / 2.0) - ln_gamma((n - 1.0) / 2.0)).exp()
}

/// All 8 Minitab / Nelson special-cause tests. Returns per-point lists of failed test numbers.
pub(crate) fn special_causes(x: &[f64], cl: f64, sigma: f64, tests: &[u8]) -> Vec<Vec<u8>> {
    let n = x.len();
    let mut flags = vec![vec![]; n];
    if !(sigma > 0.0) { return flags; }
    let fin = |w: &[f64]| w.iter().all(|v| v.is_finite());
    for &t in tests {
        match t {
            1 => for i in 0..n { if x[i].is_finite() && (x[i] - cl).abs() > 3.0 * sigma { flags[i].push(1); } },
            2 => { // 9 in a row on the same side of the center line
                let (mut run, mut side) = (0, 0.0);
                for i in 0..n {
                    if !x[i].is_finite() || x[i] == cl { run = 0; side = 0.0; continue; }
                    let sg = (x[i] - cl).signum();
                    if sg == side { run += 1 } else { run = 1; side = sg; }
                    if run >= 9 { flags[i].push(2); }
                }
            }
            3 => for i in 5..n { // 6 in a row steadily increasing or decreasing
                let w = &x[i - 5..=i];
                if fin(w) && (w.windows(2).all(|p| p[1] > p[0]) || w.windows(2).all(|p| p[1] < p[0])) { flags[i].push(3); }
            },
            4 => for i in 13..n { // 14 in a row alternating up and down
                let w = &x[i - 13..=i];
                if !fin(w) { continue; }
                let d: Vec<f64> = w.windows(2).map(|p| p[1] - p[0]).collect();
                if d.iter().all(|v| *v != 0.0) && d.windows(2).all(|p| p[0] * p[1] < 0.0) { flags[i].push(4); }
            },
            5 | 6 => { // 2 of 3 beyond 2σ / 4 of 5 beyond 1σ, same side
                let (len, need, k) = if t == 5 { (3, 2, 2.0) } else { (5, 4, 1.0) };
                for i in len - 1..n {
                    let w = &x[i + 1 - len..=i];
                    if !fin(w) { continue; }
                    let up = w.iter().filter(|v| **v - cl > k * sigma).count();
                    let dn = w.iter().filter(|v| cl - **v > k * sigma).count();
                    if (up >= need && x[i] - cl > k * sigma) || (dn >= need && cl - x[i] > k * sigma) { flags[i].push(t); }
                }
            }
            7 => for i in 14..n { // 15 in a row within 1σ
                if x[i - 14..=i].iter().all(|v| v.is_finite() && (v - cl).abs() < sigma) { flags[i].push(7); }
            },
            8 => for i in 7..n { // 8 in a row beyond 1σ (either side)
                if x[i - 7..=i].iter().all(|v| v.is_finite() && (v - cl).abs() > sigma) { flags[i].push(8); }
            },
            _ => {}
        }
    }
    flags
}

/// Build a control chart plot. `limits`: per-point (lcl, ucl) or constant.
pub(crate) fn control_plot(title: &str, ylabel: &str, xs: &[f64], cl: f64, lcl: &[f64], ucl: &[f64], flags: &[Vec<u8>], xlabel: &str) -> PlotSpec {
    let idx: Vec<f64> = (1..=xs.len()).map(|i| i as f64).collect();
    let mut sp = PlotSpec::new(title, xlabel, ylabel);
    sp.items.push(Item::Line { name: "".into(), pts: idx.iter().zip(xs).filter(|(_, b)| b.is_finite()).map(|(a, b)| [*a, *b]).collect(), tone: Tone::Series(0), dashed: false, width: 1.8 });
    let ok: Vec<[f64; 2]> = idx.iter().zip(xs).zip(flags).filter(|((_, b), f)| f.is_empty() && b.is_finite()).map(|((a, b), _)| [*a, *b]).collect();
    let bad: Vec<[f64; 2]> = idx.iter().zip(xs).zip(flags).filter(|(_, f)| !f.is_empty()).map(|((a, b), _)| [*a, *b]).collect();
    sp.items.push(Item::Points { name: "In control".into(), pts: ok, tone: Tone::Series(0), radius: 3.5 });
    if !bad.is_empty() { sp.items.push(Item::Points { name: "Out of control".into(), pts: bad, tone: Tone::Danger, radius: 5.5 }); }
    let n = xs.len();
    let lim = |v: &[f64]| -> Vec<[f64; 2]> {
        // step line for variable limits
        let mut pts = vec![];
        for i in 0..n { let (a, b) = (i as f64 + 0.5, i as f64 + 1.5); pts.push([a, v[i.min(v.len() - 1)]]); pts.push([b, v[i.min(v.len() - 1)]]); }
        pts
    };
    sp.items.push(Item::Line { name: format!("UCL = {}", f4(*ucl.last().unwrap_or(&f64::NAN))), pts: lim(ucl), tone: Tone::Danger, dashed: true, width: 1.8 });
    sp.items.push(Item::Line { name: format!("CL = {}", f4(cl)), pts: vec![[0.5, cl], [n as f64 + 0.5, cl]], tone: Tone::Good, dashed: false, width: 1.8 });
    sp.items.push(Item::Line { name: format!("LCL = {}", f4(*lcl.last().unwrap_or(&f64::NAN))), pts: lim(lcl), tone: Tone::Danger, dashed: true, width: 1.8 });
    sp.legend = true;
    sp.height = 300.0;
    sp
}

pub(crate) fn flag_table(flags: &[Vec<u8>], what: &str) -> Option<Block> {
    let rows: Vec<Vec<String>> = flags.iter().enumerate().filter(|(_, f)| !f.is_empty())
        .map(|(i, f)| vec![s(i + 1), f.iter().map(|t| t.to_string()).collect::<Vec<_>>().join(", ")]).collect();
    if rows.is_empty() { return None; }
    Some(table(&[what, "Failed test(s)"], rows))
}

fn subgroups(ws: &Worksheet, p: &Params) -> Result<Vec<Vec<f64>>, String> {
    need(!p.a.is_empty(), "Select the observation column(s).")?;
    if p.a.len() > 1 {
        let cols: Vec<Vec<Option<f64>>> = p.a.iter().map(|&c| ws.num_opt(c)).collect();
        let n = cols.iter().map(|c| c.len()).max().unwrap_or(0);
        Ok((0..n).map(|r| cols.iter().filter_map(|c| c.get(r).copied().flatten()).collect::<Vec<f64>>()).filter(|v: &Vec<f64>| v.len() >= 2).collect())
    } else {
        let x = ws.nums(p.a[0]);
        let m = p.subgroup.max(2);
        need(x.len() >= 2 * m, &format!("Need at least {} observations for subgroups of size {m}.", 2 * m))?;
        Ok(x.chunks(m).filter(|c| c.len() == m).map(|c| c.to_vec()).collect())
    }
}

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    let mut out = vec![];
    match kind {
        RunChart => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            need(x.len() >= 8, "Need at least 8 observations.")?;
            let med = median(&x);
            let nm = ws.col_label(c);
            // runs about the median
            let signs: Vec<i8> = x.iter().filter(|v| **v != med).map(|v| if *v > med { 1 } else { -1 }).collect();
            let runs = 1 + signs.windows(2).filter(|w| w[0] != w[1]).count();
            let (n1, n2) = (signs.iter().filter(|v| **v > 0).count() as f64, signs.iter().filter(|v| **v < 0).count() as f64);
            let nn = n1 + n2;
            let er = 2.0 * n1 * n2 / nn + 1.0;
            let vr = 2.0 * n1 * n2 * (2.0 * n1 * n2 - nn) / (nn * nn * (nn - 1.0));
            let z = (runs as f64 - er) / vr.sqrt();
            let p_clust = norm_cdf(z); let p_mix = 1.0 - norm_cdf(z);
            let ud = x.windows(2).filter(|w| w[0] != w[1]).map(|w| if w[1] > w[0] { 1 } else { -1 }).collect::<Vec<i8>>();
            let udruns = 1 + ud.windows(2).filter(|w| w[0] != w[1]).count();
            let nu = ud.len() as f64;
            let eu = (2.0 * nu - 1.0) / 3.0;
            let vu = (16.0 * nu - 29.0) / 90.0;
            let zu = (udruns as f64 - eu) / vu.sqrt();
            out.push(Block::Heading(format!("Run Chart of {nm}")));
            out.push(table(&["Test", "Observed runs", "Expected runs", "P-value (clustering)", "P-value (mixtures)"], vec![
                vec!["Runs about median".into(), s(runs), format!("{:.2}", er), fp(p_clust), fp(p_mix)],
                vec!["Runs up and down".into(), s(udruns), format!("{:.2}", eu), fp(norm_cdf(zu)), fp(1.0 - norm_cdf(zu))]]));
            let n = x.len() as f64;
            let mut sp = PlotSpec::new(&format!("Run Chart of {nm}"), "Observation", &nm);
            let pts: Vec<[f64; 2]> = x.iter().enumerate().map(|(i, v)| [i as f64 + 1.0, *v]).collect();
            sp.items.push(Item::Line { name: "".into(), pts: pts.clone(), tone: Tone::Series(0), dashed: false, width: 1.8 });
            sp.items.push(Item::Points { name: "".into(), pts, tone: Tone::Series(0), radius: 3.5 });
            sp.items.push(Item::HLine { name: format!("Median = {}", f4(med)), y: med, tone: Tone::Good, dashed: true });
            sp.legend = true; sp.height = 300.0;
            let _ = n;
            out.push(Block::Plot(sp));
        }
        IMR => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            need(x.len() >= 5, "Need at least 5 observations.")?;
            let nm = ws.col_label(c);
            let mr: Vec<f64> = x.windows(2).map(|w| (w[1] - w[0]).abs()).collect();
            let (xbar, mrbar) = (mean(&x), mean(&mr));
            let sigma = mrbar / 1.128;
            let (ucl, lcl) = (xbar + 3.0 * sigma, xbar - 3.0 * sigma);
            let flags = special_causes(&x, xbar, sigma, if p.flag2 { &ALL_TESTS } else { &[1] });
            let mr_ucl = mrbar * (1.0 + 3.0 * d3(2) / d2(2));
            let mflags: Vec<Vec<u8>> = mr.iter().map(|v| if *v > mr_ucl { vec![1] } else { vec![] }).collect();
            out.push(Block::Heading(format!("I-MR Chart of {nm}")));
            out.push(Block::Stats(vec![("Mean (CL)".into(), f4(xbar)), ("UCL".into(), f4(ucl)), ("LCL".into(), f4(lcl)), ("Avg moving range".into(), f4(mrbar)), ("Estimated σ (MR̄/1.128)".into(), f4(sigma))]));
            out.push(Block::Plot(control_plot(&format!("I Chart of {nm}"), "Individual value", &x, xbar, &[lcl], &[ucl], &flags, "Observation")));
            out.push(Block::Plot(control_plot(&format!("MR Chart of {nm}"), "Moving range", &mr, mrbar, &[0.0], &[mr_ucl], &mflags, "Observation")));
            if let Some(t) = flag_table(&flags, "Observation") {
                out.push(Block::Note(TEST_NOTE.into()));
                out.push(t);
            } else { out.push(Block::Note("✓ No special-cause signals found on the I chart.".into())); }
        }
        XbarR | XbarS => {
            let groups = subgroups(ws, p)?;
            need(groups.len() >= 2, "Need at least two subgroups.")?;
            let nmax = groups.iter().map(|g| g.len()).max().unwrap();
            let nn = groups[0].len().min(nmax);
            let means: Vec<f64> = groups.iter().map(|g| mean(g)).collect();
            let ranges: Vec<f64> = groups.iter().map(|g| g.iter().cloned().fold(f64::NEG_INFINITY, f64::max) - g.iter().cloned().fold(f64::INFINITY, f64::min)).collect();
            let sds: Vec<f64> = groups.iter().map(|g| sd(g)).collect();
            let xbb = mean(&means);
            let nm = names(ws, &p.a).join(", ");
            let (lcl_x, ucl_x, sigma_hat, disp, dcl, dl, du, dname) = if kind == XbarR {
                let rbar = mean(&ranges);
                let sigma = rbar / d2(nn);
                let k = 3.0 / (d2(nn) * (nn as f64).sqrt());
                (xbb - k * rbar, xbb + k * rbar, sigma, ranges.clone(), rbar, (rbar * (1.0 - 3.0 * d3(nn) / d2(nn))).max(0.0), rbar * (1.0 + 3.0 * d3(nn) / d2(nn)), "R")
            } else {
                let sbar = mean(&sds);
                let sigma = sbar / c4(nn);
                let k = 3.0 / (c4(nn) * (nn as f64).sqrt());
                let w = 3.0 * (1.0 - c4(nn).powi(2)).sqrt() / c4(nn);
                (xbb - k * sbar, xbb + k * sbar, sigma, sds.clone(), sbar, (sbar * (1.0 - w)).max(0.0), sbar * (1.0 + w), "S")
            };
            let sig_mean = sigma_hat / (nn as f64).sqrt();
            let flags = special_causes(&means, xbb, sig_mean, if p.flag2 { &ALL_TESTS } else { &[1] });
            let dflags: Vec<Vec<u8>> = disp.iter().map(|v| if *v > du || *v < dl { vec![1] } else { vec![] }).collect();
            out.push(Block::Heading(format!("Xbar-{dname} Chart of {nm}")));
            out.push(Block::Stats(vec![("Subgroup size".into(), s(nn)), ("Subgroups".into(), s(groups.len())), ("Grand mean".into(), f4(xbb)), ("Xbar UCL".into(), f4(ucl_x)), ("Xbar LCL".into(), f4(lcl_x)), (format!("{dname}bar"), f4(dcl)), ("Estimated σ".into(), f4(sigma_hat))]));
            out.push(Block::Plot(control_plot(&format!("Xbar Chart of {nm}"), "Sample mean", &means, xbb, &[lcl_x], &[ucl_x], &flags, "Subgroup")));
            out.push(Block::Plot(control_plot(&format!("{dname} Chart of {nm}"), if kind == XbarR { "Sample range" } else { "Sample StDev" }, &disp, dcl, &[dl], &[du], &dflags, "Subgroup")));
            if let Some(t) = flag_table(&flags, "Subgroup") { out.push(t); } else { out.push(Block::Note("✓ No special-cause signals found on the Xbar chart.".into())); }
        }
        PChart => {
            let d = ws.num_opt(first(&p.a, "Number of defectives")?);
            let sizes: Vec<Option<f64>> = match p.b.first() { Some(&b) => ws.num_opt(b), None => vec![Some(p.subgroup as f64); d.len()] };
            let pairs: Vec<(f64, f64)> = d.iter().zip(&sizes).filter_map(|(a, b)| Some(((*a)?, (*b)?))).collect();
            need(pairs.len() >= 2, "Need at least two subgroups.")?;
            need(pairs.iter().all(|(x, n)| *n > 0.0 && *x >= 0.0 && x <= n), "Defectives must be between 0 and the subgroup size.")?;
            let pbar = pairs.iter().map(|a| a.0).sum::<f64>() / pairs.iter().map(|a| a.1).sum::<f64>();
            let ps: Vec<f64> = pairs.iter().map(|(x, n)| x / n).collect();
            let ucl: Vec<f64> = pairs.iter().map(|(_, n)| (pbar + 3.0 * (pbar * (1.0 - pbar) / n).sqrt()).min(1.0)).collect();
            let lcl: Vec<f64> = pairs.iter().map(|(_, n)| (pbar - 3.0 * (pbar * (1.0 - pbar) / n).sqrt()).max(0.0)).collect();
            let flags: Vec<Vec<u8>> = ps.iter().enumerate().map(|(i, v)| if *v > ucl[i] || *v < lcl[i] { vec![1] } else { vec![] }).collect();
            out.push(Block::Heading("P Chart".into()));
            out.push(Block::Stats(vec![("Average proportion (p̄)".into(), f4(pbar)), ("Subgroups".into(), s(ps.len()))]));
            out.push(Block::Plot(control_plot("P Chart", "Proportion", &ps, pbar, &lcl, &ucl, &flags, "Sample")));
            if let Some(t) = flag_table(&flags, "Sample") { out.push(t); }
        }
        CChart => {
            let x = ws.nums(first(&p.a, "Number of defects")?);
            need(x.len() >= 2, "Need at least two observations.")?;
            let cbar = mean(&x);
            let (ucl, lcl) = (cbar + 3.0 * cbar.sqrt(), (cbar - 3.0 * cbar.sqrt()).max(0.0));
            let flags = special_causes(&x, cbar, cbar.sqrt(), &[1, 2, 3]);
            out.push(Block::Heading("C Chart".into()));
            out.push(Block::Stats(vec![("Mean defects (c̄)".into(), f4(cbar)), ("UCL".into(), f4(ucl)), ("LCL".into(), f4(lcl))]));
            out.push(Block::Plot(control_plot("C Chart", "Sample count", &x, cbar, &[lcl], &[ucl], &flags, "Sample")));
            if let Some(t) = flag_table(&flags, "Sample") { out.push(t); }
        }
        Capability => {
            let c = first(&p.a, "Variable")?;
            let x = ws.nums(c);
            need(x.len() >= 10, "Need at least 10 observations.")?;
            let (lsl, usl) = (Params::lim(&p.lsl), Params::lim(&p.usl));
            need(lsl.is_some() || usl.is_some(), "Enter at least one specification limit (LSL or USL).")?;
            if let (Some(l), Some(u)) = (lsl, usl) { need(l < u, "LSL must be smaller than USL.")?; }
            let (m, so) = (mean(&x), sd(&x));
            let n = x.len();
            let sw = if p.subgroup <= 1 {
                let mr: Vec<f64> = x.windows(2).map(|w| (w[1] - w[0]).abs()).collect();
                mean(&mr) / 1.128
            } else {
                let sg = p.subgroup.min(25);
                let gs: Vec<&[f64]> = x.chunks(sg).filter(|c| c.len() == sg).collect();
                need(gs.len() >= 2, "Not enough data for the chosen subgroup size.")?;
                let sp2 = gs.iter().map(|g| var(g)).sum::<f64>() / gs.len() as f64;
                sp2.sqrt() // pooled within-subgroup sigma
            };
            let nm = ws.col_label(c);
            let idx = |sig: f64| -> (Option<f64>, Option<f64>, Option<f64>, Option<f64>) {
                let cpu = usl.map(|u| (u - m) / (3.0 * sig)); let cpl = lsl.map(|l| (m - l) / (3.0 * sig));
                let cp = match (lsl, usl) { (Some(l), Some(u)) => Some((u - l) / (6.0 * sig)), _ => None };
                let cpk = match (cpu, cpl) { (Some(a), Some(b)) => Some(a.min(b)), (Some(a), None) => Some(a), (None, Some(b)) => Some(b), _ => None };
                (cp, cpu, cpl, cpk)
            };
            let (cp, cpu, cpl, cpk) = idx(sw);
            let (pp, ppu, ppl, ppk) = idx(so);
            let o = |v: Option<f64>| v.map(f4).unwrap_or_else(|| "*".into());
            out.push(Block::Heading(format!("Process Capability of {nm}")));
            out.push(table(&["Process data", ""], vec![
                vec!["LSL".into(), o(lsl)], vec!["Target".into(), o(Params::lim(&p.target))], vec!["USL".into(), o(usl)],
                vec!["Sample mean".into(), f4(m)], vec!["Sample N".into(), s(n)], vec!["StDev (within)".into(), f4(sw)], vec!["StDev (overall)".into(), f4(so)]]));
            out.push(table(&["Index", "Potential (within)", "Overall"], vec![
                vec!["Cp / Pp".into(), o(cp), o(pp)], vec!["CPU / PPU".into(), o(cpu), o(ppu)], vec!["CPL / PPL".into(), o(cpl), o(ppl)], vec!["Cpk / Ppk".into(), o(cpk), o(ppk)]]));
            let obs_lo = lsl.map(|l| 1e6 * x.iter().filter(|v| **v < l).count() as f64 / n as f64);
            let obs_hi = usl.map(|u| 1e6 * x.iter().filter(|v| **v > u).count() as f64 / n as f64);
            let exp = |sig: f64| (lsl.map(|l| 1e6 * norm_cdf((l - m) / sig)), usl.map(|u| 1e6 * (1.0 - norm_cdf((u - m) / sig))));
            let (ew_lo, ew_hi) = exp(sw); let (eo_lo, eo_hi) = exp(so);
            let tot = |a: Option<f64>, b: Option<f64>| Some(a.unwrap_or(0.0) + b.unwrap_or(0.0));
            let pm = |v: Option<f64>| v.map(|x| format!("{:.2}", x)).unwrap_or_else(|| "*".into());
            out.push(table(&["PPM", "Observed", "Expected within", "Expected overall"], vec![
                vec!["< LSL".into(), pm(obs_lo), pm(ew_lo), pm(eo_lo)], vec!["> USL".into(), pm(obs_hi), pm(ew_hi), pm(eo_hi)], vec!["Total".into(), pm(tot(obs_lo, obs_hi)), pm(tot(ew_lo, ew_hi)), pm(tot(eo_lo, eo_hi))]]));
            if let Some(k) = cpk { out.push(Block::Note(format!("Cpk = {:.3}: {}", k, if k >= 1.67 { "excellent — capable process" } else if k >= 1.33 { "capable process" } else if k >= 1.0 { "marginally capable — improvement recommended" } else { "not capable — the process produces defects" }))); }
            let mut h = hist_plot(&format!("Process Capability of {nm}"), &nm, &x, p.bins, false, 0);
            let (start, step, nb) = nice_bins(&x, p.bins);
            let (lo, hi) = (start.min(lsl.unwrap_or(f64::INFINITY)), (start + nb as f64 * step).max(usl.unwrap_or(f64::NEG_INFINITY)));
            let curve = |sig: f64| (0..=160).map(|i| { let xx = lo + (hi - lo) * i as f64 / 160.0; [xx, norm_pdf((xx - m) / sig) / sig * n as f64 * step] }).collect::<Vec<_>>();
            h.items.push(Item::Line { name: "Overall".into(), pts: curve(so), tone: Tone::Muted, dashed: true, width: 2.0 });
            h.items.push(Item::Line { name: "Within".into(), pts: curve(sw), tone: Tone::Danger, dashed: false, width: 2.5 });
            if let Some(l) = lsl { h.items.push(Item::VLine { name: "LSL".into(), x: l, tone: Tone::Warn, dashed: false }); }
            if let Some(u) = usl { h.items.push(Item::VLine { name: "USL".into(), x: u, tone: Tone::Warn, dashed: false }); }
            if let Some(t) = Params::lim(&p.target) { h.items.push(Item::VLine { name: "Target".into(), x: t, tone: Tone::Good, dashed: true }); }
            h.legend = true; h.height = 380.0;
            out.push(Block::Plot(h));
        }
        Pareto => {
            let c = first(&p.a, "Categories")?;
            let cats = ws.cats(c);
            let vals = p.b.first().map(|&v| ws.num_opt(v));
            let mut order: Vec<String> = vec![];
            for x in cats.iter().flatten() { if !order.contains(x) { order.push(x.clone()); } }
            let mut totals: Vec<(String, f64)> = order.into_iter().map(|l| {
                let t = cats.iter().enumerate().filter(|(_, c)| c.as_ref() == Some(&l)).map(|(r, _)| match &vals { Some(v) => v.get(r).copied().flatten().unwrap_or(0.0), None => 1.0 }).sum();
                (l, t)
            }).collect();
            totals.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());
            let tot: f64 = totals.iter().map(|t| t.1).sum();
            need(tot > 0.0, "Total count is zero.")?;
            let mut cum = 0.0;
            let mut rows = vec![];
            let mut sp = PlotSpec::new(&format!("Pareto Chart of {}", ws.col_label(c)), &ws.col_label(c), "Count");
            let mut cum_pts = vec![];
            for (i, (l, v)) in totals.iter().enumerate() {
                cum += v;
                rows.push(vec![l.clone(), f4(*v), format!("{:.1}", 100.0 * v / tot), format!("{:.1}", 100.0 * cum / tot)]);
                sp.items.push(Item::Bars { name: l.clone(), bars: vec![(i as f64 + 1.0, *v, 0.7)], tone: Tone::Series(0) });
                sp.x_ticks.push((i as f64 + 1.0, l.clone()));
                cum_pts.push([i as f64 + 1.0, cum]);
                sp.items.push(Item::Text { x: i as f64 + 1.0, y: cum, text: format!("{:.0}%", 100.0 * cum / tot), tone: Tone::Muted });
            }
            sp.items.push(Item::Line { name: "Cumulative (count)".into(), pts: cum_pts.clone(), tone: Tone::Danger, dashed: false, width: 2.5 });
            sp.items.push(Item::Points { name: "Cumulative (count)".into(), pts: cum_pts, tone: Tone::Danger, radius: 4.0 });
            sp.legend = false; sp.height = 380.0;
            sp.pareto_total = Some(tot);
            out.push(Block::Heading("Pareto Analysis".into()));
            out.push(table(&["Category", "Count", "Percent", "Cumulative %"], rows));
            out.push(Block::Plot(sp));
        }
        _ => return Err("Unsupported".into()),
    }
    Ok(out)
}
