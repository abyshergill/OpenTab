// Release builds on Windows run without a console window.
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

mod ai_tools;
mod analysis;
mod app;
mod calc;
mod data;
mod dialogs;
mod graph_editor;
mod grid;
mod ollama;
mod ollama_ui;
mod output;
mod plotview;
mod rng;
mod stats;
mod svgexport;
mod theme;
mod tools;

const ICON_SVG: &str = include_str!("../assets/icon.svg");

/// Rasterise the SVG app icon at the given size (RGBA, un-premultiplied).
fn render_icon(size: u32) -> Option<(Vec<u8>, resvg::tiny_skia::Pixmap)> {
    let tree = resvg::usvg::Tree::from_str(ICON_SVG, &resvg::usvg::Options::default()).ok()?;
    let mut pm = resvg::tiny_skia::Pixmap::new(size, size)?;
    let s = size as f32 / tree.size().width();
    resvg::render(&tree, resvg::tiny_skia::Transform::from_scale(s, s), &mut pm.as_mut());
    let mut rgba = Vec::with_capacity((size * size * 4) as usize);
    for p in pm.pixels() {
        let c = p.demultiply();
        rgba.extend_from_slice(&[c.red(), c.green(), c.blue(), c.alpha()]);
    }
    Some((rgba, pm))
}

fn main() -> eframe::Result {
    let args: Vec<String> = std::env::args().collect();
    if let Some(i) = args.iter().position(|a| a == "--export-icon") {
        // opentab --export-icon <file.png> [size]   (size defaults to 1024)
        let path = args.get(i + 1).cloned().unwrap_or("icon.png".into());
        let size = args.get(i + 2).and_then(|s| s.parse::<u32>().ok()).unwrap_or(1024).clamp(16, 4096);
        match render_icon(size) {
            Some((_, pm)) if pm.save_png(&path).is_ok() => println!("wrote {path}"),
            _ => { eprintln!("could not write {path}"); std::process::exit(1); }
        }
        return Ok(());
    }
    let demo = args.iter().any(|a| a == "--demo");
    let mut vp = egui::ViewportBuilder::default()
        .with_title("OpenTab")
        .with_app_id("opentab")
        .with_inner_size([1360.0, 840.0])
        .with_min_inner_size([960.0, 600.0]);
    if let Some((rgba, _)) = render_icon(256) {
        vp = vp.with_icon(egui::IconData { rgba, width: 256, height: 256 });
    }
    let options = eframe::NativeOptions { viewport: vp, ..Default::default() };
    eframe::run_native("OpenTab", options, Box::new(move |cc| Ok(Box::new(app::App::new(cc, demo)))))
}
