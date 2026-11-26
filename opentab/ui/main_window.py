"""Main window: menus, toolbar, navigator, session / worksheet views, command palette, files, undo / redo."""
from __future__ import annotations

import re
import traceback
from pathlib import Path

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QIcon, QKeySequence
from PyQt6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                             QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSplitter, QToolBar, QVBoxLayout,
                             QWidget)

from .. import __version__
from .. import analysis as A
from .. import output as O
from .. import stats as S
from ..analysis import AnalysisError, Kind, Params
from ..data import Project, Worksheet, fmt_num, parse_delimited, sample_data, sniff_delimiter, to_csv
from ..theme import DARK, LIGHT, stylesheet
from .common import History, app_pixmap, clear_layout, discard, icon
from .dialogs import AnalysisDialog
from .grid import Grid
from .palette import CommandPalette
from .session import SessionView
from .tools import TOOL_ORDER, TOOLS, ToolDialog

ACTIONS = [("Load sample data", "act:sample"), ("Import CSV…", "act:import"), ("Export worksheet as CSV…", "act:export_csv"),
           ("Export session as text…", "act:export_session"), ("Open project…", "act:open"), ("Save project", "act:save"),
           ("New worksheet", "act:new_sheet"), ("Toggle dark / light theme", "act:theme"), ("Toggle split view", "act:split"),
           ("Undo", "act:undo"), ("Redo", "act:redo"), ("Clear session output", "act:clear"), ("Keyboard shortcuts", "act:shortcuts")]

SHORTCUTS = [("Ctrl/⌘+K", "Command palette"), ("Ctrl/⌘+S · Ctrl/⌘+O", "Save / open project"), ("Ctrl/⌘+N", "New worksheet"),
             ("Ctrl/⌘+Z · Ctrl/⌘+Shift+Z", "Undo / redo"), ("Arrow keys, Tab", "Move in the grid (Shift extends selection)"),
             ("Type · Enter · F2", "Edit the current cell (Enter moves down)"),
             ("Ctrl/⌘+C · X · V", "Copy / cut / paste cells (tab-separated, Excel compatible)"), ("Delete", "Clear selected cells"),
             ("Ctrl/⌘+A", "Select all cells"), ("Click header", "Select a column"),
             ("Right-click header", "Sort, convert, insert, clear or delete columns"), ("Double-click header", "Rename column"),
             ("Right-click graph", "Save as SVG / PNG / PDF, or copy")]


class MainWindow(QMainWindow):
    def __init__(self, demo=False, light=False, split=False, sheet_view=False):
        super().__init__()
        self.project = Project.new_empty()
        self.sheet = 0
        self.view = "session"  # or "sheet"
        self.split = split
        self.hist = History()
        self.saved: dict[Kind, Params] = {}
        self.next_id = 1
        self.file: Path | None = None
        self.dark = not light
        self.pal = DARK if self.dark else LIGHT
        self.zoom = 1.0
        self.status_text = "Ready"
        self.sel_stats = None

        self.setWindowTitle("OpenTab")
        self.setWindowIcon(QIcon(app_pixmap(256)))
        self.resize(1360, 840)
        self.setMinimumSize(960, 600)

        self.session = SessionView(self.notify)
        self.session.command.connect(self._welcome_command)
        self.session.changed_entries = self.refresh_nav
        self.grid = Grid(self)
        self.grid.selection_stats.connect(self._sel_stats)
        self.grid.changed.connect(self._grid_changed)

        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._build_status()
        self.apply_theme()
        self.grid.set_sheet(self.ws())
        self.grid.selectionModel().currentChanged.connect(lambda *_: self._update_cellbar())

        if demo:
            self.load_sample()
            self.run_demo()
        if sheet_view:
            self.view = "sheet"
        self.refresh_all()

    # ================================================================================== state helpers
    def ws(self) -> Worksheet:
        self.sheet = min(self.sheet, len(self.project.sheets) - 1)
        return self.project.sheets[self.sheet]

    def push_history(self):
        self.hist.push(self.project)
        self._update_undo_actions()

    def notify(self, msg: str):
        self.status_text = msg
        self._update_status()

    def sheet_changed(self):
        self.grid.set_sheet(self.ws())
        self.refresh_nav()
        self._update_status()

    def refresh_all(self):
        self.grid.set_sheet(self.ws())
        self.refresh_tabs()
        self.refresh_nav()
        self._apply_view()
        self._update_status()
        self._update_undo_actions()

    def add_output(self, title, blocks):
        e = O.OutputEntry(self.next_id, title, f"Worksheet: {self.ws().name}", blocks)
        self.next_id += 1
        self.session.add_entry(e)
        if not self.split:
            self.view = "session"
            self._apply_view()
        self.refresh_tabs()
        self.refresh_nav()

    # ================================================================================== menus & toolbar
    def _act(self, menu, text, fn, shortcut=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(lambda _=False: fn())
        menu.addAction(a)
        return a

    def _kind_menu(self, menu, kinds):
        for k in kinds:
            self._act(menu, k.title, lambda k=k: self.open_analysis(k))

    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        self._act(f, "New worksheet", self.new_sheet, "Ctrl+N")
        self._act(f, "Open project…", self.open_project, "Ctrl+O")
        self._act(f, "Save project", lambda: self.save_project(False), "Ctrl+S")
        self._act(f, "Save project as…", lambda: self.save_project(True), "Ctrl+Shift+S")
        f.addSeparator()
        self._act(f, "Import CSV…", self.import_csv)
        self._act(f, "Export worksheet as CSV…", self.export_csv)
        self._act(f, "Export session as text…", self.export_session)
        f.addSeparator()
        self._act(f, "Load sample data", self.load_sample)
        f.addSeparator()
        self._act(f, "Quit", self.close, "Ctrl+Q")

        e = mb.addMenu("&Edit")
        self.undo_act = self._act(e, "Undo", self.undo, "Ctrl+Z")
        self.redo_act = self._act(e, "Redo", self.redo, "Ctrl+Shift+Z")
        e.addSeparator()
        self._act(e, "Copy cells", self.grid.copy)
        self._act(e, "Cut cells", lambda: (self.grid.copy(), self.grid.clear_selection()))
        self._act(e, "Paste cells", self.grid.paste)
        self._act(e, "Clear selected cells", self.grid.clear_selection)
        e.addSeparator()
        self._act(e, "Clear session output", self.clear_session)

        d = mb.addMenu("&Data")
        for t in ("Sort", "Stack", "Standardize", "Pattern"):
            self._act(d, TOOLS[t][0], lambda t=t: self.open_tool(t))

        c = mb.addMenu("&Calc")
        for t in ("Calculator", "Random", "ProbDist"):
            self._act(c, TOOLS[t][0], lambda t=t: self.open_tool(t))
        self._act(c, Kind.ColumnStats.title, lambda: self.open_analysis(Kind.ColumnStats))

        s = mb.addMenu("&Stat")
        for name, kinds in (("Basic Statistics", A.BASIC), ("Regression", A.REGR), ("ANOVA", A.ANOVA),
                            ("Nonparametrics", A.NONPAR), ("Time Series", A.TSERIES)):
            self._kind_menu(s.addMenu(name), kinds)
        s.addSeparator()
        self._kind_menu(s, [Kind.SampleSize])

        self._kind_menu(mb.addMenu("&Graph"), A.GRAPHS)
        q = mb.addMenu("&Quality")
        self._kind_menu(q.addMenu("Control Charts"), A.CONTROL)
        self._kind_menu(q, A.QUALITY)

        v = mb.addMenu("&View")
        self.theme_act = self._act(v, "Switch to light theme", self.toggle_theme)
        self.split_act = self._act(v, "Split view (session + worksheet)", self.toggle_split)
        self.split_act.setCheckable(True)
        self.nav_act = self._act(v, "Show navigator", self.toggle_nav)
        self.nav_act.setCheckable(True)
        self.nav_act.setChecked(True)
        v.addSeparator()
        self._act(v, "Zoom in", lambda: self.set_zoom(self.zoom + 0.1), "Ctrl+=")
        self._act(v, "Zoom out", lambda: self.set_zoom(self.zoom - 0.1), "Ctrl+-")
        self._act(v, "Actual size", lambda: self.set_zoom(1.0), "Ctrl+0")

        h = mb.addMenu("&Help")
        self._act(h, "Command palette…", self.open_palette, "Ctrl+K")
        self._act(h, "Keyboard shortcuts", self.show_shortcuts)
        self._act(h, "About OpenTab", self.show_about)

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)
        self.toolbar = tb
        self.tb_actions = []

        def add(name, tip, fn):
            a = QAction(tip, self)
            a.setToolTip(tip)
            a.triggered.connect(lambda _=False: fn())
            tb.addAction(a)
            self.tb_actions.append((a, name))
            return a

        add("open", "Open project (Ctrl+O)", self.open_project)
        add("save", "Save project (Ctrl+S)", lambda: self.save_project(False))
        add("download", "Import CSV", self.import_csv)
        tb.addSeparator()
        self.tb_undo = add("undo", "Undo (Ctrl+Z)", self.undo)
        self.tb_redo = add("redo", "Redo (Ctrl+Shift+Z)", self.redo)
        tb.addSeparator()
        add("sheet_plus", "New worksheet", self.new_sheet)
        add("calc", "Calculator", lambda: self.open_tool("Calculator"))
        tb.addSeparator()
        add("sigma", "Descriptive statistics", lambda: self.open_analysis(Kind.Descriptive))
        add("target", "1-sample t", lambda: self.open_analysis(Kind.OneSampleT))
        add("trend", "Regression", lambda: self.open_analysis(Kind.Regression))
        add("bars", "Histogram", lambda: self.open_analysis(Kind.Histogram))
        add("scatter", "Scatterplot", lambda: self.open_analysis(Kind.Scatter))
        add("curve", "Capability analysis", lambda: self.open_analysis(Kind.Capability))
        spacer = QWidget()
        spacer.setObjectName("spacer")
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.search_btn = QPushButton("  Search commands     Ctrl+K")
        self.search_btn.setObjectName("search")
        self.search_btn.setMinimumWidth(230)
        self.search_btn.clicked.connect(self.open_palette)
        tb.addWidget(self.search_btn)
        self.tb_split = add("columns", "Split view", self.toggle_split)
        self.tb_theme = add("sun", "Toggle theme", self.toggle_theme)

    def _build_central(self):
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.nav = QFrame()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(260)
        nv = QVBoxLayout(self.nav)
        nv.setContentsMargins(12, 10, 8, 8)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_pixmap(34))
        brand.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        n1 = QLabel("OpenTab")
        n1.setStyleSheet("font-size: 17px; font-weight: 700;")
        n2 = QLabel("Statistical workbench")
        n2.setObjectName("muted")
        bt.addWidget(n1)
        bt.addWidget(n2)
        brand.addLayout(bt)
        brand.addStretch(1)
        nv.addLayout(brand)
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        nv.addWidget(self.nav_scroll, 1)
        h.addWidget(self.nav)

        main = QWidget()
        mv = QVBoxLayout(main)
        mv.setContentsMargins(10, 8, 10, 6)
        mv.setSpacing(6)
        self.tabs_row = QHBoxLayout()
        self.tabs_row.setSpacing(4)
        mv.addLayout(self.tabs_row)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.session)
        sheet_panel = QWidget()
        sp = QVBoxLayout(sheet_panel)
        sp.setContentsMargins(0, 0, 0, 0)
        sp.setSpacing(4)
        cellbar = QFrame()
        cellbar.setObjectName("cellbar")
        cb = QHBoxLayout(cellbar)
        cb.setContentsMargins(10, 4, 10, 4)
        self.cell_addr = QLabel("")
        self.cell_addr.setObjectName("accent")
        self.cell_val = QLabel("")
        cb.addWidget(self.cell_addr)
        cb.addWidget(QLabel("│"))
        cb.addWidget(self.cell_val, 1)
        hint = QLabel("Type to edit · Enter/Tab to move · Ctrl+C/V copy & paste · right-click headers for options")
        hint.setObjectName("muted")
        hint.setStyleSheet("font-size: 11px;")
        cb.addWidget(hint)
        sp.addWidget(cellbar)
        sp.addWidget(self.grid, 1)
        self.sheet_panel = sheet_panel
        self.splitter.addWidget(sheet_panel)
        self.splitter.setSizes([700, 600])
        mv.addWidget(self.splitter, 1)
        h.addWidget(main, 1)
        self.setCentralWidget(root)

    def _build_status(self):
        sb = self.statusBar()
        self.status_dot = QLabel("●")
        self.status_label = QLabel("Ready")
        sb.addWidget(self.status_dot)
        sb.addWidget(self.status_label, 1)
        self.sel_label = QLabel("")
        self.info_label = QLabel("")
        sb.addPermanentWidget(self.sel_label)
        sb.addPermanentWidget(self.info_label)

    # ================================================================================== theme / view
    def apply_theme(self):
        css = stylesheet(self.pal)
        if self.zoom != 1.0:
            css = re.sub(r"font-size:\s*([\d.]+)px", lambda m: f"font-size: {float(m.group(1)) * self.zoom:.1f}px", css)
        QApplication.instance().setStyleSheet(css)
        for a, name in self.tb_actions:
            a.setIcon(icon("moon" if (name == "sun" and not self.dark) else name, self.pal.text))
        self.search_btn.setIcon(icon("search", self.pal.muted, 15))
        self.status_dot.setStyleSheet(f"color: {self.pal.good}; font-size: 10px;")
        self.sel_label.setStyleSheet(f"color: {self.pal.accent};")
        self.theme_act.setText("Switch to light theme" if self.dark else "Switch to dark theme")
        self.session.set_palette(self.pal)
        self.grid.model_.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, max(len(self.ws().cols) - 1, 0))
        self.refresh_tabs()
        self.refresh_nav()

    def toggle_theme(self):
        self.dark = not self.dark
        self.pal = DARK if self.dark else LIGHT
        self.apply_theme()

    def set_zoom(self, z):
        self.zoom = max(0.8, min(1.6, round(z, 2)))
        self.apply_theme()
        self.grid.verticalHeader().setDefaultSectionSize(int(24 * self.zoom))
        self.grid.horizontalHeader().setDefaultSectionSize(int(110 * self.zoom))

    def toggle_split(self):
        self.split = not self.split
        self._apply_view()
        self.refresh_tabs()

    def toggle_nav(self):
        self.nav.setVisible(not self.nav.isVisible())
        self.nav_act.setChecked(self.nav.isVisible())

    def _apply_view(self):
        self.split_act.setChecked(self.split)
        if self.split:
            self.session.show()
            self.sheet_panel.show()
        else:
            self.session.setVisible(self.view == "session")
            self.sheet_panel.setVisible(self.view == "sheet")
        self._update_cellbar()

    def set_view(self, view, sheet=None):
        if sheet is not None and sheet != self.sheet:
            self.sheet = sheet
            self.grid.set_sheet(self.ws())
        self.view = view
        self._apply_view()
        self.refresh_tabs()
        self.refresh_nav()
        self._update_status()

    # ================================================================================== tabs & navigator
    def refresh_tabs(self):
        clear_layout(self.tabs_row)

        def pill(text, checked, fn):
            b = QPushButton(text)
            b.setObjectName("pill")
            b.setCheckable(True)
            b.setChecked(checked)
            b.clicked.connect(lambda _=False: fn())
            self.tabs_row.addWidget(b)
            return b

        pill("▤  Session", self.view == "session" or self.split, lambda: self.set_view("session"))
        sep = QLabel("│")
        sep.setObjectName("muted")
        self.tabs_row.addWidget(sep)
        for i, ws in enumerate(self.project.sheets):
            b = pill(f"▦  {ws.name}", (self.view == "sheet" or self.split) and i == self.sheet, lambda i=i: self.set_view("sheet", i))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, i=i, b=b: self._sheet_menu(i, b.mapToGlobal(pos)))
        plus = QPushButton("+")
        plus.setObjectName("flat")
        plus.setToolTip("New worksheet")
        plus.clicked.connect(self.new_sheet)
        self.tabs_row.addWidget(plus)
        self.tabs_row.addStretch(1)

    def _sheet_menu(self, i, gpos):
        m = QMenu(self)
        m.addAction("Rename…", lambda: self.rename_sheet(i))
        m.addAction("Duplicate", lambda: self.duplicate_sheet(i))
        d = m.addAction("Delete", lambda: self.delete_sheet(i))
        d.setEnabled(len(self.project.sheets) > 1)
        m.exec(gpos)

    def refresh_nav(self):
        pal = self.pal
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(1)

        def section(t):
            l = QLabel(t)
            l.setObjectName("section")
            l.setContentsMargins(4, 10, 0, 3)
            v.addWidget(l)

        def navbtn(text, fn, selected=False, tip=None, right=None):
            b = QPushButton(text)
            b.setObjectName("flat")
            if selected:
                b.setStyleSheet(f"background: {pal.accent_soft}; border-radius: 6px;")
            if tip:
                b.setToolTip(tip)
            b.clicked.connect(lambda _=False: fn())
            if right is not None:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.addWidget(b, 1)
                rl = QLabel(right)
                rl.setObjectName("muted")
                rl.setStyleSheet("font-size: 11px;")
                row.addWidget(rl)
                v.addLayout(row)
            else:
                v.addWidget(b)
            return b

        section("WORKSHEETS")
        for i, ws in enumerate(self.project.sheets):
            b = navbtn(ws.name, lambda i=i: self.set_view("sheet", i), i == self.sheet, right=f"{ws.used_rows()}×{len(ws.cols)}")
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, i=i, b=b: self._sheet_menu(i, b.mapToGlobal(pos)))
        nb = navbtn("+  New worksheet", self.new_sheet)
        nb.setStyleSheet(f"color: {pal.muted};")

        ws = self.ws()
        section(f"COLUMNS · {ws.name.upper()}")
        for i, c in enumerate(ws.cols):
            n = c.used_len()
            tag = "123" if c.numeric else "abc"
            tip = None
            if c.numeric and n:
                x = ws.nums(i)
                if x:
                    tip = (f"N = {len(x)}\nMean = {fmt_num(S.mean(x))}\nStDev = {fmt_num(S.sd(x))}\n"
                           f"Min = {fmt_num(min(x))}   Max = {fmt_num(max(x))}")
            navbtn(f"{tag}   {c.name}", lambda i=i: self._goto_column(i), tip=tip, right=str(n))

        section("SESSION OUTPUT")
        entries = self.session.entries
        if not entries:
            l = QLabel("No results yet")
            l.setStyleSheet(f"color: {pal.muted}; font-style: italic; padding-left: 6px;")
            v.addWidget(l)
        for i in range(len(entries) - 1, max(len(entries) - 41, -1), -1):
            navbtn(f"{i + 1}  {entries[i].title}", lambda i=i: (self.set_view("session"), self.session.scroll_to(i)))
        v.addStretch(1)
        discard(self.nav_scroll.takeWidget())
        self.nav_scroll.setWidget(w)

    def _goto_column(self, i):
        if not self.split:
            self.set_view("sheet")
        self.grid.selectColumn(i)

    # ================================================================================== status
    def _sel_stats(self, s):
        self.sel_stats = s
        self._update_status()

    def _grid_changed(self):
        self._update_cellbar()
        self._update_status()
        self._update_undo_actions()
        self.refresh_nav()

    def _update_cellbar(self):
        a, v = self.grid.address()
        self.cell_addr.setText(a)
        self.cell_val.setText(v if v else "empty")

    def _update_status(self):
        self.status_label.setText(self.status_text)
        ws = self.ws()
        self.info_label.setText(f"{ws.name}  ·  {ws.used_rows()} rows × {len(ws.cols)} columns  ")
        if self.sel_stats:
            n, s, m = self.sel_stats
            self.sel_label.setText(f"Count {n}   Sum {fmt_num(s)}   Mean {fmt_num(m)}   │")
        else:
            self.sel_label.setText("")

    def _update_undo_actions(self):
        self.undo_act.setEnabled(bool(self.hist.undo))
        self.redo_act.setEnabled(bool(self.hist.redo))
        self.tb_undo.setEnabled(bool(self.hist.undo))
        self.tb_redo.setEnabled(bool(self.hist.redo))

    # ================================================================================== commands
    def all_commands(self):
        out = []
        for g, kinds in (("Basic Statistics", A.BASIC), ("Regression", A.REGR), ("ANOVA", A.ANOVA), ("Nonparametrics", A.NONPAR),
                         ("Time Series", A.TSERIES), ("Graph", A.GRAPHS), ("Control Charts", A.CONTROL), ("Quality Tools", A.QUALITY)):
            out += [(k.title, g, k.value) for k in kinds]
        out.append((Kind.SampleSize.title, "Power & Sample Size", Kind.SampleSize.value))
        out.append((Kind.ColumnStats.title, "Calc", Kind.ColumnStats.value))
        out += [(TOOLS[t][0], "Calc / Data", f"tool:{t}") for t in TOOL_ORDER]
        out += [(n, "Action", c) for n, c in ACTIONS]
        return out

    def execute(self, cid: str):
        if cid.startswith("tool:"):
            self.open_tool(cid[5:])
        elif cid.startswith("act:"):
            {"sample": self.load_sample, "import": self.import_csv, "export_csv": self.export_csv,
             "export_session": self.export_session, "open": self.open_project, "save": lambda: self.save_project(False),
             "new_sheet": self.new_sheet, "theme": self.toggle_theme, "split": self.toggle_split, "undo": self.undo,
             "redo": self.redo, "clear": self.clear_session, "shortcuts": self.show_shortcuts}[cid[4:]]()
        else:
            self.open_analysis(Kind(cid))

    def open_palette(self):
        p = CommandPalette(self, self.all_commands(), self.pal)
        if p.exec() and p.chosen:
            self.execute(p.chosen)

    def _welcome_command(self, c):
        if c.startswith("analysis:"):
            self.open_analysis(Kind(c.split(":", 1)[1]))
        else:
            self.execute(f"act:{c}")

    # ================================================================================== analyses & tools
    def open_analysis(self, kind: Kind):
        params = self.saved.get(kind, Params.new(kind)).clone()
        dlg = AnalysisDialog(self, kind, params, self.ws(), self.pal)
        dlg.run_requested.connect(lambda k, p: self._run_analysis(dlg, k, p))
        dlg.exec()

    def _run_analysis(self, dlg, kind, p):
        ws = self.ws()
        try:
            blocks = A.run(kind, ws, p)
        except AnalysisError as e:
            dlg.set_error(str(e))
            return
        except Exception:  # numerical failure on odd data: keep the app alive, tell the user
            traceback.print_exc()
            dlg.set_error("The calculation failed on this data (for example, constant or too few values). Check your selection.")
            return
        self.saved[kind] = p
        dlg.accept()
        self.add_output(kind.title, blocks)
        self.notify(f"{kind.title} complete")

    def open_tool(self, key):
        ToolDialog(self, key).exec()

    def run_demo(self):
        ws = self.ws()
        col = ws.find
        jobs = []
        p = Params.new(Kind.Descriptive); p.a = [col("Diameter"), col("Weight")]; p.c = col("Machine"); jobs.append((Kind.Descriptive, p))
        p = Params.new(Kind.OneWayAnova); p.a = [col("Diameter")]; p.c = col("Machine"); jobs.append((Kind.OneWayAnova, p))
        p = Params.new(Kind.Regression); p.a = [col("Weight")]; p.b = [col("Hours")]; jobs.append((Kind.Regression, p))
        p = Params.new(Kind.Capability); p.a = [col("Diameter")]; p.lsl = "9.6"; p.usl = "10.4"; p.subgroup = 5; jobs.append((Kind.Capability, p))
        for k, p in jobs:
            self.add_output(k.title, A.run(k, ws, p))
        self.session.verticalScrollBar().setValue(0)

    # ================================================================================== worksheets
    def new_sheet(self):
        self.push_history()
        n = len(self.project.sheets) + 1
        names = {s.name for s in self.project.sheets}
        while f"Worksheet {n}" in names:
            n += 1
        self.project.sheets.append(Worksheet.new(f"Worksheet {n}", 8, 60))
        self.set_view("sheet", len(self.project.sheets) - 1)

    def rename_sheet(self, i):
        name, ok = QInputDialog.getText(self, "Rename worksheet", "Worksheet name:", text=self.project.sheets[i].name)
        if ok and name.strip():
            self.push_history()
            self.project.sheets[i].name = name.strip()
            self.refresh_tabs()
            self.refresh_nav()
            self._update_status()

    def duplicate_sheet(self, i):
        self.push_history()
        c = self.project.sheets[i].clone()
        c.name += " copy"
        self.project.sheets.insert(i + 1, c)
        self.set_view("sheet", i + 1)

    def delete_sheet(self, i):
        if len(self.project.sheets) <= 1:
            return
        if QMessageBox.question(self, "Delete worksheet", f"Delete “{self.project.sheets[i].name}”? (You can undo this.)") != QMessageBox.StandardButton.Yes:
            return
        self.push_history()
        self.project.sheets.pop(i)
        self.sheet = min(self.sheet, len(self.project.sheets) - 1)
        self.refresh_all()

    def load_sample(self):
        blank = len(self.project.sheets) == 1 and self.project.sheets[0].used_rows() == 0
        self.push_history()
        if blank:
            self.project.sheets.clear()
        first_new = len(self.project.sheets)
        self.project.sheets.extend(sample_data())
        self.sheet = first_new
        self.refresh_all()
        self.notify("Loaded sample data: Manufacturing, Defects and Blood Pressure worksheets")

    def undo(self):
        if self.hist.undo:
            self.hist.redo.append(self.project)
            self.project = self.hist.undo.pop()
            self.refresh_all()
            self.notify("Undo")

    def redo(self):
        if self.hist.redo:
            self.hist.undo.append(self.project)
            self.project = self.hist.redo.pop()
            self.refresh_all()
            self.notify("Redo")

    def clear_session(self):
        self.session.clear()
        self.refresh_nav()
        self.notify("Session cleared")

    # ================================================================================== files
    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import data", "", "Data files (*.csv *.tsv *.txt);;All files (*)")
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
            ws = parse_delimited(text, Path(path).stem, sniff_delimiter(text, path))
        except Exception as e:
            self.notify(f"Import failed: {e}")
            QMessageBox.warning(self, "Import failed", str(e))
            return
        self.push_history()
        if len(self.project.sheets) == 1 and self.project.sheets[0].used_rows() == 0:
            self.project.sheets.clear()
        self.project.sheets.append(ws)
        self.sheet = len(self.project.sheets) - 1
        self.view = "sheet"
        self.refresh_all()
        self.notify(f"Imported {ws.used_rows()} rows × {len(ws.cols)} columns from {Path(path).name}")

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export worksheet", f"{self.ws().name}.csv", "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(to_csv(self.ws()), encoding="utf-8")
                self.notify(f"Exported {path}")
            except OSError as e:
                self.notify(f"Export failed: {e}")

    def export_session(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export session", "session.txt", "Text (*.txt)")
        if path:
            try:
                Path(path).write_text("\n\n".join(O.entry_to_text(e) for e in self.session.entries), encoding="utf-8")
                self.notify(f"Session saved to {path}")
            except OSError as e:
                self.notify(f"Export failed: {e}")

    def save_project(self, as_new):
        path = self.file
        if as_new or path is None:
            p, _ = QFileDialog.getSaveFileName(self, "Save project", "project.otp", "OpenTab project (*.otp)")
            if not p:
                return
            path = Path(p)
        try:
            path.write_text(self.project.to_json(), encoding="utf-8")
            self.file = path
            self.setWindowTitle(f"OpenTab — {path.name}")
            self.notify(f"Saved {path}")
        except OSError as e:
            self.notify(f"Save failed: {e}")

    def open_project(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open project", "", "OpenTab project (*.otp);;All files (*)")
        if not p:
            return
        try:
            proj = Project.from_json(Path(p).read_text(encoding="utf-8"))
        except Exception as e:
            self.notify(f"Open failed: {e}")
            QMessageBox.warning(self, "Open failed", str(e))
            return
        if not proj.sheets:
            self.notify("Project file contains no worksheets")
            return
        self.push_history()
        self.project = proj
        self.sheet = 0
        self.file = Path(p)
        self.view = "sheet"
        self.setWindowTitle(f"OpenTab — {self.file.name}")
        self.refresh_all()
        self.notify(f"Opened {p}")

    # ================================================================================== dialogs
    def show_shortcuts(self):
        d = QDialog(self)
        d.setWindowTitle("Keyboard shortcuts")
        g = QGridLayout(d)
        g.setContentsMargins(20, 18, 20, 18)
        g.setHorizontalSpacing(30)
        for i, (k, desc) in enumerate(SHORTCUTS):
            kl = QLabel(k)
            kl.setObjectName("accent")
            g.addWidget(kl, i, 0)
            g.addWidget(QLabel(desc), i, 1)
        d.exec()

    def show_about(self):
        d = QDialog(self)
        d.setWindowTitle("About OpenTab")
        v = QVBoxLayout(d)
        v.setContentsMargins(30, 24, 30, 24)
        for w in (self._logo(80), QLabel("OpenTab"), QLabel(f"Version {__version__}"),
                  QLabel("An open-source statistical analysis workbench written in Python (PyQt6, NumPy, SciPy, Matplotlib)."),
                  QLabel("Descriptive statistics · hypothesis tests · regression · ANOVA\nnon-parametrics · control charts · capability · graphs")):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(w)
        v.itemAt(1).widget().setStyleSheet("font-size: 24px; font-weight: 700;")
        v.itemAt(2).widget().setObjectName("muted")
        d.exec()

    def _logo(self, size):
        l = QLabel()
        l.setPixmap(app_pixmap(size))
        return l
