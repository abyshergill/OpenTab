"""Session window: scrolling list of result cards (tables, key stats, interactive customizable graphs) plus welcome page."""
from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import output as O
from .. import plotting
from .common import app_pixmap, discard, icon
from .graph_editor import GraphStyleDialog


class PlotCanvas(FigureCanvasQTAgg):
    """Interactive Matplotlib canvas supporting post-creation color, palette, and typography editing."""

    def __init__(self, spec: O.PlotSpec, pal, notify, card=None):
        self.fig = Figure(figsize=(6, spec.height / 80), dpi=100)
        super().__init__(self.fig)
        self.spec, self.pal, self.notify, self.card = spec, pal, notify, card
        self.setFixedHeight(int(spec.height))
        self.setMinimumWidth(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.setToolTip("Double-click or right-click to customize colors, fonts, labels, or export")
        plotting.render(spec, self.fig, pal)

    def refresh_plot(self):
        self.setFixedHeight(int(self.spec.height))
        plotting.render(self.spec, self.fig, self.pal)
        self.draw_idle()

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self.customize()
            return
        super().mouseDoubleClickEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.spec.pie is None:
            try:
                self.fig.tight_layout(pad=0.95)
            except Exception:
                pass

    def wheelEvent(self, ev):
        ev.ignore()  # let the session scroll smoothly

    def customize(self, *, references=False):
        siblings = self.card.plot_canvases if self.card is not None else [self]
        dlg = GraphStyleDialog(self.window(), self.spec, self.pal, sibling_count=len(siblings))
        if references and dlg.ref_tab is not None:
            dlg.tabs.setCurrentWidget(dlg.ref_tab)
        if dlg.exec():
            dlg.apply_to(self.spec, style_only=False)
            if dlg.apply_all and len(siblings) > 1:
                for cv in siblings:
                    if cv is not self:
                        dlg.apply_to(cv.spec, style_only=True)
                        cv.refresh_plot()
            self.refresh_plot()
            self.notify(f"Updated graph appearance for “{self.spec.title}”")

    def _quick_scheme(self, scheme_key: str):
        if self.spec.style is None:
            self.spec.style = O.GraphStyle()
        self.spec.style.palette_name = scheme_key
        self.spec.style.custom_colors.clear()
        self.refresh_plot()
        self.notify(f"Applied “{O.COLOR_PRESETS[scheme_key][0]}” color scheme")

    def _quick_font(self, fam: str):
        if self.spec.style is None:
            self.spec.style = O.GraphStyle()
        self.spec.style.font_family = fam
        self.refresh_plot()
        self.notify(f"Applied “{fam}” font family")

    def reset_style(self):
        self.spec.style = O.GraphStyle()
        self.refresh_plot()
        self.notify("Reset graph colors and fonts to theme defaults")

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Customize colors && fonts…", self.customize)
        if self.spec.pie is None and not (self.spec.x_ticks and self.spec.y_ticks):
            m.addAction("Reference Lines / Limits…", lambda: self.customize(references=True))
        pal_menu = m.addMenu("Quick color scheme")
        for key, (label, _) in O.COLOR_PRESETS.items():
            act = pal_menu.addAction(label, lambda k=key: self._quick_scheme(k))
            act.setCheckable(True)
            act.setChecked((self.spec.style.palette_name if self.spec.style else "theme") == key)
        font_menu = m.addMenu("Quick font family")
        cur_font = self.spec.style.font_family if self.spec.style else "DejaVu Sans"
        for fam in O.FONT_FAMILIES:
            act = font_menu.addAction(fam, lambda f=fam: self._quick_font(f))
            act.setCheckable(True)
            act.setChecked(cur_font == fam)
        m.addAction("Reset graph style", self.reset_style)
        m.addSeparator()
        m.addAction("Save graph as PNG…", lambda: self.save("png"))
        m.addAction("Save graph as SVG…", lambda: self.save("svg"))
        m.addAction("Save graph as PDF…", lambda: self.save("pdf"))
        m.addAction("Copy graph image", self.copy_image)
        m.exec(self.mapToGlobal(pos))

    def save(self, ext):
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in self.spec.title).strip() or "graph"
        path, _ = QFileDialog.getSaveFileName(self, "Save graph", f"{safe}.{ext}", f"{ext.upper()} (*.{ext})")
        if path:
            try:
                plotting.export(self.spec, path, self.pal)
                self.notify(f"Saved {path}")
            except Exception as e:  # pragma: no cover - file-system errors
                self.notify(f"Could not save graph: {e}")

    def copy_image(self):
        QGuiApplication.clipboard().setPixmap(self.grab())
        self.notify("Copied graph to clipboard")


class GraphBlockWidget(QFrame):
    """Frameless container pairing a PlotCanvas with visible quick actions for Colors & Fonts, Copy, and Export."""

    def __init__(self, spec: O.PlotSpec, pal, notify, card):
        super().__init__()
        self.setObjectName("graphWrap")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(2)

        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 0)
        bar.setSpacing(6)
        hint = QLabel("Double-click graph to edit colors & fonts")
        hint.setObjectName("muted")
        bar.addWidget(hint)
        bar.addStretch(1)

        self.canvas = PlotCanvas(spec, pal, notify, card=card)

        style_btn = QPushButton("  Colors && Fonts")
        style_btn.setObjectName("graphAction")
        style_btn.setIcon(icon("palette", pal.accent, 14))
        style_btn.setIconSize(QSize(14, 14))
        style_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        style_btn.setToolTip("Customize color palette, custom series colors, fonts, labels, and gridlines")
        style_btn.clicked.connect(self.canvas.customize)
        bar.addWidget(style_btn)

        copy_btn = QPushButton("Copy")
        copy_btn.setObjectName("graphAction")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setToolTip("Copy graph image to clipboard")
        copy_btn.clicked.connect(self.canvas.copy_image)
        bar.addWidget(copy_btn)

        save_btn = QPushButton("Export")
        save_btn.setObjectName("graphAction")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setToolTip("Save graph as PNG, SVG, or PDF")
        save_btn.clicked.connect(lambda: self.canvas.save("png"))
        bar.addWidget(save_btn)

        v.addLayout(bar)
        v.addWidget(self.canvas)


def _table_widget(b: O.Table) -> QTableWidget:
    t = QTableWidget(len(b.rows), len(b.headers))
    t.setHorizontalHeaderLabels(b.headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.SelectionMode.ContiguousSelection)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    t.setShowGrid(False)
    for i, r in enumerate(b.rows):
        for j, c in enumerate(r):
            it = QTableWidgetItem(c)
            if j > 0:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(i, j, it)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    hh.setStretchLastSection(False)
    hh.setDefaultAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    t.verticalHeader().setDefaultSectionSize(24)
    t.resizeColumnsToContents()
    rows_h = 24 * len(b.rows) + hh.sizeHint().height() + 6
    t.setFixedHeight(min(rows_h, 460))
    t.setSizeAdjustPolicy(QAbstractItemView.SizeAdjustPolicy.AdjustToContents)
    width = sum(t.columnWidth(j) for j in range(len(b.headers))) + 10
    t.setMaximumWidth(width + (14 if rows_h > 460 else 0))
    t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    return t


def _stats_widget(b: O.Stats, pal) -> QFrame:
    f = QFrame()
    f.setObjectName("stats")
    g = QGridLayout(f)
    g.setContentsMargins(14, 10, 14, 10)
    g.setHorizontalSpacing(28)
    g.setVerticalSpacing(4)
    per_row = 4
    for i, (k, v) in enumerate(b.items):
        cell = QVBoxLayout()
        kl = QLabel(k)
        kl.setObjectName("statKey")
        vl = QLabel(v)
        vl.setObjectName("statVal")
        vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cell.addWidget(kl)
        cell.addWidget(vl)
        g.addLayout(cell, i // per_row, i % per_row)
    g.setColumnStretch(per_row, 1)
    return f


class OutputCard(QFrame):
    removed = pyqtSignal(object)

    def __init__(self, entry: O.OutputEntry, number: int, pal, notify, wide: bool):
        super().__init__()
        self.entry, self.pal, self.notify = entry, pal, notify
        self.plot_canvases: list[PlotCanvas] = []
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 16)
        head = QHBoxLayout()
        bar = QFrame()
        bar.setFixedSize(4, 36)
        bar.setStyleSheet(f"background: {pal.accent}; border-radius: 2px;")
        head.addWidget(bar)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        t = QLabel(entry.title)
        t.setObjectName("h1")
        sub = QLabel(f"#{number}  ·  {entry.subtitle}")
        sub.setObjectName("muted")
        tv.addWidget(t)
        tv.addWidget(sub)
        head.addLayout(tv)
        head.addStretch(1)
        self.number_label = sub

        has_plots = any(isinstance(b, O.PlotSpec) for b in entry.blocks)
        if has_plots:
            gbtn = QToolButton()
            gbtn.setIcon(icon("palette", pal.accent, 16))
            gbtn.setIconSize(QSize(16, 16))
            gbtn.setToolTip("Customize graph colors & fonts")
            gbtn.clicked.connect(lambda: self.plot_canvases[0].customize() if self.plot_canvases else None)
            head.addWidget(gbtn)

        cp_btn = QToolButton()
        cp_btn.setIcon(icon("copy", pal.muted, 16))
        cp_btn.setIconSize(QSize(16, 16))
        cp_btn.setToolTip("Copy results as text")
        cp_btn.clicked.connect(self.copy_text)
        head.addWidget(cp_btn)

        self.chev_btn = QToolButton()
        self.chev_btn.setIcon(icon("chevron_down", pal.muted, 16))
        self.chev_btn.setIconSize(QSize(16, 16))
        self.chev_btn.setToolTip("Collapse / expand")
        self.chev_btn.clicked.connect(self.toggle)
        head.addWidget(self.chev_btn)

        rm_btn = QToolButton()
        rm_btn.setIcon(icon("x", pal.muted, 16))
        rm_btn.setIconSize(QSize(16, 16))
        rm_btn.setToolTip("Remove from session")
        rm_btn.clicked.connect(lambda: self.removed.emit(self))
        head.addWidget(rm_btn)

        v.addLayout(head)
        self.body = QWidget()
        self.body.setObjectName("cardBody")
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(8, 8, 0, 0)
        bl.setSpacing(10)
        self._fill(bl, wide)
        v.addWidget(self.body)

    def set_number(self, n):
        self.number_label.setText(f"#{n}  ·  {self.entry.subtitle}")

    def _make_graph(self, spec: O.PlotSpec) -> GraphBlockWidget:
        gw = GraphBlockWidget(spec, self.pal, self.notify, self)
        self.plot_canvases.append(gw.canvas)
        return gw

    def _fill(self, bl, wide):
        blocks = self.entry.blocks
        i = 0
        while i < len(blocks):
            b = blocks[i]
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if (
                wide
                and isinstance(b, O.PlotSpec)
                and isinstance(nxt, O.PlotSpec)
                and b.height <= 300
                and nxt.height <= 300
                and b.pie is None
                and nxt.pie is None
            ):
                row = QHBoxLayout()
                row.setSpacing(10)
                row.addWidget(self._make_graph(b))
                row.addWidget(self._make_graph(nxt))
                bl.addLayout(row)
                i += 2
                continue
            if isinstance(b, O.Table):
                self._add_table(bl, b)
            else:
                bl.addWidget(self._block(b))
            i += 1

    def _add_table(self, bl, b):
        row = QHBoxLayout()
        row.addWidget(_table_widget(b))
        row.addStretch(1)
        bl.addLayout(row)

    def _block(self, b):
        if isinstance(b, O.Heading):
            l = QLabel(b.text)
            l.setObjectName("h2")
            l.setContentsMargins(0, 6, 0, 0)
            return l
        if isinstance(b, O.Text):
            l = QLabel(b.text)
            f = QFont("DejaVu Sans Mono")
            f.setStyleHint(QFont.StyleHint.Monospace)
            l.setFont(f)
            l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            l.setWordWrap(True)
            return l
        if isinstance(b, O.Note):
            l = QLabel(b.text)
            l.setObjectName("muted")
            l.setWordWrap(True)
            return l
        if isinstance(b, O.Stats):
            return _stats_widget(b, self.pal)
        if isinstance(b, O.PlotSpec):
            return self._make_graph(b)
        return QLabel(str(b))

    def toggle(self):
        vis = not self.body.isVisible()
        self.body.setVisible(vis)
        self.chev_btn.setIcon(icon("chevron_down" if vis else "chevron", self.pal.muted, 16))

    def copy_text(self):
        QGuiApplication.clipboard().setText(O.entry_to_text(self.entry))
        self.notify("Copied results to clipboard")


class SessionView(QScrollArea):
    command = pyqtSignal(str)  # welcome-page buttons: "sample", "import", "open", or "analysis:<Kind>"

    def __init__(self, notify):
        super().__init__()
        self.setObjectName("sessionScroll")
        self.notify = notify
        self.pal = None
        self.entries: list[O.OutputEntry] = []
        self.cards: list[OutputCard] = []
        self.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner.setObjectName("sessionInner")
        self.lay = QVBoxLayout(self.inner)
        self.lay.setContentsMargins(18, 16, 18, 16)
        self.lay.setSpacing(14)
        self.setWidget(self.inner)
        self.welcome = None

    def _wide(self):
        return self.viewport().width() > 900

    def set_palette(self, pal):
        self.pal = pal
        self.rebuild()

    def rebuild(self):
        for c in self.cards:
            discard(c)
        self.cards = []
        if self.welcome is not None:
            discard(self.welcome)
            self.welcome = None
        while self.lay.count():
            self.lay.takeAt(0)
        if not self.entries:
            self.welcome = self._welcome()
            self.lay.addWidget(self.welcome)
            return
        self.lay.addStretch(1)
        for i, e in enumerate(self.entries):
            self._append_card(e, i + 1)

    def _append_card(self, e, n):
        card = OutputCard(e, n, self.pal, self.notify, self._wide())
        card.removed.connect(self.remove_card)
        self.cards.append(card)
        self.lay.insertWidget(len(self.cards) - 1, card)
        return card

    def add_entry(self, e: O.OutputEntry):
        self.entries.append(e)
        if len(self.entries) == 1:
            self.rebuild()
            card = self.cards[-1]
        else:
            card = self._append_card(e, len(self.entries))
        QTimer.singleShot(80, lambda: self.verticalScrollBar().setValue(card.y() - 10))

    def remove_card(self, card):
        i = self.cards.index(card)
        self.cards.pop(i)
        self.entries.pop(i)
        discard(card)
        if not self.entries:
            self.rebuild()
        for k, c in enumerate(self.cards):
            c.set_number(k + 1)
        self.changed_entries()

    def changed_entries(self):
        pass  # replaced by the main window to refresh the navigator

    def clear(self):
        self.entries = []
        self.rebuild()

    def scroll_to(self, i):
        if 0 <= i < len(self.cards):
            self.verticalScrollBar().setValue(self.cards[i].y() - 10)

    # ------------------------------------------------------------------ welcome
    def _welcome(self):
        w = QWidget()
        w.setObjectName("transparentHost")
        v = QVBoxLayout(w)
        v.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        v.addSpacing(34)
        logo = QLabel()
        logo.setPixmap(app_pixmap(92))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(logo)
        t = QLabel("Welcome to OpenTab")
        t.setObjectName("heroTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        s = QLabel(
            "Minitab-style statistical engineering workbench — SPC, Capability Sixpack, Gage R&R, DOE, ANOVA, "
            "Regression, Weibull Reliability, and customizable graphs."
        )
        s.setObjectName("muted")
        s.setWordWrap(True)
        s.setMaximumWidth(680)
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Max-width label: flank it with stretches so it stays centred on wide windows
        # (added directly, it sticks to the left once the window is wider than 680px).
        srow = QHBoxLayout()
        srow.addStretch(1)
        srow.addWidget(s, 100)
        srow.addStretch(1)
        v.addLayout(srow)
        v.addSpacing(16)
        row = QHBoxLayout()
        row.addStretch(1)
        for text, cmd, primary in (
            ("Load sample data", "sample", True),
            ("Import CSV / Excel…", "import", False),
            ("Open project…", "open", False),
        ):
            b = QPushButton(text)
            if primary:
                b.setObjectName("primary")
            b.setMinimumSize(156, 36)
            b.clicked.connect(lambda _=False, c=cmd: self.command.emit(c))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(24)
        qs = QLabel("QUICK START ANALYSES")
        qs.setObjectName("section")
        qs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(qs)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        quick_items = (
            ("Descriptive", "Descriptive Stats", "Mean, StDev, IQR & histograms"),
            ("TwoSampleT", "2-Sample t Test", "Compare two group means"),
            ("Regression", "Multiple Regression", "OLS, VIF & 4-in-1 residuals"),
            ("IMR", "I-MR Control Chart", "Shewhart & Nelson SPC rules"),
            ("CapabilitySixpack", "Capability Sixpack", "SPC + Normality + Cp/Cpk/Ppk"),
            ("GageRR", "Gage R&R (MSA)", "Crossed repeatability & operators"),
        )
        for idx, (kind, title, desc) in enumerate(quick_items):
            b = QPushButton(f"{title}\n{desc}")
            b.setObjectName("welcomeCard")
            b.setMinimumSize(200, 58)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=kind: self.command.emit(f"analysis:{k}"))
            grid.addWidget(b, idx // 3, idx % 3)
        hwrap = QHBoxLayout()
        hwrap.addStretch(1)
        hwrap.addLayout(grid)
        hwrap.addStretch(1)
        v.addLayout(hwrap)
        v.addSpacing(18)
        tip = QLabel("Tip: press Ctrl+K to search commands · Ctrl+E to repeat last dialog · Double-click any graph to edit colors & fonts")
        tip.setObjectName("muted")
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(tip)
        v.addStretch(1)
        return w
