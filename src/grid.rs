//! Spreadsheet-style worksheet editor: type to edit, Minitab '*' missing cells, Enter/Tab/arrows, TSV copy/paste,
//! column & row menus, hidden columns and fill-down.
use crate::data::{fmt_num, Project, Values, Worksheet};
use crate::theme::Palette;
use egui::{Align, Align2, Color32, CornerRadius, FontId, Key, Layout, Rect, Sense, Stroke, StrokeKind, TextEdit, Ui, Vec2};
use egui_extras::{Column, TableBuilder};

#[derive(Default)]
pub struct History {
    pub undo: Vec<Project>,
    pub redo: Vec<Project>,
}
impl History {
    pub fn push(&mut self, p: &Project) {
        self.undo.push(p.clone());
        if self.undo.len() > 80 { self.undo.remove(0); }
        self.redo.clear();
    }
}

pub struct Edit { r: usize, c: usize, buf: String, fresh: bool }

pub struct Grid {
    pub cur: (usize, usize),
    pub anchor: (usize, usize),
    edit: Option<Edit>,
    dragging: bool,
    scroll_to_cur: bool,
    rename: Option<(usize, String, bool)>,
    /// Columns hidden from view (per worksheet visit; reset when switching sheets).
    pub hidden: std::collections::BTreeSet<usize>,
    /// Status-bar message for the app to show (set by grid actions).
    pub notice: Option<String>,
    /// Column whose quick summary should be sent to the Session.
    pub summary_request: Option<usize>,
}

impl Default for Grid {
    fn default() -> Self {
        Grid { cur: (0, 0), anchor: (0, 0), edit: None, dragging: false, scroll_to_cur: false, rename: None, hidden: Default::default(), notice: None, summary_request: None }
    }
}

const ROW_H: f32 = 26.0;

impl Grid {
    pub fn reset(&mut self) { *self = Grid::default(); }

    pub fn sel_rect(&self) -> ((usize, usize), (usize, usize)) {
        ((self.cur.0.min(self.anchor.0), self.cur.1.min(self.anchor.1)), (self.cur.0.max(self.anchor.0), self.cur.1.max(self.anchor.1)))
    }

    pub fn selection_stats(&self, ws: &Worksheet) -> Option<(usize, f64, f64)> {
        let ((r0, c0), (r1, c1)) = self.sel_rect();
        if (r0, c0) == (r1, c1) { return None; }
        let mut v = vec![];
        for c in c0..=c1.min(ws.cols.len().saturating_sub(1)) {
            if let Values::Num(col) = &ws.cols[c].values {
                for r in r0..=r1.min(col.len().saturating_sub(1)) { if let Some(x) = col[r] { v.push(x); } }
            }
        }
        if v.is_empty() { None } else { let s: f64 = v.iter().sum(); Some((v.len(), s, s / v.len() as f64)) }
    }

    fn commit(&mut self, project: &mut Project, sheet: usize, hist: &mut History) -> bool {
        if let Some(e) = self.edit.take() {
            let ws = &mut project.sheets[sheet];
            if e.c < ws.cols.len() {
                let old = ws.cols[e.c].display(e.r);
                // typing '*' into an already-missing numeric cell is not a change
                let same_missing = ws.cols[e.c].is_numeric() && ws.cols[e.c].is_blank(e.r) && matches!(e.buf.trim(), "" | "*");
                if old != e.buf && !same_missing {
                    hist.push(project);
                    let ws = &mut project.sheets[sheet];
                    if e.r + 3 >= ws.rows { let n = ws.rows + 25; ws.ensure_rows(n); }
                    ws.cols[e.c].set_str(e.r, &e.buf);
                    return true;
                }
            }
        }
        false
    }

    fn copy_text(&self, ws: &Worksheet) -> String {
        let ((r0, c0), (r1, c1)) = self.sel_rect();
        (r0..=r1).map(|r| (c0..=c1.min(ws.cols.len().saturating_sub(1))).map(|c| ws.cols[c].display(r)).collect::<Vec<_>>().join("\t")).collect::<Vec<_>>().join("\n")
    }

    fn clear_selection(&mut self, project: &mut Project, sheet: usize, hist: &mut History) {
        hist.push(project);
        let ((r0, c0), (r1, c1)) = self.sel_rect();
        let ws = &mut project.sheets[sheet];
        for c in c0..=c1.min(ws.cols.len().saturating_sub(1)) { for r in r0..=r1.min(ws.rows.saturating_sub(1)) { ws.cols[c].clear(r); } }
    }

    /// Copy the top cell of the selection down through the selected rows (Ctrl/⌘+D).
    pub fn fill_down(&mut self, project: &mut Project, sheet: usize, hist: &mut History) -> bool {
        let ((r0, c0), (r1, c1)) = self.sel_rect();
        if r1 <= r0 { self.notice = Some("Select two or more rows to fill down".into()); return false; }
        hist.push(project);
        let ws = &mut project.sheets[sheet];
        for c in c0..=c1.min(ws.cols.len().saturating_sub(1)) {
            let top = ws.cols[c].display(r0);
            for r in r0 + 1..=r1.min(ws.rows.saturating_sub(1)) { ws.cols[c].set_str(r, &top); }
        }
        self.notice = Some(format!("Filled down {} row(s)", r1 - r0));
        true
    }

    fn visible(&self, ncols: usize) -> Vec<usize> { (0..ncols).filter(|c| !self.hidden.contains(c)).collect() }
    /// Step left / right over hidden columns.
    fn step_col(&self, c: usize, right: bool, ncols: usize) -> usize {
        let vis = self.visible(ncols);
        if vis.is_empty() { return c; }
        if right { vis.iter().copied().find(|v| *v > c).unwrap_or(*vis.last().unwrap()) } else { vis.iter().rev().copied().find(|v| *v < c).unwrap_or(vis[0]) }
    }

    fn paste(&mut self, text: &str, project: &mut Project, sheet: usize, hist: &mut History) {
        let lines: Vec<&str> = text.lines().collect();
        if lines.is_empty() { return; }
        hist.push(project);
        let ws = &mut project.sheets[sheet];
        let (r0, c0) = self.sel_rect().0;
        let delim = if text.contains('\t') { '\t' } else if lines.len() > 1 || !text.contains(',') { '\t' } else { ',' };
        ws.ensure_rows(r0 + lines.len() + 10);
        let width = lines.iter().map(|l| l.split(delim).count()).max().unwrap_or(1);
        while ws.cols.len() < c0 + width { ws.add_col(); }
        for (i, l) in lines.iter().enumerate() {
            for (j, cell) in l.split(delim).enumerate() {
                ws.cols[c0 + j].set_str(r0 + i, cell.trim_matches('"'));
            }
        }
        self.anchor = (r0, c0);
        self.cur = (r0 + lines.len() - 1, c0 + width - 1);
    }

    /// Draw the grid. Returns true if data changed.
    pub fn show(&mut self, ui: &mut Ui, project: &mut Project, sheet: usize, hist: &mut History, pal: &Palette) -> bool {
        let mut changed = false;
        let ctx = ui.ctx().clone();
        let nrows = project.sheets[sheet].rows;
        let ncols = project.sheets[sheet].cols.len();
        self.cur = (self.cur.0.min(nrows.saturating_sub(1)), self.cur.1.min(ncols.saturating_sub(1)));
        self.anchor = (self.anchor.0.min(nrows.saturating_sub(1)), self.anchor.1.min(ncols.saturating_sub(1)));

        // Invisible focus anchor: keeps Tab / arrow keys for the grid instead of egui's focus traversal.
        let gid = ui.scope_id().with("grid_focus");
        ui.interact(ui.max_rect(), gid, Sense::focusable_noninteractive());
        ctx.memory_mut(|m| {
            if m.focused().is_none() { m.request_focus(gid); }
            m.set_focus_lock_filter(gid, egui::EventFilter { tab: true, horizontal_arrows: true, vertical_arrows: true, escape: false });
        });

        // ---------- keyboard ----------
        if self.edit.is_none() && self.rename.is_none() && !ctx.text_edit_focused() && ncols > 0 {
            let events = ctx.input(|i| i.events.clone());
            let mods = ctx.input(|i| i.modifiers);
            for ev in events {
                match ev {
                    egui::Event::Copy => ctx.copy_text(self.copy_text(&project.sheets[sheet])),
                    egui::Event::Cut => { ctx.copy_text(self.copy_text(&project.sheets[sheet])); self.clear_selection(project, sheet, hist); changed = true; }
                    egui::Event::Paste(t) => { self.paste(&t, project, sheet, hist); changed = true; }
                    egui::Event::Text(t) if !mods.command && !t.chars().all(|c| c.is_control()) => {
                        self.edit = Some(Edit { r: self.cur.0, c: self.cur.1, buf: t, fresh: true });
                        self.anchor = self.cur;
                    }
                    egui::Event::Key { key, pressed: true, modifiers, .. } => {
                        let (mut r, mut c) = self.cur;
                        let mut moved = true;
                        match key {
                            Key::ArrowDown => r = (r + 1).min(nrows - 1),
                            Key::ArrowUp => r = r.saturating_sub(1),
                            Key::ArrowLeft => c = self.step_col(c, false, ncols),
                            Key::ArrowRight | Key::Tab => c = self.step_col(c, true, ncols),
                            Key::PageDown => r = (r + 20).min(nrows - 1),
                            Key::PageUp => r = r.saturating_sub(20),
                            Key::Home => { c = 0; if modifiers.command { r = 0; } }
                            Key::End => { c = ncols - 1; if modifiers.command { r = project.sheets[sheet].used_rows().max(1) - 1; } }
                            Key::Enter | Key::F2 => {
                                let txt = project.sheets[sheet].cols[c].display(r);
                                self.edit = Some(Edit { r, c, buf: txt, fresh: false });
                                moved = false;
                            }
                            Key::Delete | Key::Backspace => { self.clear_selection(project, sheet, hist); changed = true; moved = false; }
                            Key::A if modifiers.command => { self.anchor = (0, 0); self.cur = (nrows - 1, ncols - 1); moved = false; }
                            Key::D if modifiers.command => { changed |= self.fill_down(project, sheet, hist); moved = false; }
                            _ => moved = false,
                        }
                        if moved {
                            self.cur = (r, c);
                            if !modifiers.shift { self.anchor = self.cur; }
                            self.scroll_to_cur = true;
                        }
                    }
                    _ => {}
                }
            }
        }

        // ---------- table ----------
        ui.spacing_mut().item_spacing = Vec2::ZERO;
        let mut builder = TableBuilder::new(ui)
            .id_salt(("grid", sheet))
            .striped(false)
            .resizable(true)
            .cell_layout(Layout::left_to_right(Align::Center))
            .column(Column::exact(52.0));
        let vis = self.visible(ncols);
        for _ in &vis { builder = builder.column(Column::initial(118.0).at_least(56.0).clip(true)); }
        let used_rows = project.sheets[sheet].used_rows();
        let n_hidden = self.hidden.len();
        builder = builder.column(Column::exact(46.0)).min_scrolled_height(0.0).auto_shrink([false, false]);
        if self.scroll_to_cur { builder = builder.scroll_to_row(self.cur.0, None); }
        let sel = self.sel_rect();
        let pressed = ctx.input(|i| i.pointer.primary_pressed());
        let down = ctx.input(|i| i.pointer.primary_down());
        let shift = ctx.input(|i| i.modifiers.shift);
        let hover = ctx.input(|i| i.pointer.hover_pos());
        if !down { self.dragging = false; }
        let mut commit_after: Option<(usize, usize)> = None; // move cursor after commit
        let mut deferred: Vec<Deferred> = vec![];
        let mut new_cur: Option<((usize, usize), bool)> = None;
        let mut start_edit: Option<(usize, usize)> = None;
        let scroll_to = self.scroll_to_cur;
        let mut press_started_here = false;

        builder
            .header(40.0, |mut header| {
                header.col(|ui| {
                    let r = ui.max_rect();
                    ui.painter().rect_filled(r, 0.0, pal.card_alt);
                    if ui.interact(r, ui.scope_id().with("corner"), Sense::CLICK).clicked() { new_cur = Some(((0, 0), false)); deferred.push(Deferred::SelectAll); }
                });
                for &c in &vis {
                    header.col(|ui| {
                        let r = ui.max_rect();
                        let selected = c >= sel.0.1 && c <= sel.1.1;
                        ui.painter().rect_filled(r, 0.0, if selected { pal.accent_soft } else { pal.card_alt });
                        ui.painter().line_segment([r.right_top(), r.right_bottom()], Stroke::new(1.0, pal.border));
                        ui.painter().line_segment([r.left_bottom(), r.right_bottom()], Stroke::new(1.0, pal.border));
                        let col = &project.sheets[sheet].cols[c];
                        if let Some((rc, buf, fresh)) = &mut self.rename {
                            if *rc == c {
                                let te = ui.add(TextEdit::singleline(buf).desired_width(r.width() - 8.0));
                                if *fresh { te.request_focus(); *fresh = false; }
                                if te.lost_focus() {
                                    let name = buf.trim().to_string();
                                    let esc = ctx.input(|i| i.key_pressed(Key::Escape));
                                    if !esc && !name.is_empty() { deferred.push(Deferred::Rename(c, name)); }
                                    deferred.push(Deferred::EndRename);
                                }
                                return;
                            }
                        }
                        let tag = format!("C{}{}", c + 1, if col.is_numeric() { "" } else { "-T" });
                        ui.painter().text(r.left_top() + Vec2::new(8.0, 5.0), Align2::LEFT_TOP, tag, FontId::proportional(10.0), if col.is_numeric() { pal.muted } else { pal.warn });
                        ui.painter().text(r.left_top() + Vec2::new(8.0, 19.0), Align2::LEFT_TOP, &col.name, FontId::proportional(13.5), pal.text);
                        let resp = ui.interact(r, ui.scope_id().with(("hdr", c)), Sense::CLICK);
                        let resp = if resp.hovered() {
                            let ws = &project.sheets[sheet];
                            let mut t = format!("C{}{}  {} — {}", c + 1, if col.is_numeric() { "" } else { "-T" }, col.name, if col.is_numeric() { "numeric" } else { "text" });
                            let x = ws.nums(c);
                            if col.is_numeric() && !x.is_empty() {
                                t.push_str(&format!("\nN = {}  ·  Missing = {}\nMean = {}  ·  StDev = {}", x.len(), col.used_len() - x.len(), fmt_num(crate::stats::basic::mean(&x)), fmt_num(crate::stats::basic::sd(&x))));
                            }
                            t.push_str("\nDouble-click to rename · right-click for options");
                            resp.on_hover_text(t)
                        } else { resp };
                        if resp.clicked() { new_cur = Some(((0, c), false)); deferred.push(Deferred::SelectCol(c, shift)); }
                        if resp.double_clicked() { deferred.push(Deferred::StartRename(c)); }
                        resp.context_menu(|ui| {
                            if ui.button("Rename column…").clicked() { deferred.push(Deferred::StartRename(c)); ui.close(); }
                            if ui.button("Quick column summary → Session").clicked() { deferred.push(Deferred::Summary(c)); ui.close(); }
                            ui.separator();
                            if ui.button("Sort worksheet ascending").clicked() { deferred.push(Deferred::Sort(c, false)); ui.close(); }
                            if ui.button("Sort worksheet descending").clicked() { deferred.push(Deferred::Sort(c, true)); ui.close(); }
                            ui.separator();
                            if col.is_numeric() { if ui.button("Convert to text (C-T)").clicked() { deferred.push(Deferred::ToText(c)); ui.close(); } }
                            else if ui.button("Convert to numeric").clicked() { deferred.push(Deferred::ToNumeric(c)); ui.close(); }
                            if ui.button("Insert column before").clicked() { deferred.push(Deferred::InsertCol(c)); ui.close(); }
                            if ui.button("Insert column after").clicked() { deferred.push(Deferred::InsertCol(c + 1)); ui.close(); }
                            if ui.button("Hide column").clicked() { deferred.push(Deferred::Hide(c)); ui.close(); }
                            if ui.button("Clear column").clicked() { deferred.push(Deferred::ClearCol(c)); ui.close(); }
                            if ui.button(egui::RichText::new("Delete column").color(pal.danger)).clicked() { deferred.push(Deferred::DeleteCol(c)); ui.close(); }
                            ui.separator();
                            if n_hidden > 0 && ui.button(format!("Show all hidden columns ({n_hidden})")).clicked() { deferred.push(Deferred::ShowAll); ui.close(); }
                            if ui.button("Add column at end").clicked() { deferred.push(Deferred::AddCol); ui.close(); }
                        });
                    });
                }
                header.col(|ui| {
                    let r = ui.max_rect();
                    ui.painter().rect_filled(r, 0.0, pal.card_alt);
                    if ui.put(r.shrink(6.0), egui::Button::new("+").frame(false)).on_hover_text("Add column").clicked() { deferred.push(Deferred::AddCol); }
                    if n_hidden > 0 { ui.interact(r, ui.scope_id().with("addcol"), Sense::CLICK).context_menu(|ui| { if ui.button(format!("Show all hidden columns ({n_hidden})")).clicked() { deferred.push(Deferred::ShowAll); ui.close(); } }); }
                });
            })
            .body(|body| {
                body.rows(ROW_H, nrows, |mut row| {
                    let r = row.index();
                    let row_sel = r >= sel.0.0 && r <= sel.1.0;
                    // row number
                    row.col(|ui| {
                        let rect = ui.max_rect();
                        ui.painter().rect_filled(rect, 0.0, if row_sel && sel.0.1 == 0 && sel.1.1 + 1 == ncols { pal.accent_soft } else { pal.card_alt });
                        ui.painter().line_segment([rect.left_bottom(), rect.right_bottom()], Stroke::new(1.0, pal.border));
                        ui.painter().text(rect.center(), Align2::CENTER_CENTER, (r + 1).to_string(), FontId::proportional(11.5), if row_sel { pal.accent } else { pal.muted });
                        let resp = ui.interact(rect, ui.scope_id().with(("rn", r)), Sense::CLICK);
                        if resp.clicked() { deferred.push(Deferred::SelectRow(r)); }
                        resp.context_menu(|ui| {
                            if ui.button("Insert row above").clicked() { deferred.push(Deferred::InsertRow(r)); ui.close(); }
                            if ui.button("Insert 5 rows above").clicked() { for _ in 0..5 { deferred.push(Deferred::InsertRow(r)); } ui.close(); }
                            ui.separator();
                            if ui.button(egui::RichText::new("Delete row").color(pal.danger)).clicked() { deferred.push(Deferred::DeleteRow(r)); ui.close(); }
                        });
                    });
                    for &c in &vis {
                        row.col(|ui| {
                            let rect = ui.max_rect();
                            let in_sel = r >= sel.0.0 && r <= sel.1.0 && c >= sel.0.1 && c <= sel.1.1;
                            let is_cur = (r, c) == self.cur;
                            let bg = if in_sel { if is_cur { pal.card } else { pal.accent_soft } } else if r % 2 == 1 { pal.card_alt.gamma_multiply(0.45) } else { Color32::TRANSPARENT };
                            ui.painter().rect_filled(rect, 0.0, bg);
                            ui.painter().line_segment([rect.right_top(), rect.right_bottom()], Stroke::new(1.0, pal.border.gamma_multiply(0.5)));
                            ui.painter().line_segment([rect.left_bottom(), rect.right_bottom()], Stroke::new(1.0, pal.border.gamma_multiply(0.5)));
                            let editing_here = self.edit.as_ref().map_or(false, |e| e.r == r && e.c == c);
                            if editing_here {
                                let e = self.edit.as_mut().unwrap();
                                let te = ui.put(rect.shrink2(Vec2::new(1.0, 1.0)), TextEdit::singleline(&mut e.buf).frame(egui::Frame::NONE).margin(egui::Margin::symmetric(6, 4)).font(FontId::proportional(13.5)));
                                if e.fresh { te.request_focus(); e.fresh = false;
                                    if let Some(mut st) = TextEdit::load_state(&ctx, te.id) {
                                        let n = e.buf.chars().count();
                                        st.cursor.set_char_range(Some(egui::text::CCursorRange::one(egui::text::CCursor::new(n))));
                                        st.store(&ctx, te.id);
                                    }
                                }
                                let (enter, tab, esc, up, down_k) = ctx.input(|i| (i.key_pressed(Key::Enter), i.key_pressed(Key::Tab), i.key_pressed(Key::Escape), i.key_pressed(Key::ArrowUp), i.key_pressed(Key::ArrowDown)));
                                if esc { self.edit = None; ctx.memory_mut(|m| m.request_focus(gid)); }
                                else if enter || down_k { commit_after = Some((r + 1, c)); }
                                else if tab { commit_after = Some((r, c + 1)); }
                                else if up { commit_after = Some((r.saturating_sub(1), c)); }
                                else if te.lost_focus() { commit_after = Some((r, c)); }
                            } else {
                                let col = &project.sheets[sheet].cols[c];
                                let txt = col.display(r);
                                let (al, pos) = if col.is_numeric() { (Align2::RIGHT_CENTER, rect.right_center() - Vec2::new(8.0, 0.0)) } else { (Align2::LEFT_CENTER, rect.left_center() + Vec2::new(8.0, 0.0)) };
                                if !txt.is_empty() {
                                    ui.painter().with_clip_rect(rect).text(pos, al, txt, FontId::proportional(13.5), pal.text);
                                } else if col.is_numeric() && r < used_rows {
                                    // Minitab shows missing numeric values as '*'
                                    ui.painter().with_clip_rect(rect).text(pos, al, "*", FontId::proportional(13.5), pal.muted);
                                }
                                let resp = ui.interact(rect, ui.scope_id().with(("cell", r, c)), Sense::CLICK | Sense::DRAG);
                                let over = hover.map_or(false, |h| rect.contains(h));
                                if pressed && over {
                                    press_started_here = true;
                                    new_cur = Some(((r, c), shift));
                                }
                                if self.dragging && down && over && !pressed { new_cur = Some(((r, c), true)); }
                                if resp.double_clicked() { start_edit = Some((r, c)); }
                            }
                            if is_cur && self.edit.is_none() {
                                ui.painter().rect_stroke(rect.shrink(0.5), CornerRadius::ZERO, Stroke::new(2.0, pal.accent), StrokeKind::Inside);
                            } else if is_cur {
                                ui.painter().rect_stroke(rect.shrink(0.5), CornerRadius::ZERO, Stroke::new(2.0, pal.accent), StrokeKind::Inside);
                            }
                            if scroll_to && is_cur { ui.scroll_to_rect(Rect::from_min_max(rect.min - Vec2::new(40.0, 0.0), rect.max + Vec2::new(40.0, 0.0)), None); }
                        });
                    }
                    row.col(|_| {});
                });
            });
        self.scroll_to_cur = false;

        if press_started_here { self.dragging = true; if self.edit.is_none() { ctx.memory_mut(|m| m.request_focus(gid)); } }
        if let Some((pos, extend)) = new_cur {
            if self.edit.is_some() { if self.commit(project, sheet, hist) { changed = true; } }
            if !deferred.iter().any(|d| matches!(d, Deferred::SelectCol(..) | Deferred::SelectAll)) {
                self.cur = pos;
                if !extend { self.anchor = pos; }
            }
        }
        if let Some((r, c)) = start_edit {
            let txt = project.sheets[sheet].cols[c].display(r);
            self.cur = (r, c); self.anchor = (r, c);
            self.edit = Some(Edit { r, c, buf: txt, fresh: true });
        }
        if let Some((r, c)) = commit_after {
            ctx.memory_mut(|m| m.request_focus(gid));
            if self.commit(project, sheet, hist) { changed = true; }
            let nr = project.sheets[sheet].rows;
            let nc = project.sheets[sheet].cols.len();
            if r >= nr { project.sheets[sheet].ensure_rows(r + 20); }
            self.cur = (r.min(project.sheets[sheet].rows - 1), c.min(nc.saturating_sub(1)));
            self.anchor = self.cur;
            self.scroll_to_cur = true;
        }
        for d in deferred {
            changed |= self.apply(d, project, sheet, hist);
        }
        changed
    }

    fn apply(&mut self, d: Deferred, project: &mut Project, sheet: usize, hist: &mut History) -> bool {
        let rows = project.sheets[sheet].rows;
        let ncols = project.sheets[sheet].cols.len();
        let shift_hidden = |h: &mut std::collections::BTreeSet<usize>, at: usize, ins: bool| {
            *h = h.iter().filter(|&&x| ins || x != at).map(|&x| if x >= at { if ins { x + 1 } else { x - 1 } } else { x }).collect();
        };
        match d {
            Deferred::SelectAll => { self.anchor = (0, 0); self.cur = (rows - 1, ncols.saturating_sub(1)); false }
            Deferred::SelectCol(c, extend) => { if extend { self.cur = (rows - 1, c); } else { self.anchor = (0, c); self.cur = (rows - 1, c); } false }
            Deferred::SelectRow(r) => { self.anchor = (r, 0); self.cur = (r, ncols.saturating_sub(1)); false }
            Deferred::StartRename(c) => { self.rename = Some((c, project.sheets[sheet].cols[c].name.clone(), true)); false }
            Deferred::EndRename => { self.rename = None; false }
            Deferred::Rename(c, n) => { hist.push(project); project.sheets[sheet].cols[c].name = n; true }
            Deferred::Sort(c, desc) => { hist.push(project); project.sheets[sheet].sort_by(c, desc, &[]); true }
            Deferred::ToText(c) => { hist.push(project); project.sheets[sheet].cols[c].to_text(); true }
            Deferred::ToNumeric(c) => {
                hist.push(project);
                let bad = project.sheets[sheet].cols[c].to_numeric();
                if bad > 0 { self.notice = Some(format!("Converted to numeric — {bad} cell(s) could not be parsed and are now missing (*)")); }
                true
            }
            Deferred::InsertCol(c) => { hist.push(project); project.sheets[sheet].insert_col(c); shift_hidden(&mut self.hidden, c, true); true }
            Deferred::Hide(c) => {
                if self.visible(ncols).len() <= 1 { self.notice = Some("At least one column must remain visible".into()); return false; }
                self.hidden.insert(c);
                if self.cur.1 == c { self.cur.1 = self.step_col(c, true, ncols); if self.hidden.contains(&self.cur.1) { self.cur.1 = self.step_col(c, false, ncols); } self.anchor = self.cur; }
                self.notice = Some(format!("Hidden column {} (right-click any header to show hidden columns)", project.sheets[sheet].cols[c].name));
                false
            }
            Deferred::ShowAll => { self.hidden.clear(); self.notice = Some("All hidden columns restored".into()); false }
            Deferred::Summary(c) => { self.summary_request = Some(c); false }
            Deferred::ClearCol(c) => { hist.push(project); let ws = &mut project.sheets[sheet]; for r in 0..ws.rows { ws.cols[c].clear(r); } true }
            Deferred::DeleteCol(c) => { hist.push(project); project.sheets[sheet].delete_col(c); shift_hidden(&mut self.hidden, c, false); true }
            Deferred::AddCol => { hist.push(project); project.sheets[sheet].add_col(); true }
            Deferred::InsertRow(r) => { hist.push(project); project.sheets[sheet].insert_row(r); true }
            Deferred::DeleteRow(r) => { hist.push(project); project.sheets[sheet].delete_row(r); true }
        }
    }
}

enum Deferred {
    SelectAll, SelectCol(usize, bool), SelectRow(usize), StartRename(usize), EndRename, Rename(usize, String), Sort(usize, bool),
    ToText(usize), ToNumeric(usize), InsertCol(usize), ClearCol(usize), DeleteCol(usize), AddCol, InsertRow(usize), DeleteRow(usize),
    Hide(usize), ShowAll, Summary(usize),
}

/// Minitab-style address like "C3 Diameter · Row 5" (text columns are tagged C3-T)
pub fn address(ws: &Worksheet, cur: (usize, usize)) -> String {
    match ws.cols.get(cur.1) {
        Some(c) => format!("C{}{} {} · Row {}", cur.1 + 1, if c.is_numeric() { "" } else { "-T" }, c.name, cur.0 + 1),
        None => "No selection".into(),
    }
}
#[allow(dead_code)]
pub fn show_value(ws: &Worksheet, cur: (usize, usize)) -> String {
    ws.cols.get(cur.1).map(|c| c.display(cur.0)).unwrap_or_default()
}
#[allow(dead_code)]
pub fn fmt(x: f64) -> String { fmt_num(x) }
