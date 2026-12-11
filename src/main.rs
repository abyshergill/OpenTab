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
mod splash;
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
    splash::mark_start();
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
    startlog::begin();
    startlog::install_panic_hook();

    // wgpu (DirectX 12 / Vulkan / Metal) is the default renderer; OpenGL (glow) is
    // the fallback for older graphics drivers. Choose with --renderer glow|wgpu or
    // the OPENTAB_RENDERER environment variable.
    let wanted = args.iter().position(|a| a == "--renderer").and_then(|i| args.get(i + 1).cloned())
        .or_else(|| std::env::var("OPENTAB_RENDERER").ok());
    let renderer = match wanted.as_deref() { Some("glow") | Some("opengl") | Some("gl") => eframe::Renderer::Glow, _ => eframe::Renderer::Wgpu };
    startlog::line(&format!("OpenTab {} starting on {} {} with the {renderer} renderer (pid {})",
        env!("CARGO_PKG_VERSION"), std::env::consts::OS, std::env::consts::ARCH, std::process::id()));

    let icon = render_icon(256);
    // Windows: a native splash appears at once, before the graphics start.
    splash::native::show(render_icon(128).map(|(rgba, _)| rgba), 128);

    // Watchdog: if the window has not drawn anything after a while, the graphics
    // driver is stuck. With wgpu, start again with OpenGL instead of hanging.
    let timeout = std::env::var("OPENTAB_START_TIMEOUT").ok().and_then(|s| s.parse().ok()).unwrap_or(30u64);
    {
        let args = args.clone();
        let can_fallback = renderer == eframe::Renderer::Wgpu && !fallback_run;
        std::thread::spawn(move || {
            while splash::elapsed() < std::time::Duration::from_secs(timeout) {
                if splash::first_frame_drawn() { return; }
                std::thread::sleep(std::time::Duration::from_millis(200));
            }
            if splash::first_frame_drawn() { return; }
            startlog::line(&format!("no frame drawn after {timeout} s: the graphics driver seems stuck"));
            if can_fallback { relaunch_with_opengl(&args); }
        });
    }

    let mut vp = egui::ViewportBuilder::default()
        .with_title("OpenTab")
        .with_app_id("opentab")
        .with_inner_size([1360.0, 840.0])
        .with_min_inner_size([960.0, 600.0]);
    if let Some((rgba, _)) = icon {
        vp = vp.with_icon(egui::IconData { rgba, width: 256, height: 256 });
    }
    let options = eframe::NativeOptions { viewport: vp, renderer, ..Default::default() };
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        eframe::run_native("OpenTab", options, Box::new(move |cc| {
            startlog::line(&format!("window created after {} ms", splash::elapsed().as_millis()));
            Ok(Box::new(splash::Launcher::new(cc, demo, smoke)))
        }))
    }));
    splash::native::close();
    let err = match result {
        Ok(Ok(())) => { startlog::line("closed normally"); return Ok(()); }
        Ok(Err(e)) => format!("{e}"),
        Err(_) => "the program stopped unexpectedly (details above)".to_string(),
    };
    startlog::line(&format!("could not start with the {renderer} renderer: {err}"));

    // First failure with wgpu: try again in a new process with OpenGL. A new process
    // is needed because a window event loop can only be created once per process.
    if renderer == eframe::Renderer::Wgpu && !fallback_run {
        relaunch_with_opengl(&args);
    }
    if !smoke { startlog::show_error(&err); }
    std::process::exit(1);
}

/// Start OpenTab again with the OpenGL renderer, wait for it, and exit with its code.
fn relaunch_with_opengl(args: &[String]) -> ! {
    splash::native::close();
    startlog::line("retrying with the OpenGL (glow) renderer");
    let mut cmd_args: Vec<String> = Vec::new();
    let mut it = args[1..].iter();
    while let Some(a) = it.next() {
        if a == "--renderer" { it.next(); continue; }
        cmd_args.push(a.clone());
    }
    cmd_args.extend(["--renderer".into(), "glow".into(), "--fallback".into()]);
    if let Ok(exe) = std::env::current_exe() {
        match std::process::Command::new(exe).args(&cmd_args).env_remove("OPENTAB_RENDERER").status() {
            Ok(st) => std::process::exit(st.code().unwrap_or(1)),
            Err(e) => startlog::line(&format!("could not relaunch: {e}")),
        }
    }
    startlog::show_error("OpenTab could not start its graphics, and could not restart itself with OpenGL.");
    std::process::exit(1);
}

/// A start-up log, so a failure is never silent (Windows release builds have no
/// console). Written to %LOCALAPPDATA%\OpenTab\opentab.log on Windows and
/// ~/.opentab/opentab.log elsewhere. It keeps earlier launches; when it grows past
/// 256 KB it is moved to opentab.old.log.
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

    pub fn begin() {
        if let Some(p) = path() {
            if std::fs::metadata(&p).map(|m| m.len() > 256 * 1024).unwrap_or(false) {
                let _ = std::fs::rename(&p, p.with_file_name("opentab.old.log"));
            }
            if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(p) {
                let _ = writeln!(f, "----");
            }
        }
    }

    pub fn line(msg: &str) {
        eprintln!("{msg}");
        if let Some(p) = path() {
            if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(p) {
                let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
                let _ = writeln!(f, "[{t} +{}ms] {msg}", crate::splash::elapsed().as_millis());
            }
        }
    }

    pub fn install_panic_hook() {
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
        crate::splash::native::close();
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
