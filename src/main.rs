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
    let smoke = args.iter().any(|a| a == "--smoke-test");
    let fallback_run = args.iter().any(|a| a == "--fallback");
    startlog::begin(fallback_run);
    startlog::install_panic_hook(smoke);

    // wgpu (DirectX 12 / Vulkan / Metal) is the default renderer; OpenGL (glow) is
    // the fallback for older graphics drivers. Choose with --renderer glow|wgpu or
    // the OPENTAB_RENDERER environment variable.
    let wanted = args.iter().position(|a| a == "--renderer").and_then(|i| args.get(i + 1).cloned())
        .or_else(|| std::env::var("OPENTAB_RENDERER").ok());
    let renderer = match wanted.as_deref() { Some("glow") | Some("opengl") | Some("gl") => eframe::Renderer::Glow, _ => eframe::Renderer::Wgpu };
    startlog::line(&format!("OpenTab {} starting on {} {} with the {renderer} renderer", env!("CARGO_PKG_VERSION"), std::env::consts::OS, std::env::consts::ARCH));

    let mut vp = egui::ViewportBuilder::default()
        .with_title("OpenTab")
        .with_app_id("opentab")
        .with_inner_size([1360.0, 840.0])
        .with_min_inner_size([960.0, 600.0]);
    if let Some((rgba, _)) = render_icon(256) {
        vp = vp.with_icon(egui::IconData { rgba, width: 256, height: 256 });
    }
    let options = eframe::NativeOptions { viewport: vp, renderer, ..Default::default() };
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        eframe::run_native("OpenTab", options, Box::new(move |cc| {
            startlog::line("window created");
            let app = app::App::new(cc, demo);
            Ok(if smoke { Box::new(SmokeTest { app, frames: 0 }) as Box<dyn eframe::App> } else { Box::new(app) })
        }))
    }));
    let err = match result {
        Ok(Ok(())) => { startlog::line("closed normally"); return Ok(()); }
        Ok(Err(e)) => format!("{e}"),
        Err(_) => "the program stopped unexpectedly (details above)".to_string(),
    };
    startlog::line(&format!("could not start with the {renderer} renderer: {err}"));

    // First failure with wgpu: try again in a new process with OpenGL. A new process
    // is needed because a window event loop can only be created once per process.
    if renderer == eframe::Renderer::Wgpu && !fallback_run {
        startlog::line("retrying with the OpenGL (glow) renderer");
        let mut cmd_args: Vec<String> = args[1..].iter().filter(|a| *a != "--renderer" && *a != "wgpu").cloned().collect();
        cmd_args.extend(["--renderer".into(), "glow".into(), "--fallback".into()]);
        if let Ok(exe) = std::env::current_exe() {
            match std::process::Command::new(exe).args(&cmd_args).status() {
                Ok(st) => std::process::exit(st.code().unwrap_or(1)),
                Err(e) => startlog::line(&format!("could not relaunch: {e}")),
            }
        }
    }
    if !smoke { startlog::show_error(&err); }
    std::process::exit(1);
}

/// `--smoke-test`: open the window, draw 60 frames, then close and exit 0.
/// Used by CI to prove the app really starts on Windows, macOS and Linux.
struct SmokeTest { app: app::App, frames: u32 }

impl eframe::App for SmokeTest {
    fn ui(&mut self, ui: &mut egui::Ui, frame: &mut eframe::Frame) {
        eframe::App::ui(&mut self.app, ui, frame);
        self.frames += 1;
        if self.frames == 60 {
            startlog::line("smoke test passed: 60 frames drawn");
            ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close);
        }
        ui.ctx().request_repaint();
    }
}

/// A small start-up log, so a failure is never silent (Windows release builds have
/// no console). Written to %LOCALAPPDATA%\OpenTab\opentab.log on Windows and
/// ~/.opentab/opentab.log elsewhere.
mod startlog {
    use std::io::Write;
    use std::path::PathBuf;

    pub fn path() -> Option<PathBuf> {
        let dir = if cfg!(windows) {
            std::env::var_os("LOCALAPPDATA").map(|d| PathBuf::from(d).join("OpenTab"))
        } else {
            std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".opentab"))
        }?;
        std::fs::create_dir_all(&dir).ok()?;
        Some(dir.join("opentab.log"))
    }

    /// Start a fresh log, or append when this is the fallback relaunch.
    pub fn begin(append: bool) {
        if let Some(p) = path() {
            let _ = std::fs::OpenOptions::new().create(true).write(true).append(append).truncate(!append).open(p);
        }
    }

    pub fn line(msg: &str) {
        eprintln!("{msg}");
        if let Some(p) = path() {
            if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(p) {
                let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
                let _ = writeln!(f, "[{t}] {msg}");
            }
        }
    }

    pub fn install_panic_hook(_smoke: bool) {
        std::panic::set_hook(Box::new(|info| {
            let msg = info.payload().downcast_ref::<&str>().map(|s| s.to_string())
                .or_else(|| info.payload().downcast_ref::<String>().cloned())
                .unwrap_or_else(|| "unknown error".into());
            let at = info.location().map(|l| format!(" at {}:{}", l.file(), l.line())).unwrap_or_default();
            line(&format!("PANIC: {msg}{at}"));
        }));
    }

    /// Tell the user in a native message box (on Windows, a Win32 MessageBox).
    pub fn show_error(err: &str) {
        let where_ = path().map(|p| p.display().to_string()).unwrap_or_else(|| "(no log file)".into());
        let _ = rfd::MessageDialog::new()
            .set_level(rfd::MessageLevel::Error)
            .set_title("OpenTab could not start")
            .set_description(format!(
                "OpenTab could not open its window.\n\n{err}\n\nUpdating your graphics driver usually fixes this. \
                 The details are in:\n{where_}\n\nPlease attach that file to an issue at github.com/abyshergill/OpenTab/issues"))
            .set_buttons(rfd::MessageButtons::Ok)
            .show();
    }
}
