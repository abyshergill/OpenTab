//! Minitab Data, Calc & DOE tools: Calculator, Random Data, Patterned Data, Probability Distributions, Sort, Stack,
//! Unstack, Transpose, Subset Worksheet, Code/Recode, Standardize, and Create 2^k Factorial Design.
use crate::calc;
use crate::data::{fmt_num, parse_number, Project, Values, Worksheet};
use crate::grid::History;
use crate::output::*;
use crate::rng::Rng;
use crate::stats::{basic, dist::DistKind};
use crate::theme::Palette;
use egui::{Align, Layout, RichText, Ui};

pub enum ToolEvent { None, Close, Output(OutputEntry), Notice(String), /// a new worksheet was appended (show it)
    NewSheet(String),
    /// a new worksheet was appended, with a summary for the Session
    SheetWithOutput(OutputEntry, String) }

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub enum ToolKind { Calculator, Random, Pattern, ProbDist, Sort, Stack, Unstack, Transpose, Subset, Recode, Standardize, CreateDOE, GagePlan, AttributePlan }
impl ToolKind {
    pub fn title(&self) -> &'static str {
        match self {
            Self::Calculator => "Calculator", Self::Random => "Random Data", Self::Pattern => "Patterned Data",
            Self::ProbDist => "Probability Distributions", Self::Sort => "Sort Worksheet", Self::Stack => "Stack Columns", Self::Standardize => "Standardize Columns",
            Self::Unstack => "Unstack Columns", Self::Transpose => "Transpose Columns", Self::Subset => "Subset Worksheet", Self::Recode => "Code / Recode Values",
            Self::CreateDOE => "Create 2-Level Factorial Design",
            Self::GagePlan => "Create Gage R&R Worksheet", Self::AttributePlan => "Create Attribute Agreement Worksheet",
        }
    }
    pub fn description(&self) -> &'static str {
        match self {
            Self::Calculator => "Compute a new column from an expression such as ln(Weight) / Hours^2.",
            Self::Random => "Fill a column with simulated random observations from statistical distributions.",
            Self::Pattern => "Generate sequences like 1,1,2,2,3,3 for factor levels or time indices.",
            Self::ProbDist => "Density, cumulative probability or inverse quantile for common distributions.",
            Self::Sort => "Reorder rows across the worksheet by the values of a column.",
            Self::Stack => "Stack several columns into one long column with a subscripts column.",
            Self::Unstack => "Split a column into separate columns for each group in a subscripts column.",
            Self::Transpose => "Flip rows and columns into a new worksheet.",
            Self::Subset => "Create a new worksheet keeping rows that satisfy a condition (e.g. Diameter > 10.0).",
            Self::Recode => "Map old text or numeric values to new values in a target column.",
            Self::CreateDOE => "Generate a Minitab 2^k full factorial DOE worksheet with replicates and center points.",
            Self::Standardize => "Convert columns to z-scores (subtract mean, divide by standard deviation).",
            Self::GagePlan => "Create a crossed study. Each operator measures every part in each trial.",
            Self::AttributePlan => "Create a rating worksheet. Each appraiser assesses every test item in each trial.",
        }
    }
}

pub enum Tool {
    Calc { target: String, expr: String, err: Option<String> },
    Random { target: String, dist: usize, n: usize, p1: f64, p2: f64, seed: String },
    Pattern { target: String, start: f64, end: f64, step: f64, each: usize, cycles: usize },
    Prob { dist: DistKind, params: Vec<f64>, mode: usize, xs: String, err: Option<String> },
    Sort { key: usize, desc: bool },
    Stack { cols: Vec<usize>, name: String, sub: String, err: Option<String> },
    Std { cols: Vec<usize>, err: Option<String> },
    Unstack { val: usize, sub: usize, prefix: String, err: Option<String> },
    Transpose { cols: Vec<usize>, name: String, err: Option<String> },
    Subset { expr: String, name: String, err: Option<String> },
    Recode { col: usize, map: String, target: String, err: Option<String> },
    Doe { factors: Vec<(String, f64, f64)>, reps: usize, center: usize, randomize: bool, err: Option<String> },
    /// `seed` 0 = automatic (a new random order each time).
    MsaPlan { attribute: bool, opts: crate::analysis::msa::PlanOpts, seed: u64, err: Option<String> },
}

const DOE_DEFAULTS: [&str; 7] = ["Temperature", "Pressure", "Speed", "Catalyst", "Time", "FeedRate", "Concentration"];

impl Tool {
    pub fn new(kind: ToolKind, ws: &Worksheet) -> Tool {
        match kind {
            ToolKind::Calculator => Tool::Calc { target: format!("C{}", ws.cols.len() + 1), expr: String::new(), err: None },
            ToolKind::Random => Tool::Random { target: format!("C{}", ws.cols.len() + 1), dist: 0, n: 100, p1: 0.0, p2: 1.0, seed: String::new() },
            ToolKind::Pattern => Tool::Pattern { target: format!("C{}", ws.cols.len() + 1), start: 1.0, end: 5.0, step: 1.0, each: 1, cycles: 1 },
            ToolKind::ProbDist => Tool::Prob { dist: DistKind::Normal, params: DistKind::Normal.params().iter().map(|p| p.1).collect(), mode: 1, xs: "0, 1, 1.96".into(), err: None },
            ToolKind::Sort => Tool::Sort { key: 0, desc: false },
            ToolKind::Stack => Tool::Stack { cols: vec![], name: "Stacked".into(), sub: "Subscripts".into(), err: None },
            ToolKind::Standardize => Tool::Std { cols: vec![], err: None },
            ToolKind::Unstack => Tool::Unstack { val: 2.min(ws.cols.len().saturating_sub(1)), sub: 0, prefix: String::new(), err: None },
            ToolKind::Transpose => Tool::Transpose { cols: vec![], name: format!("{} (Transposed)", ws.name), err: None },
            ToolKind::Subset => Tool::Subset { expr: String::new(), name: format!("{} (Subset)", ws.name), err: None },
            ToolKind::Recode => Tool::Recode { col: 0, map: String::new(), target: "Recoded".into(), err: None },
            ToolKind::CreateDOE => Tool::Doe { factors: DOE_DEFAULTS[..3].iter().map(|n| (n.to_string(), -1.0, 1.0)).collect(), reps: 1, center: 0, randomize: true, err: None },
            ToolKind::GagePlan | ToolKind::AttributePlan => {
                let attribute = kind == ToolKind::AttributePlan;
                Tool::MsaPlan { attribute, opts: crate::analysis::msa::PlanOpts::new(attribute), seed: 0, err: None }
            }
        }
    }
    pub fn kind(&self) -> ToolKind {
        match self {
            Tool::Calc { .. } => ToolKind::Calculator, Tool::Random { .. } => ToolKind::Random, Tool::Pattern { .. } => ToolKind::Pattern,
            Tool::Prob { .. } => ToolKind::ProbDist, Tool::Sort { .. } => ToolKind::Sort, Tool::Stack { .. } => ToolKind::Stack, Tool::Std { .. } => ToolKind::Standardize,
            Tool::Unstack { .. } => ToolKind::Unstack, Tool::Transpose { .. } => ToolKind::Transpose, Tool::Subset { .. } => ToolKind::Subset,
            Tool::Recode { .. } => ToolKind::Recode, Tool::Doe { .. } => ToolKind::CreateDOE,
            Tool::MsaPlan { attribute, .. } => if *attribute { ToolKind::AttributePlan } else { ToolKind::GagePlan },
        }
    }
}

fn set_column(ws: &mut Worksheet, name: &str, vals: Vec<Option<f64>>) { ws.set_column(name, Values::Num(vals)); }

fn col_multi(ui: &mut Ui, sel: &mut Vec<usize>, ws: &Worksheet, numeric: bool, pal: &Palette) {
    egui::Frame::new().fill(pal.bg).corner_radius(10).inner_margin(6).stroke(egui::Stroke::new(1.0, pal.border)).show(ui, |ui| {
        egui::ScrollArea::vertical().max_height(160.0).id_salt("tool_cols").show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            for (i, c) in ws.cols.iter().enumerate() {
                if numeric && !c.is_numeric() { continue; }
                let mut on = sel.contains(&i);
                if ui.checkbox(&mut on, &c.name).changed() { if on { sel.push(i) } else { sel.retain(|x| *x != i) } }
            }
        });
    });
}

fn header(ui: &mut Ui, t: &str, pal: &Palette) { ui.label(RichText::new(t).color(pal.muted)); ui.add_space(4.0); }

fn footer(ui: &mut Ui, run_label: &str, pal: &Palette) -> (bool, bool) {
    let (mut run, mut cancel) = (false, false);
    ui.add_space(8.0);
    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
        if ui.add(egui::Button::new(RichText::new(run_label).strong().color(egui::Color32::WHITE)).fill(pal.accent).min_size(egui::vec2(120.0, 32.0))).clicked() { run = true; }
        if ui.button("Close").clicked() { cancel = true; }
    });
    (run, cancel)
}

fn err_box(ui: &mut Ui, e: &Option<String>, pal: &Palette) {
    if let Some(e) = e {
        egui::Frame::new().fill(pal.danger.gamma_multiply(0.18)).corner_radius(8).inner_margin(8).show(ui, |ui| { ui.label(RichText::new(format!("⚠  {e}")).color(pal.danger)); });
    }
}

pub fn show(tool: &mut Tool, ctx: &egui::Context, project: &mut Project, sheet: usize, hist: &mut History, pal: &Palette, next_id: usize) -> ToolEvent {
    let mut ev = ToolEvent::None;
    let mut open = true;
    let kind = tool.kind();
    egui::Window::new(RichText::new(kind.title()).strong().size(16.0)).open(&mut open).collapsible(false).resizable(true).default_width(520.0)
        .anchor(egui::Align2::CENTER_CENTER, [0.0, -20.0]).show(ctx, |ui| {
        header(ui, kind.description(), pal);
        match tool {
            Tool::Calc { target, expr, err } => {
                ui.horizontal(|ui| { ui.label("Store result in column"); ui.add(egui::TextEdit::singleline(target).desired_width(180.0)); });
                ui.label("Expression");
                ui.add(egui::TextEdit::multiline(expr).desired_rows(3).desired_width(f32::INFINITY).font(egui::TextStyle::Monospace).hint_text("e.g.  (Weight - mean(Weight)) / sd(Weight)   or   if(Machine = \"Machine A\", 1, 0)"));
                ui.label(RichText::new("Columns").small().color(pal.muted));
                egui::ScrollArea::vertical().id_salt("calc_cols").max_height(96.0).show(ui, |ui| ui.horizontal_wrapped(|ui| {
                    for c in &project.sheets[sheet].cols {
                        if ui.add(egui::Button::new(&c.name).small().corner_radius(12)).clicked() {
                            if c.name.chars().all(|ch| ch.is_alphanumeric() || ch == '_') { expr.push_str(&c.name); } else { expr.push_str(&format!("'{}'", c.name)); }
                        }
                    }
                }));
                ui.label(RichText::new("Functions").small().color(pal.muted));
                ui.horizontal_wrapped(|ui| {
                    for f in calc::FUNCTIONS {
                        let ins = if f.ends_with(')') { f.to_string() } else { format!("{f}(") };
                        if ui.add(egui::Button::new(&ins).small().corner_radius(12)).clicked() { expr.push_str(&ins); }
                    }
                });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Calculate  ▸", pal);
                if run {
                    let ws = &project.sheets[sheet];
                    match calc::eval_column(expr, ws) {
                        Ok(v) if target.trim().is_empty() => { let _ = v; *err = Some("Enter a column name to store the result in.".into()); }
                        Ok(v) => { hist.push(project); set_column(&mut project.sheets[sheet], target, v); *err = None; ev = ToolEvent::Notice(format!("Stored result in “{}”", target.trim())); }
                        Err(e) => *err = Some(e),
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Random { target, dist, n, p1, p2, seed } => {
                let names = ["Normal", "Uniform", "Integer", "Exponential", "Weibull", "Lognormal", "Binomial", "Poisson", "Bernoulli"];
                ui.horizontal(|ui| {
                    ui.label("Distribution");
                    egui::ComboBox::from_id_salt("rd").selected_text(names[*dist]).show_ui(ui, |ui| {
                        for (i, nme) in names.iter().enumerate() {
                            if ui.selectable_value(dist, i, *nme).clicked() {
                                (*p1, *p2) = match i { 0 => (0.0, 1.0), 1 => (0.0, 1.0), 2 => (1.0, 6.0), 3 => (1.0, 0.0), 4 => (2.0, 100.0), 5 => (0.0, 0.5), 6 => (10.0, 0.5), 7 => (4.0, 0.0), _ => (0.5, 0.0) };
                            }
                        }
                    });
                });
                let (l1, l2) = match *dist { 0 => ("Mean", "Std dev"), 1 => ("Lower", "Upper"), 2 => ("Minimum", "Maximum"), 3 => ("Mean", ""), 4 => ("Shape (β)", "Scale (η)"), 5 => ("Log-mean (μ)", "Log-sd (σ)"), 6 => ("Trials", "Event probability"), 7 => ("Mean", ""), _ => ("Event probability", "") };
                ui.horizontal(|ui| {
                    ui.label(l1); ui.add(egui::DragValue::new(p1).speed(0.05));
                    if !l2.is_empty() { ui.label(l2); ui.add(egui::DragValue::new(p2).speed(0.05)); }
                });
                ui.horizontal(|ui| {
                    ui.label("Rows"); ui.add(egui::DragValue::new(n).range(1..=1_000_000));
                    ui.label("Seed (optional)"); ui.add(egui::TextEdit::singleline(seed).desired_width(90.0));
                });
                ui.horizontal(|ui| { ui.label("Store in column"); ui.add(egui::TextEdit::singleline(target).desired_width(180.0)); });
                let (run, cancel) = footer(ui, "Generate  ▸", pal);
                if run && *dist == 4 && (*p1 <= 0.0 || *p2 <= 0.0) {
                    ev = ToolEvent::Notice("Invalid parameters: Weibull shape and scale must be positive.".into());
                } else if run {
                    let mut r = match seed.trim().parse::<u64>() { Ok(s) => Rng::new(s), Err(_) => Rng::from_time() };
                    let vals: Vec<Option<f64>> = (0..*n).map(|_| Some(match *dist {
                        0 => *p1 + *p2 * r.normal(), 1 => *p1 + (*p2 - *p1) * r.uniform(), 2 => (*p1 + ((*p2 - *p1 + 1.0) * r.uniform()).floor()).min(*p2),
                        3 => r.exponential(*p1), 4 => *p2 * (-r.uniform().ln()).powf(1.0 / *p1), 5 => (*p1 + *p2 * r.normal()).exp(),
                        6 => r.binomial(*p1 as u64, *p2), 7 => r.poisson(*p1), _ => if r.uniform() < *p1 { 1.0 } else { 0.0 },
                    })).map(|v| v.map(|x| if *dist <= 5 && *dist != 2 { (x * 1e6).round() / 1e6 } else { x })).collect();
                    hist.push(project);
                    set_column(&mut project.sheets[sheet], target, vals);
                    ev = ToolEvent::Notice(format!("Generated {} values in “{}”", n, target.trim()));
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Pattern { target, start, end, step, each, cycles } => {
                ui.horizontal(|ui| {
                    ui.label("From"); ui.add(egui::DragValue::new(start).speed(0.1));
                    ui.label("To"); ui.add(egui::DragValue::new(end).speed(0.1));
                    ui.label("In steps of"); ui.add(egui::DragValue::new(step).speed(0.1));
                });
                ui.horizontal(|ui| {
                    ui.label("Repeat each value"); ui.add(egui::DragValue::new(each).range(1..=1000));
                    ui.label("times; repeat whole sequence"); ui.add(egui::DragValue::new(cycles).range(1..=1000)); ui.label("times");
                });
                ui.horizontal(|ui| { ui.label("Store in column"); ui.add(egui::TextEdit::singleline(target).desired_width(180.0)); });
                let (run, cancel) = footer(ui, "Generate  ▸", pal);
                if run {
                    if *step == 0.0 { ev = ToolEvent::Notice("Step cannot be zero.".into()); } else {
                        let mut seq = vec![]; let mut x = *start;
                        while (*step > 0.0 && x <= *end + 1e-9) || (*step < 0.0 && x >= *end - 1e-9) { seq.push(x); x += *step; if seq.len() > 200000 { break; } }
                        let mut out = vec![];
                        for _ in 0..*cycles { for v in &seq { for _ in 0..*each { out.push(Some((v * 1e9).round() / 1e9)); } } }
                        let n = out.len();
                        hist.push(project);
                        set_column(&mut project.sheets[sheet], target, out);
                        ev = ToolEvent::Notice(format!("Generated {n} values in “{}”", target.trim()));
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Prob { dist, params, mode, xs, err } => {
                ui.horizontal(|ui| {
                    ui.label("Distribution");
                    egui::ComboBox::from_id_salt("pdist").selected_text(dist.name()).show_ui(ui, |ui| {
                        for d in DistKind::ALL { if ui.selectable_value(dist, d, d.name()).clicked() { *params = d.params().iter().map(|p| p.1).collect(); } }
                    });
                });
                ui.horizontal_wrapped(|ui| { for (i, (nme, _)) in dist.params().iter().enumerate() { ui.label(*nme); ui.add(egui::DragValue::new(&mut params[i]).speed(0.05)); } });
                ui.horizontal(|ui| {
                    ui.radio_value(mode, 0, if dist.is_discrete() { "Probability P(X = x)" } else { "Density f(x)" });
                    ui.radio_value(mode, 1, "Cumulative P(X ≤ x)");
                    ui.radio_value(mode, 2, "Inverse (x from probability)");
                });
                ui.horizontal(|ui| { ui.label(if *mode == 2 { "Probabilities" } else { "Values of x" }); ui.add(egui::TextEdit::singleline(xs).desired_width(f32::INFINITY).hint_text("comma-separated")); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Compute  ▸", pal);
                if run {
                    let vals: Vec<f64> = xs.split(|c| c == ',' || c == ' ').filter(|s| !s.is_empty()).filter_map(|s| s.parse().ok()).collect();
                    if vals.is_empty() { *err = Some("Enter at least one number.".into()); }
                    else if *mode == 2 && vals.iter().any(|v| *v <= 0.0 || *v >= 1.0) { *err = Some("Probabilities must be strictly between 0 and 1.".into()); }
                    else {
                        *err = None;
                        let pn: Vec<String> = dist.params().iter().zip(params.iter()).map(|((n, _), v)| format!("{n} = {}", fmt_num(*v))).collect();
                        let rows: Vec<Vec<String>> = vals.iter().map(|&x| {
                            let r = match *mode { 0 => dist.pdf(params, x), 1 => dist.cdf(params, x), _ => dist.inv(params, x) };
                            vec![fmt_num(x), format!("{:.6}", r)]
                        }).collect();
                        let (lo, hi) = dist.plot_range(params);
                        let mut blocks = vec![
                            Block::Heading(format!("{} Distribution", dist.name())),
                            Block::Note(pn.join(",  ")),
                            table(&[match *mode { 2 => "P(X ≤ x)", _ => "x" }, match *mode { 0 => if dist.is_discrete() { "P(X = x)" } else { "f(x)" }, 1 => "P(X ≤ x)", _ => "x" }], rows),
                        ];
                        let mut sp = PlotSpec::new(&format!("{} distribution", dist.name()), "x", if dist.is_discrete() { "Probability" } else { "Density" });
                        if dist.is_discrete() {
                            let bars = (lo as i64..=hi as i64).map(|k| (k as f64, dist.pdf(params, k as f64), 0.8)).collect();
                            sp.items.push(Item::Bars { name: "pmf".into(), bars, tone: Tone::Series(0) });
                        } else {
                            let pts: Vec<[f64; 2]> = (0..=240).map(|i| { let x = lo + (hi - lo) * i as f64 / 240.0; [x, dist.pdf(params, x)] }).filter(|p| p[1].is_finite()).collect();
                            sp.items.push(Item::Line { name: "pdf".into(), pts, tone: Tone::Series(0), dashed: false, width: 2.5 });
                        }
                        for &x in &vals { if *mode != 2 { sp.items.push(Item::VLine { name: format!("x = {}", fmt_num(x)), x, tone: Tone::Danger, dashed: true }); } else { let xv = dist.inv(params, x); sp.items.push(Item::VLine { name: format!("x = {}", fmt_num(xv)), x: xv, tone: Tone::Danger, dashed: true }); } }
                        sp.legend = true;
                        blocks.push(Block::Plot(sp));
                        ev = ToolEvent::Output(OutputEntry { id: next_id, title: format!("Probability Distribution: {}", dist.name()), subtitle: String::new(), blocks });
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Sort { key, desc } => {
                let ws = &project.sheets[sheet];
                *key = (*key).min(ws.cols.len().saturating_sub(1));
                ui.horizontal(|ui| {
                    ui.label("Sort by");
                    egui::ComboBox::from_id_salt("sk").selected_text(ws.cols.get(*key).map(|c| c.name.clone()).unwrap_or_default()).show_ui(ui, |ui| {
                        for (i, c) in ws.cols.iter().enumerate() { ui.selectable_value(key, i, &c.name); }
                    });
                    ui.radio_value(desc, false, "Ascending"); ui.radio_value(desc, true, "Descending");
                });
                let (run, cancel) = footer(ui, "Sort  ▸", pal);
                if run && !ws.cols.is_empty() {
                    hist.push(project);
                    project.sheets[sheet].sort_by(*key, *desc, &[]);
                    ev = ToolEvent::Notice("Worksheet sorted".into());
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Stack { cols, name, sub, err } => {
                ui.label("Columns to stack");
                col_multi(ui, cols, &project.sheets[sheet], false, pal);
                ui.horizontal(|ui| { ui.label("Stacked data column"); ui.add(egui::TextEdit::singleline(name).desired_width(140.0)); ui.label("Subscripts column"); ui.add(egui::TextEdit::singleline(sub).desired_width(140.0)); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Stack  ▸", pal);
                if run {
                    if cols.len() < 2 { *err = Some("Select at least two columns.".into()); } else {
                        let ws = &project.sheets[sheet];
                        let n = ws.used_rows();
                        let numeric = cols.iter().all(|&c| ws.cols[c].is_numeric());
                        let mut vals_n: Vec<Option<f64>> = vec![]; let mut vals_t: Vec<String> = vec![]; let mut subs: Vec<String> = vec![];
                        for &c in cols.iter() { for r in 0..n { if ws.cols[c].is_blank(r) { continue; } if numeric { vals_n.push(ws.num_opt(c)[r]); } else { vals_t.push(ws.cols[c].display(r)); } subs.push(ws.cols[c].name.clone()); } }
                        hist.push(project);
                        let ws = &mut project.sheets[sheet];
                        if numeric { set_text_or_num(ws, name, Values::Num(vals_n)); } else { set_text_or_num(ws, name, Values::Text(vals_t)); }
                        set_text_or_num(ws, sub, Values::Text(subs));
                        *err = None;
                        ev = ToolEvent::Notice("Columns stacked".into());
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Unstack { val, sub, prefix, err } => {
                let ws = &project.sheets[sheet];
                let names: Vec<String> = ws.cols.iter().map(|c| c.name.clone()).collect();
                *val = (*val).min(names.len().saturating_sub(1)); *sub = (*sub).min(names.len().saturating_sub(1));
                ui.horizontal(|ui| {
                    ui.label("Unstack data in:");
                    egui::ComboBox::from_id_salt("uv").selected_text(names.get(*val).cloned().unwrap_or_default()).show_ui(ui, |ui| { for (i, n) in names.iter().enumerate() { ui.selectable_value(val, i, n); } });
                    ui.label("Using subscripts in:");
                    egui::ComboBox::from_id_salt("us").selected_text(names.get(*sub).cloned().unwrap_or_default()).show_ui(ui, |ui| { for (i, n) in names.iter().enumerate() { ui.selectable_value(sub, i, n); } });
                });
                ui.horizontal(|ui| { ui.label("Column prefix (optional):"); ui.add(egui::TextEdit::singleline(prefix).desired_width(180.0).hint_text("Optional column name prefix")); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Unstack  ▸", pal);
                if run {
                    if val == sub { *err = Some("Data column and subscripts column must be different.".into()); } else {
                        let mut trial = project.sheets[sheet].clone();
                        let created = trial.unstack_by(*val, *sub, prefix);
                        if created.is_empty() { *err = Some("No non-empty group levels found in the subscripts column.".into()); } else {
                            hist.push(project);
                            project.sheets[sheet] = trial;
                            *err = None;
                            ev = ToolEvent::Notice(format!("Unstacked into {} column(s): {}", created.len(), created.iter().take(4).cloned().collect::<Vec<_>>().join(", ")));
                        }
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Transpose { cols, name, err } => {
                ui.label("Columns to transpose (leave all unchecked to transpose every column):");
                col_multi(ui, cols, &project.sheets[sheet], false, pal);
                ui.horizontal(|ui| { ui.label("New worksheet name:"); ui.add(egui::TextEdit::singleline(name).desired_width(240.0)); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Transpose  ▸", pal);
                if run {
                    let ws = &project.sheets[sheet];
                    if ws.used_rows() == 0 { *err = Some("This worksheet has no data rows to transpose.".into()); } else {
                        let nm = if name.trim().is_empty() { format!("{} (Transposed)", ws.name) } else { name.trim().to_string() };
                        let new_ws = ws.transpose_sheet(cols, &nm);
                        hist.push(project);
                        project.sheets.push(new_ws);
                        ev = ToolEvent::NewSheet(format!("Created transposed worksheet “{nm}”"));
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Subset { expr, name, err } => {
                ui.label("Condition expression (rows with a non-zero / true result are kept):");
                ui.add(egui::TextEdit::singleline(expr).desired_width(f32::INFINITY).font(egui::TextStyle::Monospace).hint_text("e.g.  Diameter > 10.0   or   Weight >= mean(Weight) and Machine = \"Machine A\""));
                ui.horizontal(|ui| { ui.label("New worksheet name:"); ui.add(egui::TextEdit::singleline(name).desired_width(240.0)); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Create Subset  ▸", pal);
                if run {
                    let ws = &project.sheets[sheet];
                    if expr.trim().is_empty() { *err = Some("Enter a filter condition such as Diameter > 10.0.".into()); } else {
                        match calc::eval_mask(expr, ws) {
                            Err(e) => *err = Some(e),
                            Ok(mask) if !mask.iter().any(|b| *b) => *err = Some("No rows matched that condition.".into()),
                            Ok(mask) => {
                                let nm = if name.trim().is_empty() { format!("{} (Subset)", ws.name) } else { name.trim().to_string() };
                                let kept = mask.iter().filter(|b| **b).count();
                                let new_ws = ws.subset_sheet(&mask, &nm);
                                hist.push(project);
                                project.sheets.push(new_ws);
                                ev = ToolEvent::NewSheet(format!("Created subset “{nm}” with {kept} matching row(s)"));
                            }
                        }
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Recode { col, map, target, err } => {
                let ws = &project.sheets[sheet];
                *col = (*col).min(ws.cols.len().saturating_sub(1));
                ui.horizontal(|ui| {
                    ui.label("Source column:");
                    egui::ComboBox::from_id_salt("rcc").selected_text(ws.cols.get(*col).map(|c| c.name.clone()).unwrap_or_default()).show_ui(ui, |ui| { for (i, c) in ws.cols.iter().enumerate() { ui.selectable_value(col, i, &c.name); } });
                });
                ui.label("Mappings (one per line:  old_value = new_value)");
                ui.add(egui::TextEdit::multiline(map).desired_rows(4).desired_width(f32::INFINITY).hint_text("Machine A = Line 1\nMachine B = Line 2\nMachine C = Line 3"));
                ui.horizontal(|ui| { ui.label("Store result in column"); ui.add(egui::TextEdit::singleline(target).desired_width(185.0)); });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Recode  ▸", pal);
                if run && !ws.cols.is_empty() {
                    let pairs: Vec<(String, String)> = map.lines().filter_map(|l| l.split_once('=')).map(|(k, v)| (k.trim().to_string(), v.trim().to_string())).collect();
                    if pairs.is_empty() { *err = Some("Enter at least one mapping line using 'old = new'.".into()); } else {
                        let c = &ws.cols[*col];
                        let out: Vec<String> = (0..ws.used_rows()).map(|r| { let cur = c.display(r); pairs.iter().rev().find(|(k, _)| *k == cur).map(|(_, v)| v.clone()).unwrap_or(cur) }).collect();
                        let numeric = out.iter().any(|s| !s.is_empty()) && out.iter().filter(|s| !s.is_empty()).all(|s| parse_number(s).is_some());
                        let vals = if numeric { Values::Num(out.iter().map(|s| parse_number(s)).collect()) } else { Values::Text(out) };
                        hist.push(project);
                        project.sheets[sheet].set_column(target, vals);
                        *err = None;
                        ev = ToolEvent::Notice(format!("Recoded {} value(s) into “{}”", pairs.len(), target.trim()));
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Doe { factors, reps, center, randomize, err } => {
                let mut k = factors.len();
                ui.horizontal(|ui| {
                    ui.label("Number of factors (2–6):"); ui.add(egui::DragValue::new(&mut k).range(2..=6));
                    ui.label("Replicates:"); ui.add(egui::DragValue::new(reps).range(1..=20));
                    ui.label("Center points:"); ui.add(egui::DragValue::new(center).range(0..=20));
                });
                while factors.len() < k { factors.push((DOE_DEFAULTS[factors.len()].to_string(), -1.0, 1.0)); }
                factors.truncate(k);
                ui.checkbox(randomize, "Randomize run order");
                egui::Grid::new("doe_f").num_columns(6).spacing([8.0, 6.0]).show(ui, |ui| {
                    for (i, (nm, lo, hi)) in factors.iter_mut().enumerate() {
                        ui.label(format!("Factor {}:", (b'A' + i as u8) as char));
                        ui.add(egui::TextEdit::singleline(nm).desired_width(140.0));
                        ui.label("Low:"); ui.add(egui::DragValue::new(lo).speed(0.1));
                        ui.label("High:"); ui.add(egui::DragValue::new(hi).speed(0.1));
                        ui.end_row();
                    }
                });
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Create Design  ▸", pal);
                if run {
                    let mut seen = std::collections::HashSet::new();
                    *err = None;
                    for (nm, lo, hi) in factors.iter() {
                        let n = nm.trim();
                        if n.is_empty() { *err = Some("Every factor must have a name.".into()); break; }
                        if !seen.insert(n.to_lowercase()) { *err = Some(format!("Duplicate factor name “{n}”.")); break; }
                        if lo == hi { *err = Some(format!("Low and High levels for “{n}” must be different.")); break; }
                    }
                    if err.is_none() {
                        let f: Vec<(String, f64, f64)> = factors.iter().map(|(n, l, h)| (n.trim().to_string(), *l, *h)).collect();
                        let seed = if *randomize { crate::rng::Rng::from_time().next_u64() } else { 42 };
                        match crate::data::make_factorial_2level(&f, *reps, *center, *randomize, seed, &format!("DOE 2^{} Factorial", f.len())) {
                            Ok(ws) => {
                                let runs = ws.used_rows();
                                hist.push(project);
                                project.sheets.push(ws);
                                ev = ToolEvent::NewSheet(format!("Created {runs}-run 2^{} factorial design — enter measurements in “Response”", f.len()));
                            }
                            Err(e) => *err = Some(e),
                        }
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::MsaPlan { attribute, opts, seed, err } => {
                use crate::analysis::msa::{plan, RunOrder};
                let attr = *attribute;
                egui::Grid::new("msa_plan").num_columns(2).spacing([10.0, 6.0]).show(ui, |ui| {
                    ui.label("Worksheet name"); ui.add(egui::TextEdit::singleline(&mut opts.name).desired_width(280.0).hint_text(if attr { "Attribute Agreement" } else { "Gage R&R" })); ui.end_row();
                    ui.label(if attr { "Test items" } else { "Parts" }); ui.add(egui::DragValue::new(&mut opts.items).range(2..=10000)); ui.end_row();
                    ui.label(if attr { "Appraisers" } else { "Operators" }); ui.add(egui::DragValue::new(&mut opts.people).range(if attr { 1 } else { 2 }..=100)); ui.end_row();
                    ui.label("Trials per person"); ui.add(egui::DragValue::new(&mut opts.trials).range(if attr { 1 } else { 2 }..=100)); ui.end_row();
                    ui.label("Names"); ui.add(egui::TextEdit::singleline(&mut opts.names).desired_width(280.0).hint_text("Optional, comma-separated · defaults to 1, 2, 3, …")); ui.end_row();
                    ui.label(if attr { "Item IDs" } else { "Part IDs" }); ui.add(egui::TextEdit::singleline(&mut opts.ids).desired_width(280.0).hint_text("Optional, comma-separated · defaults to 1, 2, 3, …")); ui.end_row();
                    if attr { ui.label("Known standards"); ui.add(egui::TextEdit::singleline(&mut opts.standards).desired_width(280.0).hint_text("Optional, one per item in ID order, e.g. Pass, Fail, Pass")); ui.end_row(); }
                    ui.label("Run order");
                    egui::ComboBox::from_id_salt("msa_order").selected_text(opts.order.label()).width(280.0).show_ui(ui, |ui| {
                        for o in RunOrder::ALL { ui.selectable_value(&mut opts.order, o, o.label()); }
                    });
                    ui.end_row();
                    ui.label("Random seed");
                    ui.add_enabled(opts.order != RunOrder::Fixed, egui::DragValue::new(seed).range(0..=2147483647).custom_formatter(|v, _| if v == 0.0 { "Automatic".into() } else { format!("{v}") }));
                    ui.end_row();
                });
                ui.add_enabled(opts.order == RunOrder::Within, egui::Checkbox::new(&mut opts.shuffle_people, "Randomize person sequence within each trial"));
                ui.checkbox(&mut opts.std_order, "Store standard run order");
                ui.label(RichText::new(format!("{} runs in a new worksheet", fmt_num((opts.items * opts.people * opts.trials) as f64))).strong());
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Create Worksheet  ▸", pal);
                if run {
                    opts.seed = if *seed == 0 { None } else { Some(*seed) };
                    match plan(attr, opts) {
                        Ok((title, blocks, mut ws)) => {
                            let taken: Vec<String> = project.sheets.iter().map(|s| s.name.to_lowercase()).collect();
                            let base = ws.name.clone();
                            let mut k = 2;
                            while taken.contains(&ws.name.to_lowercase()) { ws.name = format!("{base} {k}"); k += 1; }
                            let msg = format!("Created “{}” — {}", ws.name, if attr { "enter ratings in Results" } else { "enter readings in Measurements" });
                            let entry = OutputEntry { id: next_id, title, subtitle: format!("Worksheet: {}", ws.name), blocks };
                            hist.push(project);
                            project.sheets.push(ws);
                            *err = None;
                            ev = ToolEvent::SheetWithOutput(entry, msg);
                        }
                        Err(e) => *err = Some(e),
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
            Tool::Std { cols, err } => {
                ui.label("Columns to standardize");
                col_multi(ui, cols, &project.sheets[sheet], true, pal);
                err_box(ui, err, pal);
                let (run, cancel) = footer(ui, "Standardize  ▸", pal);
                if run {
                    if cols.is_empty() { *err = Some("Select at least one column.".into()); } else {
                        hist.push(project);
                        for &c in cols.iter() {
                            let ws = &mut project.sheets[sheet];
                            let x = ws.nums(c);
                            let (m, s) = (basic::mean(&x), basic::sd(&x));
                            let v: Vec<Option<f64>> = ws.num_opt(c).into_iter().map(|o| o.map(|v| (v - m) / s)).collect();
                            let nm = format!("Z_{}", ws.cols[c].name);
                            set_column(ws, &nm, v);
                        }
                        *err = None;
                        ev = ToolEvent::Notice("Standardized columns added".into());
                    }
                }
                if cancel { ev = ToolEvent::Close; }
            }
        }
    });
    if !open { ev = ToolEvent::Close; }
    ev
}

fn set_text_or_num(ws: &mut Worksheet, name: &str, v: Values) {
    let len = match &v { Values::Num(x) => x.len(), Values::Text(x) => x.len() };
    if len + 3 > ws.rows { ws.ensure_rows(len + 20); }
    let rows = ws.rows;
    let mut v = v;
    match &mut v { Values::Num(x) => x.resize(rows, None), Values::Text(x) => x.resize(rows, String::new()) }
    match ws.find(name) { Some(i) => ws.cols[i].values = v, None => { ws.cols.push(crate::data::Column { name: name.trim().to_string(), values: v }); } }
}
