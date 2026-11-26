"""Session window: a scrolling list of result cards (tables, key stats, graphs) plus the welcome page."""
from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                             QMenu, QPushButton, QScrollArea, QSizePolicy, QTableWidget, QTableWidgetItem, QToolButton,
                             QVBoxLayout, QWidget)

from .. import output as O
from .. import plotting
from .common import app_pixmap, discard, icon


class PlotCanvas(FigureCanvasQTAgg):
    def __init__(self, spec: O.PlotSpec, pal, notify):
        self.fig = Figure(figsize=(6, spec.height / 80), dpi=100)
        super().__init__(self.fig)
        self.spec, self.pal, self.notify = spec, pal, notify
        self.setFixedHeight(int(spec.height))
        self.setMinimumWidth(320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.setToolTip("Right-click to save or copy this graph")
        plotting.render(spec, self.fig, pal)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.spec.pie is None:
            try:
                self.fig.tight_layout()
            except Exception:  # tight_layout can fail on tiny sizes; the plot is still usable
                pass

    def wheelEvent(self, ev):
        ev.ignore()  # let the session scroll

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Save graph as SVG…", lambda: self.save("svg"))
        m.addAction("Save graph as PNG…", lambda: self.save("png"))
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
    rows_h = 24 * len(b.rows) + hh.sizeHint().height() + 4
    t.setFixedHeight(min(rows_h, 460))
    t.setSizeAdjustPolicy(QAbstractItemView.SizeAdjustPolicy.AdjustToContents)
    width = sum(t.columnWidth(j) for j in range(len(b.headers))) + 6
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
        kl.setStyleSheet(f"color: {pal.muted}; font-size: 11px;")
        vl = QLabel(v)
        vl.setStyleSheet("font-size: 17px; font-weight: 700;")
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
        for name, tip, fn in (("copy", "Copy results as text", self.copy_text), ("chevron", "Collapse / expand", self.toggle),
                              ("x", "Remove from session", lambda: self.removed.emit(self))):
            b = QToolButton()
            b.setIcon(icon(name, pal.muted, 16))
            b.setIconSize(QSize(16, 16))
            b.setToolTip(tip)
            b.clicked.connect(fn)
            head.addWidget(b)
        v.addLayout(head)
        self.body = QWidget()
        self.body.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(8, 8, 0, 0)
        bl.setSpacing(8)
        self._fill(bl, wide)
        v.addWidget(self.body)

    def set_number(self, n):
        self.number_label.setText(f"#{n}  ·  {self.entry.subtitle}")

    def _fill(self, bl, wide):
        blocks = self.entry.blocks
        i = 0
        while i < len(blocks):
            b = blocks[i]
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if (wide and isinstance(b, O.PlotSpec) and isinstance(nxt, O.PlotSpec) and b.height <= 300 and nxt.height <= 300
                    and b.pie is None and nxt.pie is None):
                row = QHBoxLayout()
                row.addWidget(PlotCanvas(b, self.pal, self.notify))
                row.addWidget(PlotCanvas(nxt, self.pal, self.notify))
                bl.addLayout(row)
                i += 2
                continue
            bl.addWidget(self._block(b)) if not isinstance(b, O.Table) else self._add_table(bl, b)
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
            f = QFont("Menlo")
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
            return PlotCanvas(b, self.pal, self.notify)
        return QLabel(str(b))

    def toggle(self):
        self.body.setVisible(not self.body.isVisible())

    def copy_text(self):
        QGuiApplication.clipboard().setText(O.entry_to_text(self.entry))
        self.notify("Copied results to clipboard")


class SessionView(QScrollArea):
    command = pyqtSignal(str)  # welcome-page buttons: "sample", "import", "open", or "analysis:<Kind>"

    def __init__(self, notify):
        super().__init__()
        self.notify = notify
        self.pal = None
        self.entries: list[O.OutputEntry] = []
        self.cards: list[OutputCard] = []
        self.setWidgetResizable(True)
        self.inner = QWidget()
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
        for i, e in enumerate(self.entries):
            self._append_card(e, i + 1)
        self.lay.addStretch(1)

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
        pal = self.pal
        w = QWidget()
        v = QVBoxLayout(w)
        v.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        v.addSpacing(40)
        logo = QLabel()
        logo.setPixmap(app_pixmap(96))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(logo)
        t = QLabel("Welcome to OpenTab")
        t.setStyleSheet("font-size: 28px; font-weight: 700;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        s = QLabel("Open-source statistical analysis, built in Python with PyQt6. Import data, run analyses, and see results here.")
        s.setObjectName("muted")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(s)
        v.addSpacing(16)
        row = QHBoxLayout()
        row.addStretch(1)
        for text, cmd, primary in (("Load sample data", "sample", True), ("Import CSV…", "import", False), ("Open project…", "open", False)):
            b = QPushButton(text)
            if primary:
                b.setObjectName("primary")
            b.setMinimumSize(150, 36)
            b.clicked.connect(lambda _=False, c=cmd: self.command.emit(c))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(24)
        qs = QLabel("QUICK START")
        qs.setObjectName("section")
        qs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(qs)
        row = QHBoxLayout()
        row.addStretch(1)
        for kind, title, desc in (("Descriptive", "Descriptive Stats", "Summarize your data"), ("TwoSampleT", "2-Sample t", "Compare two groups"),
                                  ("Regression", "Regression", "Model relationships"), ("IMR", "I-MR Chart", "Monitor a process"),
                                  ("Capability", "Capability", "Cp, Cpk, Ppk")):
            b = QPushButton(f"{title}\n{desc}")
            b.setMinimumSize(150, 58)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: {pal.card}; border: 1px solid {pal.border}; border-radius: 12px; text-align: left; padding: 10px 12px; }}"
                            f"QPushButton:hover {{ border-color: {pal.accent}; }}")
            b.clicked.connect(lambda _=False, k=kind: self.command.emit(f"analysis:{k}"))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(18)
        tip = QLabel("Tip: press Ctrl+K (⌘K on macOS) to search every command")
        tip.setObjectName("muted")
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(tip)
        v.addStretch(1)
        return w
