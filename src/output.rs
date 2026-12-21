//! Session-window output model: text, tables, and plot specs with a user-customizable GraphStyle.
use std::collections::BTreeMap;

#[derive(Clone)]
pub enum Block {
    Heading(String),
    Text(String),
    Note(String),
    Table { headers: Vec<String>, rows: Vec<Vec<String>> },
    Plot(PlotSpec),
    /// Highlighted key results ("Mean", "p-value"...)
    Stats(Vec<(String, String)>),
}

#[derive(Clone)]
pub struct OutputEntry {
    pub id: usize,
    pub title: String,
    pub subtitle: String,
    pub blocks: Vec<Block>,
}

/// Semantic color slots resolved by the theme at draw time.
#[derive(Clone, Copy, PartialEq)]
pub enum Tone { Series(usize), Danger, Warn, Good, Muted, Accent }

#[derive(Clone)]
pub enum Item {
    Line { name: String, pts: Vec<[f64; 2]>, tone: Tone, dashed: bool, width: f32 },
    Points { name: String, pts: Vec<[f64; 2]>, tone: Tone, radius: f32 },
    Bars { name: String, bars: Vec<(f64, f64, f64)>, tone: Tone }, // (x, height, width)
    /// Horizontal bars: (y, length, thickness)
    HBars { name: String, bars: Vec<(f64, f64, f64)>, tone: Tone },
    Boxes { name: String, boxes: Vec<(f64, [f64; 5])>, tone: Tone, w: f64 },
    /// Stacked bars: (x, base, top, width)
    StackBars { name: String, bars: Vec<(f64, f64, f64, f64)>, tone: Tone },
    HLine { name: String, y: f64, tone: Tone, dashed: bool },
    VLine { name: String, x: f64, tone: Tone, dashed: bool },
    Text { x: f64, y: f64, text: String, tone: Tone },
    Band { name: String, xs: Vec<f64>, lo: Vec<f64>, hi: Vec<f64>, tone: Tone },
}

#[derive(Clone)]
pub struct PlotSpec {
    pub title: String,
    pub x_label: String,
    pub y_label: String,
    pub items: Vec<Item>,
    pub x_ticks: Vec<(f64, String)>,
    /// Custom category labels on the y axis (e.g. Pareto of effects, outlier plot).
    pub y_ticks: Vec<(f64, String)>,
    pub legend: bool,
    pub height: f32,
    pub pie: Option<Vec<(String, f64)>>,
    /// Adds Minitab's secondary 0–100 % axis on the right of a Pareto chart (value = grand total).
    pub pareto_total: Option<f64>,
    pub style: GraphStyle,
    /// User reference lines in displayed axis units (vertical at X, horizontal at Y). Independent of fitted lines,
    /// control limits and style resets.
    pub ref_x: Vec<f64>,
    pub ref_y: Vec<f64>,
    /// Lower / upper limits: one value, or one per category / cell from left to right (`*` skips one).
    pub lower_limit: String,
    pub upper_limit: String,
    /// Limits are vertical lines on the X axis (histograms) instead of horizontal ones.
    pub limits_on_x: bool,
    /// Side-by-side cells of a category plot: (center, width, category index).
    pub limit_cells: Vec<(f64, f64, usize)>,
    /// Box plot means, kept so the editor can show or hide them without changing the box statistics.
    pub box_mean: Vec<[f64; 2]>,
    pub show_mean: bool,
    /// Where the graph came from, so the editor can read limits from a worksheet column again.
    pub limit_sheet: String,
    pub limit_groups: Vec<usize>,
}

/// One displayed limit pair: (cell center, cell width, lower, upper). No center = spans the whole axis.
pub type LimitRow = (Option<f64>, Option<f64>, Option<f64>, Option<f64>);

fn split_values(text: &str) -> impl Iterator<Item = &str> {
    text.split(|c: char| c == ',' || c == ';' || c.is_whitespace()).filter(|t| !t.is_empty())
}

/// Parse a list in displayed axis units, keeping order and dropping duplicates.
pub fn reference_values(text: &str, axis: &str) -> Result<Vec<f64>, String> {
    let mut out: Vec<f64> = vec![];
    for t in split_values(text) {
        match t.parse::<f64>() {
            Ok(v) if v.is_finite() && v.abs() <= 1e100 => { if !out.contains(&v) { out.push(v); } }
            _ => return Err(format!("{axis} reference lines: enter finite numbers (±1e100 max) separated by spaces or commas.")),
        }
    }
    Ok(out)
}

/// Colour of a limit line by its legend name, readable on the app's dark or light theme.
pub fn limit_color(name: &str, dark: bool) -> egui::Color32 {
    let hex = match name {
        "Upper Limit" => if dark { "#ef4444" } else { "#d82930" },
        "Lower Limit" => if dark { "#42ce84" } else { "#168344" },
        _ => if dark { "#c4a7ff" } else { "#7243ad" },
    };
    parse_hex(hex).unwrap_or(egui::Color32::RED)
}

/// Shortest text for a value on a line label ("10" rather than "10.0").
pub fn value_text(v: f64) -> String { format!("{v}") }

/// Named colour schemes for the graph editor: (key, label, colours). An empty list means “follow the theme”.
pub const COLOR_PRESETS: &[(&str, &str, &[&str])] = &[
    ("theme", "Theme Default (Auto Dark / Light)", &[]),
    ("minitab", "Minitab Classic", &["#0054a6", "#e04e39", "#008751", "#f29f05", "#7a3e9d", "#0097a7", "#c2185b", "#5d4037"]),
    ("vibrant", "Vibrant Studio", &["#6366f1", "#ec4899", "#14b8a6", "#f59e0b", "#8b5cf6", "#ef4444", "#10b981", "#3b82f6"]),
    ("ocean", "Oceanic Blue & Teal", &["#0284c7", "#0d9488", "#2563eb", "#06b6d4", "#4f46e5", "#059669", "#0ea5e9", "#1d4ed8"]),
    ("sunset", "Warm Sunset", &["#ea580c", "#dc2626", "#d97706", "#db2777", "#9333ea", "#ca8a04", "#e11d48", "#f97316"]),
    ("emerald", "Emerald & Slate", &["#059669", "#0f766e", "#475569", "#65a30d", "#0284c7", "#b45309", "#334155", "#16a34a"]),
    ("pastel", "Soft Pastel", &["#5b8bd0", "#e07a5f", "#5fa88d", "#e6a845", "#9d72b3", "#5da5b3", "#cc79a7", "#7c8798"]),
    ("mono", "Publication Monochrome", &["#1f2937", "#6b7280", "#374151", "#9ca3af", "#111827", "#4b5563", "#64748b", "#334155"]),
];

/// Font families offered by the graph editor. egui renders them with its built-in proportional or monospace
/// font; SVG / HTML exports keep the exact family name.
pub const FONT_FAMILIES: &[&str] = &["DejaVu Sans", "Inter", "Segoe UI", "Arial", "Helvetica", "Liberation Sans", "DejaVu Serif", "Georgia", "Times New Roman", "DejaVu Sans Mono"];

pub const GRID_STYLES: &[&str] = &["dashed", "dotted", "solid", "none"];
pub const LEGEND_POSITIONS: &[&str] = &["best", "upper right", "upper left", "lower right", "lower left", "none"];
pub const ALIGNS: &[&str] = &["left", "center", "right"];

/// User-customizable appearance of one graph (colours, typography, frame, geometry).
/// Empty colour strings mean “use the theme”.
#[derive(Clone, PartialEq, Debug)]
pub struct GraphStyle {
    pub palette_name: String,
    pub custom_colors: BTreeMap<usize, String>,
    pub accent_color: String,
    pub danger_color: String,
    pub bg_color: String,
    pub plot_bg_color: String,
    pub text_color: String,
    pub grid_color: String,
    pub font_family: String,
    pub title_size: f32,
    pub title_bold: bool,
    pub title_italic: bool,
    pub title_align: String,
    pub subtitle: String,
    pub label_size: f32,
    pub label_bold: bool,
    pub label_italic: bool,
    pub tick_size: f32,
    pub line_scale: f32,
    pub marker_scale: f32,
    pub bar_alpha: f32,
    pub grid_style: String,
    /// "clean" (no frame) or "box" (frame around the plot area)
    pub spine_style: String,
    pub legend_pos: String,
}

impl Default for GraphStyle {
    fn default() -> Self {
        GraphStyle {
            palette_name: "theme".into(), custom_colors: BTreeMap::new(), accent_color: String::new(), danger_color: String::new(),
            bg_color: String::new(), plot_bg_color: String::new(), text_color: String::new(), grid_color: String::new(),
            font_family: "DejaVu Sans".into(), title_size: 14.5, title_bold: true, title_italic: false, title_align: "left".into(), subtitle: String::new(),
            label_size: 12.5, label_bold: false, label_italic: false, tick_size: 11.0, line_scale: 1.0, marker_scale: 1.0, bar_alpha: 0.86,
            grid_style: "dashed".into(), spine_style: "clean".into(), legend_pos: "best".into(),
        }
    }
}

impl GraphStyle {
    /// Copy everything except the per-graph text (subtitle) — used for “apply to all graphs in this result”.
    pub fn apply_look_to(&self, other: &mut GraphStyle) {
        let sub = std::mem::take(&mut other.subtitle);
        *other = self.clone();
        other.subtitle = sub;
    }
    pub fn preset_colors(&self) -> &'static [&'static str] {
        COLOR_PRESETS.iter().find(|p| p.0 == self.palette_name).map(|p| p.2).unwrap_or(&[])
    }
    pub fn monospace(&self) -> bool { let f = self.font_family.to_lowercase(); f.contains("mono") || f.contains("consolas") }
}

/// Parse "#rrggbb" into an egui colour.
pub fn parse_hex(s: &str) -> Option<egui::Color32> {
    let h = s.trim().trim_start_matches('#');
    if h.len() < 6 { return None; }
    let v = |i: usize| u8::from_str_radix(&h[i..i + 2], 16).ok();
    Some(egui::Color32::from_rgb(v(0)?, v(2)?, v(4)?))
}
pub fn to_hex(c: egui::Color32) -> String { format!("#{:02x}{:02x}{:02x}", c.r(), c.g(), c.b()) }

impl PlotSpec {
    pub fn new(title: &str, x: &str, y: &str) -> Self {
        PlotSpec { title: title.into(), x_label: x.into(), y_label: y.into(), items: vec![], x_ticks: vec![], y_ticks: vec![], legend: false, height: 340.0, pie: None, pareto_total: None, style: GraphStyle::default(),
            ref_x: vec![], ref_y: vec![], lower_limit: String::new(), upper_limit: String::new(), limits_on_x: false, limit_cells: vec![],
            box_mean: vec![], show_mean: false, limit_sheet: String::new(), limit_groups: vec![] }
    }
    /// Items as drawn: the statistical items plus the optional box-plot means.
    pub fn drawn_items(&self) -> Vec<Item> {
        let mut v = self.items.clone();
        if self.show_mean && !self.box_mean.is_empty() {
            v.push(Item::Points { name: "Mean".into(), pts: self.box_mean.clone(), tone: Tone::Warn, radius: 5.0 });
        }
        v
    }
    /// Reference lines / limits make sense unless this is a pie or both axes are categorical.
    pub fn supports_references(&self) -> bool { self.pie.is_none() && !(!self.x_ticks.is_empty() && !self.y_ticks.is_empty()) }
    /// Axis the limits are measured on: "X" (vertical lines) or "Y" (horizontal lines).
    pub fn limit_axis(&self) -> &'static str {
        if self.limits_on_x || !self.y_ticks.is_empty() || (self.x_ticks.is_empty() && self.items.iter().any(|i| matches!(i, Item::Bars { .. }))) { "X" } else { "Y" }
    }
    /// One limit pair per displayed category, or per visible cell from left to right.
    pub fn limit_segments(&self) -> Result<Vec<LimitRow>, String> {
        if self.pie.is_some() || (self.lower_limit.trim().is_empty() && self.upper_limit.trim().is_empty()) { return Ok(vec![]); }
        let ticks: &[(f64, String)] = if self.limit_axis() == "Y" { &self.x_ticks } else { &[] };
        let mut cells: Vec<(Option<f64>, Option<f64>, usize)> = if self.limit_cells.is_empty() {
            ticks.iter().enumerate().map(|(i, (x, _))| (Some(*x), Some(0.55), i)).collect()
        } else {
            self.limit_cells.iter().map(|(x, w, i)| (Some(*x), Some(*w), *i)).collect()
        };
        if cells.is_empty() { cells.push((None, None, 0)); }
        let expand = |text: &str, name: &str| -> Result<Vec<Option<f64>>, String> {
            if text.trim().is_empty() { return Ok(vec![None; cells.len()]); }
            let mut vals = vec![];
            for t in split_values(text) { vals.push(if t == "*" { None } else { Some(reference_values(t, name)?[0]) }); }
            if vals.len() == 1 { return Ok(vec![vals[0]; cells.len()]); }
            if vals.len() == ticks.len() { return Ok(cells.iter().map(|c| vals[c.2]).collect()); }
            if vals.len() == cells.len() { return Ok(vals); }
            let mut counts: Vec<usize> = vec![1, cells.len(), ticks.len()];
            counts.retain(|c| *c != 0); counts.sort(); counts.dedup();
            Err(format!("{name}: enter {} values in display order. Use * to skip.", counts.iter().map(|c| c.to_string()).collect::<Vec<_>>().join(" or ")))
        };
        let lower = expand(&self.lower_limit, "Lower limit")?;
        let upper = expand(&self.upper_limit, "Upper limit")?;
        let mut out = vec![];
        for (((x, w, i), lo), hi) in cells.iter().zip(lower).zip(upper) {
            if let (Some(l), Some(h)) = (lo, hi) {
                if l > h {
                    let at = ticks.get(*i).map(|t| format!(" for {}", t.1)).unwrap_or_default();
                    return Err(format!("Lower limit cannot exceed upper limit{at}."));
                }
            }
            out.push((*x, *w, lo, hi));
        }
        Ok(out)
    }
    /// Lines to draw: (center, width, value, legend name). A bound shared by every cell becomes one full line;
    /// coincident lower and upper limits are drawn once.
    pub fn limit_strokes(&self) -> Vec<(Option<f64>, Option<f64>, f64, &'static str)> {
        let rows = self.limit_segments().unwrap_or_default();
        let mut out = vec![];
        if rows.is_empty() { return out; }
        let common_lo = rows.iter().all(|r| r.2 == rows[0].2);
        let common_hi = rows.iter().all(|r| r.3 == rows[0].3);
        let (lo, hi) = (rows[0].2, rows[0].3);
        if common_lo && common_hi && lo == hi {
            if let Some(v) = lo { out.push((None, None, v, "Upper / Lower Limit")); }
            return out;
        }
        if common_hi { if let Some(v) = hi { out.push((None, None, v, "Upper Limit")); } }
        if common_lo { if let Some(v) = lo { out.push((None, None, v, "Lower Limit")); } }
        for (x, w, lo, hi) in rows {
            if lo == hi {
                if let Some(v) = lo { if !(common_lo || common_hi) { out.push((x, w, v, "Upper / Lower Limit")); } }
                continue;
            }
            if !common_hi { if let Some(v) = hi { out.push((x, w, v, "Upper Limit")); } }
            if !common_lo { if let Some(v) = lo { out.push((x, w, v, "Lower Limit")); } }
        }
        out
    }
    pub fn with(mut self, i: Item) -> Self { self.items.push(i); self }
    pub fn legend(mut self) -> Self { self.legend = true; self }
    /// Distinct series indices used by the plot's items (for per-series colour pickers).
    pub fn used_series(&self) -> Vec<usize> {
        if let Some(p) = &self.pie { return (0..p.iter().filter(|s| s.1 > 0.0).count().min(8)).collect(); }
        let mut v: Vec<usize> = self.items.iter().filter_map(|it| match it {
            Item::Line { tone: Tone::Series(i), .. } | Item::Points { tone: Tone::Series(i), .. } | Item::Bars { tone: Tone::Series(i), .. }
            | Item::HBars { tone: Tone::Series(i), .. } | Item::Boxes { tone: Tone::Series(i), .. } | Item::StackBars { tone: Tone::Series(i), .. }
            | Item::HLine { tone: Tone::Series(i), .. } | Item::VLine { tone: Tone::Series(i), .. } | Item::Text { tone: Tone::Series(i), .. }
            | Item::Band { tone: Tone::Series(i), .. } => Some(*i),
            _ => None,
        }).collect();
        v.sort(); v.dedup();
        if v.is_empty() { vec![0] } else { v }
    }
}

pub fn table(headers: &[&str], rows: Vec<Vec<String>>) -> Block {
    Block::Table { headers: headers.iter().map(|s| s.to_string()).collect(), rows }
}

/// Plain-text rendering of an entry (for export / copy).
pub fn entry_to_text(e: &OutputEntry) -> String {
    let mut s = format!("=== {} ===\n", e.title);
    if !e.subtitle.is_empty() { s.push_str(&format!("({})\n", e.subtitle)); }
    for b in &e.blocks {
        match b {
            Block::Heading(h) => s.push_str(&format!("\n{}\n{}\n", h, "-".repeat(h.chars().count()))),
            Block::Text(t) | Block::Note(t) => { s.push_str(t); s.push('\n'); }
            Block::Stats(v) => for (k, val) in v { s.push_str(&format!("{k}: {val}\n")); },
            Block::Table { headers, rows } => {
                let mut w: Vec<usize> = headers.iter().map(|h| h.chars().count()).collect();
                for r in rows { for (i, c) in r.iter().enumerate() { if i < w.len() { w[i] = w[i].max(c.chars().count()); } } }
                let line = |r: &Vec<String>| r.iter().enumerate().map(|(i, c)| format!("{:>width$}", c, width = w.get(i).copied().unwrap_or(0))).collect::<Vec<_>>().join("  ");
                s.push_str(&line(headers)); s.push('\n');
                for r in rows { s.push_str(&line(r)); s.push('\n'); }
            }
            Block::Plot(p) => s.push_str(&format!("[Graph: {}]\n", p.title)),
        }
    }
    s
}
