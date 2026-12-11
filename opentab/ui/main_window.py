"""Main window: Minitab menus, toolbar, navigator, session / worksheet split views, formula bar, command palette, files, undo / redo."""
from __future__ import annotations

import re
import traceback
from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QUrl
from PyQt6.QtGui import QAction, QDesktopServices, QGuiApplication, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .. import analysis as A
from .. import calc
from .. import output as O
from .. import plotting
from .. import stats as S
from ..analysis import AnalysisError, Kind, Params
from ..data import (
    Project,
    Worksheet,
    fmt_num,
    parse_delimited,
    parse_excel,
    sample_data,
    sniff_delimiter,
    to_csv,
    to_excel,
)
from ..theme import DARK, LIGHT, build_qpalette, stylesheet
from .common import History, app_pixmap, clear_layout, discard, icon
from ..mcp_server import DesktopBridgeServer, OpenTabEngine, build_client_configs, load_ai_settings
from ..assistant_workflows import ASSISTANT_MENU_STRUCTURE, ASSISTANT_TOPICS
from .assistant import AssistantDialog
from .dialogs import AnalysisDialog
from .mcp_dialog import AIMcpDialog, QtMainThreadInvoker
from .ollama_chat import OllamaChatDialog
from .extensions import Extensions
from .grid import Grid
from .palette import CommandPalette
from .session import SessionView
from .tools import TOOL_ORDER, TOOLS, ToolDialog

ACTIONS = [
    ("Load sample data", "act:sample"),
    ("Import CSV / Excel…", "act:import"),
    ("Export worksheet as CSV…", "act:export_csv"),
    ("Export worksheet as Excel (.xlsx)…", "act:export_xlsx"),
    ("Export session as HTML report…", "act:export_html"),
    ("Export session as text…", "act:export_session"),
    ("Open project…", "act:open"),
    ("Save project", "act:save"),
    ("New worksheet", "act:new_sheet"),
    ("Repeat last dialog", "act:repeat"),
    ("Toggle dark / light theme", "act:theme"),
    ("Split view: Top / Bottom (Session + Worksheet)", "act:split_v"),
    ("Split view: Left / Right (Session + Worksheet)", "act:split_h"),
    ("Show / Hide project navigator", "act:nav"),
    ("AI & MCP Integration Hub (Claude / Codex)…", "act:mcp"),
    ("Toggle Live Desktop AI / MCP Bridge", "act:mcp_toggle"),
    ("Chat with a local AI model (Ollama)…", "act:ollama"),
    ("Undo", "act:undo"),
    ("Redo", "act:redo"),
    ("Clear session output", "act:clear"),
    ("Keyboard shortcuts", "act:shortcuts"),
]

SHORTCUTS = [
    ("Ctrl/⌘+K", "Command palette (fuzzy search all 54 analyses, Assistant workflows & tools)"),
    ("Ctrl/⌘+E", "Repeat last analysis or tool dialog (Minitab shortcut)"),
    ("Ctrl/⌘+S · Ctrl/⌘+O", "Save / open OpenTab project (.otp)"),
    ("Ctrl/⌘+N", "New worksheet"),
    ("Ctrl/⌘+Z · Ctrl/⌘+Shift+Z", "Undo / redo"),
    ("Ctrl/⌘+Shift+L", "Switch split orientation (Top/Bottom vs Left/Right)"),
    ("Ctrl/⌘+B", "Show / hide project navigator panel"),
    ("Ctrl/⌘+Shift+M", "Open AI & MCP Integration Hub (Claude Code, Claude Desktop, Codex)"),
    ("Ctrl/⌘+Shift+J", "Open local AI chat (Ollama)"),
    ("Arrow keys, Tab", "Move in the worksheet (Shift extends selection)"),
    ("Type · Enter · F2", "Edit cell ('*' enters a missing numeric value)"),
    ("Ctrl/⌘+C · X · V", "Copy / cut / paste cells (Excel & Minitab TSV compatible)"),
    ("Delete", "Clear selected cells"),
    ("Double-click graph", "Customize graph colors, palettes, fonts, labels & layout"),
    ("Right-click graph", "Quick color scheme, quick font family, or export PNG / SVG / PDF"),
]



GITHUB_USER = "abyshergill"
GITHUB_PROFILE = f"https://github.com/{GITHUB_USER}"
GITHUB_REPO = f"https://github.com/{GITHUB_USER}/OpenTab"
GITHUB_ISSUES = f"{GITHUB_REPO}/issues"

class MainWindow(QMainWindow):
    def __init__(self, demo=False, light=False, split=False, sheet_view=False, bridge=False, bridge_port=0):
        super().__init__()
        self.project = Project.new_empty()
        self.sheet = 0
        self.view = "session"  # or "sheet"
        self.split = split
        self.split_vertical = True  # True = Minitab classic Session (top) / Worksheet (bottom)
        self.show_nav_columns = False  # Keep column list hidden by default to avoid side-panel clutter
        self.hist = History()
        self.saved: dict[Kind, Params] = {}
        self.last_command: tuple[str, object] | None = None
        self.next_id = 1
        self.file: Path | None = None
        self.dark = not light
        self.pal = DARK if self.dark else LIGHT
        self.zoom = 1.0
        self.status_text = "Ready"
        self.sel_stats = None

        self.setWindowTitle("OpenTab")
        self.setWindowIcon(QIcon(app_pixmap(256)))
        self.resize(1380, 860)
        self.setMinimumSize(960, 600)

        self.session = SessionView(self.notify)
        self.session.command.connect(self._welcome_command)
        self.session.changed_entries = self.refresh_nav
        self._mcp_invoker = QtMainThreadInvoker(self)
        self.mcp_engine = OpenTabEngine(win=self)
        self.mcp_bridge = DesktopBridgeServer(self._mcp_invoker.invoke)
        self.ollama_dlg: OllamaChatDialog | None = None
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
        ai_cfg = load_ai_settings()
        if bridge or ai_cfg.get("auto_start_bridge", False):
            self.start_mcp_bridge(bridge_port or int(ai_cfg.get("bridge_port", 8765)))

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
        self.refresh_tabs()
        self.refresh_nav()
        self._update_cellbar()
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
        # Keep the menu bar inside the window on macOS too (Qt otherwise moves it
        # into the system menu bar at the top of the screen).
        mb.setNativeMenuBar(False)
        f = mb.addMenu("&File")
        self._act(f, "New worksheet", self.new_sheet, "Ctrl+N")
        self._act(f, "Open project…", self.open_project, "Ctrl+O")
        self._act(f, "Save project", lambda: self.save_project(False), "Ctrl+S")
        self._act(f, "Save project as…", lambda: self.save_project(True), "Ctrl+Shift+S")
        f.addSeparator()
        self._act(f, "Import CSV / TSV / Excel…", self.import_csv)
        self._act(f, "Export worksheet as CSV…", self.export_csv)
        self._act(f, "Export worksheet as Excel (.xlsx)…", self.export_excel)
        f.addSeparator()
        self._act(f, "Export session as HTML report…", self.export_html_session)
        self._act(f, "Export session as text…", self.export_session)
        f.addSeparator()
        self._act(f, "Load sample data", self.load_sample)
        f.addSeparator()
        self._act(f, "Quit", self.close, "Ctrl+Q")

        e = mb.addMenu("&Edit")
        self.undo_act = self._act(e, "Undo", self.undo, "Ctrl+Z")
        self.redo_act = self._act(e, "Redo", self.redo, "Ctrl+Shift+Z")
        self.repeat_act = self._act(e, "Repeat last dialog", self.repeat_last_dialog, "Ctrl+E")
        e.addSeparator()
        self._act(e, "Copy cells", self.grid.copy)
        self._act(e, "Cut cells", lambda: (self.grid.copy(), self.grid.clear_selection()))
        self._act(e, "Paste cells", self.grid.paste)
        self._act(e, "Paste with column headings…", lambda: self.grid.paste(True))
        self._act(e, "Fill down selected cells", self.grid.fill_down_selection, "Ctrl+D")
        self._act(e, "Clear selected cells", self.grid.clear_selection)
        e.addSeparator()
        self._act(e, "Clear session output", self.clear_session)

        d = mb.addMenu("&Data")
        self._act(d, "Use first data row as column headings…", self.grid.promote)
        for t in ("Subset", "Sort", "Stack", "Unstack", "Transpose", "Recode", "Standardize", "Pattern"):
            self._act(d, TOOLS[t][0], lambda t=t: self.open_tool(t))

        c = mb.addMenu("&Calc")
        for t in ("Calculator", "Random", "ProbDist"):
            self._act(c, TOOLS[t][0], lambda t=t: self.open_tool(t))
        c.addSeparator()
        self._act(c, Kind.ColumnStats.title, lambda: self.open_analysis(Kind.ColumnStats))

        s = mb.addMenu("&Stat")
        self._kind_menu(s.addMenu("Basic Statistics"), A.BASIC)
        self._kind_menu(s.addMenu("Regression"), A.REGR)
        self._kind_menu(s.addMenu("ANOVA"), A.ANOVA)
        doe_m = s.addMenu("DOE (Factorial)")
        self._act(doe_m, "Create 2-Level Factorial Design…", lambda: self.open_tool("CreateDOE"))
        self._kind_menu(doe_m, A.DOE)
        self._kind_menu(s.addMenu("Control Charts"), A.CONTROL)
        self._kind_menu(s.addMenu("Quality Tools && MSA"), A.QUALITY)
        self._kind_menu(s.addMenu("Reliability / Survival"), A.RELIAB)
        self._kind_menu(s.addMenu("Multivariate"), A.MULTIVAR)
        self._kind_menu(s.addMenu("Nonparametrics"), A.NONPAR)
        self._kind_menu(s.addMenu("Time Series"), A.TSERIES)
        s.addSeparator()
        self._kind_menu(s, [Kind.SampleSize])

        self._kind_menu(mb.addMenu("&Graph"), A.GRAPHS)

        q = mb.addMenu("&Quality")
        self._kind_menu(q.addMenu("Control Charts"), A.CONTROL)
        self._kind_menu(q, A.QUALITY)

        ai = mb.addMenu("&AI / MCP")
        self._act(ai, "AI && MCP Integration Hub (Claude / Codex)…", self.open_mcp_dialog, "Ctrl+Shift+M")
        self._act(ai, "Local AI Chat (Ollama)…", self.open_ollama_chat, "Ctrl+Shift+J")
        self.mcp_act = self._act(ai, "Live Desktop AI Bridge (localhost)", self.toggle_mcp_bridge)
        self.mcp_act.setCheckable(True)
        ai.addSeparator()
        self._act(ai, "Copy Claude Code MCP command", lambda: self._copy_ai_snippet("claude_code"))
        self._act(ai, "Copy Claude Desktop JSON config", lambda: self._copy_ai_snippet("claude_desktop"))
        self._act(ai, "Copy OpenAI Codex MCP config", lambda: self._copy_ai_snippet("codex"))

        v = mb.addMenu("&View")
        self.theme_act = self._act(v, "Switch to light theme", self.toggle_theme)
        v.addSeparator()
        self.split_v_act = self._act(v, "Split Top / Bottom (Session + Worksheet)", lambda: self.set_split_mode("vertical"))
        self.split_v_act.setCheckable(True)
        self.split_h_act = self._act(v, "Split Left / Right (Session + Worksheet)", lambda: self.set_split_mode("horizontal"))
        self.split_h_act.setCheckable(True)
        self.orient_act = self._act(v, "Switch split orientation", self.toggle_split_orientation, "Ctrl+Shift+L")
        self.split_act = self.split_v_act
        v.addSeparator()
        self.nav_act = self._act(v, "Show project navigator", self.toggle_nav, "Ctrl+B")
        self.nav_act.setCheckable(True)
        self.nav_act.setChecked(True)
        self.nav_cols_act = self._act(v, "Show worksheet columns in navigator", self.toggle_nav_columns)
        self.nav_cols_act.setCheckable(True)
        self.nav_cols_act.setChecked(self.show_nav_columns)
        v.addSeparator()
        self._act(v, "Zoom in", lambda: self.set_zoom(self.zoom + 0.1), "Ctrl+=")
        self._act(v, "Zoom out", lambda: self.set_zoom(self.zoom - 0.1), "Ctrl+-")
        self._act(v, "Actual size", lambda: self.set_zoom(1.0), "Ctrl+0")

        asst = mb.addMenu("&Assistant")
        for entry in ASSISTANT_MENU_STRUCTURE:
            if entry == "separator":
                asst.addSeparator()
            elif isinstance(entry, tuple) and entry[0].startswith("submenu:"):
                sub_title = entry[0].split(":", 1)[1]
                sub_m = asst.addMenu(sub_title)
                for sub_key, sub_lbl in entry[1]:
                    self._act(sub_m, sub_lbl, lambda k=sub_key: self.open_assistant(k))
            else:
                key, lbl = entry
                self._act(asst, lbl, lambda k=key: self.open_assistant(k))

        self.extensions = Extensions(self, mb)
        h = mb.addMenu("&Help")
        self._act(h, "Command palette…", self.open_palette, "Ctrl+K")
        self._act(h, "Keyboard shortcuts", self.show_shortcuts)
        h.addSeparator()
        self._act(h, "Contact the author on GitHub…", lambda: QDesktopServices.openUrl(QUrl(GITHUB_PROFILE)))
        self._act(h, "Report an issue or ask for binaries…", lambda: QDesktopServices.openUrl(QUrl(GITHUB_ISSUES)))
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
        add("download", "Import CSV / Excel", self.import_csv)
        tb.addSeparator()
        self.tb_undo = add("undo", "Undo (Ctrl+Z)", self.undo)
        self.tb_redo = add("redo", "Redo (Ctrl+Shift+Z)", self.redo)
        self.tb_repeat = add("repeat", "Repeat last dialog (Ctrl+E)", self.repeat_last_dialog)
        tb.addSeparator()
        add("sheet_plus", "New worksheet (Ctrl+N)", self.new_sheet)
        add("calc", "Calculator", lambda: self.open_tool("Calculator"))
        tb.addSeparator()
        add("sigma", "Descriptive statistics", lambda: self.open_analysis(Kind.Descriptive))
        add("target", "I-MR Control Chart", lambda: self.open_analysis(Kind.IMR))
        add("trend", "Regression", lambda: self.open_analysis(Kind.Regression))
        add("bars", "Histogram", lambda: self.open_analysis(Kind.Histogram))
        add("scatter", "Scatterplot", lambda: self.open_analysis(Kind.Scatter))
        add("curve", "Capability Sixpack", lambda: self.open_analysis(Kind.CapabilitySixpack))
        spacer = QWidget()
        spacer.setObjectName("spacer")
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.search_btn = QPushButton("  Search commands     Ctrl+K")
        self.search_btn.setObjectName("search")
        self.search_btn.setMinimumWidth(225)
        self.search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_btn.clicked.connect(self.open_palette)
        tb.addWidget(self.search_btn)
        self.tb_ai = add("ai", "AI & MCP Integration — Claude Code / Claude Desktop / Codex (Ctrl+Shift+M)", self.open_mcp_dialog)
        self.tb_ai.setCheckable(True)
        self.tb_nav = add("sidebar", "Show / hide project navigator (Ctrl+B)", self.toggle_nav)
        self.tb_nav.setCheckable(True)
        self.tb_nav.setChecked(True)
        self.tb_split_v = add("split_v", "Split Top / Bottom (Session above Worksheet)", lambda: self.set_split_mode("vertical"))
        self.tb_split_v.setCheckable(True)
        self.tb_split_h = add("columns", "Split Left / Right (Session beside Worksheet)", lambda: self.set_split_mode("horizontal"))
        self.tb_split_h.setCheckable(True)
        self.tb_split = self.tb_split_v
        self.tb_theme = add("sun", "Toggle Dark / Light theme", self.toggle_theme)

    def _build_central(self):
        root = QWidget()
        root.setObjectName("centralHost")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.nav = QFrame()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(256)
        nv = QVBoxLayout(self.nav)
        nv.setContentsMargins(12, 10, 8, 8)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_pixmap(34))
        brand.addWidget(logo)
        bt = QVBoxLayout()
        bt.setSpacing(0)
        n1 = QLabel("OpenTab")
        n1.setObjectName("brandTitle")
        n2 = QLabel("Statistical workbench")
        n2.setObjectName("muted")
        bt.addWidget(n1)
        bt.addWidget(n2)
        brand.addLayout(bt)
        brand.addStretch(1)
        self.nav_hide_btn = QPushButton()
        self.nav_hide_btn.setObjectName("flat")
        self.nav_hide_btn.setFixedSize(26, 26)
        self.nav_hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_hide_btn.setToolTip("Hide project navigator (Ctrl+B)")
        self.nav_hide_btn.clicked.connect(self.toggle_nav)
        brand.addWidget(self.nav_hide_btn)
        nv.addLayout(brand)
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        nv.addWidget(self.nav_scroll, 1)
        h.addWidget(self.nav)

        main = QWidget()
        main.setObjectName("centralHost")
        mv = QVBoxLayout(main)
        mv.setContentsMargins(10, 8, 10, 6)
        mv.setSpacing(6)
        self.tabs_row = QHBoxLayout()
        self.tabs_row.setSpacing(4)
        mv.addLayout(self.tabs_row)

        self.splitter = QSplitter(Qt.Orientation.Vertical if self.split_vertical else Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.session)

        sheet_panel = QWidget()
        sheet_panel.setObjectName("sheetPanel")
        sp = QVBoxLayout(sheet_panel)
        sp.setContentsMargins(0, 0, 0, 0)
        sp.setSpacing(4)
        cellbar = QFrame()
        cellbar.setObjectName("cellbar")
        cb = QHBoxLayout(cellbar)
        cb.setContentsMargins(10, 4, 10, 4)
        cb.setSpacing(8)
        self.cell_addr = QLabel("")
        self.cell_addr.setObjectName("accent")
        self.cell_addr.setMinimumWidth(135)
        self.cell_val = QLineEdit("")
        self.cell_val.setObjectName("formulaEdit")
        self.cell_val.setPlaceholderText("Value, '*' for missing, or =expression (e.g. =Weight / Hours)")
        self.cell_val.setToolTip("Enter '*' for a missing numeric value, '=expression' to compute a column, or right-click column headers to rename/hide/sort.")
        self.cell_val.returnPressed.connect(self._commit_cellbar)
        cb.addWidget(self.cell_addr)
        sep = QLabel("│")
        sep.setObjectName("muted")
        cb.addWidget(sep)
        cb.addWidget(self.cell_val, 1)
        sp.addWidget(cellbar)
        sp.addWidget(self.grid, 1)
        self.sheet_panel = sheet_panel
        self.splitter.addWidget(sheet_panel)
        self.splitter.setSizes([460, 360] if self.split_vertical else [700, 600])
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
        self.ai_status_btn = QPushButton("AI Bridge: Off")
        self.ai_status_btn.setObjectName("flat")
        self.ai_status_btn.setProperty("muted", "true")
        self.ai_status_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ai_status_btn.setToolTip("Click to configure Claude Code, Claude Desktop, or Codex MCP integration (Ctrl+Shift+M)")
        self.ai_status_btn.clicked.connect(self.open_mcp_dialog)
        sb.addPermanentWidget(self.sel_label)
        sb.addPermanentWidget(self.info_label)
        sb.addPermanentWidget(self.ai_status_btn)

    # ================================================================================== theme / view
    def apply_theme(self):
        app = QApplication.instance()
        if app is not None:
            self._pin_color_scheme(app)
            app.setPalette(build_qpalette(self.pal))
        css = stylesheet(self.pal)
        if self.zoom != 1.0:
            css = re.sub(r"font-size:\s*([\d.]+)px", lambda m: f"font-size: {float(m.group(1)) * self.zoom:.1f}px", css)
        if app is not None:
            app.setStyleSheet(css)
        for a, name in self.tb_actions:
            icon_name = "moon" if (name == "sun" and not self.dark) else name
            a.setIcon(icon(icon_name, self.pal.text))
        self.search_btn.setIcon(icon("search", self.pal.muted, 15))
        self.nav_hide_btn.setIcon(icon("x", self.pal.muted, 14))
        self.status_dot.setStyleSheet(f"color: {self.pal.good}; font-size: 10px;")
        self.sel_label.setStyleSheet(f"color: {self.pal.accent};")
        self.theme_act.setText("Switch to light theme" if self.dark else "Switch to dark theme")
        self.session.set_palette(self.pal)
        self.grid.model_.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, max(len(self.ws().cols) - 1, 0))
        self.grid.viewport().update()
        self.refresh_tabs()
        self.refresh_nav()

    def _pin_color_scheme(self, app):
        """Tell Qt which theme OpenTab uses, instead of following the operating system,
        so a light/dark OS setting can't replace OpenTab's colours (and Windows draws a
        matching title bar). If the OS theme changes anyway, re-apply OpenTab's palette."""
        hints = app.styleHints()
        want = Qt.ColorScheme.Dark if self.dark else Qt.ColorScheme.Light
        if hasattr(hints, "setColorScheme") and hints.colorScheme() != want:  # Qt 6.8+
            hints.setColorScheme(want)
        if not getattr(self, "_scheme_hooked", False) and hasattr(hints, "colorSchemeChanged"):
            self._scheme_hooked = True
            hints.colorSchemeChanged.connect(self._on_os_color_scheme)

    def _on_os_color_scheme(self, scheme):
        want = Qt.ColorScheme.Dark if self.dark else Qt.ColorScheme.Light
        if scheme != want:
            self.apply_theme()

    def toggle_theme(self):
        self.dark = not self.dark
        self.pal = DARK if self.dark else LIGHT
        self.apply_theme()
        self.notify(f"Switched to {'Dark' if self.dark else 'Light'} theme")

    def set_zoom(self, z):
        self.zoom = max(0.8, min(1.6, round(z, 2)))
        self.apply_theme()
        self.grid.verticalHeader().setDefaultSectionSize(int(25 * self.zoom))
        self.grid.horizontalHeader().setDefaultSectionSize(int(112 * self.zoom))
        self.grid.horizontalHeader().setMinimumHeight(max(46, int(round(50 * self.zoom))))

    def set_split_mode(self, mode: str):
        """Switch directly to 'vertical' (Top/Bottom) or 'horizontal' (Left/Right) in 1 click, or unsplit if already in that mode."""
        want_vertical = mode == "vertical"
        if self.split and self.split_vertical == want_vertical:
            self.split = False
            self._apply_view()
            self.refresh_tabs()
            self.notify("Returned to single-pane view")
            return
        self.split = True
        self.split_vertical = want_vertical
        self.splitter.setOrientation(Qt.Orientation.Vertical if self.split_vertical else Qt.Orientation.Horizontal)
        self._apply_view()
        self.splitter.setSizes([450, 370] if self.split_vertical else [700, 600])
        self.refresh_tabs()
        self.notify(
            "Split layout: Top / Bottom (Session above Worksheet)"
            if self.split_vertical
            else "Split layout: Left / Right (Session beside Worksheet)"
        )

    def toggle_split(self):
        self.split = not self.split
        if self.split:
            self.splitter.setOrientation(Qt.Orientation.Vertical if self.split_vertical else Qt.Orientation.Horizontal)
        self._apply_view()
        if self.split:
            self.splitter.setSizes([450, 370] if self.split_vertical else [700, 600])
        self.refresh_tabs()

    def toggle_split_orientation(self):
        target = "horizontal" if (self.split and self.split_vertical) else ("vertical" if self.split else ("horizontal" if self.split_vertical else "vertical"))
        self.set_split_mode(target)

    def toggle_nav(self):
        vis = not self.nav.isVisible()
        self.nav.setVisible(vis)
        self.nav_act.setChecked(vis)
        self.tb_nav.setChecked(vis)
        self.notify("Project navigator shown" if vis else "Project navigator hidden (press Ctrl+B or click sidebar icon to reopen)")

    def toggle_nav_columns(self):
        self.show_nav_columns = not self.show_nav_columns
        self.nav_cols_act.setChecked(self.show_nav_columns)
        self.refresh_nav()
        self.notify("Worksheet columns shown in navigator" if self.show_nav_columns else "Worksheet columns hidden in navigator")

    def _apply_view(self):
        is_v = self.split and self.split_vertical
        is_h = self.split and not self.split_vertical
        self.split_v_act.setChecked(is_v)
        self.split_h_act.setChecked(is_h)
        self.tb_split_v.setChecked(is_v)
        self.tb_split_h.setChecked(is_h)
        if self.split:
            self.splitter.setOrientation(Qt.Orientation.Vertical if self.split_vertical else Qt.Orientation.Horizontal)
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
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False: fn())
            self.tabs_row.addWidget(b)
            return b

        pill("▤  Session", self.view == "session" or self.split, lambda: self.set_view("session"))
        sep = QLabel("│")
        sep.setObjectName("muted")
        self.tabs_row.addWidget(sep)
        for i, ws in enumerate(self.project.sheets):
            b = pill(
                f"▦  {ws.name}",
                (self.view == "sheet" or self.split) and i == self.sheet,
                lambda i=i: self.set_view("sheet", i),
            )
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, i=i, b=b: self._sheet_menu(i, b.mapToGlobal(pos)))
        plus = QPushButton("+")
        plus.setObjectName("flat")
        plus.setToolTip("New worksheet (Ctrl+N)")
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
        w = QWidget()
        w.setObjectName("navScrollContent")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(2)

        def section(t):
            l = QLabel(t)
            l.setObjectName("section")
            l.setContentsMargins(4, 10, 0, 3)
            v.addWidget(l)

        def navbtn(text, fn, selected=False, muted_style=False, tip=None, right=None):
            b = QPushButton(text)
            b.setObjectName("flat")
            if selected:
                b.setProperty("selected", "true")
            if muted_style:
                b.setProperty("muted", "true")
            if tip:
                b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False: fn())
            if right is not None:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.addWidget(b, 1)
                rl = QLabel(right)
                rl.setObjectName("muted")
                row.addWidget(rl)
                v.addLayout(row)
            else:
                v.addWidget(b)
            return b

        section("WORKSHEETS")
        for i, ws in enumerate(self.project.sheets):
            b = navbtn(
                ws.name,
                lambda i=i: self.set_view("sheet", i),
                selected=(i == self.sheet),
                right=f"{ws.used_rows()}×{len(ws.cols)}",
            )
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, i=i, b=b: self._sheet_menu(i, b.mapToGlobal(pos)))
        navbtn("+  New worksheet", self.new_sheet, muted_style=True)

        if self.show_nav_columns:
            ws = self.ws()
            hdr = QHBoxLayout()
            hdr.setContentsMargins(4, 10, 0, 3)
            cl = QLabel(f"COLUMNS · {ws.name.upper()}")
            cl.setObjectName("section")
            hdr.addWidget(cl, 1)
            hb = QPushButton("Hide")
            hb.setObjectName("flat")
            hb.setProperty("muted", "true")
            hb.setCursor(Qt.CursorShape.PointingHandCursor)
            hb.clicked.connect(self.toggle_nav_columns)
            hdr.addWidget(hb)
            v.addLayout(hdr)
            for i, c in enumerate(ws.cols):
                n = c.used_len()
                tag = ws.col_tag(i)
                cname = ws.custom_col_name(i)
                tip = None
                if c.numeric and n:
                    x = ws.nums(i)
                    if x:
                        tip = (
                            f"N = {len(x)}  (Missing = {n - len(x)})\n"
                            f"Mean = {fmt_num(S.mean(x))}\n"
                            f"StDev = {fmt_num(S.sd(x)) if len(x) > 1 else '*'}\n"
                            f"Min = {fmt_num(min(x))}   Max = {fmt_num(max(x))}"
                        )
                navbtn(cname or tag, lambda i=i: self._goto_column(i), tip=tip, right=str(n))

        section("SESSION OUTPUT")
        entries = self.session.entries
        if not entries:
            l = QLabel("  No results yet")
            l.setObjectName("muted")
            v.addWidget(l)
        for i in range(len(entries) - 1, max(len(entries) - 41, -1), -1):
            navbtn(f"#{i + 1}  {entries[i].title}", lambda i=i: (self.set_view("session"), self.session.scroll_to(i)))
        v.addStretch(1)
        discard(self.nav_scroll.takeWidget())
        self.nav_scroll.setWidget(w)

    def _goto_column(self, i):
        if not self.split:
            self.set_view("sheet")
        self.grid.selectColumn(i)

    # ================================================================================== cellbar & status
    def _commit_cellbar(self):
        cur = self.grid.currentIndex()
        if not cur.isValid() or not self.ws().cols:
            return
        txt = self.cell_val.text()
        if txt.startswith("=") and len(txt) > 1:
            col_idx = cur.column()
            try:
                vals = calc.eval_column(txt[1:], self.ws())
            except calc.CalcError as e:
                self.notify(f"Formula error: {e}")
                return
            self.push_history()
            self.ws().set_column(self.ws().cols[col_idx].name, True, vals)
            self.extensions.record("calculate",self.ws().cols[col_idx].name,txt[1:])
            self.sheet_changed()
            self.notify(f"Computed formula into {self.ws().cols[col_idx].name}")
            return
        self.grid.model_.setData(cur, txt)
        self.grid.setFocus()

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
        self.cell_addr.setText(a or "No selection")
        if not self.cell_val.hasFocus():
            self.cell_val.setText(v)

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
        groups = (
            ("Basic Statistics", A.BASIC),
            ("Regression", A.REGR),
            ("ANOVA", A.ANOVA),
            ("DOE (Factorial)", A.DOE),
            ("Multivariate", A.MULTIVAR),
            ("Reliability / Survival", A.RELIAB),
            ("Nonparametrics", A.NONPAR),
            ("Time Series", A.TSERIES),
            ("Graph", A.GRAPHS),
            ("Control Charts", A.CONTROL),
            ("Quality Tools & MSA", A.QUALITY),
        )
        for g, kinds in groups:
            out += [(k.title, g, k.value) for k in kinds]
        out.append((Kind.SampleSize.title, "Power & Sample Size", Kind.SampleSize.value))
        out.append((Kind.ColumnStats.title, "Calc", Kind.ColumnStats.value))
        out += [(t.menu_title.rstrip("…"), "Assistant", f"assistant:{k}") for k, t in ASSISTANT_TOPICS.items()]
        out += [(TOOLS[t][0], "Calc / Data / DOE", f"tool:{t}") for t in TOOL_ORDER]
        out += [(n, "Action", c) for n, c in ACTIONS]
        return out

    def execute(self, cid: str):
        if cid.startswith("tool:"):
            self.open_tool(cid[5:])
        elif cid.startswith("assistant:"):
            self.open_assistant(cid.split(":", 1)[1])
        elif cid.startswith("act:"):
            {
                "sample": self.load_sample,
                "import": self.import_csv,
                "export_csv": self.export_csv,
                "export_xlsx": self.export_excel,
                "export_html": self.export_html_session,
                "export_session": self.export_session,
                "open": self.open_project,
                "save": lambda: self.save_project(False),
                "new_sheet": self.new_sheet,
                "repeat": self.repeat_last_dialog,
                "theme": self.toggle_theme,
                "split": self.toggle_split,
                "split_v": lambda: self.set_split_mode("vertical"),
                "split_h": lambda: self.set_split_mode("horizontal"),
                "split_orient": self.toggle_split_orientation,
                "nav": self.toggle_nav,
                "mcp": self.open_mcp_dialog,
                "mcp_toggle": self.toggle_mcp_bridge,
                "ollama": self.open_ollama_chat,
                "undo": self.undo,
                "redo": self.redo,
                "clear": self.clear_session,
                "shortcuts": self.show_shortcuts,
            }[cid[4:]]()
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

    def repeat_last_dialog(self):
        if self.last_command is None:
            self.notify("No previous dialog to repeat in this session yet")
            return
        ctype, key = self.last_command
        if ctype == "analysis":
            self.open_analysis(key)
        elif ctype == "assistant":
            self.open_assistant(key)
        else:
            self.open_tool(key)

    # ================================================================================== analyses & tools
    def open_analysis(self, kind: Kind):
        self.last_command = ("analysis", kind)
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
        except Exception:
            traceback.print_exc()
            dlg.set_error("The calculation failed on this data (for example, constant or too few values). Check your selection.")
            return
        self.saved[kind] = p
        dlg.accept()
        self.add_output(kind.title, blocks)
        self.notify(f"{kind.title} complete")

    def open_tool(self, key):
        self.last_command = ("tool", key)
        ToolDialog(self, key).exec()

    def open_assistant(self, topic_key: str):
        self.last_command = ("assistant", topic_key)
        AssistantDialog(self, topic_key).exec()

    def run_demo(self):
        ws = self.ws()
        col = ws.find
        jobs = []
        p = Params.new(Kind.Descriptive); p.a = [col("Diameter"), col("Weight")]; p.c = col("Machine"); jobs.append((Kind.Descriptive, p))
        p = Params.new(Kind.OneWayAnova); p.a = [col("Diameter")]; p.c = col("Machine"); jobs.append((Kind.OneWayAnova, p))
        p = Params.new(Kind.Regression); p.a = [col("Weight")]; p.b = [col("Hours")]; jobs.append((Kind.Regression, p))
        p = Params.new(Kind.CapabilitySixpack); p.a = [col("Diameter")]; p.lsl = "9.6"; p.usl = "10.4"; p.subgroup = 5; jobs.append((Kind.CapabilitySixpack, p))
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
        self.notify("Loaded sample data: Manufacturing, Defects, Blood Pressure, and Gage R&R (MSA)")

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
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import data",
            "",
            "Data & Excel files (*.csv *.tsv *.txt *.xlsx);;CSV / TSV (*.csv *.tsv *.txt);;Excel Workbook (*.xlsx);;All files (*)",
        )
        if not path:
            return
        try:
            if path.lower().endswith(".xlsx"):
                new_sheets = parse_excel(path)
            else:
                text = Path(path).read_text(encoding="utf-8-sig")
                new_sheets = [parse_delimited(text, Path(path).stem, sniff_delimiter(text, path))]
        except Exception as e:
            self.notify(f"Import failed: {e}")
            QMessageBox.warning(self, "Import failed", str(e))
            return
        self.push_history()
        if len(self.project.sheets) == 1 and self.project.sheets[0].used_rows() == 0:
            self.project.sheets.clear()
        first_idx = len(self.project.sheets)
        self.project.sheets.extend(new_sheets)
        self.sheet = first_idx
        self.view = "sheet"
        self.refresh_all()
        self.notify(f"Imported {len(new_sheets)} worksheet(s) from {Path(path).name}")

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export worksheet", f"{self.ws().name}.csv", "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(to_csv(self.ws()), encoding="utf-8")
                self.notify(f"Exported {path}")
            except OSError as e:
                self.notify(f"Export failed: {e}")

    def export_excel(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export worksheet as Excel", f"{self.ws().name}.xlsx", "Excel Workbook (*.xlsx)")
        if path:
            try:
                to_excel(self.ws(), path)
                self.notify(f"Exported Excel workbook {path}")
            except Exception as e:
                self.notify(f"Excel export failed: {e}")

    def export_html_session(self):
        if not self.session.entries:
            self.notify("No session output to export yet")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export session HTML report", "session_report.html", "HTML Report (*.html)")
        if path:
            try:
                html_doc = plotting.entries_to_html(self.session.entries, self.pal)
                Path(path).write_text(html_doc, encoding="utf-8")
                self.notify(f"Exported HTML report with SVG graphs to {path}")
            except Exception as e:
                self.notify(f"HTML export failed: {e}")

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
        g.setHorizontalSpacing(28)
        g.setVerticalSpacing(6)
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
        title = QLabel("OpenTab")
        title.setObjectName("heroTitle")
        ver = QLabel(f"Version {__version__}")
        ver.setObjectName("muted")
        for w in (
            self._logo(80),
            title,
            ver,
            QLabel("An open-source Minitab-style statistical engineering workbench written in Python (PyQt6, NumPy, Matplotlib)."),
            QLabel("Descriptive · Hypothesis Tests · Regression · ANOVA · 2^k DOE · PCA · Weibull Reliability\nShewhart & Nelson SPC · Capability Sixpack · Gage R&R (MSA) · Customizable Graphs"),
        ):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(w)
        contact = QLabel(
            f'Author: <a href="{GITHUB_PROFILE}">github.com/{GITHUB_USER}</a><br>'
            f'Project: <a href="{GITHUB_REPO}">github.com/{GITHUB_USER}/OpenTab</a><br><br>'
            f'Want the ready-to-run binaries, or need help using OpenTab?<br>'
            f'Contact me on GitHub or <a href="{GITHUB_ISSUES}">open an issue</a>.'
        )
        contact.setTextFormat(Qt.TextFormat.RichText)
        contact.setOpenExternalLinks(True)
        contact.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        contact.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addSpacing(10)
        v.addWidget(contact)
        d.exec()

    def _logo(self, size):
        l = QLabel()
        l.setPixmap(app_pixmap(size))
        return l

    # ================================================================================== AI / MCP bridge
    def _sync_mcp_indicators(self):
        on = self.mcp_bridge.running
        self.mcp_act.setChecked(on)
        self.tb_ai.setChecked(on)
        if on:
            self.ai_status_btn.setText(f"● AI Bridge :{self.mcp_bridge.port}")
            self.ai_status_btn.setProperty("selected", "true")
            self.ai_status_btn.setProperty("muted", "false")
        else:
            self.ai_status_btn.setText("AI Bridge: Off")
            self.ai_status_btn.setProperty("selected", "false")
            self.ai_status_btn.setProperty("muted", "true")
        self.ai_status_btn.style().unpolish(self.ai_status_btn)
        self.ai_status_btn.style().polish(self.ai_status_btn)

    def start_mcp_bridge(self, port: int = 0):
        cfg = load_ai_settings()
        want_port = port or int(cfg.get("bridge_port", 8765))
        try:
            bound = self.mcp_bridge.start(preferred_port=want_port, engine=self.mcp_engine)
            self._sync_mcp_indicators()
            self.notify(f"Live AI / MCP Bridge active on 127.0.0.1:{bound} (Claude Code, Claude Desktop & Codex ready)")
        except Exception as exc:
            self._sync_mcp_indicators()
            self.notify(f"Could not start AI Bridge: {exc}")

    def stop_mcp_bridge(self):
        self.mcp_bridge.stop()
        self._sync_mcp_indicators()
        self.notify("Live AI / MCP Bridge stopped (Standalone Desktop Mode)")

    def toggle_mcp_bridge(self):
        if self.mcp_bridge.running:
            self.stop_mcp_bridge()
        else:
            self.start_mcp_bridge()

    def open_mcp_dialog(self):
        AIMcpDialog(self).exec()
        self._sync_mcp_indicators()

    def open_ollama_chat(self):
        # One persistent, non-modal window: the worksheet and session stay usable while the model works.
        if self.ollama_dlg is None:
            self.ollama_dlg = OllamaChatDialog(self)
        self.ollama_dlg.show()
        self.ollama_dlg.raise_()
        self.ollama_dlg.activateWindow()

    def _copy_ai_snippet(self, key: str):
        port = self.mcp_bridge.port if self.mcp_bridge.running else int(load_ai_settings().get("bridge_port", 8765))
        cfgs = build_client_configs(port)
        QGuiApplication.clipboard().setText(cfgs[key])
        self.notify(f"Copied {key.replace('_', ' ').title()} MCP setup snippet to clipboard")

    def closeEvent(self, event):
        try:
            self.mcp_bridge.stop()
        except Exception:
            pass
        super().closeEvent(event)
