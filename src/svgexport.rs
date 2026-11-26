//! Export a PlotSpec as a standalone, print-friendly SVG (light theme).
use crate::data::fmt_num;
use crate::output::{Item, PlotSpec};
use crate::theme::LIGHT;
use std::fmt::Write;

fn esc(s: &str) -> String { s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;") }
fn hex(c: egui::Color32) -> String { format!("#{:02x}{:02x}{:02x}", c.r(), c.g(), c.b()) }

fn nice_ticks(lo: f64, hi: f64, n: usize) -> Vec<f64> {
    let raw = (hi - lo) / n.max(1) as f64;
    if raw <= 0.0 || !raw.is_finite() { return vec![lo]; }
    let mag = 10f64.powf(raw.log10().floor());
    let step = [1.0, 2.0, 2.5, 5.0, 10.0].iter().map(|m| m * mag).find(|s| *s >= raw).unwrap_or(10.0 * mag);
    let mut v = vec![];
    let mut t = (lo / step).ceil() * step;
    while t <= hi + step * 1e-9 { v.push((t / step).round() * step); t += step; }
    v
}

pub fn to_svg(spec: &PlotSpec) -> String {
    let pal = LIGHT;
    let (w, h) = (960.0f64, if spec.pie.is_some() { 460.0 } else { (spec.height as f64 + 150.0).max(420.0) });
    let mut s = String::new();
    let _ = write!(s, r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Helvetica, Arial, sans-serif"><rect width="{w}" height="{h}" fill="#ffffff"/>"##);
    let _ = write!(s, r##"<text x="{}" y="30" font-size="18" font-weight="600" fill="#1c2033">{}</text>"##, 24, esc(&spec.title));
    if let Some(slices) = &spec.pie {
        let total: f64 = slices.iter().map(|x| x.1).sum();
        let (cx, cy, r) = (260.0f64, h / 2.0 + 10.0, 150.0f64);
        let mut a0 = -std::f64::consts::FRAC_PI_2;
        for (i, (name, v)) in slices.iter().enumerate() {
            let a1 = a0 + v / total * std::f64::consts::TAU;
            let large = if a1 - a0 > std::f64::consts::PI { 1 } else { 0 };
            let col = hex(pal.series[i % 8]);
            let _ = write!(s, r##"<path d="M{cx},{cy} L{:.2},{:.2} A{r},{r} 0 {large} 1 {:.2},{:.2} Z" fill="{col}" stroke="#fff" stroke-width="2"/>"##,
                cx + r * a0.cos(), cy + r * a0.sin(), cx + r * a1.cos(), cy + r * a1.sin());
            let ly = 80.0 + i as f64 * 26.0;
            let _ = write!(s, r##"<rect x="520" y="{}" width="14" height="14" rx="3" fill="{col}"/><text x="544" y="{}" font-size="14" fill="#1c2033">{} — {} ({:.1}%)</text>"##, ly - 11.0, ly, esc(name), fmt_num(*v), 100.0 * v / total);
            a0 = a1;
        }
        s.push_str("</svg>");
        return s;
    }
    let (ml, mr, mt, mb) = (78.0f64, 24.0f64, 52.0f64, 70.0f64);
    let (pw, ph) = (w - ml - mr, h - mt - mb);
    // data bounds
    let (mut x0, mut x1, mut y0, mut y1) = (f64::INFINITY, f64::NEG_INFINITY, f64::INFINITY, f64::NEG_INFINITY);
    let mut ext = |x: f64, y: f64| { if x.is_finite() { x0 = x0.min(x); x1 = x1.max(x); } if y.is_finite() { y0 = y0.min(y); y1 = y1.max(y); } };
    for it in &spec.items {
        match it {
            Item::Line { pts, .. } | Item::Points { pts, .. } => for p in pts { ext(p[0], p[1]); },
            Item::Bars { bars, .. } => for (x, hgt, bw) in bars { ext(x - bw / 2.0, 0.0); ext(x + bw / 2.0, *hgt); },
            Item::Boxes { boxes, .. } => for (x, b) in boxes { ext(x - 0.4, b[0]); ext(x + 0.4, b[4]); },
            Item::StackBars { bars, .. } => for (x, base, top, bw) in bars { ext(x - bw / 2.0, *base); ext(x + bw / 2.0, *top); },
            Item::HLine { y, .. } => ext(f64::NAN, *y),
            Item::VLine { x, .. } => ext(*x, f64::NAN),
            Item::Text { x, y, .. } => ext(*x, *y),
            Item::Band { xs, lo, hi, .. } => { for (x, y) in xs.iter().zip(lo) { ext(*x, *y); } for (x, y) in xs.iter().zip(hi) { ext(*x, *y); } }
        }
    }
    if !x0.is_finite() { x0 = 0.0; x1 = 1.0; }
    if !y0.is_finite() { y0 = 0.0; y1 = 1.0; }
    if x1 - x0 < 1e-12 { x0 -= 0.5; x1 += 0.5; }
    if y1 - y0 < 1e-12 { y0 -= 0.5; y1 += 0.5; }
    let (px, py) = ((x1 - x0) * 0.05, (y1 - y0) * 0.08);
    let (x0, x1, y0, y1) = (x0 - px, x1 + px, y0 - py, y1 + py);
    let sx = |x: f64| ml + (x - x0) / (x1 - x0) * pw;
    let sy = |y: f64| mt + ph - (y - y0) / (y1 - y0) * ph;
    // grid + ticks
    let yt = nice_ticks(y0, y1, 6);
    let xt: Vec<(f64, String)> = if spec.x_ticks.is_empty() { nice_ticks(x0, x1, 8).into_iter().map(|v| (v, fmt_num(v))).collect() } else { spec.x_ticks.clone() };
    for t in &yt {
        let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{y:.1}" y2="{y:.1}" stroke="#e3e7f1"/><text x="{}" y="{:.1}" font-size="12" text-anchor="end" fill="#6c748f">{}</text>"##, ml + pw, ml - 8.0, sy(*t) + 4.0, fmt_num(*t), y = sy(*t));
    }
    for (t, l) in &xt {
        let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{x:.1}" x2="{x:.1}" stroke="#eef1f8"/><text x="{x:.1}" y="{}" font-size="12" text-anchor="middle" fill="#6c748f">{}</text>"##, mt + ph, mt + ph + 20.0, esc(l), x = sx(*t));
    }
    let _ = write!(s, r##"<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="none" stroke="#c9cfe0"/>"##);
    let _ = write!(s, r##"<text x="{}" y="{}" font-size="13" text-anchor="middle" fill="#1c2033">{}</text>"##, ml + pw / 2.0, h - 18.0, esc(&spec.x_label));
    let _ = write!(s, r##"<text transform="translate(22,{}) rotate(-90)" font-size="13" text-anchor="middle" fill="#1c2033">{}</text>"##, mt + ph / 2.0, esc(&spec.y_label));
    s.push_str(&format!(r##"<clipPath id="c"><rect x="{ml}" y="{mt}" width="{pw}" height="{ph}"/></clipPath><g clip-path="url(#c)">"##));
    let mut legend: Vec<(String, String, bool)> = vec![];
    for it in &spec.items {
        match it {
            Item::Band { name, xs, lo, hi, tone } => {
                let col = hex(pal.tone(*tone));
                let mut d = String::new();
                for (i, (x, y)) in xs.iter().zip(hi).enumerate() { let _ = write!(d, "{}{:.1},{:.1} ", if i == 0 { "M" } else { "L" }, sx(*x), sy(*y)); }
                for (x, y) in xs.iter().zip(lo).rev() { let _ = write!(d, "L{:.1},{:.1} ", sx(*x), sy(*y)); }
                let _ = write!(s, r##"<path d="{d}Z" fill="{col}" fill-opacity="0.15" stroke="{col}" stroke-opacity="0.5"/>"##);
                legend.push((name.clone(), col, false));
            }
            Item::Bars { name, bars, tone } => {
                let col = hex(pal.tone(*tone));
                for (x, hgt, bw) in bars {
                    let (xa, xb, ya, yb) = (sx(x - bw / 2.0), sx(x + bw / 2.0), sy(hgt.max(0.0)), sy(hgt.min(0.0)));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{ya:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="0.75" stroke="{col}"/>"##, xb - xa, yb - ya);
                }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::StackBars { name, bars, tone } => {
                let col = hex(pal.tone(*tone));
                for (x, base, top, bw) in bars {
                    let (xa, xb, ya, yb) = (sx(x - bw / 2.0), sx(x + bw / 2.0), sy(*top), sy(*base));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{ya:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="0.8" stroke="{col}"/>"##, xb - xa, yb - ya);
                }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::Boxes { boxes, tone, w, .. } => {
                let col = hex(pal.tone(*tone));
                for (x, b) in boxes {
                    let (xa, xb, xm) = (sx(x - w / 2.0), sx(x + w / 2.0), sx(*x));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="0.25" stroke="{col}" stroke-width="1.6"/><line x1="{xa:.1}" x2="{xb:.1}" y1="{m:.1}" y2="{m:.1}" stroke="{col}" stroke-width="2"/><line x1="{xm:.1}" x2="{xm:.1}" y1="{:.1}" y2="{:.1}" stroke="{col}"/><line x1="{xm:.1}" x2="{xm:.1}" y1="{:.1}" y2="{:.1}" stroke="{col}"/>"##,
                        sy(b[3]), xb - xa, sy(b[1]) - sy(b[3]), sy(b[3]), sy(b[4]), sy(b[1]), sy(b[0]), m = sy(b[2]));
                }
            }
            Item::Line { name, pts, tone, dashed, width } => {
                let col = hex(pal.tone(*tone));
                let d: String = pts.iter().enumerate().filter(|(_, p)| p[0].is_finite() && p[1].is_finite()).map(|(i, p)| format!("{}{:.1},{:.1}", if i == 0 { "M" } else { "L" }, sx(p[0]), sy(p[1]))).collect::<Vec<_>>().join(" ");
                let _ = write!(s, r##"<path d="{d}" fill="none" stroke="{col}" stroke-width="{width}" stroke-linejoin="round"{}/>"##, if *dashed { r#" stroke-dasharray="7 5""# } else { "" });
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::Points { name, pts, tone, radius } => {
                let col = hex(pal.tone(*tone));
                for p in pts { let _ = write!(s, r##"<circle cx="{:.1}" cy="{:.1}" r="{radius}" fill="{col}" fill-opacity="0.9"/>"##, sx(p[0]), sy(p[1])); }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::HLine { name, y, tone, dashed } => {
                let col = hex(pal.tone(*tone));
                let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{y:.1}" y2="{y:.1}" stroke="{col}" stroke-width="1.6"{}/>"##, ml + pw, if *dashed { r#" stroke-dasharray="7 5""# } else { "" }, y = sy(*y));
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::VLine { name, x, tone, dashed } => {
                let col = hex(pal.tone(*tone));
                let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{x:.1}" x2="{x:.1}" stroke="{col}" stroke-width="1.6"{}/>"##, mt + ph, if *dashed { r#" stroke-dasharray="7 5""# } else { "" }, x = sx(*x));
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::Text { x, y, text, tone } => {
                let _ = write!(s, r##"<text x="{:.1}" y="{:.1}" font-size="11" text-anchor="middle" fill="{}">{}</text>"##, sx(*x), sy(*y) - 6.0, hex(pal.tone(*tone)), esc(text));
            }
        }
    }
    s.push_str("</g>");
    if spec.legend {
        let mut seen = std::collections::HashSet::new();
        let mut y = mt + 18.0;
        for (name, col, line) in legend.iter().filter(|l| seen.insert(l.0.clone())) {
            let lx = ml + pw - 220.0;
            if *line { let _ = write!(s, r##"<line x1="{lx}" x2="{}" y1="{}" y2="{}" stroke="{col}" stroke-width="3"/>"##, lx + 18.0, y - 4.0, y - 4.0); }
            else { let _ = write!(s, r##"<rect x="{lx}" y="{}" width="14" height="10" rx="2" fill="{col}"/>"##, y - 9.0); }
            let _ = write!(s, r##"<text x="{}" y="{y}" font-size="12" fill="#1c2033">{}</text>"##, lx + 26.0, esc(name));
            y += 18.0;
        }
    }
    s.push_str("</svg>");
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::analysis::*;
    use crate::output::Block;

    #[test]
    fn every_plot_exports_valid_svg() {
        let sheets = crate::data::sample_data();
        let m = &sheets[0];
        let (machine, batch, dia, hrs, wt) = (0usize, 1usize, 2usize, 3usize, 4usize);
        let mut count = 0;
        let mk = |k: Kind, f: &dyn Fn(&mut Params)| { let mut p = Params::new(k); f(&mut p); (k, p) };
        let cases = vec![
            mk(Kind::Descriptive, &|p| { p.a = vec![dia]; p.c = Some(machine); }),
            mk(Kind::Regression, &|p| { p.a = vec![wt]; p.b = vec![hrs]; }),
            mk(Kind::FittedLine, &|p| { p.a = vec![wt]; p.b = vec![hrs]; p.degree = 2; }),
            mk(Kind::OneWayAnova, &|p| { p.a = vec![dia]; p.c = Some(machine); }),
            mk(Kind::TwoWayAnova, &|p| { p.a = vec![dia]; p.c = Some(machine); p.d = Some(batch); p.flag1 = false; }),
            mk(Kind::IMR, &|p| { p.a = vec![dia]; }),
            mk(Kind::XbarR, &|p| { p.a = vec![dia]; }),
            mk(Kind::XbarS, &|p| { p.a = vec![dia]; }),
            mk(Kind::Capability, &|p| { p.a = vec![dia]; p.lsl = "9.5".into(); p.usl = "10.5".into(); }),
            mk(Kind::Acf, &|p| { p.a = vec![dia]; }),
            mk(Kind::MovingAverage, &|p| { p.a = vec![dia]; }),
            mk(Kind::PieChart, &|p| { p.a = vec![machine]; }),
            mk(Kind::BarChart, &|p| { p.a = vec![machine]; }),
            mk(Kind::SampleSize, &|_| {}),
            mk(Kind::Normality, &|p| { p.a = vec![dia]; }),
        ];
        for (k, p) in cases {
            for b in run(k, m, &p).unwrap() {
                if let Block::Plot(spec) = b {
                    let svg = to_svg(&spec);
                    resvg::usvg::Tree::from_str(&svg, &resvg::usvg::Options::default()).unwrap_or_else(|e| panic!("{} / {}: invalid SVG: {e}", k.title(), spec.title));
                    if let Ok(dir) = std::env::var("OT_SVG_OUT") { let n: String = spec.title.chars().map(|c| if c.is_alphanumeric() { c } else { '_' }).collect(); let _ = std::fs::write(format!("{dir}/{n}.svg"), &svg); }
                    count += 1;
                }
            }
        }
        // every gallery variant of every graph with a gallery
        let gallery = [Kind::Scatter, Kind::LinePlot, Kind::Histogram, Kind::Boxplot, Kind::IndividualValue, Kind::IntervalPlot, Kind::TimeSeriesPlot, Kind::ProbPlot, Kind::BarChart, Kind::MatrixPlot];
        for k in gallery {
            for v in 0..k.variants().len() {
                let mut p = Params::new(k);
                p.variant = v;
                match k {
                    Kind::Scatter => { p.a = vec![wt, dia]; p.b = vec![hrs]; p.c = Some(machine); p.overlay = v == 0; }
                    Kind::Histogram | Kind::TimeSeriesPlot | Kind::LinePlot => { p.a = if v == 1 && k != Kind::Histogram { vec![dia, wt] } else { vec![dia] }; p.c = Some(machine); }
                    Kind::Boxplot | Kind::IndividualValue | Kind::IntervalPlot => { p.a = if v < 2 { vec![dia] } else { vec![dia, wt] }; p.b = vec![machine, batch]; }
                    Kind::ProbPlot => { p.a = if v == 0 { vec![dia] } else { vec![dia, wt] }; }
                    Kind::BarChart => { p.a = vec![machine]; p.c = Some(batch); p.bars_fn = v == 2; p.b = vec![dia]; }
                    _ => { p.a = vec![dia, wt, hrs]; p.c = Some(machine); }
                }
                let blocks = run(k, m, &p).unwrap_or_else(|e| panic!("{} / {}: {e}", k.title(), k.variants()[v].0));
                assert!(!blocks.is_empty());
                for b in blocks {
                    if let Block::Plot(spec) = b {
                        resvg::usvg::Tree::from_str(&to_svg(&spec), &resvg::usvg::Options::default()).unwrap_or_else(|e| panic!("{} / {}: invalid SVG: {e}", k.title(), k.variants()[v].0));
                        count += 1;
                    }
                }
            }
        }
        let p = Params::new(Kind::Pareto);
        let mut p = p; p.a = vec![0]; p.b = vec![1];
        for b in run(Kind::Pareto, &sheets[1], &p).unwrap() { if let Block::Plot(spec) = b { resvg::usvg::Tree::from_str(&to_svg(&spec), &resvg::usvg::Options::default()).unwrap(); count += 1; } }
        assert!(count > 30, "only {count} plots exported");
        println!("{count} plots exported and re-parsed as valid SVG");
    }
}
