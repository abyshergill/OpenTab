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
    p.box_mean = means;
    p.show_mean = show_mean;
    p
}

/// Normal probability plot of a sample: x = data, y = z-score.
pub fn normal_prob_plot(title: &str, xlabel: &str, data: &[f64]) -> PlotSpec {
    let s = sorted(data);
    let pp = plotting_positions(s.len());
    let pts: Vec<[f64; 2]> = s.iter().zip(&pp).map(|(x, p)| [*x, norm_ppf(*p)]).collect();
    let (m, sdv) = (mean(&s), sd(&s));
    let (lo, hi) = (s[0], s[s.len() - 1]);
    if lo == hi || !(sdv > 0.0) {
        return PlotSpec::new(title, xlabel, "Normal score (z)").with(Item::Points { name: "Data".into(), pts, tone: Tone::Series(0), radius: 3.5 });
    }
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
    let mut out = Cells { cells: vec![], ticks: vec![], legend: m > 1, w: if gcols.is_empty() { 0.55 } else { 0.55 / m as f64 } };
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
        need(s[0] != s[s.len() - 1] && sdv > 0.0, &format!("“{nm}” needs variation to fit a {dist} probability plot."))?;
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
            sp.limit_cells = cs.cells.iter().map(|c| (c.x, cs.w, cs.ticks.iter().position(|t| (t.0 - c.x.round()).abs() < 1e-9).unwrap_or(0))).collect();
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
                if kind == Boxplot { sp.box_mean = means; sp.show_mean = p.show_mean; }
                else { sp.items.push(Item::Points { name: "Mean".into(), pts: means, tone: Tone::Warn, radius: 6.0 }); }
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
                let mut sp = PlotSpec::new(&format!("{dist} Probability Plot of {}", join_names(ws, &cols)), if dist == "Lognormal" { "ln(Data)" } else { "Data" }, "");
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
    if kind != PieChart { apply_references(kind, ws, p, &mut out)?; }
    Ok(out)
}

/// Copy the dialog's reference lines and limits onto every generated panel. Column limits are resolved to numbers
/// now, so later worksheet edits cannot change a graph already in the Session.
fn apply_references(kind: Kind, ws: &Worksheet, p: &Params, out: &mut [Block]) -> Result<(), String> {
    use Kind::*;
    let xs = reference_values(&p.ref_x, "X")?;
    let ys = reference_values(&p.ref_y, "Y")?;
    let groups: Vec<usize> = match kind {
        Boxplot | IndividualValue | IntervalPlot if kind.has_groups(p.variant) => p.b.clone(),
        BarChart => p.a.first().copied().into_iter().collect(),
        _ => vec![],
    };
    for b in out.iter_mut() {
        let Block::Plot(plot) = b else { continue };
        if plot.x_ticks.is_empty() { plot.ref_x = xs.clone(); }
        if plot.y_ticks.is_empty() { plot.ref_y = ys.clone(); }
        plot.limits_on_x = kind == Histogram;
        plot.limit_sheet = ws.name.clone();
        plot.limit_groups = groups.clone();
        plot.lower_limit = match p.lower_limit_col { None => p.lower_limit.clone(), Some(c) => column_limit(ws, plot, c, p.lower_limit_ordered)? };
        plot.upper_limit = match p.upper_limit_col { None => p.upper_limit.clone(), Some(c) => column_limit(ws, plot, c, p.upper_limit_ordered)? };
        plot.limit_segments()?;
    }
    Ok(())
}

/// Read limits from a numeric column as limit text for `plot`. With grouping columns (and `ordered` off) each
/// group's rows must hold one value; otherwise the column is one shared value or a list in display order.
pub fn column_limit(ws: &Worksheet, plot: &PlotSpec, index: usize, ordered: bool) -> Result<String, String> {
    need(index < ws.cols.len() && ws.cols[index].is_numeric(), "Select a valid numeric limit column.")?;
    let name = { let n = ws.col_label(index); if n.trim().is_empty() { format!("C{}", index + 1) } else { n } };
    let mut values = ws.num_opt(index);
    let used: Vec<f64> = values.iter().flatten().copied().collect();
    need(!used.is_empty() && used.iter().all(|v| v.is_finite()), &format!("{name}: select a column with finite numeric limits."))?;
    let groups = &plot.limit_groups;
    if !groups.is_empty() && !ordered {
        need(groups.iter().all(|&c| c < ws.cols.len()), "Grouping column unavailable. Recreate the graph.")?;
        let labels = group_labels(ws, groups);
        let mut by_group: Vec<(String, Vec<f64>)> = vec![];
        for (label, value) in labels.iter().zip(&values) {
            let (Some(l), Some(v)) = (label, value) else { continue };
            match by_group.iter_mut().find(|g| &g.0 == l) {
                Some(g) => { if !g.1.contains(v) { g.1.push(*v); } }
                None => by_group.push((l.clone(), vec![*v])),
            }
        }
        let mut res = vec![];
        for (_, label) in &plot.x_ticks {
            let found = by_group.iter().find(|g| &g.0 == label).map(|g| g.1.as_slice()).unwrap_or(&[]);
            if found.len() != 1 {
                let reason = if found.is_empty() { "missing" } else { "conflicting" };
                return Err(format!("{name}: {reason} limits for group {label}. Use one value per group or select display order."));
            }
            res.push(value_text(found[0]));
        }
        return Ok(res.join(", "));
    }
    if used.iter().all(|v| *v == used[0]) { return Ok(value_text(used[0])); }
    need(!plot.x_ticks.is_empty(), &format!("{name}: this graph requires one common value per limit."))?;
    while values.last() == Some(&None) { values.pop(); }
    need(values.iter().all(|v| v.is_some()), &format!("{name}: supply a compact list without blanks in display order."))?;
    Ok(values.iter().flatten().map(|v| value_text(*v)).collect::<Vec<_>>().join(", "))
}

#[cfg(test)]
mod reference_tests {
    use super::*;
    use crate::data::Values;
    use crate::graph_editor::StyleEditor;
    use Kind::*;

    struct T { ws: Worksheet, x: usize, y: usize, g: usize, h: usize }
    fn add(ws: &mut Worksheet, name: &str, v: Values) -> usize { ws.set_column(name, v); ws.find(name).unwrap() }
    fn num(v: &[f64]) -> Values { Values::Num(v.iter().map(|x| Some(*x)).collect()) }
    fn text(v: &[&str]) -> Values { Values::Text(v.iter().map(|s| s.to_string()).collect()) }
    fn rep<T: Clone>(v: &[T], n: usize) -> Vec<T> { (0..n).flat_map(|_| v.iter().cloned()).collect() }
    fn setup() -> T {
        let mut ws = Worksheet::from_columns("Measurements", vec![]);
        let x = add(&mut ws, "Index", num(&(1..=12).map(|v| v as f64).collect::<Vec<_>>()));
        let y = add(&mut ws, "Length", num(&[7., 6., 9., 5., 8., 9., 9., 8., 7., 5., 4., 9.]));
        let g = add(&mut ws, "Shift", text(&rep(&["A", "B"], 6)));
        let h = add(&mut ws, "Line", text(&rep(&["L", "L", "R", "R"], 3)));
        T { ws, x, y, g, h }
    }
    fn plot(kind: Kind, ws: &Worksheet, p: &Params) -> Result<PlotSpec, String> {
        run(kind, ws, p)?.into_iter().find_map(|b| if let Block::Plot(s) = b { Some(s) } else { None }).ok_or("no plot".into())
    }
    fn valid_svg(spec: &PlotSpec) -> String {
        let svg = crate::svgexport::to_svg(spec);
        resvg::usvg::Tree::from_str(&svg, &resvg::usvg::Options::default()).expect("invalid SVG");
        svg
    }
    fn bounds(spec: &PlotSpec) -> Vec<(Option<f64>, Option<f64>)> { spec.limit_segments().unwrap().into_iter().map(|r| (r.2, r.3)).collect() }

    #[test]
    fn column_limits() {
        let mut t = setup();
        for k in [Boxplot, IndividualValue, IntervalPlot, BarChart] {
            let mut p = Params::new(k);
            let group = add(&mut t.ws, "Reversed", text(&rep(&["B", "A"], 6)));
            if k == BarChart { p.a = vec![group]; } else { p.a = vec![t.y]; p.b = vec![group]; p.variant = 1; }
            p.lower_limit_col = Some(add(&mut t.ws, "LSL", num(&rep(&[2., 1.], 6))));
            p.upper_limit_col = Some(add(&mut t.ws, "USL", num(&[12.; 12])));
            let spec = plot(k, &t.ws, &p).unwrap();
            assert_eq!(bounds(&spec), vec![(Some(1.), Some(12.)), (Some(2.), Some(12.))], "{k:?}");
            let strokes = spec.limit_strokes();
            assert_eq!(strokes.len(), 3);
            assert!(strokes[0].0.is_none() && strokes[0].3 == "Upper Limit", "shared upper limit spans the axis");
            valid_svg(&spec);
            p.upper_limit_col = None; p.upper_limit = "15".into();
            assert_eq!(plot(k, &t.ws, &p).unwrap().limit_segments().unwrap()[0].3, Some(15.));
            let lsl = p.lower_limit_col.unwrap();
            t.ws.cols[lsl].set_str(0, "8");
            assert!(plot(k, &t.ws, &p).err().unwrap_or_default().contains("conflicting"));
            assert_eq!(spec.clone().limit_segments().unwrap()[1].2, Some(2.), "a saved graph keeps its resolved limits");
            p.lower_limit_col = Some(add(&mut t.ws, "List", num(&[3., 4.])));
            p.lower_limit_ordered = true;
            assert_eq!(bounds(&plot(k, &t.ws, &p).unwrap()).iter().map(|b| b.0).collect::<Vec<_>>(), vec![Some(3.), Some(4.)]);
        }
    }

    #[test]
    fn equal_bounds_are_drawn_once() {
        let t = setup();
        let mut p = Params::new(Boxplot);
        p.a = vec![t.y]; p.b = vec![t.g]; p.variant = 1;
        for (lo, hi, count) in [("5", "5", 1), ("5,6", "5,6", 2), ("2,2", "7,7", 2), ("2,3", "2,7", 3), ("2", "2,7", 2), ("", "7", 1)] {
            p.lower_limit = lo.into(); p.upper_limit = hi.into();
            assert_eq!(plot(Boxplot, &t.ws, &p).unwrap().limit_strokes().len(), count, "{lo} / {hi}");
        }
        p.lower_limit = "8".into(); p.upper_limit = "7".into();
        assert!(plot(Boxplot, &t.ws, &p).is_err());
    }

    #[test]
    fn reject_bad_columns() {
        let mut t = setup();
        let mut p = Params::new(Boxplot);
        p.a = vec![t.y]; p.b = vec![t.g]; p.variant = 1;
        let blank = add(&mut t.ws, "Blank", Values::Num(vec![]));
        let missing_b = add(&mut t.ws, "Missing B", Values::Num(vec![Some(3.), None, Some(3.)]));
        for c in [t.g, usize::MAX, blank, missing_b] {
            p.lower_limit_col = Some(c);
            assert!(plot(Boxplot, &t.ws, &p).is_err(), "column {c}");
        }
    }

    #[test]
    fn optional_box_mean() {
        let t = setup();
        for v in 0..Boxplot.variants().len() {
            let mut p = Params::new(Boxplot);
            p.a = vec![t.y, t.x]; p.b = vec![t.g]; p.variant = v; p.lower_limit = "0".into(); p.upper_limit = "15".into();
            let hidden = plot(Boxplot, &t.ws, &p).unwrap();
            assert!(!hidden.show_mean);
            let has_mean = |s: &PlotSpec| s.drawn_items().iter().any(|i| matches!(i, Item::Points { name, .. } if name == "Mean"));
            assert!(!has_mean(&hidden) && !valid_svg(&hidden).contains(">Mean<"));
            p.show_mean = true;
            let mut shown = plot(Boxplot, &t.ws, &p).unwrap();
            assert!(has_mean(&shown) && valid_svg(&shown).contains(">Mean<"));
            assert_eq!(shown.drawn_items().len(), hidden.drawn_items().len() + 1);
            shown.show_mean = false;
            assert!(!has_mean(&shown));
        }
        let mut p = Params::new(IntervalPlot);
        p.a = vec![t.y];
        assert!(plot(IntervalPlot, &t.ws, &p).unwrap().items.iter().any(|i| matches!(i, Item::Points { name, .. } if name == "Mean")), "interval plots always show means");
    }

    #[test]
    fn one_limit_per_group() {
        let mut t = setup();
        let mut p = Params::new(Boxplot);
        p.a = vec![t.y]; p.b = vec![add(&mut t.ws, "Group", text(&rep(&["A", "B", "C", "D"], 3)))]; p.variant = 1;
        p.lower_limit = "30,35,32,38".into(); p.upper_limit = "75,85,68,92".into();
        let spec = plot(Boxplot, &t.ws, &p).unwrap();
        let strokes = spec.limit_strokes();
        assert_eq!(strokes.len(), 8);
        for (i, (s, height)) in strokes.iter().zip([75., 30., 85., 35., 68., 32., 92., 38.]).enumerate() {
            assert_eq!(s.2, height);
            assert!((s.0.unwrap() - (1 + i / 2) as f64).abs() < 1e-9 && (s.1.unwrap() - 0.55).abs() < 1e-9);
        }
        assert_eq!(valid_svg(&spec).matches(">Upper Limit<").count(), 1, "one legend entry per limit");
        p.lower_limit = "30,*,30,30".into();
        assert_eq!(plot(Boxplot, &t.ws, &p).unwrap().limit_segments().unwrap()[1].2, None);
        for bad in ["1 2", "1 2 3 100", "nan"] {
            p.lower_limit = bad.into();
            assert!(plot(Boxplot, &t.ws, &p).is_err(), "{bad}");
        }
    }

    #[test]
    fn limits_per_cell_with_multiple_y() {
        let t = setup();
        let mut p = Params::new(Boxplot);
        p.a = vec![t.y, t.x]; p.b = vec![t.g]; p.variant = 3;
        p.lower_limit = "1,2".into(); p.upper_limit = "10 11 12 13".into();
        let want: Vec<(Option<f64>, Option<f64>)> = [(1., 10.), (1., 11.), (2., 12.), (2., 13.)].iter().map(|(a, b)| (Some(*a), Some(*b))).collect();
        assert_eq!(bounds(&plot(Boxplot, &t.ws, &p).unwrap()), want);
    }

    #[test]
    fn parser() {
        assert_eq!(reference_values(" -2, 0; 1e-3 0 ", "X").unwrap(), vec![-2., 0., 0.001]);
        assert!(reference_values("", "X").unwrap().is_empty());
        for bad in ["abc", "1, nan", "inf", "1e999", "---"] { assert!(reference_values(bad, "Y").is_err(), "{bad}"); }
    }

    #[test]
    fn every_graph_takes_references() {
        let mut t = setup();
        let third = add(&mut t.ws, "Third", num(&(0..12).map(|v| v as f64).collect::<Vec<_>>()));
        let categorical = [Boxplot, IntervalPlot, IndividualValue, BarChart];
        for k in crate::app::GRAPHS.iter().copied().chain([TimeSeriesPlot]) {
            for v in 0..k.variants().len().max(1) {
                let mut p = Params::new(k);
                p.variant = v;
                p.a = vec![t.y, t.x]; p.b = vec![t.x]; p.c = Some(t.g);
                if categorical.contains(&k) { p.b = vec![t.g]; }
                if matches!(k, BarChart | PieChart) { p.a = vec![t.g]; p.b = vec![]; p.c = Some(t.h); }
                if k == MatrixPlot { p.a.push(third); }
                p.ref_x = "-4, 14".into(); p.ref_y = "0 19".into();
                p.lower_limit = "1".into(); p.upper_limit = "10".into();
                let blocks = run(k, &t.ws, &p).unwrap_or_else(|e| panic!("{k:?} / {v}: {e}"));
                assert!(!blocks.is_empty());
                for b in blocks {
                    let Block::Plot(spec) = b else { continue };
                    let svg = valid_svg(&spec);
                    if k == PieChart { assert!(spec.ref_x.is_empty() && spec.ref_y.is_empty()); continue; }
                    assert_eq!(spec.limit_axis(), if k == Histogram { "X" } else { "Y" }, "{k:?} / {v}");
                    assert!(spec.limit_strokes().iter().any(|s| s.3 == "Upper Limit"));
                    assert_eq!(spec.ref_x, if categorical.contains(&k) { vec![] } else { vec![-4., 14.] }, "{k:?} / {v}");
                    assert_eq!(spec.ref_y, vec![0., 19.]);
                    assert!(svg.contains(">19<"), "{k:?} / {v}: reference value label");
                }
            }
        }
    }

    #[test]
    fn exports_keep_references_and_built_in_limits() {
        let mut spec = PlotSpec::new("Limits", "", "").with(Item::HLine { name: "UCL".into(), y: 5.0, tone: Tone::Danger, dashed: false });
        spec.ref_y = vec![7.25];
        assert!(valid_svg(&spec).contains("7.25"));
        assert!(crate::svgexport::to_png(&spec).map_or(false, |b| b.len() > 1000));
        spec.ref_y.clear();
        assert!(!valid_svg(&spec).contains("7.25"));
        assert_eq!(spec.items.len(), 1, "built-in limits are separate from reference lines");
        let mut pareto = PlotSpec::new("Pareto", "", "");
        pareto.pareto_total = Some(50.0);
        pareto.ref_y = vec![70.0];
        assert!(valid_svg(&pareto).contains(">70<"));
    }

    #[test]
    fn probability_plots_need_variation() {
        let mut t = setup();
        let mut p = Params::new(ProbPlot);
        p.a = vec![add(&mut t.ws, "Flat", num(&[3.; 8]))];
        for d in [0, 1] {
            p.dist = d;
            assert!(plot(ProbPlot, &t.ws, &p).err().unwrap_or_default().contains("variation"));
        }
        assert!(normal_prob_plot("Flat", "x", &[3.; 8]).items.iter().all(|i| matches!(i, Item::Points { .. })));
        p.a = vec![t.y, t.x]; p.variant = 1;
        assert_eq!(plot(ProbPlot, &t.ws, &p).unwrap().x_label, "ln(Data)");
        p.ref_y = "bad".into();
        assert!(plot(ProbPlot, &t.ws, &p).err().unwrap_or_default().contains("Y reference"));
    }

    #[test]
    fn editor_changes_only_this_graph() {
        let mut t = setup();
        let mut p = Params::new(Boxplot);
        p.a = vec![t.y]; p.b = vec![t.g]; p.variant = 1;
        let usl = add(&mut t.ws, "USL", num(&rep(&[10., 11.], 6)));
        let mut target = plot(Boxplot, &t.ws, &p).unwrap();
        let mut ed = StyleEditor::new(0, 0, &target, 1, Some(t.ws.clone()));
        assert!(ed.has_refs() && !ed.work.show_mean);
        ed.work.show_mean = true;
        ed.apply_to(&mut target, true);
        assert!(!target.show_mean, "style-only applies keep the graph's own content");
        ed.apply_to(&mut target, false);
        assert!(target.show_mean);
        ed.upper_src = (Some(usl), false);
        ed.update_refs();
        assert!(ed.ref_error.is_none());
        ed.apply_to(&mut target, false);
        assert_eq!(target.limit_segments().unwrap().iter().map(|r| r.3).collect::<Vec<_>>(), vec![Some(10.), Some(11.)]);

        let mut spec = PlotSpec::new("Original", "", "");
        spec.ref_y = vec![3.];
        let mut ed = StyleEditor::new(0, 0, &spec, 1, None);
        ed.ref_y_text = "bad".into();
        ed.update_refs();
        assert!(ed.ref_error.is_some(), "invalid text blocks Apply");
        ed.ref_y_text.clear();
        ed.lower_text = "30".into(); ed.upper_text = "75".into(); ed.ref_x_text = "2, 4".into();
        ed.update_refs();
        assert!(ed.ref_error.is_none());
        assert_eq!(spec.ref_y, vec![3.]);
        ed.apply_to(&mut spec, true);
        assert_eq!(spec.ref_y, vec![3.]);
        ed.apply_to(&mut spec, false);
        assert_eq!((spec.lower_limit.as_str(), spec.upper_limit.as_str()), ("30", "75"));
        assert_eq!((spec.ref_x.clone(), spec.ref_y.clone()), (vec![2., 4.], vec![]));
        let mut pie = PlotSpec::new("Pie", "", "");
        pie.pie = Some(vec![("A".into(), 1.0)]);
        assert!(!StyleEditor::new(0, 0, &pie, 1, None).has_refs());
    }
}
