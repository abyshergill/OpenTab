//! Renders a PlotSpec with egui_plot (or a custom painter for pie charts).
use crate::output::{Item, PlotSpec};
use crate::theme::Palette;
use egui::{Color32, Pos2, Sense, Stroke, Ui, Vec2};
use egui_plot::{Bar, BarChart, BoxElem, BoxPlot, BoxSpread, HLine, Legend, Line, LineStyle, Plot, PlotPoint, PlotPoints, Points, Polygon, Text, VLine};

fn fill(c: Color32, a: u8) -> Color32 { Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), a) }

pub fn show(ui: &mut Ui, spec: &PlotSpec, id: &str, pal: &Palette) {
    if let Some(slices) = &spec.pie {
        pie(ui, slices, spec.height, pal);
        return;
    }
    let ticks = spec.x_ticks.clone();
    let mut plot = Plot::new(id.to_string())
        .height(spec.height)
        .allow_scroll(false)
        .allow_zoom(false)
        .allow_boxed_zoom(true)
        .allow_double_click_reset(true)
        .x_axis_label(spec.x_label.clone())
        .y_axis_label(spec.y_label.clone())
        .show_grid(true)
        .grid_color(pal.muted);
    if !ticks.is_empty() {
        plot = plot.x_axis_formatter(move |mark, _| {
            ticks.iter().find(|(x, _)| (x - mark.value).abs() < 1e-6).map(|(_, l)| l.clone()).unwrap_or_default()
        });
    }
    if spec.legend { plot = plot.legend(Legend::default()); }
    let pal = *pal;
    plot.show(ui, |pu| {
        for item in &spec.items {
            match item {
                Item::Line { name, pts, tone, dashed, width } => {
                    let mut l = Line::new(name.clone(), PlotPoints::from(pts.clone())).color(pal.tone(*tone)).width(*width);
                    if *dashed { l = l.style(LineStyle::dashed_loose()); }
                    pu.line(l);
                }
                Item::Points { name, pts, tone, radius } => {
                    if pts.is_empty() { continue; }
                    pu.points(Points::new(name.clone(), PlotPoints::from(pts.clone())).color(pal.tone(*tone)).radius(*radius).filled(true));
                }
                Item::Bars { name, bars, tone } => {
                    let c = pal.tone(*tone);
                    let b: Vec<Bar> = bars.iter().map(|(x, h, w)| Bar::new(*x, *h).width(*w).fill(fill(c, 200)).stroke(Stroke::new(1.0, c))).collect();
                    pu.bar_chart(BarChart::new(name.clone(), b).color(c));
                }
                Item::StackBars { name, bars, tone } => {
                    let c = pal.tone(*tone);
                    let b: Vec<Bar> = bars.iter().map(|(x, base, top, w)| Bar::new(*x, top - base).base_offset(*base).width(*w).fill(fill(c, 210)).stroke(Stroke::new(1.0, c))).collect();
                    pu.bar_chart(BarChart::new(name.clone(), b).color(c));
                }
                Item::Boxes { name, boxes, tone, w } => {
                    let c = pal.tone(*tone);
                    let b: Vec<BoxElem> = boxes.iter().map(|(x, s)| BoxElem::new(*x, BoxSpread::new(s[0], s[1], s[2], s[3], s[4])).box_width(*w).whisker_width(*w * 0.45).fill(fill(c, 70)).stroke(Stroke::new(1.6, c))).collect();
                    pu.box_plot(BoxPlot::new(name.clone(), b).color(c));
                }
                Item::HLine { name, y, tone, dashed } => {
                    let mut l = HLine::new(name.clone(), *y).color(pal.tone(*tone)).width(1.6);
                    if *dashed { l = l.style(LineStyle::dashed_loose()); }
                    pu.hline(l);
                }
                Item::VLine { name, x, tone, dashed } => {
                    let mut l = VLine::new(name.clone(), *x).color(pal.tone(*tone)).width(1.6);
                    if *dashed { l = l.style(LineStyle::dashed_loose()); }
                    pu.vline(l);
                }
                Item::Text { x, y, text, tone } => {
                    pu.text(Text::new("", PlotPoint::new(*x, *y), egui::RichText::new(text.clone()).size(11.0).color(pal.tone(*tone))).anchor(egui::Align2::CENTER_BOTTOM));
                }
                Item::Band { name, xs, lo, hi, tone } => {
                    let c = pal.tone(*tone);
                    let mut poly: Vec<[f64; 2]> = xs.iter().zip(hi).map(|(x, y)| [*x, *y]).collect();
                    poly.extend(xs.iter().zip(lo).rev().map(|(x, y)| [*x, *y]));
                    pu.polygon(Polygon::new(name.clone(), PlotPoints::from(poly)).fill_color(fill(c, 38)).stroke(Stroke::new(1.0, fill(c, 140))));
                }
            }
        }
    });
}

fn pie(ui: &mut Ui, slices: &[(String, f64)], height: f32, pal: &Palette) {
    let total: f64 = slices.iter().map(|s| s.1).sum();
    if total <= 0.0 { return; }
    let (rect, _) = ui.allocate_exact_size(Vec2::new(ui.available_width(), height), Sense::hover());
    let painter = ui.painter_at(rect);
    let r = (rect.height() * 0.42).min(rect.width() * 0.3);
    let center = Pos2::new(rect.left() + r + 40.0, rect.center().y);
    let mut a0 = -std::f32::consts::FRAC_PI_2;
    for (i, (name, v)) in slices.iter().enumerate() {
        let frac = (*v / total) as f32;
        let a1 = a0 + frac * std::f32::consts::TAU;
        let steps = ((frac * 90.0) as usize).max(2);
        let mut pts = vec![center];
        for k in 0..=steps { let a = a0 + (a1 - a0) * k as f32 / steps as f32; pts.push(center + Vec2::new(a.cos(), a.sin()) * r); }
        painter.add(egui::Shape::convex_polygon(pts, pal.series[i % 8], Stroke::new(2.0, pal.card)));
        // legend
        let ly = rect.top() + 24.0 + i as f32 * 24.0;
        let lx = center.x + r + 60.0;
        painter.rect_filled(egui::Rect::from_min_size(Pos2::new(lx, ly - 7.0), Vec2::splat(14.0)), 4.0, pal.series[i % 8]);
        painter.text(Pos2::new(lx + 22.0, ly), egui::Align2::LEFT_CENTER, format!("{}   {} ({:.1}%)", name, crate::data::fmt_num(*v), 100.0 * frac as f64), egui::FontId::proportional(13.0), pal.text);
        if frac > 0.05 {
            let am = (a0 + a1) / 2.0;
            painter.text(center + Vec2::new(am.cos(), am.sin()) * r * 0.65, egui::Align2::CENTER_CENTER, format!("{:.0}%", 100.0 * frac), egui::FontId::proportional(13.0), Color32::WHITE);
        }
        a0 = a1;
    }
}
