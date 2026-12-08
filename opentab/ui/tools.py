"""Minitab Data, Calc & DOE tools: Calculator, Random Data, Patterned Data, Probability Distributions,
Sort, Stack, Unstack, Transpose, Subset Worksheet, Code/Recode, Standardize, and Create 2^k Factorial Design."""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import calc
from .. import output as O
from .. import stats as S
from ..data import fmt_num, make_factorial_2level, parse_number
from .common import clear_layout

TOOLS = {
    "Calculator": ("Calculator", "Compute a new column from an expression such as ln(Weight) / Hours^2."),
    "Random": ("Random Data", "Fill a column with simulated random observations from statistical distributions."),
    "Pattern": ("Patterned Data", "Generate sequences like 1,1,2,2,3,3 for factor levels or time indices."),
    "ProbDist": ("Probability Distributions", "Density, cumulative probability or inverse quantile for common distributions."),
    "Sort": ("Sort Worksheet", "Reorder rows across the worksheet by the values of a column."),
    "Stack": ("Stack Columns", "Stack several columns into one long column with a subscripts column."),
    "Unstack": ("Unstack Columns", "Split a column into separate columns for each group in a subscripts column."),
    "Transpose": ("Transpose Columns", "Flip rows and columns into a new worksheet."),
    "Subset": ("Subset Worksheet", "Create a new worksheet keeping rows that satisfy a condition (e.g. Diameter > 10.0)."),
    "Recode": ("Code / Recode Values", "Map old text or numeric values to new values in a target column."),
    "Standardize": ("Standardize Columns", "Convert columns to z-scores (subtract mean, divide by standard deviation)."),
    "CreateDOE": ("Create 2-Level Factorial Design", "Generate a Minitab 2^k full factorial DOE worksheet with replicates and center points."),
}

TOOL_ORDER = [
    "Calculator", "Random", "Pattern", "ProbDist", "Standardize",
    "Sort", "Stack", "Unstack", "Transpose", "Subset", "Recode", "CreateDOE",
]

RANDOM_DISTS = [
    ("Normal", "Mean", "Std dev", 0.0, 1.0),
    ("Uniform", "Lower", "Upper", 0.0, 1.0),
    ("Integer", "Minimum", "Maximum", 1.0, 6.0),
    ("Exponential", "Mean", "", 1.0, 0.0),
    ("Weibull", "Shape (β)", "Scale (η)", 2.0, 100.0),
    ("Lognormal", "Log-mean (μ)", "Log-sd (σ)", 0.0, 0.5),
    ("Binomial", "Trials", "Event probability", 10.0, 0.5),
    ("Poisson", "Mean", "", 4.0, 0.0),
    ("Bernoulli", "Event probability", "", 0.5, 0.0),
]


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
        self.setMinimumWidth(590)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(8)
        h = QLabel(title)
        h.setObjectName("h1")
        v.addWidget(h)
        d = QLabel(desc)
        d.setObjectName("muted")
        d.setWordWrap(True)
        v.addWidget(d)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        v.addLayout(self.body)
        self.err = QFrame()
        self.err.setObjectName("error")
        el = QHBoxLayout(self.err)
        el.setContentsMargins(10, 6, 10, 6)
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

    def _target(self, default_name: str | None = None):
        self.target = QLineEdit(default_name or f"C{len(self.ws.cols) + 1}")
        self.target.setFixedWidth(185)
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
        self.expr.setPlaceholderText("e.g.  (Weight - mean(Weight)) / sd(Weight)   or   ifelse(Diameter > 10.0, 1, 0)")
        f = QFont("DejaVu Sans Mono")
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.expr.setFont(f)
        self.expr.setFixedHeight(74)
        self.body.addWidget(self.expr)
        for label, items, max_h in (("Columns", [c.name for c in self.ws.cols], 96), ("Functions", calc.FUNCTIONS, 120)):
            l = QLabel(label)
            l.setObjectName("muted")
            self.body.addWidget(l)
            host = QWidget()
            host.setObjectName("optScrollContent")
            g = QGridLayout(host)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(4)
            for i, t in enumerate(items):
                b = QPushButton(t)
                b.setObjectName("chip")
                ins = f"{t}(" if label == "Functions" else (t if t.replace("_", "").isalnum() else f"'{t}'")
                b.clicked.connect(lambda _=False, s=ins: (self.expr.insertPlainText(s), self.expr.setFocus()))
                g.addWidget(b, i // 6, i % 6)
            if len(items) > 18:
                sc = QScrollArea()
                sc.setWidgetResizable(True)
                sc.setMaximumHeight(max_h)
                sc.setWidget(host)
                self.body.addWidget(sc)
            else:
                self.body.addWidget(host)
        self.go.setText("Calculate  ▸")
        self.go.clicked.connect(self._run_calc)

    def _run_calc(self):
        name = self.target.text().strip()
        expr = self.expr.toPlainText()
        try:
            from ..automation import SheetAPI
            staged = self.ws.clone()
            SheetAPI(staged).calculate(name,expr)
        except (calc.CalcError, ValueError) as e:
            self.error(str(e)); return
        self.app.push_history()
        self.ws.cols,self.ws.rows = staged.cols,staged.rows
        self.app.extensions.record('calculate',name,expr)
        self.app.sheet_changed(); self.app.notify(f'Stored result in “{name}”'); self.error(None)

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
        n, a, b = self.nrows.value(), self.p1.value(), self.p2.value()
        dname = RANDOM_DISTS[self.rdist.currentIndex()][0]
        try:
            if dname == "Normal":
                x = a + b * rng.standard_normal(n)
            elif dname == "Uniform":
                x = a + (b - a) * rng.random(n)
            elif dname == "Integer":
                x = rng.integers(int(a), int(b) + 1, n).astype(float)
            elif dname == "Exponential":
                x = rng.exponential(a, n)
            elif dname == "Weibull":
                if a <= 0 or b <= 0:
                    raise ValueError("Shape and Scale must be positive.")
                x = b * rng.weibull(a, n)
            elif dname == "Lognormal":
                x = rng.lognormal(a, b, n)
            elif dname == "Binomial":
                x = rng.binomial(int(a), b, n).astype(float)
            elif dname == "Poisson":
                x = rng.poisson(a, n).astype(float)
            else:
                x = (rng.random(n) < a).astype(float)
        except ValueError as e:
            self.error(f"Invalid parameters: {e}")
            return
        if dname in ("Normal", "Uniform", "Exponential", "Weibull", "Lognormal"):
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
        self._hrow("Repeat each value", self.each, "times; repeat whole sequence", self.cycles, "times")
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
        self.param_row.addStretch(1)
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
        self.app.add_output(
            f"Probability Distribution: {d.name}",
            [O.Heading(f"{d.name} Distribution"), O.Note(pn), O.table([h1, h2], rows), sp],
        )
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
        from ..automation import column_ref
        if not self.app.grid.command('sort', column_ref(self.ws,self.key.currentIndex()),self.desc.isChecked()):
            return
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

    # ------------------------------------------------------------------ Unstack (Minitab Data > Unstack)
    def _build_Unstack(self):
        names = [c.name for c in self.ws.cols]
        self.u_val = QComboBox()
        self.u_val.addItems(names)
        self.u_sub = QComboBox()
        self.u_sub.addItems(names)
        if len(names) > 1:
            self.u_val.setCurrentIndex(min(2, len(names) - 1))
            self.u_sub.setCurrentIndex(0)
        self._hrow("Unstack data in:", self.u_val, "Using subscripts in:", self.u_sub)
        self.u_prefix = QLineEdit("")
        self.u_prefix.setPlaceholderText("Optional column name prefix")
        self._hrow("Column prefix (optional):", self.u_prefix)
        self.go.setText("Unstack  ▸")
        self.go.clicked.connect(self._run_unstack)

    def _run_unstack(self):
        if not self.ws.cols:
            return
        vc, sc = self.u_val.currentIndex(), self.u_sub.currentIndex()
        if vc == sc:
            self.error("Data column and subscripts column must be different.")
            return
        self.app.push_history()
        created = self.ws.unstack_by(vc, sc, self.u_prefix.text())
        if not created:
            self.error("No non-empty group levels found in the subscripts column.")
            return
        self.app.sheet_changed()
        self.app.notify(f"Unstacked into {len(created)} column(s): {', '.join(created[:4])}")
        self.error(None)

    # ------------------------------------------------------------------ Transpose
    def _build_Transpose(self):
        self.body.addWidget(QLabel("Columns to transpose (leave unchecked to transpose all columns):"))
        self.tr_cols = self._col_checklist(False)
        self.tr_name = QLineEdit(f"{self.ws.name} (Transposed)")
        self.tr_name.setFixedWidth(240)
        self._hrow("New worksheet name:", self.tr_name)
        self.go.setText("Transpose  ▸")
        self.go.clicked.connect(self._run_transpose)

    def _run_transpose(self):
        cols = self._checked(self.tr_cols) or None
        if self.ws.used_rows() == 0:
            self.error("This worksheet has no data rows to transpose.")
            return
        self.app.push_history()
        new_ws = self.ws.transpose_sheet(cols, self.tr_name.text().strip() or None)
        self.app.project.sheets.append(new_ws)
        self.app.set_view("sheet", len(self.app.project.sheets) - 1)
        self.app.notify(f"Created transposed worksheet “{new_ws.name}”")
        self.accept()

    # ------------------------------------------------------------------ Subset Worksheet
    def _build_Subset(self):
        self.body.addWidget(QLabel("Condition expression (rows with non-zero / true result are kept):"))
        self.sub_expr = QLineEdit()
        self.sub_expr.setPlaceholderText("e.g.  Diameter > 10.0   or   Weight >= mean(Weight)")
        self.body.addWidget(self.sub_expr)
        self.sub_name = QLineEdit(f"{self.ws.name} (Subset)")
        self.sub_name.setFixedWidth(240)
        self._hrow("New worksheet name:", self.sub_name)
        self.go.setText("Create Subset  ▸")
        self.go.clicked.connect(self._run_subset)

    def _run_subset(self):
        expr = self.sub_expr.text().strip()
        if not expr:
            self.error("Enter a filter condition such as Diameter > 10.0.")
            return
        try:
            res = calc.eval_column(expr, self.ws)
        except calc.CalcError as e:
            self.error(str(e))
            return
        mask = [bool(v is not None and v != 0.0) for v in res]
        if not any(mask):
            self.error("No rows matched that condition.")
            return
        self.app.push_history()
        new_ws = self.ws.subset_sheet(mask, self.sub_name.text().strip() or None)
        self.app.project.sheets.append(new_ws)
        self.app.set_view("sheet", len(self.app.project.sheets) - 1)
        self.app.notify(f"Created subset “{new_ws.name}” with {sum(mask)} matching row(s)")
        self.accept()

    # ------------------------------------------------------------------ Code / Recode
    def _build_Recode(self):
        self.rc_col = QComboBox()
        self.rc_col.addItems([c.name for c in self.ws.cols])
        self._hrow("Source column:", self.rc_col)
        self.body.addWidget(QLabel("Mappings (one per line:  old_value = new_value)"))
        self.rc_map = QPlainTextEdit()
        self.rc_map.setPlaceholderText("Machine A = Line 1\nMachine B = Line 2\nMachine C = Line 3")
        self.rc_map.setFixedHeight(95)
        self.body.addWidget(self.rc_map)
        self._target("Recoded")
        self.go.setText("Recode  ▸")
        self.go.clicked.connect(self._run_recode)

    def _run_recode(self):
        if not self.ws.cols:
            return
        mapping: dict[str, str] = {}
        for line in self.rc_map.toPlainText().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                mapping[k.strip()] = v.strip()
        if not mapping:
            self.error("Enter at least one mapping line using 'old = new'.")
            return
        c = self.ws.cols[self.rc_col.currentIndex()]
        n = self.ws.used_rows()
        raw_out = []
        for r in range(n):
            cur = c.display(r)
            raw_out.append(mapping.get(cur, cur))
        non_empty = [s for s in raw_out if s != ""]
        is_num = bool(non_empty) and all(parse_number(s) is not None for s in non_empty)
        vals = [parse_number(s) if s != "" else None for s in raw_out] if is_num else raw_out
        self._store(self.target.text(), is_num, vals, f"Recoded {len(mapping)} value(s) into “{self.target.text().strip()}”")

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

    # ------------------------------------------------------------------ Create 2^k Factorial DOE
    def _build_CreateDOE(self):
        self.doe_k = QSpinBox()
        self.doe_k.setRange(2, 6)
        self.doe_k.setValue(3)
        self.doe_reps = QSpinBox()
        self.doe_reps.setRange(1, 20)
        self.doe_reps.setValue(1)
        self.doe_center = QSpinBox()
        self.doe_center.setRange(0, 20)
        self.doe_center.setValue(0)
        self._hrow("Number of factors (2–6):", self.doe_k, "Replicates:", self.doe_reps, "Center points:", self.doe_center)

        self.doe_rand = QCheckBox("Randomize run order")
        self.doe_rand.setChecked(True)
        self.body.addWidget(self.doe_rand)

        self.doe_factors_box = QVBoxLayout()
        self.body.addLayout(self.doe_factors_box)
        self.doe_k.valueChanged.connect(self._rebuild_doe_factors)
        self._rebuild_doe_factors(3)
        self.go.setText("Create Design  ▸")
        self.go.clicked.connect(self._run_create_doe)

    def _rebuild_doe_factors(self, k: int):
        clear_layout(self.doe_factors_box)
        self.doe_rows = []
        defaults = [("Temperature", -1.0, 1.0), ("Pressure", -1.0, 1.0), ("Speed", -1.0, 1.0),
                    ("Catalyst", -1.0, 1.0), ("Time", -1.0, 1.0), ("FeedRate", -1.0, 1.0)]
        for i in range(k):
            nm0, lo0, hi0 = defaults[i]
            r = QHBoxLayout()
            ne = QLineEdit(nm0)
            ne.setFixedWidth(140)
            lo = _dspin(lo0, -1e9, 1e9, 3, 1.0)
            hi = _dspin(hi0, -1e9, 1e9, 3, 1.0)
            r.addWidget(QLabel(f"Factor {chr(65 + i)}:"))
            r.addWidget(ne)
            r.addWidget(QLabel("Low:"))
            r.addWidget(lo)
            r.addWidget(QLabel("High:"))
            r.addWidget(hi)
            r.addStretch(1)
            self.doe_factors_box.addLayout(r)
            self.doe_rows.append((ne, lo, hi))

    def _run_create_doe(self):
        factors = []
        seen = set()
        for ne, lo, hi in self.doe_rows:
            nm = ne.text().strip()
            if not nm:
                self.error("Every factor must have a name.")
                return
            if nm.lower() in seen:
                self.error(f"Duplicate factor name “{nm}”.")
                return
            if lo.value() == hi.value():
                self.error(f"Low and High levels for “{nm}” must be different.")
                return
            seen.add(nm.lower())
            factors.append((nm, lo.value(), hi.value()))
        ws = make_factorial_2level(
            factors,
            replicates=self.doe_reps.value(),
            center_pts=self.doe_center.value(),
            randomize=self.doe_rand.isChecked(),
            name=f"DOE 2^{len(factors)} Factorial",
        )
        self.app.push_history()
        self.app.project.sheets.append(ws)
        self.app.set_view("sheet", len(self.app.project.sheets) - 1)
        self.app.notify(f"Created {ws.used_rows()}-run 2^{len(factors)} factorial design — enter measurements in “Response”")
        self.accept()
