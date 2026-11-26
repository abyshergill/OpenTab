use crate::analysis::{self, Kind, Params};
use crate::data::{self, fmt_num, Project, Worksheet};
use crate::dialogs::{AnalysisDialog, DialogResult};
use crate::grid::{self, Grid, History};
use crate::output::*;
use crate::plotview;
use crate::theme::{self, Palette};
use crate::tools::{self, Tool, ToolEvent, ToolKind};
use egui::{Align, Align2, Color32, CornerRadius, Key, Layout, Modifiers, RichText, Sense, Stroke, Vec2};
use std::collections::{HashMap, HashSet};
use std::path::PathBuf;

macro_rules! icon {
    ($n:literal) => { egui::include_image!(concat!("../assets/icons/", $n, ".svg")) };
}

#[derive(Clone, Copy, PartialEq)]
pub enum View { Session, Sheet }

#[derive(Clone)]
enum Cmd {
    Analysis(Kind), Tool(ToolKind), LoadSample, ImportCsv, ExportCsv, ExportSession, SaveProject, OpenProject, NewSheet, ToggleTheme, ToggleSplit,
    Undo, Redo, ClearSession, ShowShortcuts,
}

pub const BASIC: &[Kind] = &[Kind::Descriptive, Kind::Tally, Kind::OneSampleT, Kind::TwoSampleT, Kind::PairedT, Kind::OneProp, Kind::TwoProp, Kind::Correlation, Kind::Covariance, Kind::Normality, Kind::ChiSquare, Kind::Variances];
pub const REGR: &[Kind] = &[Kind::Regression, Kind::FittedLine];
pub const ANOVA: &[Kind] = &[Kind::OneWayAnova, Kind::TwoWayAnova];
pub const NONPAR: &[Kind] = &[Kind::MannWhitney, Kind::KruskalWallis, Kind::Wilcoxon];
pub const TSERIES: &[Kind] = &[Kind::TimeSeriesPlot, Kind::MovingAverage, Kind::ExpSmooth, Kind::Acf];
pub const GRAPHS: &[Kind] = &[Kind::Scatter, Kind::LinePlot, Kind::Histogram, Kind::Boxplot, Kind::IndividualValue, Kind::IntervalPlot, Kind::ProbPlot, Kind::BarChart, Kind::PieChart, Kind::MatrixPlot];
pub const CONTROL: &[Kind] = &[Kind::IMR, Kind::XbarR, Kind::XbarS, Kind::PChart, Kind::CChart];
pub const QUALITY: &[Kind] = &[Kind::RunChart, Kind::Capability, Kind::Pareto];
pub const TOOLS: &[ToolKind] = &[ToolKind::Calculator, ToolKind::Random, ToolKind::Pattern, ToolKind::ProbDist, ToolKind::Standardize, ToolKind::Sort, ToolKind::Stack];

pub struct App {
    pub project: Project,
    pub sheet: usize,
    pub view: View,
    pub split: bool,
    pub outputs: Vec<OutputEntry>,
    next_id: usize,
    pub dark: bool,
    pal: Palette,
    grid: Grid,
    hist: History,
    dialog: Option<AnalysisDialog>,
    tool: Option<Tool>,
    saved: HashMap<Kind, Params>,
    palette_open: bool,
    palette_q: String,
    palette_sel: usize,
    shortcuts_open: bool,
    about_open: bool,
    status: String,
    status_time: f64,
    file: Option<PathBuf>,
    show_nav: bool,
    scroll_end: bool,
    scroll_to_entry: Option<usize>,
    collapsed: HashSet<usize>,
    rename_buf: String,
    ui_scale: f32,
    debug_scroll: Option<f32>,
    themed: Option<bool>,
}

impl App {
    pub fn new(cc: &eframe::CreationContext<'_>, demo: bool) -> Self {
        egui_extras::install_image_loaders(&cc.egui_ctx);
        theme::apply(&cc.egui_ctx, &theme::DARK);
        Self::build(demo)
    }

    /// Construct the application state without needing a window (also used by tests).
    pub fn build(demo: bool) -> Self {
        let dark = true;
        let pal = theme::DARK;
        let mut app = App {
            project: Project::new_empty(), sheet: 0, view: View::Session, split: false, outputs: vec![], next_id: 1, dark, pal, grid: Grid::default(),
            hist: History::default(), dialog: None, tool: None, saved: HashMap::new(), palette_open: false, palette_q: String::new(), palette_sel: 0,
            shortcuts_open: false, about_open: false, status: "Ready".into(), status_time: 0.0, file: None, show_nav: true, scroll_end: false, scroll_to_entry: None,
            collapsed: HashSet::new(), rename_buf: String::new(), ui_scale: 1.0, debug_scroll: None, themed: Some(true),
        };
        if demo { app.load_sample(); app.run_demo(); }
        let args: Vec<String> = std::env::args().collect();
        if args.iter().any(|a| a == "--light") { app.dark = false; }
        if args.iter().any(|a| a == "--split") { app.split = true; }
        if args.iter().any(|a| a == "--sheet") { app.view = View::Sheet; }
        if let Some(i) = args.iter().position(|a| a == "--sheetno") { app.sheet = args[i + 1].parse().unwrap_or(0); app.view = View::Sheet; }
        if let Some(i) = args.iter().position(|a| a == "--goto") { app.scroll_to_entry = args[i + 1].parse::<usize>().ok(); }
        if let Some(i) = args.iter().position(|a| a == "--scrolly") { app.debug_scroll = args[i + 1].parse::<f32>().ok(); }
        if args.iter().any(|a| a == "--palette") { app.palette_open = true; }
        if let Some(i) = args.iter().position(|a| a == "--cmd") {
            let q = args[i + 1].to_lowercase();
            if let Some((_, _, c)) = app.all_commands().into_iter().find(|c| c.0.to_lowercase().contains(&q)) { app.exec(c); }
        }
        app
    }

    fn run_demo(&mut self) {
        let ws_idx = 0;
        self.sheet = ws_idx;
        let ws = self.project.sheets[0].clone();
        let col = |n: &str| ws.find(n).unwrap();
        let mut jobs: Vec<(Kind, Params)> = vec![];
        let mut p = Params::new(Kind::Descriptive); p.a = vec![col("Diameter"), col("Weight")]; p.c = Some(col("Machine")); jobs.push((Kind::Descriptive, p));
        let mut p = Params::new(Kind::OneWayAnova); p.a = vec![col("Diameter")]; p.c = Some(col("Machine")); jobs.push((Kind::OneWayAnova, p));
        let mut p = Params::new(Kind::Regression); p.a = vec![col("Weight")]; p.b = vec![col("Hours")]; jobs.push((Kind::Regression, p));
        let mut p = Params::new(Kind::Capability); p.a = vec![col("Diameter")]; p.lsl = "9.6".into(); p.usl = "10.4".into(); p.subgroup = 5; jobs.push((Kind::Capability, p));
        for (k, p) in jobs { if let Ok(b) = analysis::run(k, &ws, &p) { self.push_output(k.title(), &ws.name.clone(), b); } }
        self.scroll_end = false;
    }

    fn ws(&self) -> &Worksheet { &self.project.sheets[self.sheet.min(self.project.sheets.len() - 1)] }

    fn notify(&mut self, msg: impl Into<String>) { self.status = msg.into(); self.status_time = f64::NAN; }

    fn push_output(&mut self, title: &str, sheet: &str, blocks: Vec<Block>) {
        let id = self.next_id; self.next_id += 1;
        self.outputs.push(OutputEntry { id, title: title.into(), subtitle: format!("Worksheet: {sheet}"), blocks });
        self.scroll_end = true;
    }

    fn open_dialog(&mut self, kind: Kind) {
        let saved = self.saved.get(&kind).cloned();
        self.dialog = Some(AnalysisDialog::new(kind, saved, self.ws()));
        self.tool = None;
    }
    fn open_tool(&mut self, k: ToolKind) { self.tool = Some(Tool::new(k, self.ws())); self.dialog = None; }

    fn load_sample(&mut self) {
        let blank = self.project.sheets.len() == 1 && self.project.sheets[0].used_rows() == 0;
        self.hist.push(&self.project);
        if blank { self.project.sheets.clear(); }
        self.project.sheets.extend(data::sample_data());
        self.sheet = 0;
        self.grid.reset();
        self.notify("Loaded sample data: Manufacturing, Defects and Blood Pressure worksheets");
    }

    fn undo(&mut self) {
        if let Some(p) = self.hist.undo.pop() {
            self.hist.redo.push(std::mem::replace(&mut self.project, p));
            self.sheet = self.sheet.min(self.project.sheets.len() - 1);
            self.notify("Undo");
        }
    }
    fn redo(&mut self) {
        if let Some(p) = self.hist.redo.pop() {
            self.hist.undo.push(std::mem::replace(&mut self.project, p));
            self.sheet = self.sheet.min(self.project.sheets.len() - 1);
            self.notify("Redo");
        }
    }

    fn new_sheet(&mut self) {
        self.hist.push(&self.project);
        let n = self.project.sheets.len() + 1;
        self.project.sheets.push(Worksheet::new(&format!("Worksheet {n}"), 8, 60));
        self.sheet = n - 1;
        self.view = View::Sheet;
        self.grid.reset();
    }

    fn import_csv(&mut self) {
        if let Some(path) = rfd::FileDialog::new().add_filter("Data files", &["csv", "tsv", "txt"]).pick_file() {
            match std::fs::read_to_string(&path) {
                Ok(text) => {
                    let delim = if path.extension().map_or(false, |e| e == "tsv") || text.lines().next().map_or(false, |l| l.matches('\t').count() > l.matches(',').count()) { b'\t' } else if text.lines().next().map_or(false, |l| l.matches(';').count() > l.matches(',').count()) { b';' } else { b',' };
                    let name = path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or("Imported".into());
                    match data::parse_delimited(&text, &name, delim) {
                        Ok(ws) => {
                            self.hist.push(&self.project);
                            let msg = format!("Imported {} rows × {} columns from {}", ws.used_rows(), ws.cols.len(), path.file_name().unwrap().to_string_lossy());
                            let blank = self.project.sheets.len() == 1 && self.project.sheets[0].used_rows() == 0;
                            if blank { self.project.sheets.clear(); }
                            self.project.sheets.push(ws);
                            self.sheet = self.project.sheets.len() - 1;
                            self.view = View::Sheet;
                            self.grid.reset();
                            self.notify(msg);
                        }
                        Err(e) => self.notify(format!("Import failed: {e}")),
                    }
                }
                Err(e) => self.notify(format!("Could not read file: {e}")),
            }
        }
    }

    fn export_csv(&mut self) {
        if let Some(path) = rfd::FileDialog::new().add_filter("CSV", &["csv"]).set_file_name(format!("{}.csv", self.ws().name)).save_file() {
            match std::fs::write(&path, data::to_csv(self.ws())) { Ok(_) => self.notify(format!("Exported {}", path.display())), Err(e) => self.notify(format!("Export failed: {e}")) }
        }
    }
    fn export_session(&mut self) {
        if let Some(path) = rfd::FileDialog::new().add_filter("Text", &["txt"]).set_file_name("session.txt").save_file() {
            let text = self.outputs.iter().map(entry_to_text).collect::<Vec<_>>().join("\n\n");
            match std::fs::write(&path, text) { Ok(_) => self.notify(format!("Session saved to {}", path.display())), Err(e) => self.notify(format!("Export failed: {e}")) }
        }
    }
    fn save_project(&mut self, as_new: bool) {
        let path = if as_new || self.file.is_none() {
            rfd::FileDialog::new().add_filter("OpenTab project", &["otp"]).set_file_name("project.otp").save_file()
        } else { self.file.clone() };
        if let Some(path) = path {
            match serde_json::to_string(&self.project).map_err(|e| e.to_string()).and_then(|s| std::fs::write(&path, s).map_err(|e| e.to_string())) {
                Ok(_) => { self.notify(format!("Saved {}", path.display())); self.file = Some(path); }
                Err(e) => self.notify(format!("Save failed: {e}")),
            }
        }
    }
    fn open_project(&mut self) {
        if let Some(path) = rfd::FileDialog::new().add_filter("OpenTab project", &["otp"]).pick_file() {
            match std::fs::read_to_string(&path).map_err(|e| e.to_string()).and_then(|s| serde_json::from_str::<Project>(&s).map_err(|e| e.to_string())) {
                Ok(p) if !p.sheets.is_empty() => { self.hist.push(&self.project); self.project = p; self.sheet = 0; self.file = Some(path.clone()); self.grid.reset(); self.view = View::Sheet; self.notify(format!("Opened {}", path.display())); }
                Ok(_) => self.notify("Project file contains no worksheets"),
                Err(e) => self.notify(format!("Open failed: {e}")),
            }
        }
    }

    fn exec(&mut self, c: Cmd) {
        match c {
            Cmd::Analysis(k) => self.open_dialog(k),
            Cmd::Tool(t) => self.open_tool(t),
            Cmd::LoadSample => self.load_sample(),
            Cmd::ImportCsv => self.import_csv(),
            Cmd::ExportCsv => self.export_csv(),
            Cmd::ExportSession => self.export_session(),
            Cmd::SaveProject => self.save_project(false),
            Cmd::OpenProject => self.open_project(),
            Cmd::NewSheet => self.new_sheet(),
            Cmd::ToggleTheme => self.dark = !self.dark,
            Cmd::ToggleSplit => self.split = !self.split,
            Cmd::Undo => self.undo(),
            Cmd::Redo => self.redo(),
            Cmd::ClearSession => { self.outputs.clear(); self.notify("Session cleared"); }
            Cmd::ShowShortcuts => self.shortcuts_open = true,
        }
    }

    fn all_commands(&self) -> Vec<(String, &'static str, Cmd)> {
        let mut v: Vec<(String, &'static str, Cmd)> = vec![];
        for (g, list) in [("Basic Statistics", BASIC), ("Regression", REGR), ("ANOVA", ANOVA), ("Nonparametrics", NONPAR), ("Time Series", TSERIES), ("Graph", GRAPHS), ("Control Charts", CONTROL), ("Quality Tools", QUALITY)] {
            for k in list { v.push((k.title().to_string(), g, Cmd::Analysis(*k))); }
        }
        v.push((Kind::SampleSize.title().to_string(), "Power & Sample Size", Cmd::Analysis(Kind::SampleSize)));
        v.push((Kind::ColumnStats.title().to_string(), "Calc", Cmd::Analysis(Kind::ColumnStats)));
        for t in TOOLS { v.push((t.title().to_string(), "Calc / Data", Cmd::Tool(*t))); }
        for (n, c) in [("Load sample data", Cmd::LoadSample), ("Import CSV…", Cmd::ImportCsv), ("Export worksheet as CSV…", Cmd::ExportCsv), ("Export session as text…", Cmd::ExportSession),
            ("Open project…", Cmd::OpenProject), ("Save project", Cmd::SaveProject), ("New worksheet", Cmd::NewSheet), ("Toggle dark / light theme", Cmd::ToggleTheme),
            ("Toggle split view", Cmd::ToggleSplit), ("Undo", Cmd::Undo), ("Redo", Cmd::Redo), ("Clear session output", Cmd::ClearSession), ("Keyboard shortcuts", Cmd::ShowShortcuts)] {
            v.push((n.to_string(), "Action", c));
        }
        v
    }

    // ------------------------------------------------------------------------------------------------
    // UI pieces
    // ------------------------------------------------------------------------------------------------
    fn kind_menu(&mut self, ui: &mut egui::Ui, kinds: &[Kind]) {
        for k in kinds {
            if ui.button(k.title()).clicked() { self.open_dialog(*k); ui.close(); }
        }
    }

    fn menu_bar(&mut self, ui: &mut egui::Ui) {
        let mut cmd: Option<Cmd> = None;
        egui::MenuBar::new().ui(ui, |ui| {
            ui.menu_button("File", |ui| {
                if ui.button("New worksheet").clicked() { cmd = Some(Cmd::NewSheet); ui.close(); }
                if ui.add(egui::Button::new("Open project…").shortcut_text("⌘O")).clicked() { cmd = Some(Cmd::OpenProject); ui.close(); }
                if ui.add(egui::Button::new("Save project").shortcut_text("⌘S")).clicked() { cmd = Some(Cmd::SaveProject); ui.close(); }
                if ui.button("Save project as…").clicked() { self.save_project(true); ui.close(); }
                ui.separator();
                if ui.button("Import CSV…").clicked() { cmd = Some(Cmd::ImportCsv); ui.close(); }
                if ui.button("Export worksheet as CSV…").clicked() { cmd = Some(Cmd::ExportCsv); ui.close(); }
                if ui.button("Export session as text…").clicked() { cmd = Some(Cmd::ExportSession); ui.close(); }
                ui.separator();
                if ui.button("Load sample data").clicked() { cmd = Some(Cmd::LoadSample); ui.close(); }
                ui.separator();
                if ui.button("Quit").clicked() { ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close); }
            });
            ui.menu_button("Edit", |ui| {
                if ui.add_enabled(!self.hist.undo.is_empty(), egui::Button::new("Undo").shortcut_text("⌘Z")).clicked() { cmd = Some(Cmd::Undo); ui.close(); }
                if ui.add_enabled(!self.hist.redo.is_empty(), egui::Button::new("Redo").shortcut_text("⇧⌘Z")).clicked() { cmd = Some(Cmd::Redo); ui.close(); }
                ui.separator();
                if ui.button("Clear session output").clicked() { cmd = Some(Cmd::ClearSession); ui.close(); }
                ui.label(RichText::new("Copy / paste / delete work directly in the grid").small().color(self.pal.muted));
            });
            ui.menu_button("Data", |ui| {
                for t in [ToolKind::Sort, ToolKind::Stack, ToolKind::Standardize, ToolKind::Pattern] {
                    if ui.button(t.title()).clicked() { cmd = Some(Cmd::Tool(t)); ui.close(); }
                }
            });
            ui.menu_button("Calc", |ui| {
                for t in [ToolKind::Calculator, ToolKind::Random, ToolKind::ProbDist] { if ui.button(t.title()).clicked() { cmd = Some(Cmd::Tool(t)); ui.close(); } }
                if ui.button(Kind::ColumnStats.title()).clicked() { cmd = Some(Cmd::Analysis(Kind::ColumnStats)); ui.close(); }
            });
            ui.menu_button("Stat", |ui| {
                ui.menu_button("Basic Statistics", |ui| self.kind_menu(ui, BASIC));
                ui.menu_button("Regression", |ui| self.kind_menu(ui, REGR));
                ui.menu_button("ANOVA", |ui| self.kind_menu(ui, ANOVA));
                ui.menu_button("Nonparametrics", |ui| self.kind_menu(ui, NONPAR));
                ui.menu_button("Time Series", |ui| self.kind_menu(ui, TSERIES));
                ui.separator();
                self.kind_menu(ui, &[Kind::SampleSize]);
            });
            ui.menu_button("Graph", |ui| self.kind_menu(ui, GRAPHS));
            ui.menu_button("Quality", |ui| {
                ui.menu_button("Control Charts", |ui| self.kind_menu(ui, CONTROL));
                self.kind_menu(ui, QUALITY);
            });
            ui.menu_button("View", |ui| {
                if ui.button(if self.dark { "Switch to light theme" } else { "Switch to dark theme" }).clicked() { cmd = Some(Cmd::ToggleTheme); ui.close(); }
                if ui.checkbox(&mut self.split, "Split view (session + worksheet)").clicked() { ui.close(); }
                if ui.checkbox(&mut self.show_nav, "Show navigator").clicked() { ui.close(); }
                ui.separator();
                ui.horizontal(|ui| { ui.label("Interface zoom"); if ui.add(egui::Slider::new(&mut self.ui_scale, 0.8..=1.6).show_value(false)).changed() { ui.ctx().set_zoom_factor(self.ui_scale); } });
            });
            ui.menu_button("Help", |ui| {
                if ui.add(egui::Button::new("Command palette…").shortcut_text("⌘K")).clicked() { self.palette_open = true; self.palette_q.clear(); ui.close(); }
                if ui.button("Keyboard shortcuts").clicked() { cmd = Some(Cmd::ShowShortcuts); ui.close(); }
                if ui.button("About OpenTab").clicked() { self.about_open = true; ui.close(); }
            });
        });
        if let Some(c) = cmd { self.exec(c); }
    }

    fn tbtn(&self, ui: &mut egui::Ui, icon: egui::ImageSource<'static>, tip: &str, enabled: bool) -> egui::Response {
        let img = egui::Image::new(icon).tint(self.pal.text).fit_to_exact_size(Vec2::splat(18.0));
        ui.add_enabled(enabled, egui::Button::image(img).frame(false).min_size(Vec2::splat(32.0))).on_hover_text(tip)
    }

    fn toolbar(&mut self, ui: &mut egui::Ui) {
        let mut cmd: Option<Cmd> = None;
        ui.horizontal_centered(|ui| {
            ui.add_space(4.0);
            if self.tbtn(ui, icon!("open"), "Open project (⌘O)", true).clicked() { cmd = Some(Cmd::OpenProject); }
            if self.tbtn(ui, icon!("save"), "Save project (⌘S)", true).clicked() { cmd = Some(Cmd::SaveProject); }
            if self.tbtn(ui, icon!("download"), "Import CSV", true).clicked() { cmd = Some(Cmd::ImportCsv); }
            ui.separator();
            if self.tbtn(ui, icon!("undo"), "Undo (⌘Z)", !self.hist.undo.is_empty()).clicked() { cmd = Some(Cmd::Undo); }
            if self.tbtn(ui, icon!("redo"), "Redo (⇧⌘Z)", !self.hist.redo.is_empty()).clicked() { cmd = Some(Cmd::Redo); }
            ui.separator();
            if self.tbtn(ui, icon!("sheet_plus"), "New worksheet", true).clicked() { cmd = Some(Cmd::NewSheet); }
            if self.tbtn(ui, icon!("calc"), "Calculator", true).clicked() { cmd = Some(Cmd::Tool(ToolKind::Calculator)); }
            ui.separator();
            if self.tbtn(ui, icon!("sigma"), "Descriptive statistics", true).clicked() { cmd = Some(Cmd::Analysis(Kind::Descriptive)); }
            if self.tbtn(ui, icon!("target"), "1-sample t", true).clicked() { cmd = Some(Cmd::Analysis(Kind::OneSampleT)); }
            if self.tbtn(ui, icon!("trend"), "Regression", true).clicked() { cmd = Some(Cmd::Analysis(Kind::Regression)); }
            if self.tbtn(ui, icon!("bars"), "Histogram", true).clicked() { cmd = Some(Cmd::Analysis(Kind::Histogram)); }
            if self.tbtn(ui, icon!("scatter"), "Scatterplot", true).clicked() { cmd = Some(Cmd::Analysis(Kind::Scatter)); }
            if self.tbtn(ui, icon!("curve"), "Capability analysis", true).clicked() { cmd = Some(Cmd::Analysis(Kind::Capability)); }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.add_space(6.0);
                if self.tbtn(ui, if self.dark { icon!("sun") } else { icon!("moon") }, "Toggle theme", true).clicked() { cmd = Some(Cmd::ToggleTheme); }
                if self.tbtn(ui, icon!("columns"), "Split view", true).clicked() { cmd = Some(Cmd::ToggleSplit); }
                let b = egui::Button::image_and_text(egui::Image::new(icon!("search")).tint(self.pal.muted).fit_to_exact_size(Vec2::splat(15.0)), RichText::new("Search commands   ⌘K").color(self.pal.muted).size(12.5)).corner_radius(16).min_size(Vec2::new(210.0, 28.0));
                if ui.add(b).clicked() { self.palette_open = true; self.palette_q.clear(); self.palette_sel = 0; }
            });
        });
        if let Some(c) = cmd { self.exec(c); }
    }

    fn navigator(&mut self, ui: &mut egui::Ui) {
        let pal = self.pal;
        ui.add_space(6.0);
        ui.horizontal(|ui| {
            ui.add(egui::Image::new(egui::include_image!("../assets/icon.svg")).fit_to_exact_size(Vec2::splat(34.0)));
            ui.vertical(|ui| {
                ui.add_space(1.0);
                ui.label(RichText::new("OpenTab").strong().size(17.0));
                ui.label(RichText::new("Statistical workbench").size(11.0).color(pal.muted));
            });
        });
        ui.add_space(8.0);
        let section = |ui: &mut egui::Ui, t: &str| { ui.add_space(6.0); ui.label(RichText::new(t).size(10.5).strong().color(pal.muted)); ui.add_space(2.0); };
        egui::ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            section(ui, "WORKSHEETS");
            let mut action: Option<(usize, u8)> = None;
            for (i, ws) in self.project.sheets.iter().enumerate() {
                let sel = i == self.sheet;
                let label = format!("{}   {}×{}", ws.name, ws.used_rows(), ws.cols.len());
                let r = ui.add(egui::Button::selectable(sel, label).min_size(Vec2::new(ui.available_width(), 26.0)));
                if r.clicked() { action = Some((i, 0)); }
                r.context_menu(|ui| {
                    ui.label("Rename");
                    let resp = ui.text_edit_singleline(&mut self.rename_buf);
                    if resp.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter)) { action = Some((i, 1)); ui.close(); }
                    ui.separator();
                    if ui.button("Duplicate").clicked() { action = Some((i, 2)); ui.close(); }
                    if ui.add_enabled(self.project.sheets.len() > 1, egui::Button::new(RichText::new("Delete").color(pal.danger))).clicked() { action = Some((i, 3)); ui.close(); }
                });
                if r.secondary_clicked() { self.rename_buf = ws.name.clone(); }
            }
            if ui.add(egui::Button::new("+  New worksheet").frame(false)).clicked() { self.new_sheet(); }
            if let Some((i, a)) = action {
                match a {
                    0 => { self.sheet = i; self.grid.reset(); if self.view == View::Session && !self.split { self.view = View::Sheet; } }
                    1 => { self.hist.push(&self.project); self.project.sheets[i].name = self.rename_buf.clone(); }
                    2 => { self.hist.push(&self.project); let mut c = self.project.sheets[i].clone(); c.name.push_str(" copy"); self.project.sheets.insert(i + 1, c); }
                    _ => { self.hist.push(&self.project); self.project.sheets.remove(i); self.sheet = self.sheet.min(self.project.sheets.len() - 1); self.grid.reset(); }
                }
            }
            section(ui, &format!("COLUMNS · {}", self.ws().name.to_uppercase()));
            let ws = self.ws().clone();
            let mut pick: Option<usize> = None;
            for (i, c) in ws.cols.iter().enumerate() {
                let n = c.used_len();
                let (tag, col) = if c.is_numeric() { ("123", pal.accent) } else { ("abc", pal.warn) };
                let r = ui.horizontal(|ui| {
                    ui.add_sized([30.0, 18.0], egui::Label::new(RichText::new(tag).size(10.5).color(col).monospace()));
                    ui.label(&c.name);
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| { ui.label(RichText::new(n.to_string()).size(11.0).color(pal.muted)); });
                }).response.interact(Sense::click());
                if r.clicked() { pick = Some(i); }
                if c.is_numeric() && n > 0 { let x = ws.nums(i); r.on_hover_text(format!("N = {}\nMean = {}\nStDev = {}\nMin = {}   Max = {}", x.len(), fmt_num(crate::stats::basic::mean(&x)), fmt_num(crate::stats::basic::sd(&x)), fmt_num(x.iter().cloned().fold(f64::INFINITY, f64::min)), fmt_num(x.iter().cloned().fold(f64::NEG_INFINITY, f64::max)))); }
            }
            if let Some(i) = pick { self.grid.anchor = (0, i); self.grid.cur = (ws.rows - 1, i); if self.view == View::Session && !self.split { self.view = View::Sheet; } }
            section(ui, "SESSION OUTPUT");
            if self.outputs.is_empty() { ui.label(RichText::new("No results yet").italics().color(pal.muted)); }
            let mut goto = None;
            for (i, o) in self.outputs.iter().enumerate().rev().take(40) {
                if ui.add(egui::Button::new(format!("{}  {}", i + 1, o.title)).frame(false).min_size(Vec2::new(ui.available_width(), 22.0))).clicked() { goto = Some(i); }
            }
            if let Some(i) = goto { self.view = View::Session; self.scroll_to_entry = Some(i); }
        });
    }

    fn tab_bar(&mut self, ui: &mut egui::Ui) {
        let pal = self.pal;
        ui.horizontal(|ui| {
            ui.add_space(2.0);
            let pill = |ui: &mut egui::Ui, text: String, sel: bool| -> egui::Response {
                let rt = RichText::new(text).strong().color(if sel { Color32::WHITE } else { pal.text });
                ui.add(egui::Button::new(rt).fill(if sel { pal.accent } else { Color32::TRANSPARENT }).stroke(Stroke::NONE).corner_radius(16).min_size(Vec2::new(0.0, 28.0)))
            };
            if pill(ui, "▤  Session".into(), self.view == View::Session && !self.split || (self.split && self.view == View::Session)).clicked() { self.view = View::Session; }
            ui.separator();
            let n = self.project.sheets.len();
            for i in 0..n {
                let name = format!("▦  {}", self.project.sheets[i].name);
                if pill(ui, name, self.view == View::Sheet && self.sheet == i).clicked() { self.view = View::Sheet; self.sheet = i; self.grid.reset(); }
            }
            if ui.add(egui::Button::new("+").frame(false)).on_hover_text("New worksheet").clicked() { self.new_sheet(); }
        });
    }

    fn sheet_view(&mut self, ui: &mut egui::Ui) {
        let pal = self.pal;
        let sheet = self.sheet.min(self.project.sheets.len() - 1);
        // cell bar
        let ws = &self.project.sheets[sheet];
        let addr = grid::address(ws, self.grid.cur);
        let val = grid::show_value(ws, self.grid.cur);
        egui::Frame::new().fill(pal.card).corner_radius(10).inner_margin(egui::Margin::symmetric(10, 5)).stroke(Stroke::new(1.0, pal.border)).show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new(addr).strong().color(pal.accent));
                ui.separator();
                ui.label(RichText::new(if val.is_empty() { "empty".to_string() } else { val }).monospace());
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.label(RichText::new("Type to edit · Enter/Tab to move · ⌘C/⌘V copy & paste · right-click headers for options").size(11.0).color(pal.muted));
                });
            });
        });
        ui.add_space(4.0);
        let changed = self.grid.show(ui, &mut self.project, sheet, &mut self.hist, &pal);
        if changed { self.status_time = f64::NAN; }
    }

    // ----- Session -----
    fn welcome(&mut self, ui: &mut egui::Ui) {
        let pal = self.pal;
        ui.vertical_centered(|ui| {
            ui.add_space(50.0);
            ui.add(egui::Image::new(egui::include_image!("../assets/icon.svg")).fit_to_exact_size(Vec2::splat(96.0)));
            ui.add_space(10.0);
            ui.label(RichText::new("Welcome to OpenTab").size(28.0).strong());
            ui.label(RichText::new("Open-source statistical analysis, built in Rust. Import data, run analyses, and see results here.").color(pal.muted));
            ui.add_space(18.0);
            let mut cmd = None;
            ui.horizontal(|ui| {
                ui.add_space((ui.available_width() - 520.0).max(0.0) / 2.0);
                if ui.add(egui::Button::new(RichText::new("Load sample data").strong().color(Color32::WHITE)).fill(pal.accent).min_size(Vec2::new(160.0, 36.0))).clicked() { cmd = Some(Cmd::LoadSample); }
                if ui.add(egui::Button::new("Import CSV…").min_size(Vec2::new(140.0, 36.0))).clicked() { cmd = Some(Cmd::ImportCsv); }
                if ui.add(egui::Button::new("Open project…").min_size(Vec2::new(140.0, 36.0))).clicked() { cmd = Some(Cmd::OpenProject); }
            });
            ui.add_space(26.0);
            ui.label(RichText::new("QUICK START").size(11.0).strong().color(pal.muted));
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                ui.add_space((ui.available_width() - 760.0).max(0.0) / 2.0);
                for (k, t, d) in [(Kind::Descriptive, "Descriptive Stats", "Summarize your data"), (Kind::TwoSampleT, "2-Sample t", "Compare two groups"), (Kind::Regression, "Regression", "Model relationships"), (Kind::IMR, "I-MR Chart", "Monitor a process"), (Kind::Capability, "Capability", "Cp, Cpk, Ppk")] {
                    let r = egui::Frame::new().fill(pal.card).corner_radius(12).inner_margin(12).stroke(Stroke::new(1.0, pal.border)).show(ui, |ui| {
                        ui.vertical(|ui| {
                            ui.set_width(130.0);
                            ui.label(RichText::new(t).strong());
                            ui.label(RichText::new(d).size(11.5).color(pal.muted));
                        });
                    }).response.interact(Sense::click());
                    if r.hovered() { ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand); }
                    if r.clicked() { cmd = Some(Cmd::Analysis(k)); }
                }
            });
            ui.add_space(20.0);
            ui.label(RichText::new("Tip: press ⌘K to search every command").color(pal.muted));
            if let Some(c) = cmd { self.exec(c); }
        });
    }

    fn session_view(&mut self, ui: &mut egui::Ui) {
        if self.outputs.is_empty() { self.welcome(ui); return; }
        let pal = self.pal;
        let mut delete: Option<usize> = None;
        let scroll_to = self.scroll_to_entry.take();
        let scroll_end = std::mem::take(&mut self.scroll_end);
        let wide = ui.available_width() > 980.0;
        let mut sa = egui::ScrollArea::vertical().auto_shrink([false, false]).id_salt("session");
        if let Some(y) = self.debug_scroll.take() { sa = sa.vertical_scroll_offset(y); }
        sa.show(ui, |ui| {
            ui.set_width(ui.available_width());
            let n = self.outputs.len();
            for (ei, e) in self.outputs.iter().enumerate() {
                let collapsed = self.collapsed.contains(&e.id);
                let frame = egui::Frame::new().fill(pal.card).corner_radius(14).inner_margin(16).stroke(Stroke::new(1.0, pal.border));
                let resp = frame.show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    ui.horizontal(|ui| {
                        let (rect, _) = ui.allocate_exact_size(Vec2::new(4.0, 34.0), Sense::hover());
                        ui.painter().rect_filled(rect, 2.0, pal.accent);
                        ui.vertical(|ui| {
                            ui.add_space(0.0);
                            ui.label(RichText::new(&e.title).size(17.0).strong());
                            ui.label(RichText::new(format!("#{}  ·  {}", ei + 1, e.subtitle)).size(11.5).color(pal.muted));
                        });
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            let ib = |ui: &mut egui::Ui, img: egui::Image<'static>, tip: &str| ui.add(egui::Button::image(img.tint(pal.muted).fit_to_exact_size(Vec2::splat(16.0))).frame(false)).on_hover_text(tip);
                            if ib(ui, egui::Image::new(icon!("x")), "Remove from session").clicked() { delete = Some(ei); }
                            let chev = egui::Image::new(icon!("chevron")).rotate(if collapsed { 0.0 } else { std::f32::consts::FRAC_PI_2 }, Vec2::splat(0.5));
                            if ib(ui, chev, "Collapse / expand").clicked() {
                                if collapsed { self.collapsed.remove(&e.id); } else { self.collapsed.insert(e.id); }
                            }
                            if ib(ui, egui::Image::new(icon!("copy")), "Copy results as text").clicked() { ui.ctx().copy_text(entry_to_text(e)); self.status = "Copied results to clipboard".into(); }
                        });
                    });
                    if !collapsed {
                        ui.add_space(8.0);
                        let mut bi = 0;
                        while bi < e.blocks.len() {
                            if let (Block::Plot(a), Some(Block::Plot(b))) = (&e.blocks[bi], e.blocks.get(bi + 1)) {
                                if wide && a.height <= 300.0 && b.height <= 300.0 && a.pie.is_none() && b.pie.is_none() {
                                    ui.columns(2, |cols| {
                                        plot_card(&mut cols[0], a, &format!("p{}_{}", e.id, bi), &pal);
                                        plot_card(&mut cols[1], b, &format!("p{}_{}", e.id, bi + 1), &pal);
                                    });
                                    bi += 2;
                                    continue;
                                }
                            }
                            block_ui(ui, &e.blocks[bi], &format!("p{}_{}", e.id, bi), &pal);
                            bi += 1;
                        }
                    }
                });
                if scroll_to == Some(ei) { ui.scroll_to_rect(resp.response.rect, Some(Align::TOP)); }
                if scroll_end && ei + 1 == n { ui.scroll_to_rect(resp.response.rect, Some(Align::TOP)); }
                ui.add_space(14.0);
            }
        });
        if let Some(i) = delete { self.outputs.remove(i); }
    }

    fn status_bar(&mut self, ui: &mut egui::Ui) {
        let pal = self.pal;
        let ws = self.ws();
        let stats = self.grid.selection_stats(ws);
        let (rows, cols) = (ws.used_rows(), ws.cols.len());
        let name = ws.name.clone();
        ui.horizontal_centered(|ui| {
            ui.add_space(8.0);
            ui.label(RichText::new("●").color(pal.good).size(10.0));
            ui.label(RichText::new(&self.status).size(12.0).color(pal.muted));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.add_space(8.0);
                ui.label(RichText::new(format!("{name}  ·  {rows} rows × {cols} columns")).size(12.0).color(pal.muted));
                if let Some((n, s, m)) = stats {
                    ui.separator();
                    ui.label(RichText::new(format!("Count {n}   Sum {}   Mean {}", fmt_num(s), fmt_num(m))).size(12.0).color(pal.accent));
                }
            });
        });
    }

    fn command_palette(&mut self, ctx: &egui::Context) {
        if !self.palette_open { return; }
        let pal = self.pal;
        let cmds = self.all_commands();
        let q = self.palette_q.to_lowercase();
        let matches: Vec<usize> = cmds.iter().enumerate().filter(|(_, c)| {
            let hay = format!("{} {} {}", c.0.to_lowercase(), c.1.to_lowercase(), keywords(&c.2));
            q.split_whitespace().all(|w| hay.contains(w))
        }).map(|(i, _)| i).collect();
        self.palette_sel = self.palette_sel.min(matches.len().saturating_sub(1));
        let (down, up, enter, esc) = ctx.input(|i| (i.key_pressed(Key::ArrowDown), i.key_pressed(Key::ArrowUp), i.key_pressed(Key::Enter), i.key_pressed(Key::Escape)));
        if down && self.palette_sel + 1 < matches.len() { self.palette_sel += 1; }
        if up { self.palette_sel = self.palette_sel.saturating_sub(1); }
        let mut run: Option<Cmd> = None;
        egui::Window::new("palette").title_bar(false).collapsible(false).resizable(false).fixed_size([580.0, 440.0]).anchor(Align2::CENTER_TOP, [0.0, 90.0]).show(ctx, |ui| {
            let te = ui.add(egui::TextEdit::singleline(&mut self.palette_q).hint_text("Type a command or analysis…  (e.g. “t test”, “control”, “histogram”)").desired_width(f32::INFINITY).font(egui::TextStyle::Heading).frame(egui::Frame::NONE));
            te.request_focus();
            ui.separator();
            egui::ScrollArea::vertical().max_height(380.0).show(ui, |ui| {
                if matches.is_empty() { ui.label(RichText::new("No matching commands").color(pal.muted)); }
                for (n, &i) in matches.iter().enumerate() {
                    let (label, group, cmd) = &cmds[i];
                    let sel = n == self.palette_sel;
                    let r = ui.add(egui::Button::selectable(sel, "").min_size(Vec2::new(ui.available_width(), 30.0)));
                    let rect = r.rect;
                    ui.painter().text(rect.left_center() + Vec2::new(10.0, 0.0), Align2::LEFT_CENTER, label, egui::FontId::proportional(14.5), pal.text);
                    ui.painter().text(rect.right_center() - Vec2::new(10.0, 0.0), Align2::RIGHT_CENTER, group, egui::FontId::proportional(11.5), pal.muted);
                    if sel { r.scroll_to_me(None); }
                    if r.clicked() { run = Some(cmd.clone()); }
                    if sel && enter { run = Some(cmd.clone()); }
                }
            });
        });
        if esc { self.palette_open = false; }
        if let Some(c) = run { self.palette_open = false; self.exec(c); }
    }

    fn handle_shortcuts(&mut self, ctx: &egui::Context) {
        let cmd = |k| egui::KeyboardShortcut::new(Modifiers::COMMAND, k);
        let (k, s, o, z, zs, n) = ctx.input_mut(|i| (
            i.consume_shortcut(&cmd(Key::K)), i.consume_shortcut(&cmd(Key::S)), i.consume_shortcut(&cmd(Key::O)),
            i.consume_shortcut(&egui::KeyboardShortcut::new(Modifiers::COMMAND | Modifiers::SHIFT, Key::Z)), false, i.consume_shortcut(&cmd(Key::N)),
        ));
        let _ = (z, zs);
        if k { self.palette_open = !self.palette_open; self.palette_q.clear(); self.palette_sel = 0; }
        if s { self.save_project(false); }
        if o { self.open_project(); }
        if n { self.new_sheet(); }
        if z && !ctx.text_edit_focused() { self.redo(); }
        else if !ctx.text_edit_focused() && ctx.input_mut(|i| i.consume_shortcut(&cmd(Key::Z))) { self.undo(); }
    }

    fn modals(&mut self, ctx: &egui::Context) {
        let pal = self.pal;
        // analysis dialog
        if let Some(d) = &mut self.dialog {
            let sheet = self.sheet.min(self.project.sheets.len() - 1);
            let ws = &self.project.sheets[sheet];
            match d.show(ctx, ws, &pal) {
                DialogResult::Cancel => { self.dialog = None; }
                DialogResult::Run => {
                    let kind = d.kind;
                    let p = d.p.clone();
                    let r = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| analysis::run(kind, ws, &p)));
                    match r {
                        Ok(Ok(blocks)) => {
                            let name = ws.name.clone();
                            self.saved.insert(kind, p);
                            self.dialog = None;
                            self.push_output(kind.title(), &name, blocks);
                            if !self.split { self.view = View::Session; }
                            self.notify(format!("{} complete", kind.title()));
                        }
                        Ok(Err(e)) => d.error = Some(e),
                        Err(_) => d.error = Some("The calculation failed on this data (for example, constant or too few values). Check your selection.".into()),
                    }
                }
                DialogResult::None => {}
            }
        }
        // tools
        if let Some(t) = &mut self.tool {
            let sheet = self.sheet.min(self.project.sheets.len() - 1);
            let id = self.next_id;
            match tools::show(t, ctx, &mut self.project, sheet, &mut self.hist, &pal, id) {
                ToolEvent::Close => self.tool = None,
                ToolEvent::Notice(m) => { self.notify(m); }
                ToolEvent::Output(mut e) => {
                    e.id = self.next_id; self.next_id += 1;
                    e.subtitle = format!("Worksheet: {}", self.project.sheets[sheet].name);
                    self.outputs.push(e); self.scroll_end = true;
                    if !self.split { self.view = View::Session; }
                    self.tool = None;
                }
                ToolEvent::None => {}
            }
        }
        if self.shortcuts_open {
            let mut open = true;
            egui::Window::new("Keyboard shortcuts").open(&mut open).collapsible(false).resizable(false).anchor(Align2::CENTER_CENTER, [0.0, 0.0]).show(ctx, |ui| {
                egui::Grid::new("sc").num_columns(2).spacing([30.0, 8.0]).show(ui, |ui| {
                    for (k, d) in [("⌘K", "Command palette"), ("⌘S / ⌘O", "Save / open project"), ("⌘N", "New worksheet"), ("⌘Z / ⇧⌘Z", "Undo / redo"), ("Arrow keys, Tab", "Move in the grid (⇧ extends selection)"),
                        ("Type · Enter · F2", "Edit the current cell"), ("⌘C / ⌘X / ⌘V", "Copy / cut / paste cells (tab-separated, Excel compatible)"), ("Delete", "Clear selected cells"), ("⌘A", "Select all cells"),
                        ("Click header", "Select a column"), ("Right-click header", "Sort, convert, insert or delete columns"), ("Double-click header", "Rename column")] {
                        ui.label(RichText::new(k).strong().color(pal.accent)); ui.label(d); ui.end_row();
                    }
                });
            });
            self.shortcuts_open = open;
        }
        if self.about_open {
            let mut open = true;
            egui::Window::new("About OpenTab").open(&mut open).collapsible(false).resizable(false).anchor(Align2::CENTER_CENTER, [0.0, 0.0]).show(ctx, |ui| {
                ui.vertical_centered(|ui| {
                    ui.add(egui::Image::new(egui::include_image!("../assets/icon.svg")).fit_to_exact_size(Vec2::splat(80.0)));
                    ui.label(RichText::new("OpenTab").size(24.0).strong());
                    ui.label(RichText::new(format!("Version {}", env!("CARGO_PKG_VERSION"))).color(pal.muted));
                    ui.add_space(8.0);
                    ui.label("An open-source statistical analysis workbench written in Rust.");
                    ui.label("Descriptive statistics · hypothesis tests · regression · ANOVA\nnon-parametrics · control charts · capability · graphs");
                });
            });
            self.about_open = open;
        }
    }
}

fn keywords(c: &Cmd) -> &'static str {
    match c {
        Cmd::Analysis(k) => match k {
            Kind::Descriptive => "summary mean median stdev quartiles skewness statistics",
            Kind::OneSampleT => "one sample t test ttest mean confidence interval",
            Kind::TwoSampleT => "two sample t test ttest welch compare means independent",
            Kind::PairedT => "paired t test ttest before after difference",
            Kind::OneProp => "one proportion binomial exact rate",
            Kind::TwoProp => "two proportions compare rates",
            Kind::Correlation => "pearson spearman relationship association",
            Kind::Normality => "anderson darling jarque bera normal distribution test",
            Kind::ChiSquare => "chi square chisq contingency crosstab categorical",
            Kind::Variances => "levene bartlett f test homogeneity variance",
            Kind::Regression => "linear model ols multiple predictors least squares",
            Kind::FittedLine => "polynomial curve fit trend line prediction interval",
            Kind::OneWayAnova => "anova f test one way tukey fisher bonferroni compare groups",
            Kind::TwoWayAnova => "anova two way factorial interaction glm",
            Kind::MannWhitney => "nonparametric wilcoxon rank sum u test",
            Kind::KruskalWallis => "nonparametric rank anova",
            Kind::Wilcoxon => "nonparametric signed rank median",
            Kind::IMR => "individuals moving range control chart spc shewhart",
            Kind::XbarR | Kind::XbarS => "control chart spc subgroup shewhart",
            Kind::PChart | Kind::CChart => "control chart attribute defects defectives spc",
            Kind::Capability => "cpk ppk cp pp six sigma process capability specification",
            Kind::Pareto => "defects 80 20 ranking quality",
            Kind::Histogram => "distribution frequency bins",
            Kind::Boxplot => "box whisker quartile outlier",
            Kind::Scatter => "xy relationship plot",
            Kind::LinePlot => "line chart trend xy",
            Kind::ProbPlot => "qq normal quantile",
            Kind::SampleSize => "power sample size effect",
            _ => "",
        },
        Cmd::Tool(t) => match t {
            ToolKind::Calculator => "formula expression compute column math",
            ToolKind::Random => "simulate generate normal uniform sample",
            ToolKind::Pattern => "sequence index levels generate",
            ToolKind::ProbDist => "pdf cdf quantile inverse normal t chi binomial poisson",
            ToolKind::Standardize => "zscore normalize scale",
            ToolKind::Sort => "order rows",
            ToolKind::Stack => "reshape long unpivot",
        },
        _ => "",
    }
}

fn plot_card(ui: &mut egui::Ui, spec: &PlotSpec, id: &str, pal: &Palette) {
    egui::Frame::new().fill(pal.card_alt).corner_radius(12).inner_margin(12).show(ui, |ui| {
        ui.set_width(ui.available_width());
        ui.horizontal(|ui| {
            ui.label(RichText::new(&spec.title).strong());
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                let img = egui::Image::new(icon!("download")).tint(pal.muted).fit_to_exact_size(Vec2::splat(15.0));
                if ui.add(egui::Button::image(img).frame(false)).on_hover_text("Export graph as SVG").clicked() {
                    let name: String = spec.title.chars().map(|c| if c.is_alphanumeric() { c } else { '_' }).collect();
                    if let Some(path) = rfd::FileDialog::new().add_filter("SVG image", &["svg"]).set_file_name(format!("{name}.svg")).save_file() {
                        let _ = std::fs::write(path, crate::svgexport::to_svg(spec));
                    }
                }
            });
        });
        ui.add_space(4.0);
        plotview::show(ui, spec, id, pal);
    });
    ui.add_space(8.0);
}

fn block_ui(ui: &mut egui::Ui, b: &Block, id: &str, pal: &Palette) {
    match b {
        Block::Heading(h) => { ui.add_space(6.0); ui.label(RichText::new(h).size(14.5).strong().color(pal.accent)); ui.add_space(2.0); }
        Block::Text(t) => { ui.label(RichText::new(t).monospace()); ui.add_space(4.0); }
        Block::Note(t) => {
            egui::Frame::new().fill(pal.accent_soft.gamma_multiply(0.6)).corner_radius(8).inner_margin(egui::Margin::symmetric(10, 6)).show(ui, |ui| {
                ui.label(RichText::new(t).size(12.5).color(pal.text));
            });
            ui.add_space(6.0);
        }
        Block::Stats(items) => {
            ui.horizontal_wrapped(|ui| {
                for (k, v) in items {
                    egui::Frame::new().fill(pal.card_alt).corner_radius(10).inner_margin(egui::Margin::symmetric(12, 8)).stroke(Stroke::new(1.0, pal.border)).show(ui, |ui| {
                        ui.vertical(|ui| {
                            ui.label(RichText::new(k).size(11.0).color(pal.muted));
                            ui.label(RichText::new(v).size(17.0).strong());
                        });
                    });
                }
            });
            ui.add_space(6.0);
        }
        Block::Table { headers, rows } => {
            egui::ScrollArea::horizontal().id_salt(format!("{id}_t")).auto_shrink([false, true]).show(ui, |ui| {
                egui::Frame::new().fill(pal.card_alt).corner_radius(10).inner_margin(egui::Margin::symmetric(12, 8)).show(ui, |ui| {
                    egui::Grid::new(format!("{id}_g")).striped(true).spacing([22.0, 6.0]).show(ui, |ui| {
                        for (i, h) in headers.iter().enumerate() {
                            if i == 0 { ui.label(RichText::new(h).strong().color(pal.muted).size(12.0)); }
                            else { ui.with_layout(Layout::right_to_left(Align::Center), |ui| { ui.label(RichText::new(h).strong().color(pal.muted).size(12.0)); }); }
                        }
                        ui.end_row();
                        for r in rows {
                            for (i, c) in r.iter().enumerate() {
                                if i == 0 { ui.label(RichText::new(c).strong()); }
                                else { ui.with_layout(Layout::right_to_left(Align::Center), |ui| { ui.label(c); }); }
                            }
                            ui.end_row();
                        }
                    });
                });
            });
            ui.add_space(8.0);
        }
        Block::Plot(p) => plot_card(ui, p, id, pal),
    }
}

impl eframe::App for App {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) { self.draw(ui); }
}

impl App {
    pub fn draw(&mut self, ui: &mut egui::Ui) {
        let ctx = ui.ctx().clone();
        self.pal = if self.dark { theme::DARK } else { theme::LIGHT };
        if self.themed != Some(self.dark) {
            theme::apply(&ctx, &self.pal);
            self.themed = Some(self.dark);
        }
        let pal = self.pal;
        self.handle_shortcuts(&ctx);

        egui::Panel::top("menu").frame(egui::Frame::new().fill(pal.panel).inner_margin(egui::Margin::symmetric(8, 2))).show(ui, |ui| self.menu_bar(ui));
        egui::Panel::top("toolbar").exact_size(44.0).frame(egui::Frame::new().fill(pal.panel).inner_margin(egui::Margin::symmetric(8, 2)).stroke(Stroke::new(1.0, pal.border))).show(ui, |ui| self.toolbar(ui));
        egui::Panel::bottom("status").exact_size(26.0).frame(egui::Frame::new().fill(pal.panel).stroke(Stroke::new(1.0, pal.border))).show(ui, |ui| self.status_bar(ui));
        if self.show_nav {
            egui::Panel::left("nav").default_size(240.0).size_range(190.0..=420.0).resizable(true)
                .frame(egui::Frame::new().fill(pal.panel).inner_margin(egui::Margin::symmetric(12, 6)).stroke(Stroke::new(1.0, pal.border))).show(ui, |ui| self.navigator(ui));
        }
        if self.split {
            egui::Panel::bottom("split").default_size(320.0).size_range(120.0..=900.0).resizable(true)
                .frame(egui::Frame::new().fill(pal.bg).inner_margin(egui::Margin::same(10)).stroke(Stroke::new(1.0, pal.border))).show(ui, |ui| self.sheet_view(ui));
        }
        egui::CentralPanel::default().frame(egui::Frame::new().fill(pal.bg).inner_margin(egui::Margin::same(12))).show(ui, |ui| {
            self.tab_bar(ui);
            ui.add_space(6.0);
            if self.split || self.view == View::Session { self.session_view(ui); } else { self.sheet_view(ui); }
        });
        self.command_palette(&ctx);
        self.modals(&ctx);
        let _ = CornerRadius::ZERO;
    }
}

#[cfg(test)]
mod ui_tests {
    use super::*;
    use egui::{Event, Key, Modifiers, Pos2, RawInput, Rect};

    struct Harness { ctx: egui::Context, app: App, t: f64 }
    impl Harness {
        fn new(demo: bool) -> Self {
            let ctx = egui::Context::default();
            theme::apply(&ctx, &theme::DARK);
            let mut h = Harness { ctx, app: App::build(demo), t: 0.0 };
            h.frame(vec![]); h.frame(vec![]);
            h
        }
        fn frame(&mut self, events: Vec<Event>) {
            self.t += 0.05;
            let mut raw = RawInput::default();
            raw.screen_rect = Some(Rect::from_min_size(Pos2::ZERO, egui::vec2(1360.0, 840.0)));
            raw.time = Some(self.t);
            raw.events = events;
            let app = &mut self.app;
            let mut out = self.ctx.run_ui(raw, |ui| app.draw(ui));
            out.textures_delta.clear();
        }
        fn text(&mut self, s: &str) { self.frame(vec![Event::Text(s.into())]); self.frame(vec![]); }
        fn key(&mut self, k: Key) {
            self.frame(vec![Event::Key { key: k, physical_key: None, pressed: true, repeat: false, modifiers: Modifiers::NONE }]);
            self.frame(vec![]);
        }
        fn cell(&self, r: usize, c: usize) -> String { self.app.project.sheets[0].cols[c].display(r) }
    }

    #[test]
    fn typing_enter_and_navigation_edit_cells() {
        let mut h = Harness::new(false);
        h.app.view = View::Sheet;
        h.frame(vec![]);
        h.text("42"); h.key(Key::Enter);
        assert_eq!(h.cell(0, 0), "42", "typed value should be committed on Enter");
        assert_eq!(h.app.grid.cur, (1, 0), "Enter should move down");
        h.text("3.5"); h.key(Key::Tab);
        assert_eq!(h.cell(1, 0), "3.5");
        assert_eq!(h.app.grid.cur, (1, 1), "Tab should move right");
        h.text("hello"); h.key(Key::Enter);
        assert_eq!(h.cell(1, 1), "hello");
        assert!(!h.app.project.sheets[0].cols[1].is_numeric(), "text entry converts the column to text");
        // arrow navigation + delete
        h.key(Key::ArrowUp); h.key(Key::ArrowLeft);
        assert_eq!(h.app.grid.cur, (1, 0));
        h.key(Key::Delete);
        assert_eq!(h.cell(1, 0), "");
        // undo restores the cleared cell
        h.app.undo();
        assert_eq!(h.cell(1, 0), "3.5");
    }

    #[test]
    fn paste_tsv_and_copy_roundtrip() {
        let mut h = Harness::new(false);
        h.app.view = View::Sheet;
        h.frame(vec![]);
        h.frame(vec![Event::Paste("a\tb\n1\t2\n3\t4".into())]);
        assert_eq!(h.cell(0, 0), "a"); assert_eq!(h.cell(1, 1), "2"); assert_eq!(h.cell(2, 0), "3");
        assert_eq!(h.app.project.sheets[0].cols[0].used_len(), 3);
        // pasting beyond existing columns creates them
        let before = h.app.project.sheets[0].cols.len();
        h.app.grid.anchor = (0, before - 1); h.app.grid.cur = (0, before - 1);
        h.frame(vec![Event::Paste("1\t2\t3".into())]);
        assert_eq!(h.app.project.sheets[0].cols.len(), before + 2);
    }

    #[test]
    fn command_palette_opens_dialogs_and_runs_analysis() {
        let mut h = Harness::new(true);
        h.frame(vec![]);
        assert_eq!(h.app.outputs.len(), 4, "demo mode produces four results");
        h.app.palette_open = true;
        h.frame(vec![]);
        h.text("two sample");
        h.key(Key::Enter);
        assert!(h.app.dialog.is_some() && !h.app.palette_open, "palette should open the 2-sample t dialog");
        h.app.dialog = None;
        // palette: tool
        h.app.palette_open = true; h.app.palette_q.clear(); h.frame(vec![]);
        h.text("calculator"); h.key(Key::Enter);
        assert!(h.app.tool.is_some());
    }

    #[test]
    fn theme_toggle_and_split_do_not_panic() {
        let mut h = Harness::new(true);
        for _ in 0..3 {
            h.app.dark = !h.app.dark; h.app.split = !h.app.split; h.app.view = if h.app.split { View::Session } else { View::Sheet };
            h.frame(vec![]); h.frame(vec![]);
        }
        h.app.exec(Cmd::NewSheet); h.frame(vec![]);
        assert_eq!(h.app.project.sheets.len(), 4);
        h.app.hist.undo.len(); h.app.undo(); h.frame(vec![]);
        assert_eq!(h.app.project.sheets.len(), 3);
    }

    #[test]
    fn every_dialog_and_tool_renders() {
        let mut h = Harness::new(true);
        let cmds = h.app.all_commands();
        for (name, _, c) in cmds {
            if matches!(c, Cmd::Analysis(_) | Cmd::Tool(_)) {
                h.app.exec(c);
                h.frame(vec![]); h.frame(vec![]);
                assert!(h.app.dialog.is_some() || h.app.tool.is_some(), "{name} did not open");
            }
        }
    }
}
