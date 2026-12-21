//! Generic analysis dialog: column picker + per-analysis options.
use crate::analysis::*;
use crate::data::Worksheet;
use crate::theme::Palette;
use egui::{Align, Layout, RichText, Ui};

pub struct AnalysisDialog {
    pub kind: Kind,
    pub p: Params,
    pub active: usize,
    pub error: Option<String>,
    /// True while the graph-type gallery (Simple / With Groups / …) is showing.
    pub gallery: bool,
}

pub enum DialogResult { None, Cancel, Run }

fn get(p: &Params, w: char) -> Vec<usize> {
    match w { 'a' => p.a.clone(), 'b' => p.b.clone(), 'c' => p.c.into_iter().collect(), _ => p.d.into_iter().collect() }
}
fn add(p: &mut Params, w: char, idx: usize, multi: bool) {
    match w {
        'a' => { if multi { if !p.a.contains(&idx) { p.a.push(idx) } } else { p.a = vec![idx] } }
        'b' => { if multi { if !p.b.contains(&idx) { p.b.push(idx) } } else { p.b = vec![idx] } }
        'c' => p.c = Some(idx),
        _ => p.d = Some(idx),
    }
}
fn remove(p: &mut Params, w: char, idx: usize) {
    match w { 'a' => p.a.retain(|x| *x != idx), 'b' => p.b.retain(|x| *x != idx), 'c' => p.c = None, _ => p.d = None }
}

impl AnalysisDialog {
    pub fn new(kind: Kind, saved: Option<Params>, ws: &Worksheet) -> Self {
        let fresh = saved.is_none();
        let mut p = saved.unwrap_or_else(|| Params::new(kind));
        if fresh { prefill_msa(kind, &mut p, ws); }
        let n = ws.cols.len();
        p.a.retain(|&i| i < n); p.b.retain(|&i| i < n);
        if p.c.map_or(false, |i| i >= n) { p.c = None; }
        if p.d.map_or(false, |i| i >= n) { p.d = None; }
        if p.trial_col.map_or(false, |i| i >= n) { p.trial_col = None; }
        p.variant = p.variant.min(kind.variants().len().saturating_sub(1));
        AnalysisDialog { kind, p, active: 0, error: None, gallery: !kind.variants().is_empty() }
    }


    /// Minitab-style “pick a graph” gallery shown before the column dialog.
    fn show_gallery(&mut self, ctx: &egui::Context, pal: &Palette) -> DialogResult {
        let mut result = DialogResult::None;
        let mut open = true;
        let kind = self.kind;
        let variants = kind.variants();
        egui::Window::new(RichText::new(kind.title()).strong().size(16.0))
            .open(&mut open)
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, [0.0, -20.0])
            .show(ctx, |ui| {
                ui.label(RichText::new("Choose a graph type").color(pal.muted));
                ui.add_space(6.0);
                let per_row = 3;
                for row in variants.chunks(per_row).enumerate() {
                    ui.horizontal(|ui| {
                        for (k, (name, desc)) in row.1.iter().enumerate() {
                            let idx = row.0 * per_row + k;
                            let sel = idx == self.p.variant;
                            let size = egui::vec2(172.0, 132.0);
                            let (rect, resp) = ui.allocate_exact_size(size, egui::Sense::click());
                            let hot = resp.hovered();
                            let painter = ui.painter_at(rect);
                            painter.rect(rect, 10, if sel { pal.accent_soft } else if hot { pal.card_alt } else { pal.bg },
                                egui::Stroke::new(if sel || hot { 1.6 } else { 1.0 }, if sel || hot { pal.accent } else { pal.border }), egui::StrokeKind::Inside);
                            thumb(&painter, egui::Rect::from_min_max(rect.min + egui::vec2(12.0, 10.0), rect.max - egui::vec2(12.0, 38.0)), kind, idx, pal);
                            painter.text(egui::pos2(rect.center().x, rect.bottom() - 22.0), egui::Align2::CENTER_CENTER, *name, egui::FontId::proportional(13.0), pal.text);
                            let tip = resp.on_hover_text(*desc);
                            if tip.clicked() { self.p.variant = idx; self.gallery = false; self.error = None; self.active = 0; }
                        }
                    });
                    ui.add_space(4.0);
                }
                ui.add_space(4.0);
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui.button("Cancel").clicked() { result = DialogResult::Cancel; }
                });
            });
        if !open { result = DialogResult::Cancel; }
        result
    }

    pub fn show(&mut self, ctx: &egui::Context, ws: &Worksheet, pal: &Palette) -> DialogResult {
        let mut result = DialogResult::None;
        let mut open = true;
        let kind = self.kind;
        if self.gallery { return self.show_gallery(ctx, pal); }
        let variants = kind.variants();
        let heading = if variants.is_empty() { kind.title().to_string() } else { format!("{} — {}", kind.title(), variants[self.p.variant.min(variants.len() - 1)].0) };
        egui::Window::new(RichText::new(heading).strong().size(16.0))
            .open(&mut open)
            .collapsible(false)
            .resizable(true)
            .default_width(760.0)
            .anchor(egui::Align2::CENTER_CENTER, [0.0, -20.0])
            .show(ctx, |ui| {
                ui.label(RichText::new(kind.description()).color(pal.muted));
                ui.add_space(6.0);
                let slots = kind.slots(&self.p);
                if self.active >= slots.len() { self.active = 0; }
                if !slots.is_empty() {
                    ui.columns(2, |cols| {
                        // ---------- left: columns list ----------
                        let ui = &mut cols[0];
                        ui.label(RichText::new(format!("Columns in “{}”", ws.name)).strong());
                        egui::Frame::new().fill(pal.bg).corner_radius(10).inner_margin(6).stroke(egui::Stroke::new(1.0, pal.border)).show(ui, |ui| {
                            egui::ScrollArea::vertical().max_height(230.0).min_scrolled_height(230.0).id_salt("collist").show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                if ws.cols.is_empty() { ui.label("This worksheet has no columns."); }
                                for (i, col) in ws.cols.iter().enumerate() {
                                    let ok = !slots[self.active].numeric || col.is_numeric();
                                    let taken = get(&self.p, slots[self.active].which).contains(&i);
                                    let label = format!("{}  {}   {}", if col.is_numeric() { "123" } else { "abc" }, col.name, if taken { "✓" } else { "" });
                                    let r = ui.add_enabled(ok, egui::Button::selectable(taken, label).min_size(egui::vec2(ui.available_width(), 24.0)));
                                    if r.clicked() {
                                        let s = &slots[self.active];
                                        if taken { remove(&mut self.p, s.which, i); } else {
                                            add(&mut self.p, s.which, i, s.multi);
                                            if !s.multi && self.active + 1 < slots.len() { self.active += 1; }
                                        }
                                    }
                                    if !ok { r.on_disabled_hover_text("This box needs a numeric column"); }
                                }
                            });
                        });
                        // ---------- right: slots ----------
                        let ui = &mut cols[1];
                        for (si, s) in slots.iter().enumerate() {
                            let active = si == self.active;
                            let frame = egui::Frame::new().fill(if active { pal.accent_soft } else { pal.card_alt }).corner_radius(10).inner_margin(8)
                                .stroke(egui::Stroke::new(if active { 1.5 } else { 1.0 }, if active { pal.accent } else { pal.border }));
                            let resp = frame.show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(s.label).small().strong().color(if active { pal.accent } else { pal.muted }));
                                let sel = get(&self.p, s.which);
                                if sel.is_empty() { ui.label(RichText::new("click columns on the left").italics().color(pal.muted)); }
                                ui.horizontal_wrapped(|ui| {
                                    for idx in sel {
                                        let nm = ws.cols.get(idx).map(|c| c.name.clone()).unwrap_or_default();
                                        if ui.add(egui::Button::new(format!("{nm}  ✕")).small().corner_radius(12)).clicked() { remove(&mut self.p, s.which, idx); }
                                    }
                                });
                            });
                            if resp.response.interact(egui::Sense::click()).clicked() { self.active = si; }
                            ui.add_space(2.0);
                        }
                    });
                    ui.add_space(6.0);
                }
                ui.separator();
                egui::CollapsingHeader::new(RichText::new("Options").strong()).default_open(true).show(ui, |ui| {
                    options(ui, kind, &mut self.p, pal);
                    if kind == Kind::AttributeAgreement { attribute_options(ui, ws, &mut self.p, pal); }
                    if !kind.variants().is_empty() { reference_options(ui, kind, ws, &mut self.p); }
                });
                if let Some(e) = &self.error {
                    ui.add_space(4.0);
                    egui::Frame::new().fill(pal.danger.gamma_multiply(0.18)).corner_radius(8).inner_margin(8).show(ui, |ui| {
                        ui.label(RichText::new(format!("⚠  {e}")).color(pal.danger));
                    });
                }
                ui.add_space(8.0);
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    let run_label = if kind.variants().is_empty() { "Run analysis  ▸" } else { "Create graph  ▸" };
                    if ui.add(egui::Button::new(RichText::new(run_label).strong().color(egui::Color32::WHITE)).fill(pal.accent).min_size(egui::vec2(140.0, 32.0))).clicked() {
                        if kind == Kind::AttributeAgreement && msa::good_choices(ws, &self.p).len() == 2 && self.p.good_value.is_empty() {
                            self.error = Some("Select the value of good or acceptable items before running the analysis.".into());
                        } else { result = DialogResult::Run; }
                    }
                    if ui.button("Cancel").clicked() { result = DialogResult::Cancel; }
                    if !kind.variants().is_empty() && ui.button("◂  Graph type").clicked() { self.gallery = true; }
                });
            });
        if !open { result = DialogResult::Cancel; }
        result
    }
}

/// Tiny schematic preview of a graph variant, drawn with the painter.
fn thumb(pt: &egui::Painter, r: egui::Rect, kind: Kind, v: usize, pal: &Palette) {
    use egui::{pos2, Stroke};
    let ax = Stroke::new(1.0, pal.muted);
    pt.line_segment([r.left_bottom(), r.right_bottom()], ax);
    pt.line_segment([r.left_bottom(), r.left_top()], ax);
    let at = |fx: f32, fy: f32| pos2(r.left() + fx * r.width(), r.bottom() - fy * r.height());
    let col = |i: usize| pal.series[i % 8];
    let dot = |fx: f32, fy: f32, i: usize| pt.circle_filled(at(fx, fy), 3.0, col(i));
    let seg = |a: (f32, f32), b: (f32, f32), i: usize, w: f32| pt.line_segment([at(a.0, a.1), at(b.0, b.1)], Stroke::new(w, col(i)));
    let poly = |p: &[(f32, f32)], i: usize, w: f32| { for k in 1..p.len() { seg(p[k - 1], p[k], i, w); } };
    let rect = |x0: f32, x1: f32, y0: f32, y1: f32, i: usize, fill: bool| {
        let rr = egui::Rect::from_two_pos(at(x0, y0), at(x1, y1));
        if fill { pt.rect_filled(rr, 1.0, col(i).gamma_multiply(0.7)); }
        pt.rect_stroke(rr, 1.0, Stroke::new(1.4, col(i)), egui::StrokeKind::Inside);
    };
    match kind {
        Kind::Scatter => {
            let a = [(0.1, 0.2), (0.2, 0.35), (0.3, 0.3), (0.4, 0.5), (0.5, 0.55), (0.6, 0.62), (0.7, 0.78), (0.85, 0.85)];
            let b = [(0.12, 0.45), (0.25, 0.6), (0.38, 0.72), (0.5, 0.85), (0.62, 0.9), (0.75, 0.95)];
            let grouped = matches!(v, 1 | 3 | 5);
            for (i, (x, y)) in a.iter().enumerate() { dot(*x, *y, 0); let _ = i; }
            if grouped { for (x, y) in b { dot(x, y, 1); } }
            if matches!(v, 2 | 3) { seg((0.05, 0.15), (0.9, 0.88), 0, 1.6); if grouped { seg((0.1, 0.5), (0.8, 0.97), 1, 1.6); } }
            if matches!(v, 4 | 5) { poly(&a.to_vec(), 0, 1.4); if grouped { poly(&b.to_vec(), 1, 1.4); } }
        }
        Kind::Histogram => {
            let h = [0.2, 0.45, 0.8, 0.6, 0.3];
            let grouped = v >= 2;
            for (i, y) in h.iter().enumerate() {
                let x0 = 0.05 + i as f32 * 0.18;
                if grouped { rect(x0, x0 + 0.18, 0.0, *y, 0, false); rect(x0 + 0.06, x0 + 0.24, 0.0, y * 0.7, 1, false); } else { rect(x0, x0 + 0.18, 0.0, *y, 0, true); }
            }
            if v == 1 || v == 3 { let c: Vec<(f32, f32)> = (0..=20).map(|k| { let x = k as f32 / 20.0; (0.05 + x * 0.9, 0.12 + 0.75 * (-((x - 0.5) * 3.2).powi(2)).exp()) }).collect(); poly(&c, 2, 1.8); }
        }
        Kind::Boxplot | Kind::IndividualValue | Kind::IntervalPlot => {
            // (x, series)
            let items: Vec<(f32, usize)> = match v { 0 => vec![(0.5, 0)], 1 => vec![(0.2, 0), (0.5, 1), (0.8, 2)], 2 => vec![(0.3, 0), (0.7, 1)], _ => vec![(0.14, 0), (0.3, 1), (0.54, 0), (0.7, 1)] };
            for (k, (x, s)) in items.iter().enumerate() {
                let w = if items.len() > 2 { 0.07 } else { 0.1 };
                let sh = 0.1 * ((k % 3) as f32 - 1.0);
                match kind {
                    Kind::Boxplot => { rect(x - w, x + w, 0.35 + sh, 0.7 + sh, *s, true); seg((*x, 0.7 + sh), (*x, 0.92 + sh * 0.5), *s, 1.4); seg((*x, 0.35 + sh), (*x, 0.12 + sh * 0.5), *s, 1.4); seg((x - w, 0.52 + sh), (x + w, 0.52 + sh), *s, 2.0); }
                    Kind::IndividualValue => { for (j, d) in [0.25, 0.4, 0.5, 0.58, 0.72, 0.83].iter().enumerate() { dot(x + ((j % 3) as f32 - 1.0) * 0.04, d + sh, *s); } }
                    _ => { seg((*x, 0.3 + sh), (*x, 0.8 + sh), *s, 2.0); seg((x - w, 0.3 + sh), (x + w, 0.3 + sh), *s, 2.0); seg((x - w, 0.8 + sh), (x + w, 0.8 + sh), *s, 2.0); dot(*x, 0.55 + sh, *s); }
                }
            }
        }
        Kind::TimeSeriesPlot | Kind::LinePlot => {
            let a = [(0.05, 0.4), (0.2, 0.6), (0.35, 0.45), (0.5, 0.7), (0.65, 0.55), (0.8, 0.8), (0.95, 0.65)];
            poly(&a.to_vec(), 0, 1.8);
            if v >= 1 { let b: Vec<(f32, f32)> = a.iter().map(|(x, y)| (*x, 1.0 - y * 0.8)).collect(); poly(&b, 1, 1.8); }
            for (x, y) in a { dot(x, y, 0); }
        }
        Kind::ProbPlot => {
            for k in 0..8 { let x = 0.1 + k as f32 * 0.11; dot(x, x * 0.9 + 0.05 + 0.04 * ((k % 3) as f32 - 1.0), 0); }
            seg((0.05, 0.08), (0.95, 0.95), 2, 1.6);
            if v == 1 { for k in 0..8 { let x = 0.1 + k as f32 * 0.11; dot(x, (x * 0.7 + 0.2 + 0.04 * ((k % 2) as f32)).min(0.95), 1); } }
        }
        Kind::BarChart => {
            for i in 0..4 {
                let x = 0.08 + i as f32 * 0.23;
                let (h1, h2) = ([0.5, 0.8, 0.35, 0.65][i], [0.3, 0.45, 0.5, 0.25][i]);
                match v {
                    0 => rect(x, x + 0.17, 0.0, h1, i, true),
                    1 => { rect(x, x + 0.09, 0.0, h1, 0, true); rect(x + 0.09, x + 0.18, 0.0, h2, 1, true); }
                    _ => { rect(x, x + 0.17, 0.0, h1 * 0.6, 0, true); rect(x, x + 0.17, h1 * 0.6, h1 * 0.6 + h2 * 0.5, 1, true); }
                }
            }
        }
        Kind::MatrixPlot => {
            for gx in 0..2 { for gy in 0..2 {
                let cell = egui::Rect::from_min_size(pos2(r.left() + gx as f32 * r.width() / 2.0 + 2.0, r.top() + gy as f32 * r.height() / 2.0 + 2.0), egui::vec2(r.width() / 2.0 - 4.0, r.height() / 2.0 - 4.0));
                pt.rect_stroke(cell, 1.0, Stroke::new(1.0, pal.border), egui::StrokeKind::Inside);
                for k in 0..5 { let f = k as f32 / 4.0; let c = if v == 1 && k % 2 == 1 { 1 } else { 0 };
                    pt.circle_filled(pos2(cell.left() + (0.1 + 0.8 * f) * cell.width(), cell.bottom() - (0.15 + 0.7 * ((f * 1.7 + gx as f32 * 0.3 + gy as f32 * 0.2) % 1.0)) * cell.height()), 2.0, col(c)); }
            } }
        }
        _ => {}
    }
}

fn num(ui: &mut Ui, label: &str, v: &mut f64) {
    ui.horizontal(|ui| { ui.label(label); ui.add(egui::DragValue::new(v).speed(0.05).max_decimals(6)); });
}
fn conf(ui: &mut Ui, p: &mut Params, label: &str) {
    ui.horizontal(|ui| { ui.label(label); ui.add(egui::DragValue::new(&mut p.conf).range(50.0..=99.99).speed(0.1).suffix(" %")); });
}
fn alt(ui: &mut Ui, p: &mut Params) {
    ui.horizontal(|ui| {
        ui.label("Alternative hypothesis");
        egui::ComboBox::from_id_salt("alt").selected_text(p.alt.label()).show_ui(ui, |ui| {
            ui.selectable_value(&mut p.alt, Alt::TwoSided, "not equal (two-sided)");
            ui.selectable_value(&mut p.alt, Alt::Less, "less than");
            ui.selectable_value(&mut p.alt, Alt::Greater, "greater than");
        });
    });
}

fn options(ui: &mut Ui, kind: Kind, p: &mut Params, pal: &Palette) {
    use Kind::*;
    let _ = pal;
    match kind {
        Descriptive => { ui.checkbox(&mut p.flag1, "Show histogram with fitted normal curve"); }
        Tally | Covariance | KruskalWallis | RunChart | CChart | Pareto => {
            ui.label(RichText::new("No additional options.").color(pal.muted));
        }
        Boxplot => { ui.checkbox(&mut p.show_mean, "Show mean"); }
        AttributeAgreement => { conf(ui, p, "Confidence level"); }
        TimeSeriesPlot | LinePlot | IndividualValue | MatrixPlot | PieChart => {
            ui.label(RichText::new("Tip: after creating a graph, double-click it in the Session to customize colors & fonts.").color(pal.muted));
        }
        IMR => { ui.checkbox(&mut p.flag2, "Perform all 8 Minitab / Nelson special-cause tests (uncheck for Rule 1 ±3σ only)"); }
        OneSampleZ => {
            ui.horizontal(|ui| { ui.label("Known standard deviation (σ)"); ui.add(egui::DragValue::new(&mut p.sigma).range(1e-9..=1e12).speed(0.05).max_decimals(6)); });
            num(ui, "Hypothesized mean (μ₀)", &mut p.mu0); alt(ui, p); conf(ui, p, "Confidence level");
        }
        OutlierTest => {
            ui.horizontal(|ui| { ui.label("Significance level α"); ui.add(egui::DragValue::new(&mut p.alpha).range(0.001..=0.25).speed(0.005).max_decimals(3)); });
            ui.horizontal(|ui| {
                ui.label("Alternative hypothesis");
                let lab = |a: Alt| match a { Alt::TwoSided => "Smallest or largest data value is an outlier (two-sided)", Alt::Less => "Smallest data value is an outlier", Alt::Greater => "Largest data value is an outlier" };
                egui::ComboBox::from_id_salt("galt").selected_text(lab(p.alt)).show_ui(ui, |ui| {
                    for a in [Alt::TwoSided, Alt::Less, Alt::Greater] { ui.selectable_value(&mut p.alt, a, lab(a)); }
                });
            });
        }
        FactorialAnova => { ui.checkbox(&mut p.flag1, "Include all 2-way factor interactions"); conf(ui, p, "Confidence level (Pareto α = 1 − conf)"); }
        PCA => {
            ui.horizontal(|ui| {
                ui.label("Matrix type:");
                ui.radio_value(&mut p.flag1, true, "Correlation (standardized)");
                ui.radio_value(&mut p.flag1, false, "Covariance (raw units)");
            });
        }
        WeibullAnalysis => {
            ui.label(RichText::new("Fits a 2-parameter Weibull (MLE shape β, scale η, MTTF, B10/B50/B90 percentiles, probability & survival plots).").color(pal.muted));
        }
        NPChart => {
            ui.horizontal(|ui| { ui.label("Constant subgroup size (used when no subgroup size column is selected)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(1..=100000)); });
        }
        UChart => {
            ui.horizontal(|ui| { ui.label("Constant inspection units per subgroup (if no unit size column)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(1..=100000)); });
        }
        CapabilitySixpack => {
            ui.columns(3, |c| {
                c[0].label("Lower spec (LSL)"); c[0].text_edit_singleline(&mut p.lsl);
                c[1].label("Target"); c[1].text_edit_singleline(&mut p.target);
                c[2].label("Upper spec (USL)"); c[2].text_edit_singleline(&mut p.usl);
            });
            ui.horizontal(|ui| { ui.label("Subgroup size (1 = Individuals moving range)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(1..=25)); });
        }
        GageRR => {
            ui.horizontal(|ui| { ui.label("Process tolerance (USL − LSL, optional)"); ui.add(egui::TextEdit::singleline(&mut p.tolerance).desired_width(120.0).hint_text("e.g. 0.8")); });
            ui.checkbox(&mut p.flag2, "Pool Part*Operator interaction into Repeatability when p > 0.25 (Minitab standard)");
        }
        OneSampleT => { num(ui, "Hypothesized mean", &mut p.mu0); alt(ui, p); conf(ui, p, "Confidence level"); }
        TwoSampleT | MannWhitney => {
            ui.checkbox(&mut p.stacked, "Both samples are in one column (with a subscripts column)");
            if kind == TwoSampleT {
                num(ui, "Hypothesized difference", &mut p.mu0);
                ui.checkbox(&mut p.equal_var, "Assume equal variances (pooled t test)");
            }
            alt(ui, p); conf(ui, p, "Confidence level");
        }
        PairedT => { num(ui, "Hypothesized mean difference", &mut p.mu0); alt(ui, p); conf(ui, p, "Confidence level"); }
        OneProp => {
            num(ui, "Number of events", &mut p.events1); num(ui, "Number of trials", &mut p.trials1); num(ui, "Hypothesized proportion", &mut p.p0);
            alt(ui, p); conf(ui, p, "Confidence level");
        }
        TwoProp => {
            ui.columns(2, |c| {
                num(&mut c[0], "Events (sample 1)", &mut p.events1); num(&mut c[0], "Trials (sample 1)", &mut p.trials1);
                num(&mut c[1], "Events (sample 2)", &mut p.events2); num(&mut c[1], "Trials (sample 2)", &mut p.trials2);
            });
            num(ui, "Hypothesized difference", &mut p.mu0);
            alt(ui, p); conf(ui, p, "Confidence level");
        }
        Correlation => { ui.checkbox(&mut p.flag1, "Use Spearman rank correlation"); conf(ui, p, "Confidence level"); }
        Normality | Variances | OneWayAnova => {
            conf(ui, p, "Confidence level");
            if kind == OneWayAnova {
                ui.horizontal(|ui| {
                    ui.label("Pairwise comparisons");
                    egui::ComboBox::from_id_salt("cmp").selected_text(match p.comparison { Comparison::None => "None", Comparison::Tukey => "Tukey", Comparison::Fisher => "Fisher (LSD)", Comparison::Bonferroni => "Bonferroni" }).show_ui(ui, |ui| {
                        ui.selectable_value(&mut p.comparison, Comparison::Tukey, "Tukey");
                        ui.selectable_value(&mut p.comparison, Comparison::Fisher, "Fisher (LSD)");
                        ui.selectable_value(&mut p.comparison, Comparison::Bonferroni, "Bonferroni");
                        ui.selectable_value(&mut p.comparison, Comparison::None, "None");
                    });
                });
            }
        }
        ChiSquare => { ui.checkbox(&mut p.flag1, "Data are already a table of counts (one column per category)"); }
        Regression => {
            ui.checkbox(&mut p.flag1, "Fit intercept"); ui.checkbox(&mut p.flag2, "Show 4-in-1 residual diagnostic plots"); conf(ui, p, "Confidence level");
        }
        FittedLine => {
            ui.horizontal(|ui| {
                ui.label("Type of model");
                egui::ComboBox::from_id_salt("deg").selected_text(["Linear", "Quadratic", "Cubic", "Quartic", "Quintic"][p.degree.clamp(1, 5) - 1]).show_ui(ui, |ui| {
                    for (i, n) in ["Linear", "Quadratic", "Cubic", "Quartic", "Quintic"].iter().enumerate() { ui.selectable_value(&mut p.degree, i + 1, *n); }
                });
            });
            p.flag1 = true;
            ui.checkbox(&mut p.flag2, "Show residual plots"); conf(ui, p, "Confidence level (bands)");
        }
        TwoWayAnova => { ui.checkbox(&mut p.flag1, "Include interaction term"); ui.checkbox(&mut p.flag2, "Show residual plots"); conf(ui, p, "Confidence level"); }
        Wilcoxon => { num(ui, "Hypothesized median", &mut p.mu0); alt(ui, p); conf(ui, p, "Confidence level"); }
        XbarR | XbarS => {
            ui.horizontal(|ui| { ui.label("Subgroup size (single-column input)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(2..=25)); });
            ui.label(RichText::new("If you select several columns, each row is treated as one subgroup.").color(pal.muted).small());
            ui.checkbox(&mut p.flag2, "Perform all 8 Minitab / Nelson special-cause tests on the Xbar chart");
        }
        PChart => {
            ui.horizontal(|ui| { ui.label("Constant subgroup size (if no size column)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(1..=100000)); });
        }
        Capability => {
            ui.columns(3, |c| {
                c[0].label("Lower spec (LSL)"); c[0].text_edit_singleline(&mut p.lsl);
                c[1].label("Target"); c[1].text_edit_singleline(&mut p.target);
                c[2].label("Upper spec (USL)"); c[2].text_edit_singleline(&mut p.usl);
            });
            ui.horizontal(|ui| { ui.label("Subgroup size (1 = use moving range)"); ui.add(egui::DragValue::new(&mut p.subgroup).range(1..=25)); });
            ui.horizontal(|ui| { ui.label("Histogram bins (0 = auto)"); ui.add(egui::DragValue::new(&mut p.bins).range(0..=60)); });
        }
        MovingAverage => {
            ui.horizontal(|ui| { ui.label("MA length"); ui.add(egui::DragValue::new(&mut p.window).range(2..=60)); });
            ui.checkbox(&mut p.flag1, "Center the moving averages");
        }
        ExpSmooth => { ui.horizontal(|ui| { ui.label("Smoothing constant α"); ui.add(egui::DragValue::new(&mut p.alpha).range(0.01..=1.0).speed(0.01)); }); }
        Acf => { ui.horizontal(|ui| { ui.label("Number of lags"); ui.add(egui::DragValue::new(&mut p.lags).range(1..=100)); }); }
        Scatter => {
            if p.a.len() > 1 && !kind.has_groups(p.variant) { ui.checkbox(&mut p.overlay, "Overlay all Y variables on one graph"); }
            else { ui.label(RichText::new("No additional options.").color(pal.muted)); }
        }
        BarChart => {
            ui.horizontal(|ui| {
                ui.label("Bars represent");
                ui.radio_value(&mut p.bars_fn, false, "Counts of unique values");
                ui.radio_value(&mut p.bars_fn, true, "A function of a variable");
            });
            if p.bars_fn {
                ui.horizontal(|ui| {
                    ui.label("Function");
                    egui::ComboBox::from_id_salt("bf").selected_text(p.stat.name()).show_ui(ui, |ui| { for s in ColStat::ALL { ui.selectable_value(&mut p.stat, s, s.name()); } });
                });
            }
        }
        Histogram => {
            ui.horizontal(|ui| { ui.label("Number of bins (0 = automatic)"); ui.add(egui::DragValue::new(&mut p.bins).range(0..=60)); });
        }
        IntervalPlot => { conf(ui, p, "Confidence level"); }
        ProbPlot => {
            ui.horizontal(|ui| {
                ui.label("Distribution");
                egui::ComboBox::from_id_salt("pd").selected_text(["Normal", "Lognormal", "Exponential"][p.dist.min(2)]).show_ui(ui, |ui| {
                    for (i, n) in ["Normal", "Lognormal", "Exponential"].iter().enumerate() { ui.selectable_value(&mut p.dist, i, *n); }
                });
            });
        }
        ColumnStats => {
            ui.horizontal(|ui| {
                ui.label("Statistic");
                egui::ComboBox::from_id_salt("cs").selected_text(p.stat.name()).show_ui(ui, |ui| { for s in ColStat::ALL { ui.selectable_value(&mut p.stat, s, s.name()); } });
            });
        }
        SampleSize => {
            ui.horizontal(|ui| {
                ui.radio_value(&mut p.flag1, false, "1-sample t"); ui.radio_value(&mut p.flag1, true, "2-sample t");
                ui.separator();
                ui.radio_value(&mut p.ss_mode, 0, "Find sample size"); ui.radio_value(&mut p.ss_mode, 1, "Find power");
            });
            num(ui, "Difference to detect", &mut p.effect); num(ui, "Standard deviation", &mut p.sigma);
            if p.ss_mode == 0 { num(ui, "Target power (0–1)", &mut p.power); } else { num(ui, "Sample size (per group)", &mut p.nsample); }
            alt(ui, p); conf(ui, p, "Confidence level (1 − α)");
        }
    }
}

/// Measurement studies start from the columns a study worksheet creates, when they are present.
fn prefill_msa(kind: Kind, p: &mut Params, ws: &Worksheet) {
    let attr = match kind { Kind::AttributeAgreement => true, Kind::GageRR => false, _ => return };
    let names = if attr { ["Results", "Test Items", "Appraisers"] } else { ["Measurements", "Parts", "Operators"] };
    let [result, items, people] = names.map(|n| ws.find(n));
    p.c = items; p.d = people;
    if let Some(r) = result { if attr || ws.cols[r].is_numeric() { p.a = vec![r]; } }
    if attr {
        if let Some(s) = ws.find("Standards") { if ws.cols[s].used_len() > 0 { p.b = vec![s]; } }
        p.trial_col = ws.find("Trials");
    }
}

fn attribute_options(ui: &mut Ui, ws: &Worksheet, p: &mut Params, pal: &Palette) {
    ui.horizontal(|ui| {
        ui.label("Trial IDs:");
        let name = |c: Option<usize>| c.and_then(|i| ws.cols.get(i)).map(|c| c.name.clone()).unwrap_or_else(|| "Infer from row order".into());
        egui::ComboBox::from_id_salt("msa_trial").selected_text(name(p.trial_col)).width(240.0).show_ui(ui, |ui| {
            ui.selectable_value(&mut p.trial_col, None, "Infer from row order");
            for (i, c) in ws.cols.iter().enumerate() { ui.selectable_value(&mut p.trial_col, Some(i), &c.name); }
        }).response.on_hover_text("Use the recorded trial IDs. Unequal trials and additional retests are supported.");
    });
    let choices = msa::good_choices(ws, p);
    if !choices.contains(&p.good_value) { p.good_value.clear(); }
    ui.horizontal(|ui| {
        ui.label("Value of good or acceptable items:");
        ui.add_enabled_ui(choices.len() == 2, |ui| {
            let shown = if choices.len() != 2 { "Not applicable".to_string() } else if p.good_value.is_empty() { "Select the acceptable value…".to_string() } else { p.good_value.clone() };
            egui::ComboBox::from_id_salt("msa_good").selected_text(shown).width(220.0).show_ui(ui, |ui| {
                for c in &choices { ui.selectable_value(&mut p.good_value, c.clone(), c); }
            });
        });
    });
    let hint = if choices.len() == 2 { "This selection determines which errors are false accepts and false rejects." }
        else if choices.is_empty() { "Select appraisal results and known standards to calculate acceptance errors." }
        else { "Acceptance errors require two categories. General agreement remains available." };
    ui.label(RichText::new(hint).small().color(pal.muted));
    if choices.len() != 2 { p.good_value.clear(); }
}

/// Picker for where a limit comes from: typed values or a numeric column. With groups, a column can be matched to
/// the group rows or read as a list in display order. `id` keeps several pickers apart.
pub fn limit_source(ui: &mut Ui, id: &str, ws: &Worksheet, grouped: bool, col: &mut Option<usize>, ordered: &mut bool) -> bool {
    let label = |c: usize, by_order: bool| {
        let base = format!("C{} · {}", c + 1, ws.col_label(c));
        if !grouped { base } else if by_order { format!("{base} · display order") } else { format!("{base} · group rows") }
    };
    let shown = match *col {
        None => "Manual".to_string(),
        Some(c) if c < ws.cols.len() && ws.cols[c].is_numeric() => label(c, grouped && *ordered),
        Some(_) => "Column unavailable".to_string(),
    };
    let mut changed = false;
    egui::ComboBox::from_id_salt(id).selected_text(shown).width(190.0).show_ui(ui, |ui| {
        if ui.selectable_label(col.is_none(), "Manual").clicked() { *col = None; *ordered = false; changed = true; }
        for (i, c) in ws.cols.iter().enumerate() {
            if !c.is_numeric() { continue; }
            for by_order in if grouped { vec![false, true] } else { vec![false] } {
                let on = *col == Some(i) && (!grouped || *ordered == by_order);
                if ui.selectable_label(on, label(i, by_order)).clicked() { *col = Some(i); *ordered = by_order; changed = true; }
            }
        }
    }).response.on_hover_text("Manual: type a value or list. Group rows: match limits to worksheet groups. Display order: one shared value or one per displayed group, left to right.");
    changed
}

/// Lower / upper limits and reference lines, offered for every graph with a gallery.
fn reference_options(ui: &mut Ui, kind: Kind, ws: &Worksheet, p: &mut Params) {
    use Kind::*;
    let grouped = matches!(kind, BarChart | Boxplot | IntervalPlot | IndividualValue);
    let by_rows = kind == BarChart || (grouped && kind.has_groups(p.variant));
    let axis = if kind == Histogram { "X" } else { "Y" };
    ui.add_space(4.0);
    ui.horizontal_wrapped(|ui| {
        for lower in [true, false] {
            let (label, example) = if lower { ("Lower limit", "30, 35, 32, 38") } else { ("Upper limit", "75, 85, 68, 92") };
            ui.label(format!("{label} ({axis}):"));
            let (text, col, ordered) = if lower { (&mut p.lower_limit, &mut p.lower_limit_col, &mut p.lower_limit_ordered) } else { (&mut p.upper_limit, &mut p.upper_limit_col, &mut p.upper_limit_ordered) };
            limit_source(ui, if lower { "lim_lo_src" } else { "lim_hi_src" }, ws, by_rows, col, ordered);
            if col.is_none() {
                ui.add(egui::TextEdit::singleline(text).desired_width(130.0).hint_text(if grouped { example } else { "Optional" }))
                    .on_hover_text(if grouped { "One value for all groups or one per group from left to right. Use * to skip." } else { "Optional limit in displayed axis units" });
            }
        }
    });
    ui.horizontal(|ui| {
        ui.label("Reference lines:");
        if !grouped {
            ui.label("X (vertical)");
            ui.add(egui::TextEdit::singleline(&mut p.ref_x).desired_width(130.0).hint_text("e.g. 9.5, 10, 10.5"))
                .on_hover_text("Use displayed axis units. Separate values with spaces or commas. Applies to all generated panels.");
        }
        ui.label("Y (horizontal)");
        ui.add(egui::TextEdit::singleline(&mut p.ref_y).desired_width(130.0).hint_text("e.g. 9.5, 10, 10.5"))
            .on_hover_text("Use displayed axis units. Separate values with spaces or commas. Applies to all generated panels.");
    });
}
