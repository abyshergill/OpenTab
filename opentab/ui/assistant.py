"""Native PyQt6 Minitab-style Assistant dialog: guided decision trees, column slots, DOE planner & Report Cards."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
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
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..analysis import AnalysisError, Params
from ..assistant_workflows import (
    ASSISTANT_TOPICS,
    AssistantBranch,
    AssistantTopic,
    effective_slots,
    run_assistant_branch,
)
from .common import clear_layout, discard


class AssistantDialog(QDialog):
    """Guided Minitab Assistant workflow dialog."""

    def __init__(self, win, topic_key: str):
        super().__init__(win)
        self.win = win
        self.ws = win.ws()
        self.pal = win.pal
        self.topic: AssistantTopic = ASSISTANT_TOPICS[topic_key]
        self.branch_idx = 0
        self.active_slot = 0
        self.p = Params()
        self.extra: dict = {
            "doe_goal": "maximize",
            "doe_target": 0.0,
            "target_pct": 0.0,
            "target_dpu": 0.0,
            "replicates": 1,
            "center_pts": 0,
            "randomize": True,
            "seed": 42,
            "sheet_name": "DOE 2-Level",
            "factors": [
                ["Temperature", "150", "200"],
                ["Pressure", "40", "80"],
                ["Time", "10", "30"],
            ],
        }

        self.setWindowTitle(self.topic.heading)
        self.setModal(True)
        self.resize(880, 680)

        self.root_lay = QVBoxLayout(self)
        self.root_lay.setContentsMargins(16, 14, 16, 14)
        self.root_lay.setSpacing(10)
        self.body_host: QWidget | None = None
        self._init_branch_defaults()
        self._rebuild()

    @property
    def branch(self) -> AssistantBranch:
        return self.topic.branches[self.branch_idx]

    def _init_branch_defaults(self):
        b = self.branch
        if b.base_kind is not None:
            self.p = Params.new(b.base_kind)
        else:
            self.p = Params()
        if b.key == "ba_spc_xbarr":
            self.p.subgroup = 5
        elif b.key == "cc_xbarr":
            self.p.subgroup = 5
        elif b.key == "cc_xbars":
            self.p.subgroup = 10
        self.active_slot = 0

    def _select_branch(self, idx: int):
        if idx == self.branch_idx:
            return
        self.branch_idx = idx
        self._init_branch_defaults()
        self._rebuild()

    # ------------------------------------------------------------------ UI construction
    def _rebuild(self):
        if self.body_host is not None:
            self.root_lay.removeWidget(self.body_host)
            discard(self.body_host)

        self.body_host = QWidget()
        self.body_host.setObjectName("transparentHost")
        v = QVBoxLayout(self.body_host)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(9)

        h1 = QLabel(self.topic.heading)
        h1.setObjectName("h1")
        v.addWidget(h1)

        sub = QLabel(self.topic.prompt)
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)

        # Decision-tree branch cards
        if len(self.topic.branches) > 1:
            cols_per_row = 2 if len(self.topic.branches) <= 4 else 3
            grid = QGridLayout()
            grid.setSpacing(8)
            for i, br in enumerate(self.topic.branches):
                btn = QPushButton(f"{br.title}\n{br.subtitle}")
                btn.setObjectName("welcomeCard")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                if i == self.branch_idx:
                    btn.setStyleSheet(
                        f"QPushButton#welcomeCard {{ background: {self.pal.accent_soft}; "
                        f"border: 1.6px solid {self.pal.accent}; border-radius: 10px; "
                        f"padding: 9px 12px; text-align: left; color: {self.pal.text}; font-weight: 600; }}"
                    )
                btn.clicked.connect(lambda _=False, i=i: self._select_branch(i))
                grid.addWidget(btn, i // cols_per_row, i % cols_per_row)
            v.addLayout(grid)

        guide = QFrame()
        guide.setObjectName("stats")
        gl = QHBoxLayout(guide)
        gl.setContentsMargins(12, 8, 12, 8)
        g_lbl = QLabel(f"✦  {self.branch.title}:  {self.branch.when_to_use}")
        g_lbl.setWordWrap(True)
        gl.addWidget(g_lbl)
        v.addWidget(guide)

        # Column slots OR DOE design builder
        self.cur_slots = effective_slots(self.branch, self.p.stacked)
        if self.active_slot >= len(self.cur_slots):
            self.active_slot = 0

        if "doe_builder" in self.branch.options:
            v.addWidget(self._build_doe_planner(), 1)
        elif self.cur_slots:
            row = QHBoxLayout()
            row.setSpacing(12)
            left = QVBoxLayout()
            clab = QLabel(f"Columns in “{self.ws.name}”")
            clab.setObjectName("h2")
            left.addWidget(clab)
            self.collist = QListWidget()
            self.collist.setMinimumHeight(190)
            self.collist.itemClicked.connect(self._col_clicked)
            left.addWidget(self.collist, 1)
            hint = QLabel("Click a box on the right, then click worksheet columns on the left.")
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

        if self.branch.options and "doe_builder" not in self.branch.options:
            grp = QGroupBox("Assistant Parameters & Targets")
            self.opt_lay = QVBoxLayout(grp)
            self.opt_lay.setSpacing(6)
            self._populate_options()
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
        if self.branch.base_kind is not None:
            classic_btn = QPushButton("Open Classic Stat Dialog…")
            classic_btn.setToolTip(f"Switch to the standard {self.branch.base_kind.title} dialog")
            classic_btn.clicked.connect(self._open_classic)
            btns.addWidget(classic_btn)
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        run_btn = QPushButton("Create DOE Worksheet  ▸" if "doe_builder" in self.branch.options else "Run Assistant  ▸")
        run_btn.setObjectName("primary")
        run_btn.setDefault(True)
        run_btn.clicked.connect(self._execute)
        btns.addWidget(run_btn)
        v.addLayout(btns)

        self.root_lay.addWidget(self.body_host)

    # ------------------------------------------------------------------ DOE planner widget
    def _build_doe_planner(self) -> QWidget:
        box = QGroupBox("2-Level Factorial Screening / Characterization Planner")
        lay = QVBoxLayout(box)
        lay.setSpacing(8)

        top = QHBoxLayout()
        top.addWidget(QLabel("Number of factors (k):"))
        sb_k = QSpinBox()
        sb_k.setRange(2, 7)
        sb_k.setValue(len(self.extra["factors"]))

        def on_k_changed(k_val: int):
            cur = self.extra["factors"]
            while len(cur) < k_val:
                idx = len(cur) + 1
                cur.append([f"Factor{chr(64 + idx)}", "-1", "1"])
            del cur[k_val:]
            self._rebuild()

        sb_k.valueChanged.connect(on_k_changed)
        top.addWidget(sb_k)
        top.addSpacing(14)

        top.addWidget(QLabel("Replicates:"))
        sb_rep = QSpinBox()
        sb_rep.setRange(1, 20)
        sb_rep.setValue(int(self.extra["replicates"]))
        top.addWidget(sb_rep)
        top.addSpacing(14)

        top.addWidget(QLabel("Center points:"))
        sb_cp = QSpinBox()
        sb_cp.setRange(0, 20)
        sb_cp.setValue(int(self.extra["center_pts"]))
        top.addWidget(sb_cp)
        top.addStretch(1)
        lay.addLayout(top)

        fgrid = QGridLayout()
        fgrid.setSpacing(6)
        fgrid.addWidget(QLabel("Factor"), 0, 0)
        fgrid.addWidget(QLabel("Name"), 0, 1)
        fgrid.addWidget(QLabel("Low (−1)"), 0, 2)
        fgrid.addWidget(QLabel("High (+1)"), 0, 3)
        for i, row_vals in enumerate(self.extra["factors"]):
            fgrid.addWidget(QLabel(f"Factor {chr(65 + i)}"), i + 1, 0)
            for j in range(3):
                le = QLineEdit(row_vals[j])
                le.textChanged.connect(lambda txt, i=i, j=j: self._set_factor_cell(i, j, txt))
                fgrid.addWidget(le, i + 1, j + 1)
        lay.addLayout(fgrid)

        bot = QHBoxLayout()
        cb_rand = QCheckBox("Randomize run order")
        cb_rand.setChecked(bool(self.extra["randomize"]))
        cb_rand.toggled.connect(lambda on: self.extra.__setitem__("randomize", on))
        bot.addWidget(cb_rand)
        bot.addSpacing(14)
        bot.addWidget(QLabel("Worksheet name:"))
        le_nm = QLineEdit(str(self.extra["sheet_name"]))
        le_nm.setFixedWidth(160)
        le_nm.textChanged.connect(lambda txt: self.extra.__setitem__("sheet_name", txt))
        bot.addWidget(le_nm)
        bot.addStretch(1)
        self.doe_budget_lbl = QLabel("")
        self.doe_budget_lbl.setObjectName("accent")
        bot.addWidget(self.doe_budget_lbl)
        lay.addLayout(bot)

        def update_budget():
            self.extra["replicates"] = sb_rep.value()
            self.extra["center_pts"] = sb_cp.value()
            k_now = len(self.extra["factors"])
            runs = sb_rep.value() * (1 << k_now) + sb_cp.value()
            self.doe_budget_lbl.setText(f"Total Runs: {runs}  ({1 << k_now} corners × {sb_rep.value()} + {sb_cp.value()} center)")

        sb_rep.valueChanged.connect(lambda *_: update_budget())
        sb_cp.valueChanged.connect(lambda *_: update_budget())
        update_budget()
        lay.addStretch(1)
        return box

    def _set_factor_cell(self, i: int, j: int, txt: str):
        self.extra["factors"][i][j] = txt

    # ------------------------------------------------------------------ Slot management
    def _get_slot_vals(self, w: str) -> list[int]:
        if w in ("a", "b"):
            return list(getattr(self.p, w))
        val = getattr(self.p, w)
        return [] if val is None else [val]

    def _add_slot_val(self, w: str, idx: int, multi: bool):
        if w in ("a", "b"):
            lst = getattr(self.p, w)
            if multi:
                if idx not in lst:
                    lst.append(idx)
            else:
                setattr(self.p, w, [idx])
        else:
            setattr(self.p, w, idx)

    def _remove_slot_val(self, w: str, idx: int):
        if w in ("a", "b"):
            setattr(self.p, w, [x for x in getattr(self.p, w) if x != idx])
        else:
            setattr(self.p, w, None)

    def _refresh_slots(self):
        clear_layout(self.slot_box)
        for si, (w, label, multi, _num) in enumerate(self.cur_slots):
            f = QFrame()
            f.setObjectName("slot")
            f.setProperty("active", "true" if si == self.active_slot else "false")
            f.setCursor(Qt.CursorShape.PointingHandCursor)
            fl = QVBoxLayout(f)
            fl.setContentsMargins(10, 8, 10, 8)
            fl.setSpacing(5)
            lab = QLabel(label)
            lab.setWordWrap(True)
            lab.setObjectName("slotTitleActive" if si == self.active_slot else "slotTitle")
            fl.addWidget(lab)
            sel = self._get_slot_vals(w)
            if not sel:
                e = QLabel("click column on the left")
                e.setObjectName("slotEmpty")
                fl.addWidget(e)
            else:
                g = QGridLayout()
                g.setSpacing(5)
                for ci, idx in enumerate(sel):
                    b = QPushButton(f"{self.ws.col_label(idx)}  ✕")
                    b.setObjectName("chip")
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(lambda _=False, w=w, idx=idx: (self._remove_slot_val(w, idx), self._refresh_slots()))
                    g.addWidget(b, ci // 3, ci % 3)
                hw = QHBoxLayout()
                hw.addLayout(g)
                hw.addStretch(1)
                fl.addLayout(hw)
            f.mousePressEvent = lambda _e, si=si: self._activate_slot(si)
            self.slot_box.addWidget(f)
        self.slot_box.addStretch(1)
        self._refresh_collist()

    def _activate_slot(self, si: int):
        self.active_slot = si
        self._refresh_slots()

    def _refresh_collist(self):
        self.collist.clear()
        w, _label, _multi, num_only = self.cur_slots[self.active_slot]
        taken = self._get_slot_vals(w)
        for i, c in enumerate(self.ws.cols):
            ok = (not num_only) or c.numeric
            cname = self.ws.custom_col_name(i)
            disp_name = cname or self.ws.col_tag(i)
            item = QListWidgetItem(f"{'123' if c.numeric else 'abc'}   {disp_name}{'   ✓' if i in taken else ''}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            if not ok:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setToolTip(f"{disp_name} is text — this slot requires numeric data")
            elif i in taken:
                item.setForeground(QColor(self.pal.accent))
            self.collist.addItem(item)

    def _col_clicked(self, item: QListWidgetItem):
        i = item.data(Qt.ItemDataRole.UserRole)
        if i is None or not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
            return
        w, _label, multi, _num = self.cur_slots[self.active_slot]
        if i in self._get_slot_vals(w):
            self._remove_slot_val(w, i)
        else:
            self._add_slot_val(w, i, multi)
            if not multi and self.active_slot + 1 < len(self.cur_slots):
                self.active_slot += 1
        self._refresh_slots()

    # ------------------------------------------------------------------ Option controls
    def _populate_options(self):
        opts = self.branch.options
        if "stacked" in opts:
            cb = QCheckBox("Measurements are stacked in one column (with a Stage / Group column)")
            cb.setChecked(self.p.stacked)
            cb.toggled.connect(self._toggle_stacked)
            self.opt_lay.addWidget(cb)

        if "specs" in opts:
            r = QHBoxLayout()
            for lbl, attr, ph in (("Lower spec (LSL):", "lsl", "optional"), ("Target:", "target", "optional"), ("Upper spec (USL):", "usl", "optional")):
                r.addWidget(QLabel(lbl))
                le = QLineEdit(str(getattr(self.p, attr)))
                le.setFixedWidth(92)
                le.setPlaceholderText(ph)
                le.textChanged.connect(lambda t, a=attr: setattr(self.p, a, t))
                r.addWidget(le)
                r.addSpacing(8)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "subgroup" in opts:
            self._add_int_opt("Subgroup size (1 = Individuals moving range):", "subgroup", 1, 25)
        if "subgroup_min2" in opts:
            self._add_int_opt("Subgroup size (n ≥ 2):", "subgroup", 2, 25)
        if "subgroup_2_8" in opts:
            self._add_int_opt("Subgroup size (2 to 8):", "subgroup", 2, 8)
        if "subgroup_9_25" in opts:
            self._add_int_opt("Subgroup size (9 to 25):", "subgroup", 9, 25)
        if "subgroup_attr" in opts:
            self._add_int_opt("Constant sample / lot size (when no size column selected):", "subgroup", 1, 100000)
        if "subgroup_unit" in opts:
            self._add_int_opt("Constant inspection units (when no units column selected):", "subgroup", 1, 100000)

        if "tolerance" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Process tolerance (USL − LSL, optional):"))
            le = QLineEdit(self.p.tolerance)
            le.setFixedWidth(120)
            le.setPlaceholderText("e.g. 0.8")
            le.textChanged.connect(lambda t: setattr(self.p, "tolerance", t))
            r.addWidget(le)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "mu0" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Target / Reference value (μ₀):"))
            sb = QDoubleSpinBox()
            sb.setRange(-1e12, 1e12)
            sb.setDecimals(5)
            sb.setValue(float(self.p.mu0))
            sb.valueChanged.connect(lambda v: setattr(self.p, "mu0", v))
            r.addWidget(sb)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "prop1" in opts:
            r = QHBoxLayout()
            for lbl, attr, lo, hi, dec in (
                ("Events:", "events1", 0, 1e9, 0),
                ("Trials:", "trials1", 1, 1e9, 0),
                ("Target proportion:", "p0", 0.0001, 0.9999, 4),
            ):
                r.addWidget(QLabel(lbl))
                sb = QDoubleSpinBox()
                sb.setRange(lo, hi)
                sb.setDecimals(dec)
                sb.setValue(float(getattr(self.p, attr)))
                sb.valueChanged.connect(lambda v, a=attr: setattr(self.p, a, v))
                r.addWidget(sb)
                r.addSpacing(10)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "target_pct" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Target maximum % Defective (0 = none):"))
            sb = QDoubleSpinBox()
            sb.setRange(0.0, 100.0)
            sb.setDecimals(3)
            sb.setSuffix(" %")
            sb.setValue(float(self.extra["target_pct"]))
            sb.valueChanged.connect(lambda v: self.extra.__setitem__("target_pct", v))
            r.addWidget(sb)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "target_dpu" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Target maximum DPU (0 = none):"))
            sb = QDoubleSpinBox()
            sb.setRange(0.0, 1e6)
            sb.setDecimals(4)
            sb.setValue(float(self.extra["target_dpu"]))
            sb.valueChanged.connect(lambda v: self.extra.__setitem__("target_dpu", v))
            r.addWidget(sb)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "doe_goal" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Response Optimizer Goal:"))
            cb = QComboBox()
            for txt, val in (("Maximize Response (Y)", "maximize"), ("Minimize Response (Y)", "minimize"), ("Hit Target Value (Y₀)", "target")):
                cb.addItem(txt, val)
            cur_g = self.extra["doe_goal"]
            cb.setCurrentIndex({"maximize": 0, "minimize": 1, "target": 2}.get(cur_g, 0))
            r.addWidget(cb)
            r.addSpacing(12)
            t_lbl = QLabel("Target Y₀:")
            t_sb = QDoubleSpinBox()
            t_sb.setRange(-1e12, 1e12)
            t_sb.setDecimals(4)
            t_sb.setValue(float(self.extra["doe_target"]))
            t_sb.valueChanged.connect(lambda v: self.extra.__setitem__("doe_target", v))
            t_lbl.setVisible(cur_g == "target")
            t_sb.setVisible(cur_g == "target")

            def on_goal_idx(idx: int):
                gval = cb.itemData(idx)
                self.extra["doe_goal"] = gval
                t_lbl.setVisible(gval == "target")
                t_sb.setVisible(gval == "target")

            cb.currentIndexChanged.connect(on_goal_idx)
            r.addWidget(t_lbl)
            r.addWidget(t_sb)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

        if "conf" in opts:
            r = QHBoxLayout()
            r.addWidget(QLabel("Confidence level:"))
            sb = QDoubleSpinBox()
            sb.setRange(50.0, 99.99)
            sb.setDecimals(1)
            sb.setSuffix(" %")
            sb.setValue(float(self.p.conf))
            sb.valueChanged.connect(lambda v: setattr(self.p, "conf", v))
            r.addWidget(sb)
            r.addStretch(1)
            self.opt_lay.addLayout(r)

    def _add_int_opt(self, label: str, attr: str, lo: int, hi: int):
        r = QHBoxLayout()
        r.addWidget(QLabel(label))
        sb = QSpinBox()
        sb.setRange(lo, hi)
        sb.setValue(max(lo, min(hi, int(getattr(self.p, attr)))))
        setattr(self.p, attr, sb.value())
        sb.valueChanged.connect(lambda v: setattr(self.p, attr, v))
        r.addWidget(sb)
        r.addStretch(1)
        self.opt_lay.addLayout(r)

    def _toggle_stacked(self, on: bool):
        self.p.stacked = on
        self.p.b = []
        self.p.c = None
        self.active_slot = 0
        self._rebuild()

    def _set_error(self, msg: str | None):
        if msg:
            self.err_label.setText(f"⚠  {msg}")
            self.err.show()
        else:
            self.err.hide()

    def _open_classic(self):
        k = self.branch.base_kind
        if k is None:
            return
        self.win.saved[k] = self.p.clone()
        self.reject()
        self.win.open_analysis(k)

    def _execute(self):
        self._set_error(None)
        run_extra = dict(self.extra)
        if "doe_builder" in self.branch.options:
            parsed_factors = []
            seen = set()
            for idx, (nm, lo_s, hi_s) in enumerate(self.extra["factors"]):
                clean_nm = nm.strip() or f"Factor{chr(65 + idx)}"
                if clean_nm.lower() in seen:
                    self._set_error(f"Duplicate factor name “{clean_nm}”.")
                    return
                seen.add(clean_nm.lower())
                try:
                    lo_v, hi_v = float(lo_s.strip()), float(hi_s.strip())
                except ValueError:
                    self._set_error(f"Factor “{clean_nm}” Low and High levels must be numeric.")
                    return
                if lo_v == hi_v:
                    self._set_error(f"Factor “{clean_nm}” Low and High levels must differ.")
                    return
                parsed_factors.append((clean_nm, lo_v, hi_v))
            run_extra["factors"] = parsed_factors

        try:
            title, blocks, new_ws = run_assistant_branch(self.branch.key, self.ws, self.p, run_extra)
        except AnalysisError as e:
            self._set_error(str(e))
            return
        except Exception as e:
            self._set_error(f"Assistant error: {e}")
            return

        if new_ws is not None:
            self.win.push_history()
            self.win.project.sheets.append(new_ws)
            self.win.sheet = len(self.win.project.sheets) - 1
            self.win.sheet_changed()

        self.win.last_command = ("assistant", self.topic.key)
        self.win.add_output(title, blocks)
        self.win.notify(f"Completed {title}")
        self.accept()
