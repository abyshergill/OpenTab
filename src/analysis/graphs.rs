use super::*;
use crate::output::*;
use crate::stats::{basic::*, dist::*, ols};

/// "Nice" histogram binning. Returns (start, step, count).
pub fn nice_bins(data: &[f64], k: usize) -> (f64, f64, usize) {
    let (mn, mx) = (data.iter().cloned().fold(f64::INFINITY, f64::min), data.iter().cloned().fold(f64::NEG_INFINITY, f64::max));
    let k = if k == 0 { ((data.len() as f64).log2().ceil() as usize + 1).clamp(5, 30) } else { k };
    if mx <= mn { return (mn - 0.5, 1.0, 1); }
    let raw = (mx - mn) / k as f64;
    let mag = 10f64.powf(raw.log10().floor());
    let step = [1.0, 2.0, 2.5, 5.0, 10.0].iter().map(|m| m * mag).find(|s| *s >= raw * 0.999).unwrap_or(10.0 * mag);
    let start = (mn / step).floor() * step;
    let mut n = ((mx - start) / step).ceil() as usize;
    if start + n as f64 * step <= mx { n += 1; }
    (start, step, n.max(1))
}

pub fn hist_plot(title: &str, xlabel: &str, data: &[f64], bins: usize, fit: bool, tone: usize) -> PlotSpec {
    let (start, step, n) = nice_bins(data, bins);
    let mut counts = vec![0.0; n];
    for &v in data {
        let i = (((v - start) / step).floor() as usize).min(n - 1);
        counts[i] += 1.0;
    }
    let bars = counts.iter().enumerate().map(|(i, &c)| (start + (i as f64 + 0.5) * step, c, step * 0.96)).collect();
    let mut p = PlotSpec::new(title, xlabel, "Frequency").with(Item::Bars { name: String::new(), bars, tone: Tone::Series(tone) });
    if fit && data.len() > 2 {
        let (m, s) = (mean(data), sd(data));
        if s > 0.0 {
            let (lo, hi) = (start, start + n as f64 * step);
            let pts = (0..=120).map(|i| { let x = lo + (hi - lo) * i as f64 / 120.0; [x, norm_pdf((x - m) / s) / s * data.len() as f64 * step] }).collect();
            p = p.with(Item::Line { name: format!("Normal (μ={}, σ={})", f4(m), f4(s)), pts, tone: Tone::Danger, dashed: false, width: 2.5 }).legend();
        }
    }
    p
}

pub fn box_stats(v: &[f64]) -> ([f64; 5], Vec<f64>) {
    let s = sorted(v);
    let (q1, med, q3) = (quantile_sorted(&s, 0.25), quantile_sorted(&s, 0.5), quantile_sorted(&s, 0.75));
    let iqr = q3 - q1;
    let (lf, uf) = (q1 - 1.5 * iqr, q3 + 1.5 * iqr);
    let lo = s.iter().cloned().find(|&x| x >= lf).unwrap_or(q1);
    let hi = s.iter().rev().cloned().find(|&x| x <= uf).unwrap_or(q3);
    let out = s.iter().cloned().filter(|&x| x < lf || x > uf).collect();
    ([lo, q1, med, q3, hi], out)
}

pub fn box_plot(title: &str, xlabel: &str, ylabel: &str, groups: &[(String, Vec<f64>)], show_mean: bool) -> PlotSpec {
    let mut p = PlotSpec::new(title, xlabel, ylabel);
    let mut means = vec![];
    let mut outs = vec![];
    for (i, (name, v)) in groups.iter().enumerate() {
        if v.is_empty() { continue; }
        let x = i as f64 + 1.0;
        let (b, o) = box_stats(v);
        p.items.push(Item::Boxes { name: name.clone(), boxes: vec![(x, b)], tone: Tone::Series(i), w: 0.55 });
        p.x_ticks.push((x, name.clone()));
        means.push([x, mean(v)]);
        outs.extend(o.into_iter().map(|y| [x, y]));
    }
    if !outs.is_empty() { p.items.push(Item::Points { name: "Outliers".into(), pts: outs, tone: Tone::Danger, radius: 3.0 }); }
    if show_mean { p.items.push(Item::Points { name: "Mean".into(), pts: means, tone: Tone::Warn, radius: 5.0 }); }
    p
}

/// Normal probability plot of a sample: x = data, y = z-score.
pub fn normal_prob_plot(title: &str, xlabel: &str, data: &[f64]) -> PlotSpec {
    let s = sorted(data);
    let pp = plotting_positions(s.len());
    let pts: Vec<[f64; 2]> = s.iter().zip(&pp).map(|(x, p)| [*x, norm_ppf(*p)]).collect();
    let (m, sdv) = (mean(&s), sd(&s));
    let (lo, hi) = (s[0], s[s.len() - 1]);
    let line = vec![[lo, (lo - m) / sdv], [hi, (hi - m) / sdv]];
    PlotSpec::new(title, xlabel, "Normal score (z)")
        .with(Item::Line { name: "Fit".into(), pts: line, tone: Tone::Danger, dashed: false, width: 2.0 })
        .with(Item::Points { name: "Data".into(), pts, tone: Tone::Series(0), radius: 3.5 })
}

// ------------------------------------------------------------------------------------------------
// Helpers shared by the gallery variants
// ------------------------------------------------------------------------------------------------

/// One label per row built from one or more categorical columns ("A / B"); None if any is blank.
fn group_labels(ws: &Worksheet, cols: &[usize]) -> Vec<Option<String>> {
    let parts: Vec<Vec<Option<String>>> = cols.iter().map(|&c| ws.cats(c)).collect();
    let n = parts.iter().map(|p| p.len()).min().unwrap_or(0);
    (0..n).map(|r| {
        let mut v = vec![];
        for p in &parts { v.push(p[r].clone()?); }
        Some(v.join(" / "))
    }).collect()
}
fn levels_of(g: &[Option<String>]) -> Vec<String> { level_sort(g.iter().flatten().cloned().collect()) }
fn join_names(ws: &Worksheet, cols: &[usize]) -> String { names(ws, cols).join(", ") }

/// One drawable cell of a box / individual-value / interval plot.
struct Cell { x: f64, series: usize, name: String, data: Vec<f64> }
struct Cells { cells: Vec<Cell>, ticks: Vec<(f64, String)>, legend: bool, w: f64 }

fn build_cells(ws: &Worksheet, ys: &[usize], gcols: &[usize]) -> Result<Cells, String> {
    let m = ys.len();
    let mut out = Cells { cells: vec![], ticks: vec![], legend: m > 1, w: 0.55 / m as f64 };
    if gcols.is_empty() {
        for (j, &c) in ys.iter().enumerate() {
            let d = ws.nums(c);
            if d.is_empty() { continue; }
            out.cells.push(Cell { x: j as f64 + 1.0, series: j, name: ws.col_label(c), data: d });
            out.ticks.push((j as f64 + 1.0, ws.col_label(c)));
        }
    } else {
        let g = group_labels(ws, gcols);
        let levels = levels_of(&g);
        let step = 0.8 / m as f64;
        for (i, l) in levels.iter().enumerate() {
            out.ticks.push((i as f64 + 1.0, l.clone()));
            for (j, &c) in ys.iter().enumerate() {
                let y = ws.num_opt(c);
                let d: Vec<f64> = y.iter().zip(&g).filter_map(|(y, gl)| match (y, gl) { (Some(y), Some(gl)) if gl == l => Some(*y), _ => None }).collect();
                if d.is_empty() { continue; }
                let x = i as f64 + 1.0 + (j as f64 - (m as f64 - 1.0) / 2.0) * step;
                out.cells.push(Cell { x, series: if m == 1 { i } else { j }, name: if m == 1 { l.clone() } else { ws.col_label(c) }, data: d });
            }
        }
    }
    need(!out.cells.is_empty(), "No numeric data found for the selected columns.")?;
    Ok(out)
}

fn series_name(seen: &mut Vec<String>, name: &str) -> String {
    if seen.iter().any(|s| s == name) { String::new() } else { seen.push(name.to_string()); name.to_string() }
}

fn ols_line(pts: &[[f64; 2]]) -> Option<(f64, f64, f64, f64, f64)> {
    if pts.len() < 3 { return None; }
    let xv: Vec<f64> = pts.iter().map(|p| p[0]).collect();
    let yv: Vec<f64> = pts.iter().map(|p| p[1]).collect();
    let design: Vec<Vec<f64>> = xv.iter().map(|v| vec![1.0, *v]).collect();
    let f = ols::fit(&design, &yv, true)?;
    let (lo, hi) = (xv.iter().cloned().fold(f64::INFINITY, f64::min), xv.iter().cloned().fold(f64::NEG_INFINITY, f64::max));
    if !(hi > lo) { return None; }
    Some((f.beta[0], f.beta[1], f.r2, lo, hi))
}

struct Ser { name: String, pts: Vec<[f64; 2]>, tone: usize }

fn scatter_plot(title: String, xl: &str, yl: &str, sers: &[Ser], reg: bool, conn: bool) -> PlotSpec {
    let mut sp = PlotSpec::new(&title, xl, yl);
    for s in sers {
        if s.pts.is_empty() { continue; }
        sp.items.push(Item::Points { name: s.name.clone(), pts: s.pts.clone(), tone: Tone::Series(s.tone), radius: 4.0 });
        if conn { sp.items.push(Item::Line { name: String::new(), pts: s.pts.clone(), tone: Tone::Series(s.tone), dashed: false, width: 1.8 }); }
        if reg {
            if let Some((a, b, r2, lo, hi)) = ols_line(&s.pts) {
                let name = if sers.len() == 1 { format!("y = {} + {}x   (R² = {}%)", f4(a), f4(b), f4(r2 * 100.0)) } else { format!("{} fit (R² = {}%)", s.name, f4(r2 * 100.0)) };
                sp.items.push(Item::Line { name, pts: vec![[lo, a + b * lo], [hi, a + b * hi]], tone: Tone::Series(s.tone), dashed: sers.len() > 1, width: 2.2 });
            }
        }
    }
    sp.legend = sers.len() > 1 || reg;
    sp
}

fn agg(stat: ColStat, v: &[f64]) -> f64 {
    match stat {
        ColStat::Mean => mean(v), ColStat::Sum => v.iter().sum(), ColStat::Min => v.iter().cloned().fold(f64::INFINITY, f64::min),
        ColStat::Max => v.iter().cloned().fold(f64::NEG_INFINITY, f64::max), ColStat::Median => quantile_sorted(&sorted(v), 0.5),
        ColStat::StDev => if v.len() > 1 { sd(v) } else { 0.0 }, ColStat::Count => v.len() as f64, ColStat::SSQ => v.iter().map(|x| x * x).sum(),
    }
}

fn prob_series(dist: &str, nm: &str, data: &[f64]) -> Result<(String, String, Vec<[f64; 2]>, Vec<[f64; 2]>), String> {
    let mut d = data.to_vec();
    need(d.len() >= 3, &format!("“{nm}” needs at least 3 values."))?;
    if dist != "Normal" { need(d.iter().all(|v| *v > 0.0), &format!("{dist} fit requires positive values."))?; }
    if dist == "Lognormal" { d.iter_mut().for_each(|v| *v = v.ln()); }
    let s = sorted(&d);
    let pp = plotting_positions(s.len());
    Ok(if dist == "Exponential" {
        let m = mean(&s);
        let pts = s.iter().zip(&pp).map(|(x, p)| [*x, -(1.0 - p).ln()]).collect();
        (nm.to_string(), "−ln(1−F)".into(), pts, vec![[0.0, 0.0], [s[s.len() - 1], s[s.len() - 1] / m]])
    } else {
        let (m, sdv) = (mean(&s), sd(&s));
        let pts = s.iter().zip(&pp).map(|(x, p)| [*x, norm_ppf(*p)]).collect();
        (if dist == "Lognormal" { format!("ln({nm})") } else { nm.to_string() }, "Normal score (z)".into(), pts,
            vec![[s[0], (s[0] - m) / sdv], [s[s.len() - 1], (s[s.len() - 1] - m) / sdv]])
    })
}

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    let mut out = vec![];
    let v = p.variant;
    match kind {
        Histogram => {
            need(!p.a.is_empty(), "Select at least one graph variable.")?;
            let grouped = kind.has_groups(v);
            let fit = v == 1 || v == 3;
            if grouped { need(p.c.is_some(), "Select a categorical variable for grouping.")?; }
            for (k, &c) in p.a.iter().enumerate() {
                let nm = ws.col_label(c);
                let d = ws.nums(c);
                need(d.len() >= 2, &format!("“{nm}” needs at least 2 numeric values."))?;
                if !grouped {
                    out.push(Block::Plot(hist_plot(&format!("Histogram of {nm}"), &nm, &d, p.bins, fit, k)));
                    continue;
                }
                let gname = ws.col_label(p.c.unwrap());
                let y = ws.num_opt(c);
                let g = ws.cats(p.c.unwrap());
                let levels = levels_of(&g);
                let (start, step, n) = nice_bins(&d, p.bins);
                let mut sp = PlotSpec::new(&format!("Histogram of {nm}  by {gname}"), &nm, "Frequency");
                for (i, l) in levels.iter().enumerate() {
                    let vals: Vec<f64> = y.iter().zip(&g).filter_map(|(y, gl)| match (y, gl) { (Some(y), Some(gl)) if gl == l => Some(*y), _ => None }).collect();
                    if vals.is_empty() { continue; }
                    let mut counts = vec![0.0; n];
                    for &x in &vals { counts[(((x - start) / step).floor() as usize).min(n - 1)] += 1.0; }
                    let mut pts = vec![[start, 0.0]];
                    for (b, &ct) in counts.iter().enumerate() { pts.push([start + b as f64 * step, ct]); pts.push([start + (b + 1) as f64 * step, ct]); }
                    pts.push([start + n as f64 * step, 0.0]);
                    sp.items.push(Item::Line { name: l.clone(), pts, tone: Tone::Series(i), dashed: false, width: 2.4 });
                    if fit && vals.len() > 2 {
                        let (m, s) = (mean(&vals), sd(&vals));
                        if s > 0.0 {
                            let (lo, hi) = (start, start + n as f64 * step);
                            let cur = (0..=120).map(|q| { let x = lo + (hi - lo) * q as f64 / 120.0; [x, norm_pdf((x - m) / s) / s * vals.len() as f64 * step] }).collect();
                            sp.items.push(Item::Line { name: String::new(), pts: cur, tone: Tone::Series(i), dashed: true, width: 1.6 });
                        }
                    }
                }
                need(!sp.items.is_empty(), "No complete data found for the selected columns.")?;
                sp.legend = true;
                out.push(Block::Plot(sp));
            }
        }
        Boxplot | IndividualValue | IntervalPlot => {
            need(!p.a.is_empty(), "Select at least one Y variable.")?;
            let ys: Vec<usize> = if v < 2 { vec![p.a[0]] } else { p.a.clone() };
            let gcols: Vec<usize> = if kind.has_groups(v) { need(!p.b.is_empty(), "Select at least one categorical variable for grouping.")?; p.b.clone() } else { vec![] };
            let cs = build_cells(ws, &ys, &gcols)?;
            let what = match kind { Boxplot => "Boxplot", IndividualValue => "Individual Value Plot", _ => "Interval Plot" };
            let mut title = format!("{what} of {}", if ys.len() > 3 { format!("{} Y variables", ys.len()) } else { join_names(ws, &ys) });
            if !gcols.is_empty() { title += &format!("  by {}", join_names(ws, &gcols)); }
            if kind == IntervalPlot { title += &format!("   ({}% CI for the mean)", p.conf); }
            let yl = if ys.len() == 1 { ws.col_label(ys[0]) } else { "Data".into() };
            let mut sp = PlotSpec::new(&title, &join_names(ws, &gcols), &yl);
            sp.x_ticks = cs.ticks.clone();
            sp.legend = cs.legend;
            let mut seen = vec![];
            let (mut outs, mut means): (Vec<[f64; 2]>, Vec<[f64; 2]>) = (vec![], vec![]);
            let mut ser_means: Vec<(usize, Vec<[f64; 2]>)> = vec![];
            for c in &cs.cells {
                let nm = if cs.legend { series_name(&mut seen, &c.name) } else { c.name.clone() };
                let m = mean(&c.data);
                match kind {
                    Boxplot => {
                        let (b, o) = box_stats(&c.data);
                        sp.items.push(Item::Boxes { name: nm, boxes: vec![(c.x, b)], tone: Tone::Series(c.series), w: cs.w });
                        outs.extend(o.into_iter().map(|y| [c.x, y]));
                        means.push([c.x, m]);
                    }
                    IndividualValue => {
                        let spread = cs.w / 0.55;
                        let pts = c.data.iter().enumerate().map(|(j, y)| [c.x + (((j * 37) % 11) as f64 - 5.0) * 0.025 * spread, *y]).collect();
                        sp.items.push(Item::Points { name: nm, pts, tone: Tone::Series(c.series), radius: 3.5 });
                        match ser_means.iter_mut().find(|(s, _)| *s == c.series) { Some((_, v)) => v.push([c.x, m]), None => ser_means.push((c.series, vec![[c.x, m]])) }
                    }
                    _ => {
                        let se = if c.data.len() > 1 { sd(&c.data) / (c.data.len() as f64).sqrt() } else { 0.0 };
                        let tc = if c.data.len() > 1 { t_ppf(1.0 - (1.0 - p.conf / 100.0) / 2.0, c.data.len() as f64 - 1.0) } else { 0.0 };
                        let (lo, hi, cap) = (m - tc * se, m + tc * se, cs.w * 0.25);
                        sp.items.push(Item::Line { name: nm, pts: vec![[c.x, lo], [c.x, hi]], tone: Tone::Series(c.series), dashed: false, width: 3.0 });
                        for e in [lo, hi] {
                            sp.items.push(Item::Line { name: String::new(), pts: vec![[c.x - cap, e], [c.x + cap, e]], tone: Tone::Series(c.series), dashed: false, width: 3.0 });
                        }
                        means.push([c.x, m]);
                    }
                }
            }
            if kind == IndividualValue {
                for (s, pts) in ser_means { if pts.len() > 1 { sp.items.push(Item::Line { name: String::new(), pts, tone: Tone::Series(s), dashed: true, width: 1.5 }); } }
            } else {
                if !outs.is_empty() { sp.items.push(Item::Points { name: "Outliers".into(), pts: outs, tone: Tone::Danger, radius: 3.0 }); }
                sp.items.push(Item::Points { name: "Mean".into(), pts: means, tone: Tone::Warn, radius: if kind == Boxplot { 5.0 } else { 6.0 } });
                sp.legend = true;
            }
            out.push(Block::Plot(sp));
        }
        Scatter => {
            need(!p.a.is_empty(), "Select at least one Y variable.")?;
            let x = first(&p.b, "X variable")?;
            let xn = ws.col_label(x);
            let xs = ws.num_opt(x);
            let (grouped, reg, conn) = (kind.has_groups(v), v == 2 || v == 3, v == 4 || v == 5);
            if grouped { need(p.c.is_some(), "Select a categorical variable for grouping.")?; }
            let pairs = |yc: usize| -> Vec<(usize, f64, f64)> {
                let ys = ws.num_opt(yc);
                (0..xs.len().min(ys.len())).filter_map(|r| Some((r, xs[r]?, ys[r]?))).collect()
            };
            if p.overlay && !grouped && p.a.len() > 1 {
                let sers: Vec<Ser> = p.a.iter().enumerate().map(|(i, &yc)| Ser { name: ws.col_label(yc), pts: pairs(yc).iter().map(|(_, a, b)| [*a, *b]).collect(), tone: i }).collect();
                need(sers.iter().any(|s| s.pts.len() >= 2), "Not enough paired data.")?;
                out.push(Block::Plot(scatter_plot(format!("Scatterplot of {} vs {xn}", join_names(ws, &p.a)), &xn, "Y", &sers, reg, conn)));
            } else {
                for &yc in &p.a {
                    let yn = ws.col_label(yc);
                    let all = pairs(yc);
                    need(all.len() >= 2, "Not enough paired data.")?;
                    let sers: Vec<Ser> = match p.c.filter(|_| grouped) {
                        Some(g) => {
                            let gl = ws.cats(g);
                            levels_of(&gl).iter().enumerate().map(|(i, l)| Ser {
                                name: l.clone(), tone: i,
                                pts: all.iter().filter(|(r, _, _)| gl.get(*r).and_then(|q| q.as_ref()) == Some(l)).map(|(_, a, b)| [*a, *b]).collect(),
                            }).collect()
                        }
                        None => vec![Ser { name: "Data".into(), pts: all.iter().map(|(_, a, b)| [*a, *b]).collect(), tone: 0 }],
                    };
                    let by = if grouped { format!("  by {}", ws.col_label(p.c.unwrap())) } else { String::new() };
                    out.push(Block::Plot(scatter_plot(format!("Scatterplot of {yn} vs {xn}{by}"), &xn, &yn, &sers, reg, conn)));
                }
            }
        }
        LinePlot => {
            need(!p.a.is_empty(), "Select at least one Y variable.")?;
            let xs = p.b.first().map(|&c| ws.num_opt(c));
            let xn = p.b.first().map(|&c| ws.col_label(c)).unwrap_or_else(|| "Index".into());
            let xat = |r: usize| -> Option<f64> { match &xs { Some(s) => s.get(r).copied().flatten(), None => Some(r as f64 + 1.0) } };
            let sorted_pts = |mut v: Vec<[f64; 2]>| { v.sort_by(|a, b| a[0].partial_cmp(&b[0]).unwrap()); v };
            let mk = |yc: usize, rows: &dyn Fn(usize) -> bool| -> Vec<[f64; 2]> {
                let y = ws.num_opt(yc);
                sorted_pts((0..y.len()).filter(|&r| rows(r)).filter_map(|r| Some([xat(r)?, y[r]?])).collect())
            };
            let add = |sp: &mut PlotSpec, name: String, pts: Vec<[f64; 2]>, tone: usize| {
                sp.items.push(Item::Line { name: name.clone(), pts: pts.clone(), tone: Tone::Series(tone), dashed: false, width: 2.2 });
                sp.items.push(Item::Points { name: String::new(), pts, tone: Tone::Series(tone), radius: 3.0 });
            };
            if kind.has_groups(v) {
                let g = p.c.ok_or("Select a categorical variable for grouping.")?;
                let gl = ws.cats(g);
                let yc = p.a[0];
                let mut sp = PlotSpec::new(&format!("Line Plot of {}  by {}", ws.col_label(yc), ws.col_label(g)), &xn, &ws.col_label(yc));
                for (i, l) in levels_of(&gl).iter().enumerate() {
                    add(&mut sp, l.clone(), mk(yc, &|r| gl.get(r).and_then(|q| q.as_ref()) == Some(l)), i);
                }
                sp.legend = true;
                out.push(Block::Plot(sp));
            } else {
                let cols: Vec<usize> = if v == 1 { p.a.clone() } else { vec![p.a[0]] };
                let mut sp = PlotSpec::new(&format!("Line Plot of {}", join_names(ws, &cols)), &xn, if cols.len() == 1 { ws.col_label(cols[0]) } else { "Y".into() }.as_str());
                for (i, &c) in cols.iter().enumerate() { add(&mut sp, ws.col_label(c), mk(c, &|_| true), i); }
                sp.legend = cols.len() > 1;
                out.push(Block::Plot(sp));
            }
        }
        MatrixPlot => {
            need(p.a.len() >= 2, "Select at least two variables.")?;
            if kind.has_groups(v) { need(p.c.is_some(), "Select a categorical variable for grouping.")?; }
            let gl = p.c.filter(|_| kind.has_groups(v)).map(|g| ws.cats(g));
            for i in 1..p.a.len() {
                for j in 0..i {
                    let (xc, yc) = (p.a[j], p.a[i]);
                    let (xs, ys) = (ws.num_opt(xc), ws.num_opt(yc));
                    let n = xs.len().min(ys.len());
                    let mut sp = PlotSpec::new(&format!("{} vs {}", ws.col_label(yc), ws.col_label(xc)), &ws.col_label(xc), &ws.col_label(yc));
                    match &gl {
                        Some(g) => {
                            for (k, l) in levels_of(g).iter().enumerate() {
                                let pts = (0..n).filter(|&r| g.get(r).and_then(|q| q.as_ref()) == Some(l)).filter_map(|r| Some([xs[r]?, ys[r]?])).collect();
                                sp.items.push(Item::Points { name: l.clone(), pts, tone: Tone::Series(k), radius: 3.0 });
                            }
                            sp.legend = true;
                        }
                        None => sp.items.push(Item::Points { name: "".into(), pts: (0..n).filter_map(|r| Some([xs[r]?, ys[r]?])).collect(), tone: Tone::Series(0), radius: 3.0 }),
                    }
                    sp.height = 260.0;
                    out.push(Block::Plot(sp));
                }
            }
        }
        TimeSeriesPlot => {
            need(!p.a.is_empty(), "Select at least one series.")?;
            let stamp = p.b.first().map(|&c| ws.num_opt(c));
            let xl = p.b.first().map(|&c| ws.col_label(c)).unwrap_or_else(|| "Index".into());
            let xat = |r: usize| -> Option<f64> { match &stamp { Some(s) => s.get(r).copied().flatten(), None => Some(r as f64 + 1.0) } };
            let line = |sp: &mut PlotSpec, name: String, pts: Vec<[f64; 2]>, tone: usize| {
                sp.items.push(Item::Line { name: name.clone(), pts: pts.clone(), tone: Tone::Series(tone), dashed: false, width: 2.0 });
                sp.items.push(Item::Points { name, pts, tone: Tone::Series(tone), radius: 3.0 });
            };
            if kind.has_groups(v) {
                let c = p.a[0];
                let g = first(&p.c.into_iter().collect::<Vec<_>>(), "Categorical variable for grouping")?;
                let (gl, y) = (ws.cats(g), ws.num_opt(c));
                let mut sp = PlotSpec::new(&format!("Time Series Plot of {}  by {}", ws.col_label(c), ws.col_label(g)), &xl, &ws.col_label(c));
                for (i, l) in levels_of(&gl).iter().enumerate() {
                    let pts: Vec<[f64; 2]> = (0..y.len()).filter(|&r| gl.get(r).and_then(|q| q.as_ref()) == Some(l)).filter_map(|r| Some([xat(r)?, y[r]?])).collect();
                    line(&mut sp, l.clone(), pts, i);
                }
                sp.legend = true;
                out.push(Block::Plot(sp));
            } else {
                let cols: Vec<usize> = if v == 1 { p.a.clone() } else { vec![p.a[0]] };
                let mut sp = PlotSpec::new(&format!("Time Series Plot of {}", join_names(ws, &cols)), &xl, if cols.len() == 1 { ws.col_label(cols[0]) } else { String::new() }.as_str());
                for (i, &c) in cols.iter().enumerate() {
                    let y = ws.num_opt(c);
                    let pts: Vec<[f64; 2]> = (0..y.len()).filter_map(|r| Some([xat(r)?, y[r]?])).collect();
                    line(&mut sp, ws.col_label(c), pts, i);
                }
                sp.legend = cols.len() > 1;
                out.push(Block::Plot(sp));
            }
        }
        ProbPlot => {
            need(!p.a.is_empty(), "Select at least one variable.")?;
            let dist = ["Normal", "Lognormal", "Exponential"][p.dist.min(2)];
            let cols: Vec<usize> = if v == 0 { vec![p.a[0]] } else { p.a.clone() };
            if cols.len() == 1 {
                let nm = ws.col_label(cols[0]);
                let (xl, yl, pts, line) = prob_series(dist, &nm, &ws.nums(cols[0]))?;
                out.push(Block::Plot(PlotSpec::new(&format!("{dist} Probability Plot of {nm}"), &xl, &yl)
                    .with(Item::Line { name: "Fit".into(), pts: line, tone: Tone::Danger, dashed: false, width: 2.0 })
                    .with(Item::Points { name: "Data".into(), pts, tone: Tone::Series(0), radius: 3.5 })));
            } else {
                let mut sp = PlotSpec::new(&format!("{dist} Probability Plot of {}", join_names(ws, &cols)), "Data", "");
                for (i, &c) in cols.iter().enumerate() {
                    let nm = ws.col_label(c);
                    let (_, yl, pts, line) = prob_series(dist, &nm, &ws.nums(c))?;
                    sp.y_label = yl;
                    sp.items.push(Item::Line { name: String::new(), pts: line, tone: Tone::Series(i), dashed: true, width: 1.6 });
                    sp.items.push(Item::Points { name: nm, pts, tone: Tone::Series(i), radius: 3.5 });
                }
                sp.legend = true;
                out.push(Block::Plot(sp));
            }
        }
        PieChart => {
            let c = first(&p.a, "Categories")?;
            let cats = ws.cats(c);
            let vals = p.b.first().map(|&v| ws.num_opt(v));
            let levels = if p.b.is_empty() { levels_of(&cats) } else {
                let mut seen: Vec<String> = vec![];
                for x in cats.iter().flatten() { if !seen.contains(x) { seen.push(x.clone()); } }
                seen
            };
            let totals: Vec<(String, f64)> = levels.into_iter().map(|l| {
                let t: f64 = cats.iter().enumerate().filter(|(_, c)| c.as_ref() == Some(&l))
                    .map(|(r, _)| match &vals { Some(v) => v.get(r).copied().flatten().unwrap_or(0.0), None => 1.0 }).sum();
                (l, t)
            }).collect();
            let mut sp = PlotSpec::new(&format!("Pie Chart of {}", ws.col_label(c)), "", "");
            sp.pie = Some(totals);
            sp.height = 380.0;
            out.push(Block::Plot(sp));
        }
        BarChart => {
            let c = first(&p.a, "Categorical variable")?;
            let nm = ws.col_label(c);
            let cats = ws.cats(c);
            let second = if v > 0 { Some(p.c.ok_or("Select a second categorical variable for clusters / stacks.")?) } else { None };
            let fcol = if p.bars_fn { Some(first(&p.b, "Function variable")?) } else { None };
            let fv = fcol.map(|f| ws.num_opt(f));
            let cats2 = second.map(|s| ws.cats(s));
            let l1 = levels_of(&cats);
            let l2: Vec<String> = cats2.as_ref().map(|c2| levels_of(c2)).unwrap_or_else(|| vec![String::new()]);
            let value = |a: &str, b: &str| -> f64 {
                let vals: Vec<f64> = (0..cats.len()).filter(|&r| cats[r].as_deref() == Some(a) && cats2.as_ref().map_or(true, |c2| c2.get(r).and_then(|x| x.as_deref()) == Some(b)))
                    .filter_map(|r| match &fv { Some(f) => f.get(r).copied().flatten(), None => Some(0.0) }).collect();
                match &fv { Some(_) => if vals.is_empty() { 0.0 } else { agg(p.stat, &vals) }, None => vals.len() as f64 }
            };
            let ylab = match fcol { Some(f) => format!("{} of {}", p.stat.name(), ws.col_label(f)), None => "Count".into() };
            let mut title = format!("Bar Chart of {nm}");
            if let Some(s) = second { title += &format!("  by {}", ws.col_label(s)); }
            let mut sp = PlotSpec::new(&title, &nm, &ylab);
            for (i, l) in l1.iter().enumerate() { sp.x_ticks.push((i as f64 + 1.0, l.clone())); }
            match v {
                0 => for (i, l) in l1.iter().enumerate() {
                    sp.items.push(Item::Bars { name: l.clone(), bars: vec![(i as f64 + 1.0, value(l, ""), 0.7)], tone: Tone::Series(i) });
                },
                1 => {
                    let m = l2.len() as f64;
                    let w = 0.8 / m;
                    for (j, b) in l2.iter().enumerate() {
                        let bars = l1.iter().enumerate().map(|(i, a)| (i as f64 + 1.0 + (j as f64 - (m - 1.0) / 2.0) * w, value(a, b), w * 0.92)).collect();
                        sp.items.push(Item::Bars { name: b.clone(), bars, tone: Tone::Series(j) });
                    }
                    sp.legend = true;
                }
                _ => {
                    let mut base = vec![0.0; l1.len()];
                    for (j, b) in l2.iter().enumerate() {
                        let mut bars = vec![];
                        for (i, a) in l1.iter().enumerate() { let t = value(a, b); bars.push((i as f64 + 1.0, base[i], base[i] + t, 0.7)); base[i] += t; }
                        sp.items.push(Item::StackBars { name: b.clone(), bars, tone: Tone::Series(j) });
                    }
                    sp.legend = true;
                }
            }
            out.push(Block::Plot(sp));
        }
        _ => return Err("Not a graph".into()),
    }
    Ok(out)
}
