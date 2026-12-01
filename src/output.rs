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
}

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
        PlotSpec { title: title.into(), x_label: x.into(), y_label: y.into(), items: vec![], x_ticks: vec![], y_ticks: vec![], legend: false, height: 340.0, pie: None, pareto_total: None, style: GraphStyle::default() }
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
