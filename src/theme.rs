use egui::{Color32, CornerRadius, FontFamily, FontId, Stroke, TextStyle, Visuals};

#[derive(Clone, Copy)]
pub struct Palette {
    pub dark: bool,
    pub bg: Color32,
    pub panel: Color32,
    pub card: Color32,
    pub card_alt: Color32,
    pub border: Color32,
    pub text: Color32,
    pub muted: Color32,
    pub accent: Color32,
    pub accent_soft: Color32,
    pub danger: Color32,
    pub warn: Color32,
    pub good: Color32,
    pub series: [Color32; 8],
}

const fn c(r: u8, g: u8, b: u8) -> Color32 { Color32::from_rgb(r, g, b) }

pub const DARK: Palette = Palette {
    dark: true,
    bg: c(15, 17, 26),
    panel: c(21, 24, 36),
    card: c(27, 31, 46),
    card_alt: c(33, 38, 56),
    border: c(48, 54, 78),
    text: c(228, 231, 242),
    muted: c(139, 147, 174),
    accent: c(129, 140, 248),
    accent_soft: c(49, 53, 105),
    danger: c(248, 113, 113),
    warn: c(251, 191, 36),
    good: c(52, 211, 153),
    series: [c(129, 140, 248), c(45, 212, 191), c(251, 146, 60), c(244, 114, 182), c(163, 230, 53), c(56, 189, 248), c(250, 204, 21), c(192, 132, 252)],
};

pub const LIGHT: Palette = Palette {
    dark: false,
    bg: c(243, 245, 250),
    panel: c(250, 251, 254),
    card: c(255, 255, 255),
    card_alt: c(241, 244, 251),
    border: c(222, 227, 240),
    text: c(28, 32, 51),
    muted: c(108, 116, 143),
    accent: c(79, 70, 229),
    accent_soft: c(224, 226, 255),
    danger: c(220, 38, 38),
    warn: c(217, 119, 6),
    good: c(5, 150, 105),
    series: [c(79, 70, 229), c(13, 148, 136), c(234, 88, 12), c(219, 39, 119), c(101, 163, 13), c(2, 132, 199), c(202, 138, 4), c(147, 51, 234)],
};

pub fn apply(ctx: &egui::Context, p: &Palette) {
    let mut v = if p.dark { Visuals::dark() } else { Visuals::light() };
    v.panel_fill = p.panel;
    v.window_fill = p.card;
    v.extreme_bg_color = p.bg;
    v.faint_bg_color = p.card_alt;
    v.code_bg_color = p.card_alt;
    v.window_stroke = Stroke::new(1.0, p.border);
    v.window_corner_radius = CornerRadius::same(14);
    v.menu_corner_radius = CornerRadius::same(10);
    v.window_shadow = egui::Shadow { offset: [0, 10], blur: 32, spread: 0, color: Color32::from_black_alpha(if p.dark { 120 } else { 40 }) };
    v.popup_shadow = v.window_shadow;
    v.hyperlink_color = p.accent;
    v.selection.bg_fill = p.accent_soft;
    v.selection.stroke = Stroke::new(1.0, p.accent);
    let r = CornerRadius::same(8);
    let w = &mut v.widgets;
    w.noninteractive.bg_fill = p.card;
    w.noninteractive.weak_bg_fill = p.card;
    w.noninteractive.bg_stroke = Stroke::new(1.0, p.border);
    v.override_text_color = Some(p.text);
    w.noninteractive.fg_stroke = Stroke::new(1.0, if p.dark { c(62, 70, 100) } else { c(200, 206, 224) });
    w.noninteractive.corner_radius = r;
    w.inactive.bg_fill = p.card_alt;
    w.inactive.weak_bg_fill = p.card_alt;
    w.inactive.bg_stroke = Stroke::new(1.0, p.border);
    w.inactive.fg_stroke = Stroke::new(1.0, p.text);
    w.inactive.corner_radius = r;
    w.hovered.bg_fill = p.accent_soft;
    w.hovered.weak_bg_fill = p.accent_soft;
    w.hovered.bg_stroke = Stroke::new(1.0, p.accent);
    w.hovered.fg_stroke = Stroke::new(1.5, p.text);
    w.hovered.corner_radius = r;
    let act_bg = if p.dark { p.accent } else { p.accent_soft };
    w.active.bg_fill = act_bg;
    w.active.weak_bg_fill = act_bg;
    w.active.bg_stroke = Stroke::new(1.0, p.accent);
    w.active.fg_stroke = Stroke::new(1.5, if p.dark { Color32::WHITE } else { p.text });
    w.active.corner_radius = r;
    w.open.bg_fill = p.accent_soft;
    w.open.weak_bg_fill = p.accent_soft;
    w.open.corner_radius = r;
    // Pin egui's theme to ours. Otherwise egui follows the operating system's
    // light/dark setting, and on first launch our colours could land in the
    // other theme's slot (wrong text colours until the theme was toggled).
    let theme = if p.dark { egui::Theme::Dark } else { egui::Theme::Light };
    ctx.set_theme(theme);
    ctx.set_visuals_of(theme, v);
    ctx.global_style_mut(|s| {
        s.spacing.item_spacing = egui::vec2(8.0, 7.0);
        s.spacing.button_padding = egui::vec2(12.0, 6.0);
        s.spacing.menu_margin = egui::Margin::same(8);
        s.spacing.window_margin = egui::Margin::same(16);
        s.spacing.interact_size.y = 28.0;
        s.spacing.scroll.bar_width = 8.0;
        s.text_styles.insert(TextStyle::Heading, FontId::new(20.0, FontFamily::Proportional));
        s.text_styles.insert(TextStyle::Body, FontId::new(14.0, FontFamily::Proportional));
        s.text_styles.insert(TextStyle::Button, FontId::new(14.0, FontFamily::Proportional));
        s.text_styles.insert(TextStyle::Small, FontId::new(11.5, FontFamily::Proportional));
        s.text_styles.insert(TextStyle::Monospace, FontId::new(13.0, FontFamily::Monospace));
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    /// First launch on a PC whose system theme differs from OpenTab's: OpenTab
    /// applies its palette before the first frame, then the first frame reports
    /// the OS theme. The palette must still be what egui draws with.
    #[test]
    fn palette_survives_the_first_frame_whatever_the_system_theme() {
        for (system, ours) in [(egui::Theme::Light, DARK), (egui::Theme::Dark, LIGHT)] {
            let ctx = egui::Context::default(); // follows the system theme, like eframe
            apply(&ctx, &ours);
            let input = egui::RawInput { system_theme: Some(system), ..Default::default() };
            let mut out = ctx.run_ui(input, |_| {});
            out.textures_delta.clear();
            let v = ctx.global_style().visuals.clone();
            assert_eq!(v.dark_mode, ours.dark, "system {system:?}");
            assert_eq!(v.override_text_color, Some(ours.text), "system {system:?}");
            assert_eq!(v.panel_fill, ours.panel, "system {system:?}");
        }
    }
}
