//! Start-up splash.
//!
//! * On Windows a small native splash window (plain Win32 + GDI, no graphics
//!   driver involved) appears the moment OpenTab.exe starts, before DirectX /
//!   Vulkan / OpenGL are set up, which is the slow and fragile part on some PCs.
//!   It closes when the main window has drawn its first frame.
//! * On every system the main window first shows a loading screen, then the
//!   worksheet once the application is ready.

use std::sync::OnceLock;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use egui::{Align2, Color32, FontId, Vec2};

use crate::theme;

static START: OnceLock<Instant> = OnceLock::new();
static FIRST_FRAME: AtomicBool = AtomicBool::new(false);

/// Call first thing in `main`.
pub fn mark_start() {
    let _ = START.set(Instant::now());
}

pub fn elapsed() -> Duration {
    START.get().map(|s| s.elapsed()).unwrap_or_default()
}

pub fn first_frame_drawn() -> bool {
    FIRST_FRAME.load(Ordering::SeqCst)
}

/// The splash stays at least this long after start so it can be read; if the
/// graphics took longer than this to start, there is no extra wait.
const MIN_SPLASH: Duration = Duration::from_millis(900);

const LOADING: &str = "Loading…";
const SLOW: &str = "Still starting: the first start can take a little longer…";
const SLOW_AFTER: Duration = Duration::from_secs(8);

/// The first part of the main window's life: a loading screen, then the app.
pub struct Launcher {
    stage: Stage,
    demo: bool,
    smoke: bool,
    smoke_frames: u32,
}

enum Stage {
    Splash { frames: u32 },
    Ready(Box<crate::app::App>),
}

impl Launcher {
    pub fn new(cc: &eframe::CreationContext<'_>, demo: bool, smoke: bool) -> Self {
        egui_extras::install_image_loaders(&cc.egui_ctx);
        theme::apply(&cc.egui_ctx, &theme::DARK);
        Launcher { stage: Stage::Splash { frames: 0 }, demo, smoke, smoke_frames: 0 }
    }
}

impl eframe::App for Launcher {
    fn ui(&mut self, ui: &mut egui::Ui, frame: &mut eframe::Frame) {
        if !FIRST_FRAME.swap(true, Ordering::SeqCst) {
            crate::startlog::line(&format!("first frame drawn after {} ms", elapsed().as_millis()));
        }
        match &mut self.stage {
            Stage::Splash { frames } => {
                *frames += 1;
                if *frames == 2 {
                    // The main window is on screen now: hand over from the native splash.
                    native::close();
                }
                draw(ui);
                ui.ctx().request_repaint();
                // OPENTAB_SPLASH_MS keeps the splash up longer (for screenshots and testing).
                let min = std::env::var("OPENTAB_SPLASH_MS").ok().and_then(|v| v.parse().ok()).map(Duration::from_millis).unwrap_or(MIN_SPLASH);
                if *frames >= 2 && elapsed() >= min {
                    let app = crate::app::App::new(ui.ctx(), self.demo);
                    crate::startlog::line(&format!("ready after {} ms", elapsed().as_millis()));
                    self.stage = Stage::Ready(Box::new(app));
                }
            }
            Stage::Ready(app) => {
                eframe::App::ui(app.as_mut(), ui, frame);
                if self.smoke {
                    self.smoke_frames += 1;
                    if self.smoke_frames == 60 {
                        crate::startlog::line("smoke test passed: 60 frames drawn");
                        ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close);
                    }
                    ui.ctx().request_repaint();
                }
            }
        }
    }
}

/// The in-window loading screen.
fn draw(ui: &mut egui::Ui) {
    let pal = theme::DARK;
    let rect = ui.max_rect();
    ui.painter().rect_filled(rect, 0.0, pal.bg);
    let t = ui.ctx().input(|i| i.time) as f32;
    let c = rect.center();
    ui.put(
        egui::Rect::from_center_size(c - Vec2::new(0.0, 70.0), Vec2::splat(96.0)),
        egui::Image::new(egui::include_image!("../assets/icon.svg")).fit_to_exact_size(Vec2::splat(96.0)),
    );
    let p = ui.painter();
    p.text(c + Vec2::new(0.0, 8.0), Align2::CENTER_TOP, "OpenTab", FontId::proportional(28.0), pal.text);
    p.text(c + Vec2::new(0.0, 46.0), Align2::CENTER_TOP, format!("Version {}", env!("CARGO_PKG_VERSION")), FontId::proportional(13.0), pal.muted);
    let msg = if elapsed() > SLOW_AFTER { SLOW } else { LOADING };
    p.text(c + Vec2::new(0.0, 96.0), Align2::CENTER_TOP, msg, FontId::proportional(14.0), pal.muted);
    // Three pulsing dots, so it is obviously alive.
    for i in 0..3 {
        let phase = (t * 3.0 - i as f32 * 0.6).sin() * 0.5 + 0.5;
        let col = Color32::from_rgba_unmultiplied(pal.accent.r(), pal.accent.g(), pal.accent.b(), (80.0 + 175.0 * phase) as u8);
        p.circle_filled(c + Vec2::new((i as f32 - 1.0) * 16.0, 132.0), 4.0, col);
    }
}

/// Native Windows splash (Win32 + GDI). On other systems these do nothing.
pub mod native {
    #[cfg(not(windows))]
    pub fn show(_icon: Option<Vec<u8>>, _icon_size: u32) {}
    #[cfg(not(windows))]
    pub fn close() {}

    #[cfg(windows)]
    pub use imp::{close, show};

    #[cfg(windows)]
    mod imp {
        use std::sync::atomic::{AtomicBool, AtomicPtr, Ordering};
        use std::sync::OnceLock;
        use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, RECT, WPARAM};
        use windows_sys::Win32::Graphics::Dwm::DwmSetWindowAttribute;
        use windows_sys::Win32::Graphics::Gdi::*;
        use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
        use windows_sys::Win32::UI::HiDpi::{GetDpiForSystem, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2};
        use windows_sys::Win32::UI::WindowsAndMessaging::*;

        static HWND_PTR: AtomicPtr<core::ffi::c_void> = AtomicPtr::new(core::ptr::null_mut());
        static CLOSED: AtomicBool = AtomicBool::new(false);
        /// Icon pixels, already composited onto the background, as BGRA rows.
        static ICON: OnceLock<(Vec<u8>, i32)> = OnceLock::new();

        const BG: (u8, u8, u8) = (15, 17, 26);
        const fn rgb(c: (u8, u8, u8)) -> u32 { c.0 as u32 | (c.1 as u32) << 8 | (c.2 as u32) << 16 }

        fn wide(s: &str) -> Vec<u16> { s.encode_utf16().chain(std::iter::once(0)).collect() }

        /// Show the splash on its own thread. `icon` is RGBA (un-premultiplied).
        pub fn show(icon: Option<Vec<u8>>, icon_size: u32) {
            if let Some(rgba) = icon {
                let mut bgra = Vec::with_capacity(rgba.len());
                for px in rgba.chunks_exact(4) {
                    let a = px[3] as u32;
                    let mix = |c: u8, b: u8| ((c as u32 * a + b as u32 * (255 - a)) / 255) as u8;
                    bgra.extend_from_slice(&[mix(px[2], BG.2), mix(px[1], BG.1), mix(px[0], BG.0), 255]);
                }
                let _ = ICON.set((bgra, icon_size as i32));
            }
            std::thread::spawn(|| unsafe { run() });
        }

        /// Close the splash (safe to call from any thread, any number of times).
        pub fn close() {
            CLOSED.store(true, Ordering::SeqCst);
            let h = HWND_PTR.load(Ordering::SeqCst);
            if !h.is_null() {
                unsafe { PostMessageW(h as HWND, WM_CLOSE, 0, 0) };
            }
        }

        unsafe fn run() {
            unsafe {
                // Same DPI mode winit uses, so the splash is sharp on high-DPI screens.
                SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
                let scale = GetDpiForSystem().max(96) as f32 / 96.0;
                let hinst = GetModuleHandleW(core::ptr::null());
                let class = wide("OpenTabSplash");
                let wc = WNDCLASSW {
                    style: CS_HREDRAW | CS_VREDRAW,
                    lpfnWndProc: Some(wndproc),
                    cbClsExtra: 0,
                    cbWndExtra: 0,
                    hInstance: hinst,
                    hIcon: core::ptr::null_mut(),
                    hCursor: LoadCursorW(core::ptr::null_mut(), IDC_APPSTARTING),
                    hbrBackground: core::ptr::null_mut(),
                    lpszMenuName: core::ptr::null(),
                    lpszClassName: class.as_ptr(),
                };
                RegisterClassW(&wc);
                let (w, h) = ((420.0 * scale) as i32, (280.0 * scale) as i32);
                let (sw, sh) = (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN));
                let title = wide("OpenTab");
                let hwnd = CreateWindowExW(
                    WS_EX_TOOLWINDOW | WS_EX_TOPMOST,
                    class.as_ptr(),
                    title.as_ptr(),
                    WS_POPUP,
                    (sw - w) / 2,
                    (sh - h) / 2,
                    w,
                    h,
                    core::ptr::null_mut(),
                    core::ptr::null_mut(),
                    hinst,
                    core::ptr::null(),
                );
                if hwnd.is_null() {
                    return;
                }
                // Rounded corners on Windows 11 (ignored on Windows 10).
                let round: u32 = 2; // DWMWCP_ROUND
                DwmSetWindowAttribute(hwnd, 33, &round as *const u32 as *const _, 4);
                HWND_PTR.store(hwnd as *mut _, Ordering::SeqCst);
                if CLOSED.load(Ordering::SeqCst) {
                    DestroyWindow(hwnd);
                    return;
                }
                ShowWindow(hwnd, SW_SHOWNOACTIVATE);
                SetTimer(hwnd, 1, 400, None);
                let mut msg: MSG = core::mem::zeroed();
                while GetMessageW(&mut msg, core::ptr::null_mut(), 0, 0) > 0 {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
                HWND_PTR.store(core::ptr::null_mut(), Ordering::SeqCst);
            }
        }

        unsafe extern "system" fn wndproc(hwnd: HWND, msg: u32, wp: WPARAM, lp: LPARAM) -> LRESULT {
            unsafe {
                match msg {
                    WM_TIMER => {
                        InvalidateRect(hwnd, core::ptr::null(), 0);
                        0
                    }
                    WM_PAINT => {
                        paint(hwnd);
                        0
                    }
                    WM_CLOSE => {
                        KillTimer(hwnd, 1);
                        DestroyWindow(hwnd);
                        0
                    }
                    WM_DESTROY => {
                        PostQuitMessage(0);
                        0
                    }
                    _ => DefWindowProcW(hwnd, msg, wp, lp),
                }
            }
        }

        unsafe fn paint(hwnd: HWND) {
            unsafe {
                let mut ps: PAINTSTRUCT = core::mem::zeroed();
                let hdc = BeginPaint(hwnd, &mut ps);
                let mut rc: RECT = core::mem::zeroed();
                GetClientRect(hwnd, &mut rc);
                let (w, h) = (rc.right - rc.left, rc.bottom - rc.top);
                let scale = h as f32 / 280.0;
                let s = |v: f32| (v * scale) as i32;

                let bg = CreateSolidBrush(rgb(BG));
                FillRect(hdc, &rc, bg);
                DeleteObject(bg as HGDIOBJ);
                // Accent line along the top.
                let accent = CreateSolidBrush(rgb((129, 140, 248)));
                let bar = RECT { left: 0, top: 0, right: w, bottom: s(4.0).max(2) };
                FillRect(hdc, &bar, accent);
                DeleteObject(accent as HGDIOBJ);

                if let Some((px, n)) = ICON.get() {
                    let d = s(84.0);
                    let mut bmi: BITMAPINFO = core::mem::zeroed();
                    bmi.bmiHeader.biSize = core::mem::size_of::<BITMAPINFOHEADER>() as u32;
                    bmi.bmiHeader.biWidth = *n;
                    bmi.bmiHeader.biHeight = -*n; // top-down rows
                    bmi.bmiHeader.biPlanes = 1;
                    bmi.bmiHeader.biBitCount = 32;
                    bmi.bmiHeader.biCompression = BI_RGB;
                    SetStretchBltMode(hdc, HALFTONE);
                    StretchDIBits(hdc, (w - d) / 2, s(36.0), d, d, 0, 0, *n, *n, px.as_ptr() as *const _, &bmi, DIB_RGB_COLORS, SRCCOPY);
                }

                SetBkMode(hdc, TRANSPARENT as i32);
                let face = wide("Segoe UI");
                let text = |y: f32, hgt: f32, size: f32, weight: i32, color: (u8, u8, u8), s_: &str| {
                    let font = CreateFontW(-s(size), 0, 0, 0, weight, 0, 0, 0, DEFAULT_CHARSET as u32, 0, 0, CLEARTYPE_QUALITY as u32, 0, face.as_ptr());
                    let old = SelectObject(hdc, font as HGDIOBJ);
                    SetTextColor(hdc, rgb(color));
                    let mut r = RECT { left: 0, top: s(y), right: w, bottom: s(y + hgt) };
                    let t = wide(s_);
                    DrawTextW(hdc, t.as_ptr(), -1, &mut r, DT_CENTER | DT_SINGLELINE | DT_VCENTER);
                    SelectObject(hdc, old);
                    DeleteObject(font as HGDIOBJ);
                };
                text(128.0, 40.0, 26.0, 600, (228, 231, 242), "OpenTab");
                text(166.0, 20.0, 12.5, 400, (139, 147, 174), &format!("Version {}", env!("CARGO_PKG_VERSION")));
                let slow = super::super::elapsed() > super::super::SLOW_AFTER;
                let dots = ".".repeat(1 + (super::super::elapsed().as_millis() / 400 % 3) as usize);
                let msg = if slow { super::super::SLOW.to_string() } else { format!("Loading{dots}") };
                text(204.0, 24.0, 13.0, 400, (139, 147, 174), &msg);
                text(244.0, 20.0, 11.0, 400, (90, 98, 125), "github.com/abyshergill/OpenTab");
                EndPaint(hwnd, &ps);
            }
        }
    }
}
