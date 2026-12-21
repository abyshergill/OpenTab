//! Renders a PlotSpec with egui_plot (or a custom painter for pie charts), honouring its GraphStyle.
use crate::output::{limit_color, parse_hex, value_text, GraphStyle, Item, PlotSpec, Tone};
use crate::theme::Palette;
use egui::{Color32, FontFamily, FontId, Pos2, RichText, Sense, Stroke, TextStyle, Ui, Vec2};
use egui_plot::{AxisHints, Bar, BarChart, BoxElem, BoxPlot, BoxSpread, Corner, GridMark, HLine, HPlacement, Legend, Line, LineStyle, Plot, PlotPoint, PlotPoints, Points, Polygon, Text, VLine};

fn fill(c: Color32, a: u8) -> Color32 { Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), a) }

fn luminance(c: Color32) -> f32 {
    let ch = |v: u8| { let v = v as f32 / 255.0; if v <= 0.04045 { v / 12.92 } else { ((v + 0.055) / 1.055).powf(2.4) } };
    0.2126 * ch(c.r()) + 0.7152 * ch(c.g()) + 0.0722 * ch(c.b())
}
/// Dark or white text, whichever reads better on `bg`.
pub fn contrast_text(bg: Color32) -> Color32 { if luminance(bg) > 0.56 { Color32::from_rgb(20, 24, 36) } else { Color32::WHITE } }

/// The theme palette merged with a graph's own style overrides.
#[derive(Clone)]
pub struct Colors {
    pub bg: Color32,
    pub plot_bg: Color32,
    pub text: Color32,
    pub muted: Color32,
    pub border: Color32,
    pub grid: Color32,
    pub series: Vec<Color32>,
    pub accent: Color32,
    pub danger: Color32,
    pub warn: Color32,
    pub good: Color32,
}

impl Colors {
    pub fn resolve(st: &GraphStyle, pal: &Palette) -> Colors {
        let bg = parse_hex(&st.bg_color).unwrap_or(pal.card_alt);
        let plot_bg = parse_hex(&st.plot_bg_color).unwrap_or(bg);
        let (text, muted, border) = match (parse_hex(&st.bg_color), parse_hex(&st.text_color)) {
            (_, Some(t)) => (t, t, pal.border),
            (Some(b), None) => if luminance(b) > 0.52 {
                (Color32::from_rgb(24, 29, 46), Color32::from_rgb(90, 99, 125), Color32::from_rgb(212, 220, 233))
            } else {
                (Color32::from_rgb(230, 234, 245), Color32::from_rgb(148, 158, 184), Color32::from_rgb(48, 55, 80))
            },
            (None, None) => (pal.text, pal.muted, pal.border),
        };
        let preset: Vec<Color32> = st.preset_colors().iter().filter_map(|h| parse_hex(h)).collect();
        let base = if preset.is_empty() { pal.series.to_vec() } else { preset };
        let series: Vec<Color32> = (0..base.len().max(12)).map(|i| st.custom_colors.get(&i).and_then(|h| parse_hex(h)).unwrap_or(base[i % base.len()])).collect();
        let accent = parse_hex(&st.accent_color).unwrap_or(if st.palette_name != "theme" { series[0] } else { pal.accent });
        Colors {
            bg, plot_bg, text, muted, border, grid: parse_hex(&st.grid_color).unwrap_or(border), accent,
            danger: parse_hex(&st.danger_color).unwrap_or(pal.danger), warn: pal.warn, good: pal.good, series,
        }
    }
    pub fn tone(&self, t: Tone) -> Color32 {
        match t {
            Tone::Series(i) => self.series[i % self.series.len()],
            Tone::Danger => self.danger, Tone::Warn => self.warn, Tone::Good => self.good, Tone::Muted => self.muted, Tone::Accent => self.accent,
        }
    }
}

fn family(st: &GraphStyle) -> FontFamily { if st.monospace() { FontFamily::Monospace } else { FontFamily::Proportional } }

/// Graph title (+ optional subtitle) styled from the GraphStyle.
pub fn title(ui: &mut Ui, spec: &PlotSpec, cols: &Colors) {
    let st = &spec.style;
    let layout = match st.title_align.as_str() {
        "center" => egui::Layout::top_down(egui::Align::Center),
        "right" => egui::Layout::top_down(egui::Align::Max),
        _ => egui::Layout::top_down(egui::Align::Min),
    };
    ui.with_layout(layout, |ui| {
        let mut t = RichText::new(&spec.title).font(FontId::new(st.title_size, family(st))).color(cols.text);
        if st.title_bold { t = t.strong(); }
        if st.title_italic { t = t.italics(); }
        ui.label(t);
        if !st.subtitle.trim().is_empty() {
            ui.label(RichText::new(st.subtitle.trim()).font(FontId::new((st.title_size - 2.2).max(10.0), family(st))).color(cols.muted));
        }
    });
}

/// Draw the plot body. Returns the plot widget's response (for double-click / context menus).
pub fn show(ui: &mut Ui, spec: &PlotSpec, id: &str, pal: &Palette) -> egui::Response {
    let st = &spec.style;
    let cols = Colors::resolve(st, pal);
    if let Some(slices) = &spec.pie {
        return pie(ui, slices, spec.height, st, &cols);
    }
    ui.scope(|ui| {
        // egui_plot reads the plot background, text colour and tick font from the ui style
        ui.visuals_mut().extreme_bg_color = cols.plot_bg;
        ui.visuals_mut().override_text_color = Some(cols.muted);
        ui.style_mut().text_styles.insert(TextStyle::Body, FontId::new(st.tick_size, family(st)));
        let label = |s: &str| {
            let mut t = RichText::new(s).font(FontId::new(st.label_size, family(st))).color(cols.muted);
            if st.label_bold { t = t.strong(); }
            if st.label_italic { t = t.italics(); }
            t
        };
        let mut plot = Plot::new(id.to_string())
            .height(spec.height)
            .allow_scroll(false)
            .allow_zoom(false)
            .allow_boxed_zoom(true)
            .allow_double_click_reset(false)
            .show_grid(st.grid_style != "none")
            .grid_color(cols.grid)
            .x_axis_label(label(&spec.x_label));
        let mut y_axes = vec![AxisHints::new_y().label(label(&spec.y_label))];
        if let Some(total) = spec.pareto_total.filter(|t| *t > 0.0) {
            // secondary axis space; the 0–100 % labels are painted below at round percentages
            y_axes.push(AxisHints::new_y().placement(HPlacement::Right).label(label("Cumulative %")).formatter(|_, _| String::new()).min_thickness(44.0));
            plot = plot.include_y(0.0).include_y(total * 1.12);
        }
        if !spec.y_ticks.is_empty() {
            let t = spec.y_ticks.clone();
            y_axes[0] = y_axes[0].clone().formatter(move |m, _| t.iter().find(|(y, _)| (y - m.value).abs() < 1e-6).map(|(_, l)| l.clone()).unwrap_or_default());
            let marks: Vec<f64> = spec.y_ticks.iter().map(|t| t.0).collect();
            plot = plot.y_grid_spacer(move |_| marks.iter().map(|v| GridMark { value: *v, step_size: 1.0 }).collect());
        }
        plot = plot.custom_y_axes(y_axes);
        if !spec.x_ticks.is_empty() {
            let ticks = spec.x_ticks.clone();
            plot = plot.x_axis_formatter(move |mark, _| ticks.iter().find(|(x, _)| (x - mark.value).abs() < 1e-6).map(|(_, l)| l.clone()).unwrap_or_default());
            let marks: Vec<f64> = spec.x_ticks.iter().map(|t| t.0).collect();
            plot = plot.x_grid_spacer(move |_| marks.iter().map(|v| GridMark { value: *v, step_size: 1.0 }).collect());
        }
        // reference lines and limits are drawn apart from the statistical items, so editing never removes built-in lines
        let strokes = spec.limit_strokes();
        let limits_x = spec.limit_axis() == "X";
        let ref_x: &[f64] = if spec.x_ticks.is_empty() { &spec.ref_x } else { &[] };
        let ref_y: &[f64] = if spec.y_ticks.is_empty() { &spec.ref_y } else { &[] };
        for v in ref_x.iter().chain(strokes.iter().filter(|s| limits_x && s.0.is_none()).map(|s| &s.2)) { plot = plot.include_x(*v); }
        for v in ref_y.iter().chain(strokes.iter().filter(|s| !limits_x || s.0.is_some()).map(|s| &s.2)) { plot = plot.include_y(*v); }
        let show_legend = (!strokes.is_empty() || spec.legend || st.legend_pos != "best") && st.legend_pos != "none";
        if show_legend {
            let corner = match st.legend_pos.as_str() { "upper left" => Corner::LeftTop, "lower right" => Corner::RightBottom, "lower left" => Corner::LeftBottom, _ => Corner::RightTop };
            plot = plot.legend(Legend::default().position(corner).text_style(TextStyle::Body));
        }
        let (lw, mk, alpha) = (st.line_scale.max(0.3), st.marker_scale.max(0.3), (st.bar_alpha.clamp(0.15, 1.0) * 255.0) as u8);
        let resp = plot.show(ui, |pu| {
            for item in &spec.drawn_items() {
                match item {
                    Item::Line { name, pts, tone, dashed, width } => {
                        let pts: Vec<[f64; 2]> = pts.iter().filter(|p| p[0].is_finite() && p[1].is_finite()).copied().collect();
                        let mut l = Line::new(name.clone(), PlotPoints::from(pts)).color(cols.tone(*tone)).width(*width * lw);
                        if *dashed { l = l.style(LineStyle::dashed_loose()); }
                        pu.line(l);
                    }
                    Item::Points { name, pts, tone, radius } => {
                        let pts: Vec<[f64; 2]> = pts.iter().filter(|p| p[0].is_finite() && p[1].is_finite()).copied().collect();
                        if pts.is_empty() { continue; }
                        pu.points(Points::new(name.clone(), PlotPoints::from(pts)).color(cols.tone(*tone)).radius(*radius * mk).filled(true));
                    }
                    Item::Bars { name, bars, tone } => {
                        let c = cols.tone(*tone);
                        let b: Vec<Bar> = bars.iter().map(|(x, h, w)| Bar::new(*x, *h).width(*w).fill(fill(c, alpha)).stroke(Stroke::new(1.0, c))).collect();
                        pu.bar_chart(BarChart::new(name.clone(), b).color(c));
                    }
                    Item::HBars { name, bars, tone } => {
                        let c = cols.tone(*tone);
                        let b: Vec<Bar> = bars.iter().map(|(y, len, w)| Bar::new(*y, *len).width(*w).fill(fill(c, alpha)).stroke(Stroke::new(1.0, c))).collect();
                        pu.bar_chart(BarChart::new(name.clone(), b).color(c).horizontal());
                    }
                    Item::StackBars { name, bars, tone } => {
                        let c = cols.tone(*tone);
                        let b: Vec<Bar> = bars.iter().map(|(x, base, top, w)| Bar::new(*x, top - base).base_offset(*base).width(*w).fill(fill(c, alpha)).stroke(Stroke::new(1.0, c))).collect();
                        pu.bar_chart(BarChart::new(name.clone(), b).color(c));
                    }
                    Item::Boxes { name, boxes, tone, w } => {
                        let c = cols.tone(*tone);
                        let b: Vec<BoxElem> = boxes.iter().map(|(x, s)| BoxElem::new(*x, BoxSpread::new(s[0], s[1], s[2], s[3], s[4])).box_width(*w).whisker_width(*w * 0.45).fill(fill(c, 70)).stroke(Stroke::new(1.6 * lw, c))).collect();
                        pu.box_plot(BoxPlot::new(name.clone(), b).color(c));
                    }
                    Item::HLine { name, y, tone, dashed } => {
                        if !y.is_finite() { continue; }
                        let mut l = HLine::new(name.clone(), *y).color(cols.tone(*tone)).width(1.6 * lw);
                        if *dashed { l = l.style(LineStyle::dashed_loose()); }
                        pu.hline(l);
                    }
                    Item::VLine { name, x, tone, dashed } => {
                        if !x.is_finite() { continue; }
                        let mut l = VLine::new(name.clone(), *x).color(cols.tone(*tone)).width(1.6 * lw);
                        if *dashed { l = l.style(LineStyle::dashed_loose()); }
                        pu.vline(l);
                    }
                    Item::Text { x, y, text, tone } => {
                        if !(x.is_finite() && y.is_finite()) { continue; }
                        pu.text(Text::new("", PlotPoint::new(*x, *y), RichText::new(text.clone()).size((st.tick_size - 0.5).max(9.0)).color(cols.tone(*tone))).anchor(egui::Align2::CENTER_BOTTOM));
                    }
                    Item::Band { name, xs, lo, hi, tone } => {
                        let c = cols.tone(*tone);
                        let mut poly: Vec<[f64; 2]> = xs.iter().zip(hi).map(|(x, y)| [*x, *y]).collect();
                        poly.extend(xs.iter().zip(lo).rev().map(|(x, y)| [*x, *y]));
                        pu.polygon(Polygon::new(name.clone(), PlotPoints::from(poly)).fill_color(fill(c, 38)).stroke(Stroke::new(1.0, fill(c, 140))));
                    }
                }
            }
            let width = 1.25 * lw;
            for (center, w, v, name) in &strokes {
                let c = limit_color(name, pal.dark);
                match (center, w) {
                    (Some(x), Some(w)) => pu.line(Line::new(name.to_string(), PlotPoints::from(vec![[x - w / 2.0, *v], [x + w / 2.0, *v]])).color(c).width(width).style(LineStyle::dashed_loose())),
                    _ if limits_x => pu.vline(VLine::new(name.to_string(), *v).color(c).width(width).style(LineStyle::dashed_loose())),
                    _ => pu.hline(HLine::new(name.to_string(), *v).color(c).width(width).style(LineStyle::dashed_loose())),
                }
            }
            for x in ref_x { pu.vline(VLine::new("", *x).color(cols.danger).width(width).style(LineStyle::dashed_loose())); }
            for y in ref_y { pu.hline(HLine::new("", *y).color(cols.danger).width(width).style(LineStyle::dashed_loose())); }
        });
        let frame = *resp.transform.frame();
        {
            // value labels at the end of each limit / reference line, on a plot-coloured backing
            let painter = ui.painter_at(frame);
            let font = FontId::new(st.tick_size, family(st));
            let at = |x: f64, y: f64| resp.transform.position_from_point(&PlotPoint::new(x, y));
            let label = |pos: Pos2, anchor: egui::Align2, text: String, color: Color32| {
                let galley = painter.layout_no_wrap(text, font.clone(), color);
                let rect = anchor.anchor_size(pos, galley.size());
                painter.rect_filled(rect.expand(1.5), 2.0, fill(cols.plot_bg, 217));
                painter.galley(rect.min, galley, color);
            };
            for (center, w, v, name) in &strokes {
                let c = limit_color(name, pal.dark);
                match (center, w) {
                    (Some(x), Some(w)) => label(at(x + w / 2.0, *v) + Vec2::new(3.0, 0.0), egui::Align2::LEFT_CENTER, value_text(*v), c),
                    _ if limits_x => label(Pos2::new(at(*v, 0.0).x, frame.top() + 3.0), egui::Align2::CENTER_TOP, value_text(*v), c),
                    _ => label(Pos2::new(frame.right() - 3.0, at(0.0, *v).y), egui::Align2::RIGHT_CENTER, value_text(*v), c),
                }
            }
            for x in ref_x { label(Pos2::new(at(*x, 0.0).x, frame.top() + 3.0), egui::Align2::CENTER_TOP, value_text(*x), cols.danger); }
            for y in ref_y { label(Pos2::new(frame.right() - 3.0, at(0.0, *y).y), egui::Align2::RIGHT_CENTER, value_text(*y), cols.danger); }
        }
        if st.spine_style == "box" {
            ui.painter().rect_stroke(frame, 0.0, Stroke::new(1.0, cols.border), egui::StrokeKind::Inside);
        }
        if let Some(total) = spec.pareto_total.filter(|t| *t > 0.0) {
            let painter = ui.painter_at(frame.expand2(Vec2::new(48.0, 8.0)));
            let x_hi = resp.transform.bounds().max()[0];
            for pct in [0.0, 20.0, 40.0, 60.0, 80.0, 100.0] {
                let p = resp.transform.position_from_point(&PlotPoint::new(x_hi, total * pct / 100.0));
                painter.line_segment([Pos2::new(frame.right(), p.y), Pos2::new(frame.right() + 4.0, p.y)], Stroke::new(1.0, cols.muted));
                painter.text(Pos2::new(frame.right() + 7.0, p.y), egui::Align2::LEFT_CENTER, format!("{pct:.0}%"), FontId::new(st.tick_size, family(st)), cols.muted);
            }
        }
        resp.response
    }).inner
}

fn pie(ui: &mut Ui, slices: &[(String, f64)], height: f32, st: &GraphStyle, cols: &Colors) -> egui::Response {
    let vals: Vec<&(String, f64)> = slices.iter().filter(|s| s.1 > 0.0).collect();
    let total: f64 = vals.iter().map(|s| s.1).sum();
    let (rect, resp) = ui.allocate_exact_size(Vec2::new(ui.available_width(), height), Sense::click());
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, 8.0, cols.plot_bg);
    if total <= 0.0 {
        painter.text(rect.center(), egui::Align2::CENTER_CENTER, "No positive values to chart", FontId::proportional(13.0), cols.muted);
        return resp;
    }
    let r = (rect.height() * 0.42).min(rect.width() * 0.3);
    let center = Pos2::new(rect.left() + r + 40.0, rect.center().y);
    let alpha = (st.bar_alpha.clamp(0.15, 1.0) * 255.0) as u8;
    let mut a0 = -std::f32::consts::FRAC_PI_2;
    for (i, (name, v)) in vals.iter().enumerate() {
        let c = cols.series[i % cols.series.len()];
        let frac = (*v / total) as f32;
        let a1 = a0 + frac * std::f32::consts::TAU;
        let steps = ((frac * 90.0) as usize).max(2);
        let mut pts = vec![center];
        for k in 0..=steps { let a = a0 + (a1 - a0) * k as f32 / steps as f32; pts.push(center + Vec2::new(a.cos(), a.sin()) * r); }
        painter.add(egui::Shape::convex_polygon(pts, fill(c, alpha), Stroke::new(2.0, cols.plot_bg)));
        if st.legend_pos != "none" {
            let ly = rect.top() + 24.0 + i as f32 * 24.0;
            let lx = center.x + r + 60.0;
            painter.rect_filled(egui::Rect::from_min_size(Pos2::new(lx, ly - 7.0), Vec2::splat(14.0)), 4.0, c);
            painter.text(Pos2::new(lx + 22.0, ly), egui::Align2::LEFT_CENTER, format!("{}   {} ({:.1}%)", name, crate::data::fmt_num(*v), 100.0 * frac as f64), FontId::new(st.tick_size + 1.5, family(st)), cols.text);
        }
        if frac > 0.045 {
            let am = (a0 + a1) / 2.0;
            painter.text(center + Vec2::new(am.cos(), am.sin()) * r * 0.65, egui::Align2::CENTER_CENTER, format!("{:.0}%", 100.0 * frac), FontId::new(st.tick_size + 1.5, family(st)), contrast_text(c));
        }
        a0 = a1;
    }
    resp
}
