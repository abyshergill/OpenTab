"""Generic analysis dialog: graph gallery → column picker + per-analysis Minitab options."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..analysis import COL_STATS, Kind, Params, has_groups, slots
from ..data import Worksheet
from .limit_source import limit_source
from .common import clear_layout, discard

K = Kind


# ============================================================================================ gallery thumbnails
def draw_thumb(pt: QPainter, r: QRectF, kind: Kind, v: int, pal) -> None:
    """Tiny schematic preview of a graph variant."""
    pt.setRenderHint(QPainter.RenderHint.Antialiasing)
    ax = QPen(QColor(pal.muted), 1.0)
    pt.setPen(ax)
    pt.drawLine(r.bottomLeft(), r.bottomRight())
    pt.drawLine(r.bottomLeft(), r.topLeft())

    def at(fx, fy):
        return QPointF(r.left() + fx * r.width(), r.bottom() - fy * r.height())

    def col(i):
        return QColor(pal.series[i % len(pal.series)])

    def dot(fx, fy, i, rad=3.0):
        pt.setPen(Qt.PenStyle.NoPen)
        pt.setBrush(col(i))
        pt.drawEllipse(at(fx, fy), rad, rad)

    def seg(a, b, i, w):
        pt.setPen(QPen(col(i), w))
        pt.drawLine(at(*a), at(*b))

    def poly(pts, i, w):
        for k in range(1, len(pts)):
            seg(pts[k - 1], pts[k], i, w)

    def rect(x0, x1, y0, y1, i, fill):
        rr = QRectF(at(x0, y1), at(x1, y0))
        c = col(i)
        if fill:
            f = QColor(c)
            f.setAlphaF(0.72)
            pt.setBrush(f)
        else:
            pt.setBrush(Qt.BrushStyle.NoBrush)
        pt.setPen(QPen(c, 1.4))
        pt.drawRect(rr)

    if kind == K.Scatter:
        a = [(0.1, 0.2), (0.2, 0.35), (0.3, 0.3), (0.4, 0.5), (0.5, 0.55), (0.6, 0.62), (0.7, 0.78), (0.85, 0.85)]
        b = [(0.12, 0.45), (0.25, 0.6), (0.38, 0.72), (0.5, 0.85), (0.62, 0.9), (0.75, 0.95)]
        grouped = v in (1, 3, 5)
        if v in (4, 5):
            poly(a, 0, 1.4)
            if grouped:
                poly(b, 1, 1.4)
        if v in (2, 3):
            seg((0.05, 0.15), (0.9, 0.88), 0, 1.6)
            if grouped:
                seg((0.1, 0.5), (0.8, 0.97), 1, 1.6)
        for x, y in a:
            dot(x, y, 0)
        if grouped:
            for x, y in b:
                dot(x, y, 1)
    elif kind == K.Histogram:
        h = [0.2, 0.45, 0.8, 0.6, 0.3]
        grouped = v >= 2
        for i, y in enumerate(h):
            x0 = 0.05 + i * 0.18
            if grouped:
                rect(x0, x0 + 0.18, 0, y, 0, False)
                rect(x0 + 0.06, x0 + 0.24, 0, y * 0.7, 1, False)
            else:
                rect(x0, x0 + 0.18, 0, y, 0, True)
        if v in (1, 3):
            poly([(0.05 + k / 20 * 0.9, 0.12 + 0.75 * math.exp(-((k / 20 - 0.5) * 3.2) ** 2)) for k in range(21)], 2, 1.8)
    elif kind in (K.Boxplot, K.IndividualValue, K.IntervalPlot):
        items = {0: [(0.5, 0)], 1: [(0.2, 0), (0.5, 1), (0.8, 2)], 2: [(0.3, 0), (0.7, 1)]}.get(
            v, [(0.14, 0), (0.3, 1), (0.54, 0), (0.7, 1)]
        )
        for k, (x, s) in enumerate(items):
            w = 0.07 if len(items) > 2 else 0.1
            sh = 0.1 * ((k % 3) - 1)
            if kind == K.Boxplot:
                rect(x - w, x + w, 0.35 + sh, 0.7 + sh, s, True)
                seg((x, 0.7 + sh), (x, 0.92 + sh * 0.5), s, 1.4)
                seg((x, 0.35 + sh), (x, 0.12 + sh * 0.5), s, 1.4)
                seg((x - w, 0.52 + sh), (x + w, 0.52 + sh), s, 2.0)
            elif kind == K.IndividualValue:
                for j, d in enumerate([0.25, 0.4, 0.5, 0.58, 0.72, 0.83]):
                    dot(x + ((j % 3) - 1) * 0.04, d + sh, s, 2.6)
            else:
                seg((x, 0.3 + sh), (x, 0.8 + sh), s, 2.0)
                seg((x - w, 0.3 + sh), (x + w, 0.3 + sh), s, 2.0)
                seg((x - w, 0.8 + sh), (x + w, 0.8 + sh), s, 2.0)
                dot(x, 0.55 + sh, s)
    elif kind in (K.TimeSeriesPlot, K.LinePlot):
        a = [(0.05, 0.4), (0.2, 0.6), (0.35, 0.45), (0.5, 0.7), (0.65, 0.55), (0.8, 0.8), (0.95, 0.65)]
        poly(a, 0, 1.8)
        if v >= 1:
            poly([(x, 1 - y * 0.8) for x, y in a], 1, 1.8)
        for x, y in a:
            dot(x, y, 0, 2.5)
    elif kind == K.ProbPlot:
        seg((0.05, 0.08), (0.95, 0.95), 2, 1.6)
        for k in range(8):
            x = 0.1 + k * 0.11
            dot(x, x * 0.9 + 0.05 + 0.04 * ((k % 3) - 1), 0, 2.6)
            if v == 1:
                dot(x, min(x * 0.7 + 0.2 + 0.04 * (k % 2), 0.95), 1, 2.6)
    elif kind == K.BarChart:
        for i in range(4):
            x = 0.08 + i * 0.23
            h1, h2 = [0.5, 0.8, 0.35, 0.65][i], [0.3, 0.45, 0.5, 0.25][i]
            if v == 0:
                rect(x, x + 0.17, 0, h1, i, True)
            elif v == 1:
                rect(x, x + 0.09, 0, h1, 0, True)
                rect(x + 0.09, x + 0.18, 0, h2, 1, True)
            else:
                rect(x, x + 0.17, 0, h1 * 0.6, 0, True)
                rect(x, x + 0.17, h1 * 0.6, h1 * 0.6 + h2 * 0.5, 1, True)
    elif kind == K.MatrixPlot:
        for gx in range(2):
            for gy in range(2):
                cell = QRectF(
                    r.left() + gx * r.width() / 2 + 2,
                    r.top() + gy * r.height() / 2 + 2,
                    r.width() / 2 - 4,
                    r.height() / 2 - 4,
                )
                pt.setPen(QPen(QColor(pal.border), 1))
                pt.setBrush(Qt.BrushStyle.NoBrush)
                pt.drawRect(cell)
                for k in range(5):
                    f = k / 4
                    c = 1 if v == 1 and k % 2 == 1 else 0
                    pt.setPen(Qt.PenStyle.NoPen)
                    pt.setBrush(col(c))
                    pt.drawEllipse(
                        QPointF(
                            cell.left() + (0.1 + 0.8 * f) * cell.width(),
                            cell.bottom() - (0.15 + 0.7 * ((f * 1.7 + gx * 0.3 + gy * 0.2) % 1.0)) * cell.height(),
                        ),
                        2,
                        2,
                    )


class ThumbButton(QAbstractButton):
    def __init__(self, kind, idx, name, desc, pal, selected):
        super().__init__()
        self.kind, self.idx, self.name, self.pal, self.selected = kind, idx, name, pal, selected
        self.setToolTip(desc)
        self.setFixedSize(QSize(180, 140))
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.pal
        hot = self.underMouse()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor(pal.accent_soft if self.selected else pal.card_alt if hot else pal.card))
        p.setPen(QPen(QColor(pal.accent if self.selected or hot else pal.border), 1.6 if self.selected or hot else 1.0))
        p.drawRoundedRect(r, 10, 10)
        draw_thumb(p, QRectF(r.left() + 14, r.top() + 12, r.width() - 28, r.height() - 52), self.kind, self.idx, pal)
        p.setPen(QColor(pal.text))
        p.drawText(
            QRectF(r.left() + 4, r.bottom() - 34, r.width() - 8, 30),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self.name,
        )
        p.end()


# ============================================================================================ the dialog
class AnalysisDialog(QDialog):
    run_requested = pyqtSignal(object, object)  # kind, params

    def __init__(self, parent, kind: Kind, params: Params, ws: Worksheet, pal):
        super().__init__(parent)
        self.kind, self.p, self.ws, self.pal = kind, params, ws, pal
        n = len(ws.cols)
        self.p.a = [i for i in self.p.a if i < n]
        self.p.b = [i for i in self.p.b if i < n]
        if self.p.c is not None and self.p.c >= n:
            self.p.c = None
        if self.p.d is not None and self.p.d >= n:
            self.p.d = None
        self.p.variant = min(self.p.variant, max(len(kind.variants) - 1, 0))
        self.active = 0
        self.setWindowTitle(kind.title)
        self.setModal(True)
        self.stack = QStackedWidget()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(self.stack)
        self.form = None
        self.stack.addWidget(self._gallery_page() if kind.variants else QWidget())
        self._build_form()
        self.stack.setCurrentIndex(0 if kind.variants else 1)
        self.resize(840, 650) if not kind.variants else self.resize(650, 430)

    # ------------------------------------------------------------------ gallery
    def _gallery_page(self):
        w = QWidget()
        w.setObjectName("transparentHost")
        v = QVBoxLayout(w)
        t = QLabel(self.kind.title)
        t.setObjectName("h1")
        v.addWidget(t)
        sub = QLabel("Choose a graph layout")
        sub.setObjectName("muted")
        v.addWidget(sub)
        g = QGridLayout()
        g.setSpacing(10)
        for i, (name, desc) in enumerate(self.kind.variants):
            b = ThumbButton(self.kind, i, name, desc, self.pal, i == self.p.variant)
            b.clicked.connect(lambda _=False, i=i: self._pick_variant(i))
            g.addWidget(b, i // 3, i % 3)
        v.addLayout(g)
        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        c = QPushButton("Cancel")
        c.clicked.connect(self.reject)
        row.addWidget(c)
        v.addLayout(row)
        return w

    def _pick_variant(self, i):
        self.p.variant = i
        self.active = 0
        self._build_form()
        self.stack.setCurrentIndex(1)
        self.resize(840, 650)

    def _back_to_gallery(self):
        old = self.stack.widget(0)
        self.stack.removeWidget(old)
        discard(old)
        self.stack.insertWidget(0, self._gallery_page())
        self.stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ form
    def _build_form(self):
        showing_form = self.form is not None and self.stack.currentWidget() is self.form
        if self.form is not None:
            self.stack.removeWidget(self.form)
            discard(self.form)
        self.form = QWidget()
        self.form.setObjectName("transparentHost")
        self.stack.insertWidget(1, self.form)
        if showing_form:
            self.stack.setCurrentWidget(self.form)
        v = QVBoxLayout(self.form)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        variants = self.kind.variants
        heading = self.kind.title if not variants else f"{self.kind.title} — {variants[self.p.variant][0]}"
        self.setWindowTitle(heading)
        h = QLabel(heading)
        h.setObjectName("h1")
        v.addWidget(h)
        d = QLabel(self.kind.description)
        d.setObjectName("muted")
        d.setWordWrap(True)
        v.addWidget(d)

        self.slots = slots(self.kind, self.p)
        if self.active >= len(self.slots):
            self.active = 0
        if self.slots:
            row = QHBoxLayout()
            row.setSpacing(12)
            left = QVBoxLayout()
            lab = QLabel(f"Columns in “{self.ws.name}”")
            lab.setObjectName("h2")
            left.addWidget(lab)
            self.collist = QListWidget()
            self.collist.setMinimumHeight(210)
            # Connect ONLY itemClicked to toggle (prevents double-click from firing itemClicked + itemDoubleClicked and canceling out!)
            self.collist.itemClicked.connect(self._col_clicked)
            left.addWidget(self.collist)
            hint = QLabel("Click a target box on the right, then click columns to add or remove them.")
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            left.addWidget(hint)
            row.addLayout(left, 1)

            self.slot_box = QVBoxLayout()
            self.slot_box.setSpacing(7)
            sw = QWidget()
            sw.setObjectName("slotScrollContent")
            sw.setLayout(self.slot_box)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setWidget(sw)
            row.addWidget(sc, 1)
            v.addLayout(row, 1)
            self._refresh_slots()

        grp = QGroupBox("Options")
        self.opt_layout = QVBoxLayout(grp)
        self.opt_layout.setSpacing(6)
        self._build_options()
        if variants:
            limits = QHBoxLayout()
            grouped = self.kind in (K.BarChart, K.Boxplot, K.IntervalPlot, K.IndividualValue)
            for attr, label, example in (("lower_limit", "Lower limit", "30, 35, 32, 38"),
                                         ("upper_limit", "Upper limit", "75, 85, 68, 92")):
                field = QLineEdit(getattr(self.p, attr))
                field.setPlaceholderText(example if grouped else "Optional")
                field.setClearButtonEnabled(True)
                field.setToolTip("One value for all groups or one per group from left to right. Use * to skip." if grouped else "Optional limit in displayed axis units")
                field.textChanged.connect(lambda value, key=attr: setattr(self.p, key, value))
                limits.addWidget(QLabel(label + (" (X):" if self.kind == K.Histogram else " (Y):")))
                by_rows = self.kind == K.BarChart or (grouped and has_groups(self.kind, self.p.variant))
                source = limit_source(self.ws, by_rows, getattr(self.p, attr + '_col'),
                                      getattr(self.p, attr + '_ordered'))
                def choose(_, key=attr, combo=source, manual=field):
                    col, ordered = combo.currentData()
                    setattr(self.p, key + '_col', col)
                    setattr(self.p, key + '_ordered', ordered)
                    manual.setVisible(col is None)
                source.currentIndexChanged.connect(choose)
                choose(0)
                limits.addWidget(source, 1)
                limits.addWidget(field, 1)
            self.opt_layout.addLayout(limits)
            refs = QHBoxLayout()
            refs.addWidget(QLabel("Reference lines:"))
            for axis in ("X", "Y"):
                if axis == "X" and self.kind in (K.BarChart, K.Boxplot, K.IntervalPlot, K.IndividualValue):
                    continue
                attr = "ref_" + axis.lower()
                field = QLineEdit(getattr(self.p, attr))
                field.setPlaceholderText("e.g. 9.5, 10, 10.5")
                field.setToolTip("Use displayed axis units. Separate values with spaces or commas. Applies to all generated panels.")
                field.textChanged.connect(lambda value, key=attr: setattr(self.p, key, value))
                refs.addWidget(QLabel(axis + (" (vertical)" if axis == "X" else " (horizontal)")))
                refs.addWidget(field, 1)
            self.opt_layout.addLayout(refs)
        v.addWidget(grp)

        self.err = QFrame()
        self.err.setObjectName("error")
        el = QHBoxLayout(self.err)
        el.setContentsMargins(10, 7, 10, 7)
        self.err_label = QLabel("")
        self.err_label.setWordWrap(True)
        el.addWidget(self.err_label)
        self.err.hide()
        v.addWidget(self.err)

        btns = QHBoxLayout()
        if variants:
            back = QPushButton("◂  Graph type")
            back.clicked.connect(self._back_to_gallery)
            btns.addWidget(back)
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        run = QPushButton("Create graph  ▸" if variants else "Run analysis  ▸")
        run.setObjectName("primary")
        run.setDefault(True)
        run.clicked.connect(self._run)
        btns.addWidget(run)
        v.addLayout(btns)

    def set_error(self, msg: str | None):
        if msg:
            self.err_label.setText(f"⚠  {msg}")
            self.err.show()
        else:
            self.err.hide()

    def _run(self):
        self.set_error(None)
        self.run_requested.emit(self.kind, self.p.clone())

    # ------------------------------------------------------------------ slots
    def _get(self, w):
        if w == "a":
            return list(self.p.a)
        if w == "b":
            return list(self.p.b)
        if w == "c":
            return [] if self.p.c is None else [self.p.c]
        return [] if self.p.d is None else [self.p.d]

    def _add(self, w, idx, multi):
        if w in "ab":
            lst = getattr(self.p, w)
            if multi:
                if idx not in lst:
                    lst.append(idx)
            else:
                setattr(self.p, w, [idx])
        else:
            setattr(self.p, w, idx)

    def _remove(self, w, idx):
        if w in "ab":
            setattr(self.p, w, [x for x in getattr(self.p, w) if x != idx])
        else:
            setattr(self.p, w, None)

    def _refresh_slots(self):
        clear_layout(self.slot_box)
        for si, s in enumerate(self.slots):
            f = QFrame()
            f.setObjectName("slot")
            f.setProperty("active", "true" if si == self.active else "false")
            f.setCursor(Qt.CursorShape.PointingHandCursor)
            fl = QVBoxLayout(f)
            fl.setContentsMargins(10, 8, 10, 8)
            fl.setSpacing(5)
            lab = QLabel(s.label)
            lab.setWordWrap(True)
            lab.setObjectName("slotTitleActive" if si == self.active else "slotTitle")
            fl.addWidget(lab)
            sel = self._get(s.which)
            if not sel:
                e = QLabel("click columns on the left")
                e.setObjectName("slotEmpty")
                fl.addWidget(e)
            else:
                grid = QGridLayout()
                grid.setSpacing(5)
                for ci, idx in enumerate(sel):
                    b = QPushButton(f"{self.ws.col_label(idx)}  ✕")
                    b.setObjectName("chip")
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(lambda _=False, w=s.which, i=idx: (self._remove(w, i), self._refresh_slots()))
                    grid.addWidget(b, ci // 3, ci % 3)
                hwrap = QHBoxLayout()
                hwrap.addLayout(grid)
                hwrap.addStretch(1)
                fl.addLayout(hwrap)
            f.mousePressEvent = lambda e, si=si: self._activate(si)
            self.slot_box.addWidget(f)
        self.slot_box.addStretch(1)
        self._refresh_cols()

    def _activate(self, si):
        self.active = si
        self._refresh_slots()

    def _refresh_cols(self):
        self.collist.clear()
        s = self.slots[self.active]
        taken = self._get(s.which)
        if not self.ws.cols:
            self.collist.addItem("This worksheet has no columns.")
        for i, c in enumerate(self.ws.cols):
            ok = (not s.numeric) or c.numeric
            # Keep exact format expected by UI & tests: "123   Name" / "123   Name   ✓"
            item = QListWidgetItem(f"{'123' if c.numeric else 'abc'}   {c.name}{'   ✓' if i in taken else ''}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            if not ok:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setToolTip(f"{self.ws.col_tag(i)}{f' ({self.ws.custom_col_name(i)})' if self.ws.custom_col_name(i) else ''} is text — this field requires a numeric column")
            else:
                item.setToolTip(f"C{i + 1}{'' if c.numeric else '-T'}  ·  {c.used_len()} rows")
                if i in taken:
                    item.setForeground(QColor(self.pal.accent))
            self.collist.addItem(item)

    def _col_clicked(self, item):
        i = item.data(Qt.ItemDataRole.UserRole)
        if i is None or not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
            return
        s = self.slots[self.active]
        if i in self._get(s.which):
            self._remove(s.which, i)
        else:
            self._add(s.which, i, s.multi)
            if not s.multi and self.active + 1 < len(self.slots):
                self.active += 1
        self._refresh_slots()

    def _reslot(self):
        """Some options change the column boxes (stacked data, table input, bar functions…)."""
        self.slots = slots(self.kind, self.p)
        if self.active >= len(self.slots):
            self.active = 0
        self._build_form()

    # ------------------------------------------------------------------ option widgets
    def _row(self, label, w, extra=None):
        r = QHBoxLayout()
        if label:
            r.addWidget(QLabel(label))
        r.addWidget(w)
        if extra is not None:
            r.addWidget(extra)
        r.addStretch(1)
        self.opt_layout.addLayout(r)
        return w

    def _num(self, label, attr, lo=-1e12, hi=1e12, step=0.1, decimals=6):
        sb = QDoubleSpinBox()
        sb.setRange(lo, hi)
        sb.setDecimals(decimals)
        sb.setSingleStep(step)
        sb.setValue(float(getattr(self.p, attr)))
        sb.setMinimumWidth(115)
        sb.valueChanged.connect(lambda v: setattr(self.p, attr, v))
        return self._row(label, sb)

    def _int(self, label, attr, lo, hi):
        sb = QSpinBox()
        sb.setRange(lo, hi)
        sb.setValue(int(getattr(self.p, attr)))
        sb.setMinimumWidth(95)
        sb.valueChanged.connect(lambda v: setattr(self.p, attr, v))
        return self._row(label, sb)

    def _conf(self, label="Confidence level"):
        sb = self._num(label, "conf", 50.0, 99.99, 0.5, 2)
        sb.setSuffix(" %")

    def _check(self, label, attr, reslot=False):
        cb = QCheckBox(label)
        cb.setChecked(bool(getattr(self.p, attr)))

        def changed(on):
            setattr(self.p, attr, on)
            if reslot:
                self._reslot()

        cb.toggled.connect(changed)
        self.opt_layout.addWidget(cb)

    def _combo(self, label, attr, options, reslot=False):
        cb = QComboBox()
        for text, val in options:
            cb.addItem(text, val)
        cur = getattr(self.p, attr)
        for i, (_, val) in enumerate(options):
            if val == cur:
                cb.setCurrentIndex(i)

        def changed(i):
            setattr(self.p, attr, options[i][1])
            if reslot:
                self._reslot()

        cb.currentIndexChanged.connect(changed)
        return self._row(label, cb)

    def _radios(self, label, attr, options, reslot=False):
        r = QHBoxLayout()
        if label:
            r.addWidget(QLabel(label))
        grp = QButtonGroup(self.form)
        for text, val in options:
            rb = QRadioButton(text)
            rb.setChecked(getattr(self.p, attr) == val)
            grp.addButton(rb)

            def toggled(on, val=val):
                if on and getattr(self.p, attr) != val:
                    setattr(self.p, attr, val)
                    if reslot:
                        self._reslot()

            rb.toggled.connect(toggled)
            r.addWidget(rb)
        r.addStretch(1)
        self.opt_layout.addLayout(r)

    def _text(self, label, attr, width=115, placeholder=""):
        le = QLineEdit(str(getattr(self.p, attr)))
        le.setFixedWidth(width)
        if placeholder:
            le.setPlaceholderText(placeholder)
        le.textChanged.connect(lambda t: setattr(self.p, attr, t))
        return self._row(label, le)

    def _alt(self):
        self._combo(
            "Alternative hypothesis",
            "alt",
            [("not equal (two-sided)", "two"), ("less than", "less"), ("greater than", "greater")],
        )

    def _none(self, hint="Tip: after creating a graph, double-click it in Session to customize colors & fonts."):
        l = QLabel(hint)
        l.setObjectName("muted")
        self.opt_layout.addWidget(l)

    def _build_options(self):
        k, p = self.kind, self.p
        if k == K.Descriptive:
            self._check("Show histogram with fitted normal curve", "flag1")
        elif k in (K.Tally, K.Covariance, K.KruskalWallis, K.RunChart, K.CChart, K.Pareto):
            self._none("No additional parameters required.")
        elif k == K.Boxplot:
            self._check("Show mean", "show_mean")
        elif k in (K.TimeSeriesPlot, K.LinePlot, K.IndividualValue, K.MatrixPlot, K.PieChart):
            self._none()
        elif k == K.OneSampleZ:
            self._num("Known standard deviation (σ)", "sigma", 1e-9, 1e12, 0.1, 6)
            self._num("Hypothesized mean (μ₀)", "mu0")
            self._alt()
            self._conf()
        elif k == K.OneSampleT:
            self._num("Hypothesized mean", "mu0")
            self._alt()
            self._conf()
        elif k in (K.TwoSampleT, K.MannWhitney):
            self._check("Both samples are in one column (with a subscripts column)", "stacked", reslot=True)
            if k == K.TwoSampleT:
                self._num("Hypothesized difference", "mu0")
                self._check("Assume equal variances (pooled t test)", "equal_var")
            self._alt()
            self._conf()
        elif k == K.PairedT:
            self._num("Hypothesized mean difference", "mu0")
            self._alt()
            self._conf()
        elif k == K.OneProp:
            self._num("Number of events", "events1", 0, 1e9, 1, 0)
            self._num("Number of trials", "trials1", 1, 1e9, 1, 0)
            self._num("Hypothesized proportion", "p0", 0.0001, 0.9999, 0.05, 4)
            self._alt()
            self._conf()
        elif k == K.TwoProp:
            r1 = QHBoxLayout()
            s_e1 = QDoubleSpinBox(); s_e1.setRange(0, 1e9); s_e1.setDecimals(0); s_e1.setValue(p.events1); s_e1.valueChanged.connect(lambda v: setattr(p, "events1", v))
            s_t1 = QDoubleSpinBox(); s_t1.setRange(1, 1e9); s_t1.setDecimals(0); s_t1.setValue(p.trials1); s_t1.valueChanged.connect(lambda v: setattr(p, "trials1", v))
            r1.addWidget(QLabel("Sample 1 — Events:")); r1.addWidget(s_e1); r1.addSpacing(12); r1.addWidget(QLabel("Trials:")); r1.addWidget(s_t1); r1.addStretch(1)
            self.opt_layout.addLayout(r1)
            r2 = QHBoxLayout()
            s_e2 = QDoubleSpinBox(); s_e2.setRange(0, 1e9); s_e2.setDecimals(0); s_e2.setValue(p.events2); s_e2.valueChanged.connect(lambda v: setattr(p, "events2", v))
            s_t2 = QDoubleSpinBox(); s_t2.setRange(1, 1e9); s_t2.setDecimals(0); s_t2.setValue(p.trials2); s_t2.valueChanged.connect(lambda v: setattr(p, "trials2", v))
            r2.addWidget(QLabel("Sample 2 — Events:")); r2.addWidget(s_e2); r2.addSpacing(12); r2.addWidget(QLabel("Trials:")); r2.addWidget(s_t2); r2.addStretch(1)
            self.opt_layout.addLayout(r2)
            self._num("Hypothesized difference", "mu0", -1, 1, 0.05, 4)
            self._alt()
            self._conf()
        elif k == K.Correlation:
            self._check("Use Spearman rank correlation", "flag1")
            self._conf()
        elif k == K.OutlierTest:
            self._num("Significance level α", "alpha", 0.001, 0.25, 0.01, 3)
            self._combo(
                "Alternative hypothesis",
                "alt",
                [
                    ("Smallest or largest data value is an outlier (two-sided)", "two"),
                    ("Smallest data value is an outlier", "less"),
                    ("Largest data value is an outlier", "greater"),
                ],
            )
        elif k in (K.Normality, K.Variances, K.OneWayAnova):
            self._conf()
            if k == K.OneWayAnova:
                self._combo(
                    "Pairwise comparisons",
                    "comparison",
                    [("Tukey", "Tukey"), ("Fisher (LSD)", "Fisher"), ("Bonferroni", "Bonferroni"), ("None", "None")],
                )
        elif k == K.ChiSquare:
            self._check("Data are already a table of counts (one column per category)", "flag1", reslot=True)
        elif k == K.Regression:
            self._check("Fit intercept", "flag1")
            self._check("Show 4-in-1 residual diagnostic plots", "flag2")
            self._conf()
        elif k == K.FittedLine:
            p.flag1 = True
            self._combo(
                "Type of model",
                "degree",
                [(n, i + 1) for i, n in enumerate(["Linear", "Quadratic", "Cubic", "Quartic", "Quintic"])],
            )
            self._check("Show residual plots", "flag2")
            self._conf("Confidence level (bands)")
        elif k == K.TwoWayAnova:
            self._check("Include interaction term", "flag1")
            self._check("Show residual plots", "flag2")
            self._conf()
        elif k == K.FactorialAnova:
            self._check("Include all 2-way factor interactions", "flag1")
            self._conf("Confidence level (Pareto α = 1 − conf)")
        elif k == K.PCA:
            self._radios("Matrix type:", "flag1", [("Correlation (standardized)", True), ("Covariance (raw units)", False)])
        elif k == K.WeibullAnalysis:
            self._none("Fits 2-parameter Weibull (MLE shape β, scale η, MTTF, B10/B50/B90 percentiles, probability & survival plots).")
        elif k == K.Wilcoxon:
            self._num("Hypothesized median", "mu0")
            self._alt()
            self._conf()
        elif k == K.IMR:
            self._check("Perform all 8 Minitab / Nelson special-cause tests (uncheck for Rule 1 ±3σ only)", "flag2")
        elif k in (K.XbarR, K.XbarS):
            self._int("Subgroup size (single-column input)", "subgroup", 2, 25)
            self._check("Perform all 8 Minitab / Nelson special-cause tests on Xbar chart", "flag2")
            l = QLabel("If you select several columns, each row is treated as one subgroup.")
            l.setObjectName("muted")
            self.opt_layout.addWidget(l)
        elif k in (K.PChart, K.NPChart):
            self._int("Constant subgroup size (used when no subgroup size column is selected)", "subgroup", 1, 100000)
        elif k == K.UChart:
            self._int("Constant inspection units per subgroup (if no unit size column)", "subgroup", 1, 100000)
        elif k in (K.Capability, K.CapabilitySixpack):
            spec_row = QHBoxLayout()
            for lbl, attr, ph in (("Lower spec (LSL):", "lsl", "optional"), ("Target:", "target", "optional"), ("Upper spec (USL):", "usl", "optional")):
                spec_row.addWidget(QLabel(lbl))
                le = QLineEdit(str(getattr(p, attr)))
                le.setFixedWidth(88)
                le.setPlaceholderText(ph)
                le.textChanged.connect(lambda t, a=attr: setattr(p, a, t))
                spec_row.addWidget(le)
                spec_row.addSpacing(8)
            spec_row.addStretch(1)
            self.opt_layout.addLayout(spec_row)
            self._int("Subgroup size (1 = Individuals moving range)", "subgroup", 1, 25)
            if k == K.Capability:
                self._int("Histogram bins (0 = auto)", "bins", 0, 60)
        elif k == K.BeforeAfterCapability:
            self._check("Measurements are stacked in one column (with a Stage column)", "stacked", reslot=True)
            spec_row = QHBoxLayout()
            for lbl, attr, ph in (("Lower spec (LSL):", "lsl", "optional"), ("Target:", "target", "optional"), ("Upper spec (USL):", "usl", "optional")):
                spec_row.addWidget(QLabel(lbl))
                le = QLineEdit(str(getattr(p, attr)))
                le.setFixedWidth(88)
                le.setPlaceholderText(ph)
                le.textChanged.connect(lambda t, a=attr: setattr(p, a, t))
                spec_row.addWidget(le)
                spec_row.addSpacing(8)
            spec_row.addStretch(1)
            self.opt_layout.addLayout(spec_row)
            self._int("Subgroup size (1 = Individuals moving range)", "subgroup", 1, 25)
            self._conf()
        elif k == K.BeforeAfterSPC:
            self._check("Measurements are stacked in one column (with a Stage column)", "stacked", reslot=True)
            self._int("Subgroup size (1 = I-MR, ≥2 = Xbar-R)", "subgroup", 1, 25)
            self._check("Perform all 8 Minitab / Nelson special-cause tests", "flag2")
            self._conf()
        elif k == K.GageRR:
            self._text("Process tolerance (USL − LSL, optional)", "tolerance", width=120, placeholder="e.g. 0.8")
            self._check("Pool Part*Operator interaction into Repeatability when p > 0.25 (Minitab standard)", "flag2")
        elif k == K.MovingAverage:
            self._int("MA length", "window", 2, 60)
            self._check("Center the moving averages", "flag1")
        elif k == K.ExpSmooth:
            self._num("Smoothing constant α", "alpha", 0.01, 1.0, 0.05, 3)
        elif k == K.Acf:
            self._int("Number of lags", "lags", 1, 100)
        elif k == K.Scatter:
            if not has_groups(k, p.variant):
                self._check("Overlay all Y variables on one graph", "overlay")
            else:
                self._none()
        elif k == K.BarChart:
            self._radios(
                "Bars represent",
                "bars_fn",
                [("Counts of unique values", False), ("A function of a variable", True)],
                reslot=True,
            )
            if p.bars_fn:
                self._combo("Function", "stat", [(s, s) for s in COL_STATS])
        elif k == K.Histogram:
            self._int("Number of bins (0 = automatic)", "bins", 0, 60)
        elif k == K.IntervalPlot:
            self._conf()
        elif k == K.ProbPlot:
            self._combo("Distribution", "dist", [("Normal", 0), ("Lognormal", 1), ("Exponential", 2)])
        elif k == K.ColumnStats:
            self._combo("Statistic", "stat", [(s, s) for s in COL_STATS])
        elif k == K.SampleSize:
            self._radios("", "flag1", [("1-sample t", False), ("2-sample t", True)])
            self._radios("", "ss_mode", [("Find sample size", 0), ("Find power", 1)], reslot=True)
            self._num("Difference to detect", "effect")
            self._num("Standard deviation", "sigma", 1e-9, 1e12)
            if p.ss_mode == 0:
                self._num("Target power (0–1)", "power", 0.01, 0.9999, 0.05, 4)
            else:
                self._num("Sample size (per group)", "nsample", 2, 1e6, 1, 0)
            self._alt()
            self._conf("Confidence level (1 − α)")
