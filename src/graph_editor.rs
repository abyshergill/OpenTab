//! Post-creation graph appearance editor: colour schemes, per-series colours, typography, labels and layout,
//! with a live preview. Opened by double-clicking a graph or its "Colors & Fonts" button.
use crate::output::*;
use crate::plotview::{self, Colors};
use crate::theme::Palette;
use egui::{Color32, RichText, Ui};

#[derive(Clone, Copy, PartialEq)]
enum Tab { Colors, Fonts, Layout }

pub struct StyleEditor {
    /// Output entry id and block index of the graph being edited.
    pub entry_id: usize,
    pub block: usize,
    /// Working copy (title, labels, height and style are editable).
    pub work: PlotSpec,
    pub apply_all: bool,
    pub siblings: usize,
    tab: Tab,
}

pub enum EditorResult { None, Cancel, Apply }

impl StyleEditor {
    pub fn new(entry_id: usize, block: usize, spec: &PlotSpec, siblings: usize) -> Self {
        StyleEditor { entry_id, block, work: spec.clone(), apply_all: false, siblings, tab: Tab::Colors }
    }

    /// Copy the edited properties onto `target`. `style_only` keeps the target's own text (title, labels, subtitle).
    pub fn apply_to(&self, target: &mut PlotSpec, style_only: bool) {
        if style_only {
            self.work.style.apply_look_to(&mut target.style);
        } else {
            target.title = self.work.title.clone();
            target.x_label = self.work.x_label.clone();
            target.y_label = self.work.y_label.clone();
            target.height = self.work.height;
            target.style = self.work.style.clone();
        }
    }

    pub fn show(&mut self, ctx: &egui::Context, pal: &Palette) -> EditorResult {
        let mut res = EditorResult::None;
        let mut open = true;
        egui::Window::new(RichText::new(format!("Customize Graph — {}", self.work.title)).strong().size(16.0))
            .open(&mut open).collapsible(false).resizable(true).default_size([980.0, 600.0])
            .anchor(egui::Align2::CENTER_CENTER, [0.0, -10.0])
            .show(ctx, |ui| {
                ui.label(RichText::new("Adjust colors, palettes, typography, labels, and visual polish with live preview.").color(pal.muted));
                ui.add_space(4.0);
                ui.columns(2, |cols| {
                    let ui = &mut cols[0];
                    ui.horizontal(|ui| {
                        ui.selectable_value(&mut self.tab, Tab::Colors, "Colors & Palette");
                        ui.selectable_value(&mut self.tab, Tab::Fonts, "Fonts & Labels");
                        ui.selectable_value(&mut self.tab, Tab::Layout, "Layout & Polish");
                    });
                    ui.separator();
                    egui::ScrollArea::vertical().id_salt("style_tabs").max_height(430.0).show(ui, |ui| {
                        match self.tab { Tab::Colors => self.colors_tab(ui, pal), Tab::Fonts => self.fonts_tab(ui), Tab::Layout => self.layout_tab(ui) }
                    });
                    // ---------- live preview ----------
                    let ui = &mut cols[1];
                    ui.label(RichText::new("LIVE PREVIEW").size(11.0).strong().color(pal.muted));
                    let mut preview = self.work.clone();
                    preview.height = preview.height.min(380.0);
                    let c = Colors::resolve(&preview.style, pal);
                    egui::Frame::new().fill(c.bg).corner_radius(12).inner_margin(12).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        plotview::title(ui, &preview, &c);
                        plotview::show(ui, &preview, "style_preview", pal);
                    });
                });
                ui.separator();
                ui.horizontal(|ui| {
                    if ui.button("Reset to Theme Defaults").clicked() { self.work.style = GraphStyle::default(); }
                    if self.siblings > 1 { ui.checkbox(&mut self.apply_all, format!("Apply palette & font style to all {} graphs in this result", self.siblings)); }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.add(egui::Button::new(RichText::new("Apply Changes  ▸").strong().color(Color32::WHITE)).fill(pal.accent).min_size(egui::vec2(140.0, 32.0))).clicked() { res = EditorResult::Apply; }
                        if ui.button("Cancel").clicked() { res = EditorResult::Cancel; }
                    });
                });
            });
        if !open { res = EditorResult::Cancel; }
        res
    }

    fn colors_tab(&mut self, ui: &mut Ui, pal: &Palette) {
        let st = &mut self.work.style;
        ui.horizontal(|ui| {
            ui.label("Color scheme:");
            let cur = COLOR_PRESETS.iter().find(|p| p.0 == st.palette_name).map(|p| p.1).unwrap_or("Theme Default");
            egui::ComboBox::from_id_salt("preset").selected_text(cur).width(240.0).show_ui(ui, |ui| {
                for (k, label, _) in COLOR_PRESETS { ui.selectable_value(&mut st.palette_name, k.to_string(), *label); }
            });
        });
        ui.horizontal(|ui| {
            if ui.button("Publication White Canvas").clicked() { st.bg_color = "#ffffff".into(); st.plot_bg_color = "#ffffff".into(); st.text_color = "#181d2e".into(); st.grid_color = "#dde3ee".into(); }
            if ui.button("Deep Slate Canvas").clicked() { st.bg_color = "#131726".into(); st.plot_bg_color = "#181d30".into(); st.text_color = "#e6eaf5".into(); st.grid_color = "#2d3550".into(); }
            if ui.button("Follow App Theme").clicked() { for c in [&mut st.bg_color, &mut st.plot_bg_color, &mut st.text_color, &mut st.grid_color] { c.clear(); } }
        });
        ui.add_space(6.0);
        ui.label(RichText::new("SERIES COLORS (CLICK TO CUSTOMIZE)").size(11.0).strong().color(pal.muted));
        let resolved = Colors::resolve(st, pal);
        egui::Grid::new("series_cols").num_columns(4).spacing([10.0, 6.0]).show(ui, |ui| {
            for (n, i) in self.work.used_series().into_iter().enumerate() {
                let st = &mut self.work.style;
                ui.label(format!("Series {}:", i + 1));
                let mut c = resolved.series[i % resolved.series.len()];
                if ui.color_edit_button_srgba(&mut c).changed() { st.custom_colors.insert(i, to_hex(c)); }
                if st.custom_colors.contains_key(&i) { if ui.small_button("↺").on_hover_text("Back to the scheme colour").clicked() { st.custom_colors.remove(&i); } } else { ui.label(""); }
                if n % 2 == 1 { ui.end_row(); }
            }
        });
        ui.add_space(6.0);
        ui.label(RichText::new("CANVAS, TEXT & REFERENCE COLORS").size(11.0).strong().color(pal.muted));
        let st = &mut self.work.style;
        egui::Grid::new("canvas_cols").num_columns(3).spacing([10.0, 6.0]).show(ui, |ui| {
            color_row(ui, "Card background", &mut st.bg_color, resolved.bg);
            color_row(ui, "Plot area", &mut st.plot_bg_color, resolved.plot_bg);
            color_row(ui, "Text", &mut st.text_color, resolved.text);
            color_row(ui, "Gridlines", &mut st.grid_color, resolved.grid);
            color_row(ui, "Accent / reference", &mut st.accent_color, resolved.accent);
            color_row(ui, "Limits / danger", &mut st.danger_color, resolved.danger);
        });
    }

    fn fonts_tab(&mut self, ui: &mut Ui) {
        let w = &mut self.work;
        egui::Grid::new("labels").num_columns(2).spacing([10.0, 6.0]).show(ui, |ui| {
            ui.label("Graph title:"); ui.text_edit_singleline(&mut w.title); ui.end_row();
            ui.label("Subtitle:"); ui.add(egui::TextEdit::singleline(&mut w.style.subtitle).hint_text("Optional subtitle / study note…")); ui.end_row();
            ui.label("X-axis label:"); ui.text_edit_singleline(&mut w.x_label); ui.end_row();
            ui.label("Y-axis label:"); ui.text_edit_singleline(&mut w.y_label); ui.end_row();
        });
        ui.add_space(6.0);
        let st = &mut w.style;
        egui::Grid::new("typo").num_columns(2).spacing([10.0, 6.0]).show(ui, |ui| {
            ui.label("Font family:");
            egui::ComboBox::from_id_salt("font").selected_text(st.font_family.clone()).show_ui(ui, |ui| { for f in FONT_FAMILIES { ui.selectable_value(&mut st.font_family, f.to_string(), *f); } });
            ui.end_row();
            ui.label("Title size:"); ui.add(egui::DragValue::new(&mut st.title_size).range(9.0..=28.0).speed(0.1).suffix(" pt")); ui.end_row();
            ui.label("Title style:"); ui.horizontal(|ui| { ui.checkbox(&mut st.title_bold, "Bold"); ui.checkbox(&mut st.title_italic, "Italic"); }); ui.end_row();
            ui.label("Title alignment:");
            egui::ComboBox::from_id_salt("align").selected_text(st.title_align.clone()).show_ui(ui, |ui| { for a in ALIGNS { ui.selectable_value(&mut st.title_align, a.to_string(), *a); } });
            ui.end_row();
            ui.label("Axis label size:"); ui.add(egui::DragValue::new(&mut st.label_size).range(8.0..=22.0).speed(0.1).suffix(" pt")); ui.end_row();
            ui.label("Axis label style:"); ui.horizontal(|ui| { ui.checkbox(&mut st.label_bold, "Bold"); ui.checkbox(&mut st.label_italic, "Italic"); }); ui.end_row();
            ui.label("Tick label size:"); ui.add(egui::DragValue::new(&mut st.tick_size).range(7.0..=20.0).speed(0.1).suffix(" pt")); ui.end_row();
        });
        ui.label(RichText::new("The app draws serif / sans families with its built-in sans font and “Mono” families with its monospace font; SVG, PNG and HTML exports use the exact family.").small().weak());
    }

    fn layout_tab(&mut self, ui: &mut Ui) {
        let w = &mut self.work;
        let st = &mut w.style;
        egui::Grid::new("layout").num_columns(2).spacing([10.0, 6.0]).show(ui, |ui| {
            ui.label("Line thickness:"); ui.add(egui::DragValue::new(&mut st.line_scale).range(0.4..=3.0).speed(0.02).suffix(" ×")); ui.end_row();
            ui.label("Point / marker size:"); ui.add(egui::DragValue::new(&mut st.marker_scale).range(0.4..=3.0).speed(0.02).suffix(" ×")); ui.end_row();
            ui.label("Bar / fill opacity:"); ui.add(egui::Slider::new(&mut st.bar_alpha, 0.2..=1.0)); ui.end_row();
            ui.label("Gridlines:");
            egui::ComboBox::from_id_salt("grid").selected_text(st.grid_style.clone()).show_ui(ui, |ui| { for g in GRID_STYLES { ui.selectable_value(&mut st.grid_style, g.to_string(), *g); } });
            ui.end_row();
            ui.label("Axes border frame:");
            egui::ComboBox::from_id_salt("spine").selected_text(if st.spine_style == "box" { "Full box" } else { "Clean (no frame)" }).show_ui(ui, |ui| {
                ui.selectable_value(&mut st.spine_style, "clean".to_string(), "Clean (no frame)");
                ui.selectable_value(&mut st.spine_style, "box".to_string(), "Full box");
            });
            ui.end_row();
            ui.label("Legend placement:");
            egui::ComboBox::from_id_salt("legend").selected_text(st.legend_pos.clone()).show_ui(ui, |ui| { for l in LEGEND_POSITIONS { ui.selectable_value(&mut st.legend_pos, l.to_string(), *l); } });
            ui.end_row();
            ui.label("Display height:"); ui.add(egui::DragValue::new(&mut w.height).range(220.0..=680.0).speed(2.0).suffix(" px")); ui.end_row();
        });
    }
}

/// A colour picker that can be set back to “Auto” (follow the theme): empty string = auto.
fn color_row(ui: &mut Ui, label: &str, value: &mut String, shown: Color32) {
    ui.label(format!("{label}:"));
    let mut c = parse_hex(value).unwrap_or(shown);
    ui.horizontal(|ui| {
        if ui.color_edit_button_srgba(&mut c).changed() { *value = to_hex(c); }
        ui.label(RichText::new(if value.is_empty() { "Auto".to_string() } else { value.to_uppercase() }).small().weak());
    });
    if !value.is_empty() { if ui.small_button("↺").on_hover_text("Follow the theme").clicked() { value.clear(); } } else { ui.label(""); }
    ui.end_row();
}
