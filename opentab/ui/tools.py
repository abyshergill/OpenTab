"""Data-manipulation tools: Calculator, Random Data, Patterned Data, Probability Distributions, Sort, Stack, Standardize."""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QRadioButton,
                             QSpinBox, QVBoxLayout, QWidget)

from .. import calc
from .. import output as O
from .. import stats as S
from ..data import fmt_num
from .common import clear_layout

TOOLS = {
    "Calculator": ("Calculator", "Compute a new column from an expression such as ln(Weight) / Hours^2."),
    "Random": ("Random Data", "Fill a column with simulated random numbers."),
    "Pattern": ("Patterned Data", "Generate sequences like 1,1,2,2,3,3 for factor levels or time indices."),
    "ProbDist": ("Probability Distributions", "Density, cumulative probability or inverse probability for common distributions."),
    "Sort": ("Sort Worksheet", "Reorder rows by the values of a column."),
    "Stack": ("Stack Columns", "Stack several columns into one, with a column of subscripts."),
    "Standardize": ("Standardize Columns", "Convert columns to z-scores (subtract mean, divide by standard deviation)."),
}
TOOL_ORDER = ["Calculator", "Random", "Pattern", "ProbDist", "Standardize", "Sort", "Stack"]

RANDOM_DISTS = [("Normal", "Mean", "Std dev", 0.0, 1.0), ("Uniform", "Lower", "Upper", 0.0, 1.0), ("Integer", "Minimum", "Maximum", 1.0, 6.0),
                ("Exponential", "Mean", "", 1.0, 0.0), ("Binomial", "Trials", "Event probability", 10.0, 0.5),
                ("Poisson", "Mean", "", 4.0, 0.0), ("Bernoulli", "Event probability", "", 0.5, 0.0)]


def _dspin(v, lo=-1e12, hi=1e12, dec=6, step=0.1):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(v)
    s.setMinimumWidth(110)
    return s


class ToolDialog(QDialog):
    def __init__(self, app, key: str):
        super().__init__(app)
        self.app, self.key = app, key
        title, desc = TOOLS[key]
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        h = QLabel(title)
        h.setObjectName("h1")
        v.addWidget(h)
        d = QLabel(desc)
        d.setObjectName("muted")
        d.setWordWrap(True)
        v.addWidget(d)
        self.body = QVBoxLayout()
        v.addLayout(self.body)
        self.err = QFrame()
        self.err.setObjectName("error")
        el = QHBoxLayout(self.err)
        self.err_label = QLabel()
        self.err_label.setWordWrap(True)
        el.addWidget(self.err_label)
        self.err.hide()
        v.addWidget(self.err)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.go = QPushButton()
        self.go.setObjectName("primary")
        self.go.setDefault(True)
        row.addWidget(self.go)
        v.addLayout(row)
        getattr(self, f"_build_{key}")()

    @property
    def ws(self):
        return self.app.ws()

    def error(self, msg):
        if msg:
            self.err_label.setText(f"⚠  {msg}")
            self.err.show()
        else:
            self.err.hide()

    def _hrow(self, *widgets):
        r = QHBoxLayout()
        for w in widgets:
            r.addWidget(QLabel(w) if isinstance(w, str) else w)
        r.addStretch(1)
        self.body.addLayout(r)

    def _target(self):
        self.target = QLineEdit(f"C{len(self.ws.cols) + 1}")
        self.target.setFixedWidth(180)
        self._hrow("Store result in column", self.target)

    def _col_checklist(self, numeric):
        lst = QListWidget()
        lst.setMaximumHeight(180)
        for i, c in enumerate(self.ws.cols):
            if numeric and not c.numeric:
                continue
            it = QListWidgetItem(c.name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, i)
            lst.addItem(it)
        self.body.addWidget(lst)
        return lst

    @staticmethod
    def _checked(lst):
        return [lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lst.count()) if lst.item(i).checkState() == Qt.CheckState.Checked]

    def _store(self, name, numeric, values, msg):
        name = name.strip()
        if not name:
            self.error("Enter a column name to store the result in.")
            return
        self.app.push_history()
        self.ws.set_column(name, numeric, values)
        self.app.sheet_changed()
        self.app.notify(msg)
        self.error(None)

    # ------------------------------------------------------------------ Calculator
    def _build_Calculator(self):
        self._target()
        self.body.addWidget(QLabel("Expression"))
        self.expr = QPlainTextEdit()
        self.expr.setPlaceholderText("e.g.  (Weight - mean(Weight)) / sd(Weight)")
        f = QFont("Menlo")
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.expr.setFont(f)
        self.expr.setFixedHeight(72)
        self.body.addWidget(self.expr)
        for label, items in (("Columns", [c.name for c in self.ws.cols]), ("Functions", calc.FUNCTIONS)):
            l = QLabel(label)
            l.setObjectName("muted")
            self.body.addWidget(l)
            g = QGridLayout()
            g.setSpacing(4)
            for i, t in enumerate(items):
                b = QPushButton(t)
                b.setObjectName("chip")
                ins = t if label == "Functions" or t.replace("_", "").isalnum() else f"'{t}'"
                b.clicked.connect(lambda _=False, s=ins: (self.expr.insertPlainText(s), self.expr.setFocus()))
                g.addWidget(b, i // 6, i % 6)
            self.body.addLayout(g)
        self.go.setText("Calculate  ▸")
        self.go.clicked.connect(self._run_calc)

    def _run_calc(self):
        try:
            v = calc.eval_column(self.expr.toPlainText(), self.ws)
        except calc.CalcError as e:
            self.error(str(e))
            return
        self._store(self.target.text(), True, v, f"Stored result in “{self.target.text().strip()}”")

    # ------------------------------------------------------------------ Random
    def _build_Random(self):
        self.rdist = QComboBox()
        self.rdist.addItems([d[0] for d in RANDOM_DISTS])
        self._hrow("Distribution", self.rdist)
        self.p1, self.p2 = _dspin(0.0), _dspin(1.0)
        self.l1, self.l2 = QLabel("Mean"), QLabel("Std dev")
        self._hrow(self.l1, self.p1, self.l2, self.p2)
        self.nrows = QSpinBox()
        self.nrows.setRange(1, 1_000_000)
        self.nrows.setValue(100)
        self.seed = QLineEdit()
        self.seed.setFixedWidth(100)
        self._hrow("Rows", self.nrows, "Seed (optional)", self.seed)
        self._target()
        self.rdist.currentIndexChanged.connect(self._rd_changed)
        self.go.setText("Generate  ▸")
        self.go.clicked.connect(self._run_random)

    def _rd_changed(self, i):
        _, a, b, va, vb = RANDOM_DISTS[i]
        self.l1.setText(a)
        self.p1.setValue(va)
        self.l2.setText(b)
        self.p2.setValue(vb)
        self.l2.setVisible(bool(b))
        self.p2.setVisible(bool(b))

    def _run_random(self):
        seed = self.seed.text().strip()
        try:
            rng = np.random.default_rng(int(seed)) if seed else np.random.default_rng(time.time_ns())
        except ValueError:
            self.error("The seed must be a whole number.")
            return
        n, a, b, d = self.nrows.value(), self.p1.value(), self.p2.value(), self.rdist.currentIndex()
        try:
            if d == 0: x = a + b * rng.standard_normal(n)
            elif d == 1: x = a + (b - a) * rng.random(n)
            elif d == 2: x = rng.integers(int(a), int(b) + 1, n).astype(float)
            elif d == 3: x = rng.exponential(a, n)
            elif d == 4: x = rng.binomial(int(a), b, n).astype(float)
            elif d == 5: x = rng.poisson(a, n).astype(float)
            else: x = (rng.random(n) < a).astype(float)
        except ValueError as e:
            self.error(f"Invalid parameters: {e}")
            return
        if d in (0, 1, 3):
            x = np.round(x, 6)
        self._store(self.target.text(), True, [float(v) for v in x], f"Generated {n} values in “{self.target.text().strip()}”")

    # ------------------------------------------------------------------ Pattern
    def _build_Pattern(self):
        self.pstart, self.pend, self.pstep = _dspin(1.0), _dspin(5.0), _dspin(1.0)
        self._hrow("From", self.pstart, "To", self.pend, "In steps of", self.pstep)
        self.each, self.cycles = QSpinBox(), QSpinBox()
        for s in (self.each, self.cycles):
            s.setRange(1, 1000)
            s.setValue(1)
        self._hrow("Repeat each value", self.each, "times; repeat the whole sequence", self.cycles, "times")
        self._target()
        self.go.setText("Generate  ▸")
        self.go.clicked.connect(self._run_pattern)

    def _run_pattern(self):
        start, end, step = self.pstart.value(), self.pend.value(), self.pstep.value()
        if step == 0:
            self.error("Step cannot be zero.")
            return
        seq, x = [], start
        while (step > 0 and x <= end + 1e-9) or (step < 0 and x >= end - 1e-9):
            seq.append(round(x, 9))
            x += step
            if len(seq) > 200000:
                break
        out = [v for _ in range(self.cycles.value()) for v in seq for _ in range(self.each.value())]
        if not out:
            self.error("The sequence is empty — check From, To and the sign of the step.")
            return
        self._store(self.target.text(), True, out, f"Generated {len(out)} values in “{self.target.text().strip()}”")

    # ------------------------------------------------------------------ Probability distributions
    def _build_ProbDist(self):
        self.pd = QComboBox()
        self.pd.addItems([d.name for d in S.DISTS])
        self._hrow("Distribution", self.pd)
        self.param_row = QHBoxLayout()
        self.body.addLayout(self.param_row)
        self.mode = QButtonGroup(self)
        r = QHBoxLayout()
        self.mode_btns = []
        for i, t in enumerate(["Density f(x)", "Cumulative P(X ≤ x)", "Inverse (x from probability)"]):
            rb = QRadioButton(t)
            rb.setChecked(i == 1)
            self.mode.addButton(rb, i)
            self.mode_btns.append(rb)
            r.addWidget(rb)
        r.addStretch(1)
        self.body.addLayout(r)
        self.xs_label = QLabel("Values of x")
        self.xs = QLineEdit("0, 1, 1.96")
        self.xs.setPlaceholderText("comma-separated")
        r2 = QHBoxLayout()
        r2.addWidget(self.xs_label)
        r2.addWidget(self.xs, 1)
        self.body.addLayout(r2)
        self.mode.idToggled.connect(lambda i, on: self.xs_label.setText("Probabilities" if self.mode.checkedId() == 2 else "Values of x"))
        self.pd.currentIndexChanged.connect(self._pd_changed)
        self._pd_changed(0)
        self.go.setText("Compute  ▸")
        self.go.clicked.connect(self._run_prob)

    def _pd_changed(self, i):
        clear_layout(self.param_row)
        d = S.DISTS[i]
        self.param_spins = []
        for name, val in d.params():
            self.param_row.addWidget(QLabel(name))
            s = _dspin(val)
            self.param_row.addWidget(s)
            self.param_spins.append(s)
        self.mode_btns[0].setText("Probability P(X = x)" if d.discrete else "Density f(x)")

    def _run_prob(self):
        d = S.DISTS[self.pd.currentIndex()]
        params = [s.value() for s in self.param_spins]
        mode = self.mode.checkedId()
        vals = []
        for tok in self.xs.text().replace(",", " ").split():
            try:
                vals.append(float(tok))
            except ValueError:
                self.error(f"“{tok}” is not a number.")
                return
        if not vals:
            self.error("Enter at least one number.")
            return
        if mode == 2 and any(v <= 0 or v >= 1 for v in vals):
            self.error("Probabilities must be strictly between 0 and 1.")
            return
        test = d.cdf(params, d.inv(params, 0.5))
        if math.isnan(test):
            self.error("Those parameters are not valid for this distribution.")
            return
        self.error(None)
        pn = ",  ".join(f"{n} = {fmt_num(v)}" for (n, _), v in zip(d.params(), params))
        f = {0: d.pdf, 1: d.cdf, 2: d.inv}[mode]
        rows = [[fmt_num(x), f"{f(params, x):.6f}"] for x in vals]
        h1 = "P(X ≤ x)" if mode == 2 else "x"
        h2 = {0: "P(X = x)" if d.discrete else "f(x)", 1: "P(X ≤ x)", 2: "x"}[mode]
        lo, hi = d.plot_range(params)
        sp = O.PlotSpec(f"{d.name} distribution", "x", "Probability" if d.discrete else "Density")
        if d.discrete:
            sp.items.append(O.Bars("pmf", [(float(k), d.pdf(params, k), 0.8) for k in range(int(lo), int(hi) + 1)], O.series(0)))
        else:
            pts = [[lo + (hi - lo) * i / 240, d.pdf(params, lo + (hi - lo) * i / 240)] for i in range(241)]
            sp.items.append(O.Line("pdf", [q for q in pts if math.isfinite(q[1])], O.series(0), False, 2.5))
        for x in vals:
            xv = d.inv(params, x) if mode == 2 else x
            sp.items.append(O.VLine(f"x = {fmt_num(xv)}", xv, O.DANGER, True))
        sp.legend = True
        self.app.add_output(f"Probability Distribution: {d.name}", [O.Heading(f"{d.name} Distribution"), O.Note(pn), O.table([h1, h2], rows), sp])
        self.accept()

    # ------------------------------------------------------------------ Sort
    def _build_Sort(self):
        self.key = QComboBox()
        self.key.addItems([c.name for c in self.ws.cols])
        self.asc, self.desc = QRadioButton("Ascending"), QRadioButton("Descending")
        self.asc.setChecked(True)
        self._hrow("Sort by", self.key, self.asc, self.desc)
        note = QLabel("All columns are reordered together so rows stay intact.")
        note.setObjectName("muted")
        self.body.addWidget(note)
        self.go.setText("Sort  ▸")
        self.go.clicked.connect(self._run_sort)

    def _run_sort(self):
        if not self.ws.cols:
            return
        self.app.push_history()
        self.ws.sort_by(self.key.currentIndex(), self.desc.isChecked())
        self.app.sheet_changed()
        self.app.notify("Worksheet sorted")

    # ------------------------------------------------------------------ Stack
    def _build_Stack(self):
        self.body.addWidget(QLabel("Columns to stack"))
        self.stack_cols = self._col_checklist(False)
        self.sname, self.ssub = QLineEdit("Stacked"), QLineEdit("Subscripts")
        self._hrow("Stacked data column", self.sname, "Subscripts column", self.ssub)
        self.go.setText("Stack  ▸")
        self.go.clicked.connect(self._run_stack)

    def _run_stack(self):
        cols = self._checked(self.stack_cols)
        if len(cols) < 2:
            self.error("Select at least two columns.")
            return
        ws = self.ws
        n = ws.used_rows()
        numeric = all(ws.cols[c].numeric for c in cols)
        vals, subs = [], []
        for c in cols:
            for r in range(n):
                if ws.cols[c].is_blank(r):
                    continue
                vals.append(ws.cols[c].values[r] if numeric else ws.cols[c].display(r))
                subs.append(ws.cols[c].name)
        self.app.push_history()
        ws.set_column(self.sname.text() or "Stacked", numeric, vals)
        ws.set_column(self.ssub.text() or "Subscripts", False, subs)
        self.app.sheet_changed()
        self.app.notify("Columns stacked")
        self.error(None)

    # ------------------------------------------------------------------ Standardize
    def _build_Standardize(self):
        self.body.addWidget(QLabel("Columns to standardize"))
        self.std_cols = self._col_checklist(True)
        note = QLabel("Results are stored in new columns named Z_<column>.")
        note.setObjectName("muted")
        self.body.addWidget(note)
        self.go.setText("Standardize  ▸")
        self.go.clicked.connect(self._run_std)

    def _run_std(self):
        cols = self._checked(self.std_cols)
        if not cols:
            self.error("Select at least one column.")
            return
        ws = self.ws
        for c in cols:
            x = ws.nums(c)
            if len(x) < 2 or S.sd(x) == 0:
                self.error(f"“{ws.col_label(c)}” needs at least two different values.")
                return
        self.app.push_history()
        for c in cols:
            x = ws.nums(c)
            m, s = S.mean(x), S.sd(x)
            ws.set_column(f"Z_{ws.cols[c].name}", True, [None if v is None else (v - m) / s for v in ws.num_opt(c)])
        self.app.sheet_changed()
        self.app.notify("Standardized columns added")
        self.error(None)
