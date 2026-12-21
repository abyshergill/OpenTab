//! Export a PlotSpec as a standalone, print-friendly SVG (light theme + the graph's own style),
//! and the whole session as a self-contained HTML report.
use crate::data::fmt_num;
use crate::output::{limit_color, value_text, Block, Item, OutputEntry, PlotSpec};
use crate::plotview::{contrast_text, Colors};
use crate::theme::LIGHT;
use std::fmt::Write;

fn esc(s: &str) -> String { s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;") }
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
    let st = &spec.style;
    let cols = Colors::resolve(st, &LIGHT);
    // the export defaults to a white page unless the user picked a background
    let (bg, plot_bg) = (if st.bg_color.is_empty() { "#ffffff".to_string() } else { hex(cols.bg) }, if st.plot_bg_color.is_empty() && st.bg_color.is_empty() { "#ffffff".to_string() } else { hex(cols.plot_bg) });
    let (text, muted, grid) = (hex(cols.text), hex(cols.muted), hex(cols.grid));
    let font = esc(&format!("{}, Helvetica, Arial, sans-serif", st.font_family));
    let (fs_title, fs_label, fs_tick) = (st.title_size as f64 * 1.25, st.label_size as f64 * 1.05, st.tick_size as f64 * 1.1);
    let (lw, mk, alpha) = (st.line_scale.max(0.3) as f64, st.marker_scale.max(0.3) as f64, st.bar_alpha.clamp(0.15, 1.0) as f64);
    let dash = match st.grid_style.as_str() { "dotted" => r#" stroke-dasharray="2 3""#, "dashed" => r#" stroke-dasharray="5 4""#, _ => "" };
    let pareto = spec.pareto_total.filter(|t| *t > 0.0);
    let (w, h) = (960.0f64, if spec.pie.is_some() { 460.0 } else { (spec.height as f64 + 150.0).max(420.0) });
    let mut s = String::new();
    let _ = write!(s, r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="{font}"><rect width="{w}" height="{h}" fill="{bg}"/>"##);
    let (tx, anchor) = match st.title_align.as_str() { "center" => (w / 2.0, "middle"), "right" => (w - 24.0, "end"), _ => (24.0, "start") };
    let _ = write!(s, r##"<text x="{tx}" y="30" font-size="{fs_title:.1}" font-weight="{}" font-style="{}" text-anchor="{anchor}" fill="{text}">{}</text>"##,
        if st.title_bold { 600 } else { 400 }, if st.title_italic { "italic" } else { "normal" }, esc(&spec.title));
    let sub = st.subtitle.trim();
    if !sub.is_empty() { let _ = write!(s, r##"<text x="{tx}" y="48" font-size="{:.1}" text-anchor="{anchor}" fill="{muted}">{}</text>"##, (fs_title - 3.0).max(11.0), esc(sub)); }
    if let Some(slices) = &spec.pie {
        let vals: Vec<&(String, f64)> = slices.iter().filter(|x| x.1 > 0.0).collect();
        let total: f64 = vals.iter().map(|x| x.1).sum();
        let (cx, cy, r) = (260.0f64, h / 2.0 + 10.0, 150.0f64);
        let mut a0 = -std::f64::consts::FRAC_PI_2;
        for (i, (name, v)) in vals.iter().enumerate() {
            let c = cols.series[i % cols.series.len()];
            let a1 = a0 + v / total * std::f64::consts::TAU;
            let large = if a1 - a0 > std::f64::consts::PI { 1 } else { 0 };
            let col = hex(c);
            let _ = write!(s, r##"<path d="M{cx},{cy} L{:.2},{:.2} A{r},{r} 0 {large} 1 {:.2},{:.2} Z" fill="{col}" fill-opacity="{alpha}" stroke="{plot_bg}" stroke-width="2"/>"##,
                cx + r * a0.cos(), cy + r * a0.sin(), cx + r * a1.cos(), cy + r * a1.sin());
            let am = (a0 + a1) / 2.0;
            if v / total >= 0.045 { let _ = write!(s, r##"<text x="{:.1}" y="{:.1}" font-size="{fs_tick:.1}" font-weight="600" text-anchor="middle" dominant-baseline="middle" fill="{}">{:.0}%</text>"##, cx + 0.65 * r * am.cos(), cy + 0.65 * r * am.sin(), hex(contrast_text(c)), 100.0 * v / total); }
            if st.legend_pos != "none" {
                let ly = 80.0 + i as f64 * 26.0;
                let _ = write!(s, r##"<rect x="520" y="{}" width="14" height="14" rx="3" fill="{col}"/><text x="544" y="{}" font-size="14" fill="{text}">{} — {} ({:.1}%)</text>"##, ly - 11.0, ly, esc(name), fmt_num(*v), 100.0 * v / total);
            }
            a0 = a1;
        }
        s.push_str("</svg>");
        return s;
    }
    let (ml, mr, mt, mb) = (if spec.y_ticks.is_empty() { 78.0f64 } else { 150.0f64 }, if pareto.is_some() { 70.0f64 } else { 24.0f64 }, if sub.is_empty() { 52.0f64 } else { 66.0f64 }, 70.0f64);
    let (pw, ph) = (w - ml - mr, h - mt - mb);
    // data bounds
    let (mut x0, mut x1, mut y0, mut y1) = (f64::INFINITY, f64::NEG_INFINITY, f64::INFINITY, f64::NEG_INFINITY);
    let mut ext = |x: f64, y: f64| { if x.is_finite() { x0 = x0.min(x); x1 = x1.max(x); } if y.is_finite() { y0 = y0.min(y); y1 = y1.max(y); } };
    let items = spec.drawn_items();
    let strokes = spec.limit_strokes();
    let limits_x = spec.limit_axis() == "X";
    let ref_x: &[f64] = if spec.x_ticks.is_empty() { &spec.ref_x } else { &[] };
    let ref_y: &[f64] = if spec.y_ticks.is_empty() { &spec.ref_y } else { &[] };
    for x in ref_x { ext(*x, f64::NAN); }
    for y in ref_y { ext(f64::NAN, *y); }
    for (center, _, v, _) in &strokes { if limits_x && center.is_none() { ext(*v, f64::NAN); } else { ext(f64::NAN, *v); } }
    for it in &items {
        match it {
            Item::Line { pts, .. } | Item::Points { pts, .. } => for p in pts { ext(p[0], p[1]); },
            Item::Bars { bars, .. } => for (x, hgt, bw) in bars { ext(x - bw / 2.0, 0.0); ext(x + bw / 2.0, *hgt); },
            Item::HBars { bars, .. } => for (y, len, bh) in bars { ext(0.0, y - bh / 2.0); ext(*len, y + bh / 2.0); },
            Item::Boxes { boxes, .. } => for (x, b) in boxes { ext(x - 0.4, b[0]); ext(x + 0.4, b[4]); },
            Item::StackBars { bars, .. } => for (x, base, top, bw) in bars { ext(x - bw / 2.0, *base); ext(x + bw / 2.0, *top); },
            Item::HLine { y, .. } => ext(f64::NAN, *y),
            Item::VLine { x, .. } => ext(*x, f64::NAN),
            Item::Text { x, y, .. } => ext(*x, *y),
            Item::Band { xs, lo, hi, .. } => { for (x, y) in xs.iter().zip(lo) { ext(*x, *y); } for (x, y) in xs.iter().zip(hi) { ext(*x, *y); } }
        }
    }
    if let Some(t) = pareto { ext(f64::NAN, 0.0); ext(f64::NAN, t * 1.12); }
    if !x0.is_finite() { x0 = 0.0; x1 = 1.0; }
    if !y0.is_finite() { y0 = 0.0; y1 = 1.0; }
    if x1 - x0 < 1e-12 { x0 -= 0.5; x1 += 0.5; }
    if y1 - y0 < 1e-12 { y0 -= 0.5; y1 += 0.5; }
    let (px, py) = ((x1 - x0) * 0.05, if pareto.is_some() { 0.0 } else { (y1 - y0) * 0.08 });
    let (x0, x1, y0, y1) = (x0 - px, x1 + px, y0 - py, y1 + py);
    let sx = |x: f64| ml + (x - x0) / (x1 - x0) * pw;
    let sy = |y: f64| mt + ph - (y - y0) / (y1 - y0) * ph;
    let _ = write!(s, r##"<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="{plot_bg}"/>"##);
    // grid + ticks
    let yt: Vec<(f64, String)> = if spec.y_ticks.is_empty() { nice_ticks(y0, y1, 6).into_iter().map(|v| (v, fmt_num(v))).collect() } else { spec.y_ticks.clone() };
    let xt: Vec<(f64, String)> = if spec.x_ticks.is_empty() { nice_ticks(x0, x1, 8).into_iter().map(|v| (v, fmt_num(v))).collect() } else { spec.x_ticks.clone() };
    for (t, l) in &yt {
        if st.grid_style != "none" { let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{y:.1}" y2="{y:.1}" stroke="{grid}" stroke-opacity="0.7"{dash}/>"##, ml + pw, y = sy(*t)); }
        let _ = write!(s, r##"<text x="{}" y="{:.1}" font-size="{fs_tick:.1}" text-anchor="end" fill="{muted}">{}</text>"##, ml - 8.0, sy(*t) + 4.0, esc(l));
    }
    for (t, l) in &xt {
        if st.grid_style != "none" { let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{x:.1}" x2="{x:.1}" stroke="{grid}" stroke-opacity="0.5"{dash}/>"##, mt + ph, x = sx(*t)); }
        let _ = write!(s, r##"<text x="{x:.1}" y="{}" font-size="{fs_tick:.1}" text-anchor="middle" fill="{muted}">{}</text>"##, mt + ph + 20.0, esc(l), x = sx(*t));
    }
    if st.spine_style == "box" { let _ = write!(s, r##"<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="none" stroke="{}"/>"##, hex(cols.border)); }
    else { let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{b}" y2="{b}" stroke="{m}"/><line x1="{ml}" x2="{ml}" y1="{mt}" y2="{b}" stroke="{m}"/>"##, ml + pw, b = mt + ph, m = hex(cols.border)); }
    if let Some(total) = pareto {
        let xr = ml + pw;
        let _ = write!(s, r##"<line x1="{xr}" x2="{xr}" y1="{mt}" y2="{}" stroke="{}"/>"##, mt + ph, hex(cols.border));
        for pct in [0.0, 20.0, 40.0, 60.0, 80.0, 100.0] {
            let y = sy(total * pct / 100.0);
            let _ = write!(s, r##"<text x="{}" y="{:.1}" font-size="{fs_tick:.1}" fill="{muted}">{pct:.0}%</text>"##, xr + 6.0, y + 4.0);
        }
        let _ = write!(s, r##"<text transform="translate({},{}) rotate(90)" font-size="{fs_label:.1}" text-anchor="middle" fill="{muted}">Cumulative %</text>"##, w - 14.0, mt + ph / 2.0);
    }
    let lab_attr = format!(r#"font-size="{fs_label:.1}" font-weight="{}" font-style="{}""#, if st.label_bold { 600 } else { 400 }, if st.label_italic { "italic" } else { "normal" });
    let _ = write!(s, r##"<text x="{}" y="{}" {lab_attr} text-anchor="middle" fill="{text}">{}</text>"##, ml + pw / 2.0, h - 18.0, esc(&spec.x_label));
    let _ = write!(s, r##"<text transform="translate(22,{}) rotate(-90)" {lab_attr} text-anchor="middle" fill="{text}">{}</text>"##, mt + ph / 2.0, esc(&spec.y_label));
    // unique clip id: several SVGs share one document in the HTML report
    static CLIP: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    let cid = CLIP.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    s.push_str(&format!(r##"<clipPath id="c{cid}"><rect x="{ml}" y="{mt}" width="{pw}" height="{ph}"/></clipPath><g clip-path="url(#c{cid})">"##));
    let mut legend: Vec<(String, String, bool)> = vec![];
    for it in &items {
        match it {
            Item::Band { name, xs, lo, hi, tone } => {
                let col = hex(cols.tone(*tone));
                let mut d = String::new();
                for (i, (x, y)) in xs.iter().zip(hi).enumerate() { let _ = write!(d, "{}{:.1},{:.1} ", if i == 0 { "M" } else { "L" }, sx(*x), sy(*y)); }
                for (x, y) in xs.iter().zip(lo).rev() { let _ = write!(d, "L{:.1},{:.1} ", sx(*x), sy(*y)); }
                let _ = write!(s, r##"<path d="{d}Z" fill="{col}" fill-opacity="0.15" stroke="{col}" stroke-opacity="0.5"/>"##);
                legend.push((name.clone(), col, false));
            }
            Item::Bars { name, bars, tone } => {
                let col = hex(cols.tone(*tone));
                for (x, hgt, bw) in bars {
                    let (xa, xb, ya, yb) = (sx(x - bw / 2.0), sx(x + bw / 2.0), sy(hgt.max(0.0)), sy(hgt.min(0.0)));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{ya:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="{alpha}" stroke="{col}"/>"##, xb - xa, yb - ya);
                }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::HBars { name, bars, tone } => {
                let col = hex(cols.tone(*tone));
                for (y, len, bh) in bars {
                    let (xa, xb, ya, yb) = (sx(len.min(0.0)), sx(len.max(0.0)), sy(y + bh / 2.0), sy(y - bh / 2.0));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{ya:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="{alpha}" stroke="{col}"/>"##, xb - xa, yb - ya);
                }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::StackBars { name, bars, tone } => {
                let col = hex(cols.tone(*tone));
                for (x, base, top, bw) in bars {
                    let (xa, xb, ya, yb) = (sx(x - bw / 2.0), sx(x + bw / 2.0), sy(*top), sy(*base));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{ya:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="{alpha}" stroke="{col}"/>"##, xb - xa, yb - ya);
                }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::Boxes { boxes, tone, w, .. } => {
                let col = hex(cols.tone(*tone));
                for (x, b) in boxes {
                    let (xa, xb, xm) = (sx(x - w / 2.0), sx(x + w / 2.0), sx(*x));
                    let _ = write!(s, r##"<rect x="{xa:.1}" y="{:.1}" width="{:.1}" height="{:.1}" fill="{col}" fill-opacity="0.25" stroke="{col}" stroke-width="{:.1}"/><line x1="{xa:.1}" x2="{xb:.1}" y1="{m:.1}" y2="{m:.1}" stroke="{col}" stroke-width="2"/><line x1="{xm:.1}" x2="{xm:.1}" y1="{:.1}" y2="{:.1}" stroke="{col}"/><line x1="{xm:.1}" x2="{xm:.1}" y1="{:.1}" y2="{:.1}" stroke="{col}"/>"##,
                        sy(b[3]), xb - xa, sy(b[1]) - sy(b[3]), 1.6 * lw, sy(b[3]), sy(b[4]), sy(b[1]), sy(b[0]), m = sy(b[2]));
                }
            }
            Item::Line { name, pts, tone, dashed, width } => {
                let col = hex(cols.tone(*tone));
                let d: String = pts.iter().filter(|p| p[0].is_finite() && p[1].is_finite()).enumerate().map(|(i, p)| format!("{}{:.1},{:.1}", if i == 0 { "M" } else { "L" }, sx(p[0]), sy(p[1]))).collect::<Vec<_>>().join(" ");
                let _ = write!(s, r##"<path d="{d}" fill="none" stroke="{col}" stroke-width="{:.2}" stroke-linejoin="round"{}/>"##, *width as f64 * lw, if *dashed { r#" stroke-dasharray="7 5""# } else { "" });
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::Points { name, pts, tone, radius } => {
                let col = hex(cols.tone(*tone));
                for p in pts.iter().filter(|p| p[0].is_finite() && p[1].is_finite()) { let _ = write!(s, r##"<circle cx="{:.1}" cy="{:.1}" r="{:.2}" fill="{col}" fill-opacity="0.9"/>"##, sx(p[0]), sy(p[1]), *radius as f64 * mk); }
                if !name.is_empty() { legend.push((name.clone(), col, false)); }
            }
            Item::HLine { name, y, tone, dashed } => {
                if !y.is_finite() { continue; }
                let col = hex(cols.tone(*tone));
                let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{y:.1}" y2="{y:.1}" stroke="{col}" stroke-width="{:.2}"{}/>"##, ml + pw, 1.6 * lw, if *dashed { r#" stroke-dasharray="7 5""# } else { "" }, y = sy(*y));
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::VLine { name, x, tone, dashed } => {
                if !x.is_finite() { continue; }
                let col = hex(cols.tone(*tone));
                let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{x:.1}" x2="{x:.1}" stroke="{col}" stroke-width="{:.2}"{}/>"##, mt + ph, 1.6 * lw, if *dashed { r#" stroke-dasharray="7 5""# } else { "" }, x = sx(*x));
                if !name.is_empty() { legend.push((name.clone(), col, true)); }
            }
            Item::Text { x, y, text, tone } => {
                if !(x.is_finite() && y.is_finite()) { continue; }
                let _ = write!(s, r##"<text x="{:.1}" y="{:.1}" font-size="{:.1}" text-anchor="middle" fill="{}">{}</text>"##, sx(*x), sy(*y) - 6.0, fs_tick - 0.5, hex(cols.tone(*tone)), esc(text));
            }
        }
    }
    // reference lines and limits, each with its value on a plot-coloured backing
    let lw_ref = 1.25 * lw;
    let tag = |s: &mut String, x: f64, y: f64, anchor: &str, text: &str, col: &str| {
        let wbox = 0.62 * fs_tick * text.chars().count() as f64 + 4.0;
        let bx = match anchor { "end" => x - wbox + 2.0, "middle" => x - wbox / 2.0, _ => x - 2.0 };
        let _ = write!(s, r##"<rect x="{bx:.1}" y="{:.1}" width="{wbox:.1}" height="{:.1}" fill="{plot_bg}" fill-opacity="0.85"/><text x="{x:.1}" y="{:.1}" font-size="{fs_tick:.1}" text-anchor="{anchor}" fill="{col}">{}</text>"##,
            y - fs_tick * 0.8, fs_tick * 1.1, y + fs_tick * 0.05, esc(text));
    };
    for (center, bw, v, name) in &strokes {
        let col = hex(limit_color(name, LIGHT.dark));
        let d = r#" stroke-dasharray="7 5""#;
        match (center, bw) {
            (Some(x), Some(bw)) => {
                let (xa, xb, y) = (sx(x - bw / 2.0), sx(x + bw / 2.0), sy(*v));
                let _ = write!(s, r##"<line x1="{xa:.1}" x2="{xb:.1}" y1="{y:.1}" y2="{y:.1}" stroke="{col}" stroke-width="{lw_ref:.2}"{d}/>"##);
                tag(&mut s, xb + 3.0, y + 4.0, "start", &value_text(*v), &col);
            }
            _ if limits_x => {
                let x = sx(*v);
                let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{x:.1}" x2="{x:.1}" stroke="{col}" stroke-width="{lw_ref:.2}"{d}/>"##, mt + ph);
                tag(&mut s, x, mt + 4.0 + fs_tick, "middle", &value_text(*v), &col);
            }
            _ => {
                let y = sy(*v);
                let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{y:.1}" y2="{y:.1}" stroke="{col}" stroke-width="{lw_ref:.2}"{d}/>"##, ml + pw);
                tag(&mut s, ml + pw - 3.0, y + 4.0, "end", &value_text(*v), &col);
            }
        }
        legend.push((name.to_string(), col, true));
    }
    let danger = hex(cols.danger);
    for x in ref_x {
        let px = sx(*x);
        let _ = write!(s, r##"<line y1="{mt}" y2="{}" x1="{px:.1}" x2="{px:.1}" stroke="{danger}" stroke-width="{lw_ref:.2}" stroke-dasharray="7 5"/>"##, mt + ph);
        tag(&mut s, px, mt + 4.0 + fs_tick, "middle", &value_text(*x), &danger);
    }
    for y in ref_y {
        let py = sy(*y);
        let _ = write!(s, r##"<line x1="{ml}" x2="{}" y1="{py:.1}" y2="{py:.1}" stroke="{danger}" stroke-width="{lw_ref:.2}" stroke-dasharray="7 5"/>"##, ml + pw);
        tag(&mut s, ml + pw - 3.0, py + 4.0, "end", &value_text(*y), &danger);
    }
    s.push_str("</g>");
    let show_legend = (!strokes.is_empty() || spec.legend || st.legend_pos != "best") && st.legend_pos != "none";
    if show_legend {
        let mut seen = std::collections::HashSet::new();
        let entries: Vec<&(String, String, bool)> = legend.iter().filter(|l| seen.insert(l.0.clone())).collect();
        let left = matches!(st.legend_pos.as_str(), "upper left" | "lower left");
        let bottom = matches!(st.legend_pos.as_str(), "lower right" | "lower left");
        let lx = if left { ml + 14.0 } else { ml + pw - 220.0 };
        let mut y = if bottom { mt + ph - 10.0 - 18.0 * entries.len() as f64 + 18.0 } else { mt + 18.0 };
        for (name, col, line) in entries {
            if *line { let _ = write!(s, r##"<line x1="{lx}" x2="{}" y1="{}" y2="{}" stroke="{col}" stroke-width="3"/>"##, lx + 18.0, y - 4.0, y - 4.0); }
            else { let _ = write!(s, r##"<rect x="{lx}" y="{}" width="14" height="10" rx="2" fill="{col}"/>"##, y - 9.0); }
            let _ = write!(s, r##"<text x="{}" y="{y}" font-size="{:.1}" fill="{text}">{}</text>"##, lx + 26.0, fs_tick, esc(name));
            y += 18.0;
        }
    }
    s.push_str("</svg>");
    s
}

/// The whole session as one self-contained HTML report: tables, key stats, notes and every graph as inline SVG.
pub fn entries_to_html(entries: &[OutputEntry]) -> String {
    let mut h = String::from(r#"<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>OpenTab Session Report</title><style>
body{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif;background:#f3f5fa;color:#1c2033;margin:0;padding:32px}
main{max-width:1040px;margin:0 auto}h1{font-size:26px;margin:0 0 4px}.sub{color:#6c748f;margin-bottom:24px}
section{background:#fff;border:1px solid #dee3f0;border-radius:14px;padding:20px 24px;margin-bottom:20px}
section>h2{font-size:19px;margin:0}section>.meta{color:#6c748f;font-size:13px;margin:2px 0 12px}
h3{color:#4f46e5;font-size:15px;margin:18px 0 6px}table{border-collapse:collapse;margin:6px 0 10px;font-size:13px}
th{color:#6c748f;font-weight:600;text-align:right;padding:4px 12px;border-bottom:1px solid #dee3f0}th:first-child,td:first-child{text-align:left}
td{text-align:right;padding:4px 12px;font-variant-numeric:tabular-nums}tr:nth-child(even) td{background:#f6f8fc}
.note{background:#eef0ff;border-radius:8px;padding:8px 12px;font-size:13px;margin:6px 0}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin:6px 0}.stat{border:1px solid #dee3f0;border-radius:10px;padding:8px 12px;background:#f6f8fc}
.stat b{display:block;font-size:17px}.stat span{color:#6c748f;font-size:11px}figure{margin:10px 0}figure svg{width:100%;height:auto;border:1px solid #eef1f8;border-radius:10px}
pre{font-size:13px}</style></head><body><main><h1>OpenTab Session Report</h1>"#);
    let _ = write!(h, r#"<div class="sub">{} result(s)</div>"#, entries.len());
    for (i, e) in entries.iter().enumerate() {
        let _ = write!(h, r#"<section><h2>{}</h2><div class="meta">#{} · {}</div>"#, esc(&e.title), i + 1, esc(&e.subtitle));
        for b in &e.blocks {
            match b {
                Block::Heading(t) => { let _ = write!(h, "<h3>{}</h3>", esc(t)); }
                Block::Text(t) => { let _ = write!(h, "<pre>{}</pre>", esc(t)); }
                Block::Note(t) => { let _ = write!(h, r#"<div class="note">{}</div>"#, esc(t)); }
                Block::Stats(items) => {
                    h.push_str(r#"<div class="stats">"#);
                    for (k, v) in items { let _ = write!(h, r#"<div class="stat"><span>{}</span><b>{}</b></div>"#, esc(k), esc(v)); }
                    h.push_str("</div>");
                }
                Block::Table { headers, rows } => {
                    h.push_str("<table><tr>");
                    for c in headers { let _ = write!(h, "<th>{}</th>", esc(c)); }
                    h.push_str("</tr>");
                    for r in rows { h.push_str("<tr>"); for c in r { let _ = write!(h, "<td>{}</td>", esc(c)); } h.push_str("</tr>"); }
                    h.push_str("</table>");
                }
                Block::Plot(p) => { let _ = write!(h, "<figure>{}</figure>", to_svg(p)); }
            }
        }
        h.push_str("</section>");
    }
    h.push_str("</main></body></html>");
    h
}

/// Rasterise an exported SVG (system fonts, loaded once) for PNG export and copy-to-clipboard.
pub fn rasterize(svg: &str, scale: f32) -> Option<resvg::tiny_skia::Pixmap> {
    static OPTS: std::sync::OnceLock<resvg::usvg::Options<'static>> = std::sync::OnceLock::new();
    let opts = OPTS.get_or_init(|| { let mut o = resvg::usvg::Options::default(); o.fontdb_mut().load_system_fonts(); o });
    let tree = resvg::usvg::Tree::from_str(svg, opts).ok()?;
    let size = tree.size();
    let mut pm = resvg::tiny_skia::Pixmap::new((size.width() * scale).ceil() as u32, (size.height() * scale).ceil() as u32)?;
    resvg::render(&tree, resvg::tiny_skia::Transform::from_scale(scale, scale), &mut pm.as_mut());
    Some(pm)
}

/// PNG bytes of a plot (2× resolution).
pub fn to_png(spec: &PlotSpec) -> Option<Vec<u8>> { rasterize(&to_svg(spec), 2.0)?.encode_png().ok() }

/// The plot as an egui image (for the clipboard).
pub fn to_color_image(spec: &PlotSpec) -> Option<egui::ColorImage> {
    let pm = rasterize(&to_svg(spec), 2.0)?;
    let px: Vec<u8> = pm.pixels().iter().flat_map(|p| { let c = p.demultiply(); [c.red(), c.green(), c.blue(), c.alpha()] }).collect();
    Some(egui::ColorImage::from_rgba_unmultiplied([pm.width() as usize, pm.height() as usize], &px))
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
