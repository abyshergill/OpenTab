//! Session-window output model: text, tables, and plot specs.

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
    pub legend: bool,
    pub height: f32,
    pub pie: Option<Vec<(String, f64)>>,
}

impl PlotSpec {
    pub fn new(title: &str, x: &str, y: &str) -> Self {
        PlotSpec { title: title.into(), x_label: x.into(), y_label: y.into(), items: vec![], x_ticks: vec![], legend: false, height: 340.0, pie: None }
    }
    pub fn with(mut self, i: Item) -> Self { self.items.push(i); self }
    pub fn legend(mut self) -> Self { self.legend = true; self }
}

pub fn table(headers: &[&str], rows: Vec<Vec<String>>) -> Block {
    Block::Table { headers: headers.iter().map(|s| s.to_string()).collect(), rows }
}

/// Plain-text rendering of an entry (for export / copy).
pub fn entry_to_text(e: &OutputEntry) -> String {
    let mut s = format!("=== {} ===\n", e.title);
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
