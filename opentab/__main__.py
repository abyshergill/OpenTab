"""Entry point:  python -m opentab [--demo] [--light] [--split] [--sheet]"""
from __future__ import annotations

import argparse
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="opentab", description="OpenTab — an open-source, Minitab-style statistical workbench.")
    ap.add_argument("--demo", action="store_true", help="start with sample data and four example analyses")
    ap.add_argument("--light", action="store_true", help="start in the light theme")
    ap.add_argument("--split", action="store_true", help="start in split view (session + worksheet)")
    ap.add_argument("--sheet", action="store_true", help="start on the worksheet view")
    args = ap.parse_args(argv)

    import matplotlib
    matplotlib.use("QtAgg")
    from PyQt6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName("OpenTab")
    app.setStyle("Fusion")
    w = MainWindow(demo=args.demo, light=args.light, split=args.split, sheet_view=args.sheet)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
