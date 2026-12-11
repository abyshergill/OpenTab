"""Entry point for OpenTab Desktop UI, Stdio MCP Server, and Token-Saving CLI."""
from __future__ import annotations

import argparse
import sys


def _set_macos_app_name(name: str) -> None:
    """Make the macOS menu bar show `name` instead of "Python".

    The bold application menu takes its title from the main bundle's CFBundleName,
    which is "Python" when launched via the interpreter. Patch it through the
    Objective-C runtime (no PyObjC needed) before QApplication is created.
    """
    if sys.platform != "darwin":
        return
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.restype = ctypes.c_void_p
        msg = objc.objc_msgSend
        msg.restype = ctypes.c_void_p

        def send(obj, sel, *args):
            msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_void_p] * len(args)
            return msg(obj, objc.sel_registerName(sel), *args)

        def nsstr(s):
            msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
            return msg(objc.objc_getClass(b"NSString"), objc.sel_registerName(b"stringWithUTF8String:"), s.encode())

        bundle = send(objc.objc_getClass(b"NSBundle"), b"mainBundle")
        info = send(bundle, b"localizedInfoDictionary") or send(bundle, b"infoDictionary")
        if info:
            send(info, b"setObject:forKey:", nsstr(name), nsstr("CFBundleName"))
    except Exception:
        pass  # purely cosmetic; never block startup


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)

    # 1) Token-saving direct CLI mode (`python main.py --cli <subcommand> ...`)
    if "--cli" in raw:
        idx = raw.index("--cli")
        headless = "--headless" in raw[:idx]
        cli_rest = [a for a in raw[idx + 1 :] if a != "--headless"]
        if "--headless" in raw[idx + 1 :]:
            headless = True
        from .mcp_server import run_cli
        return run_cli(cli_rest, headless_only=headless)

    ap = argparse.ArgumentParser(
        prog="opentab",
        description="OpenTab — Minitab-style statistical workbench (Standalone Desktop UI + MCP/CLI for Claude Code, Claude Desktop & Codex).",
    )
    ap.add_argument("--mcp", action="store_true", help="run Model Context Protocol (MCP) server over stdio (attaches to live GUI if open, else headless)")
    ap.add_argument("--headless", action="store_true", help="with --mcp, always run in-memory without attaching to an open GUI bridge")
    ap.add_argument("--bridge", action="store_true", help="enable the Live Desktop AI/MCP Bridge immediately on startup")
    ap.add_argument("--bridge-port", type=int, default=0, help="localhost port for the Live Desktop AI/MCP Bridge (default 8765)")
    ap.add_argument("--demo", action="store_true", help="start with sample data and four example analyses")
    ap.add_argument("--light", action="store_true", help="start in the light theme")
    ap.add_argument("--split", action="store_true", help="start in split view (session + worksheet)")
    ap.add_argument("--sheet", action="store_true", help="start on the worksheet view")
    args = ap.parse_args(raw)

    # 2) Stdio MCP Server mode (zero GUI / browser requirement; auto-proxies to GUI if Live Bridge is active)
    if args.mcp:
        from .mcp_server import run_stdio_mcp_server
        return run_stdio_mcp_server(headless_only=args.headless)

    # 3) Native PyQt6 Desktop Application
    from PyQt6.QtWidgets import QApplication

    _set_macos_app_name("OpenTab")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenTab")
    app.setStyle("Fusion")

    # Show the splash before the slow imports, so it is clear OpenTab is starting.
    from .ui.splash import show_splash

    splash = show_splash()
    splash.set_status("Loading the statistics engine…")
    import matplotlib

    matplotlib.use("QtAgg")
    from .ui.main_window import MainWindow

    splash.set_status("Preparing your workspace…")
    w = MainWindow(
        demo=args.demo,
        light=args.light,
        split=args.split,
        sheet_view=args.sheet,
        bridge=args.bridge,
        bridge_port=args.bridge_port,
    )
    w.show()
    splash.finish(w)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
