"""Interactive post-creation Graph Appearance Editor (colors, palettes, fonts, labels, and visual polish)."""
from __future__ import annotations

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import output as O
from .. import plotting
from .limit_source import limit_source
from ..analysis.graphs import column_limit


class ColorSwatchButton(QPushButton):
    """Clickable color swatch button with live hex preview and clear support."""

    def __init__(self, initial_hex: str, fallback_hex: str, title: str, on_change):
        super().__init__()
        self._hex = initial_hex
        self._fallback = fallback_hex
        self._title = title
        self._on_change = on_change
        self.setFixedSize(86, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick)
        self.refresh(initial_hex, fallback_hex)

    def refresh(self, hex_val: str, fallback_hex: str | None = None):
        self._hex = hex_val
        if fallback_hex is not None:
            self._fallback = fallback_hex
        shown = self._hex or self._fallback
        fg = plotting._contrast_text_for_hex(shown)
        tag = self._hex.upper() if self._hex else "Auto"
        self.setText(tag)
        self.setToolTip(f"{self._title}: {shown} (click to choose color)")
        self.setStyleSheet(
            f"QPushButton {{ background: {shown}; color: {fg}; border: 1px solid #6b7280; "
            f"border-radius: 6px; padding: 2px 6px; font-size: 11px; font-weight: 600; }}"
            f"QPushButton:hover {{ border: 2px solid {fg}; }}"
        )

    def _pick(self):
        start = QColor(self._hex or self._fallback)
        chosen = QColorDialog.getColor(start, self, f"Choose {self._title}")
        if chosen.isValid():
            self._hex = chosen.name()
            self.refresh(self._hex)
            self._on_change(self._hex)


class GraphStyleDialog(QDialog):
    """Modal editor allowing users to customize colors, fonts, labels, and layout of any created PlotSpec."""

    def __init__(self, parent, spec: O.PlotSpec, pal, sibling_count: int = 1):
        super().__init__(parent)
        self.orig_spec = spec
        self.work_spec = spec.clone()
        if self.work_spec.style is None:
            self.work_spec.style = O.GraphStyle()
        self.pal = pal
        self.apply_all = False

        self.setWindowTitle(f"Customize Graph — {spec.title}")
        self.setModal(True)
        self.resize(980, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        htitle = QLabel("Customize Graph Appearance")
        htitle.setObjectName("h1")
        hdr.addWidget(htitle)
        hsub = QLabel("Adjust colors, palettes, typography, labels, and visual polish with live preview.")
        hsub.setObjectName("muted")
        hdr.addSpacing(10)
        hdr.addWidget(hsub, 1)
        root.addLayout(hdr)

        body = QHBoxLayout()
        body.setSpacing(14)

        # Left controls: tabbed inspector
        self.tabs = QTabWidget()
        self.tabs.setMinimumWidth(410)
        self.tabs.setMaximumWidth(450)
        self.tabs.addTab(self._build_colors_tab(), "Colors && Palette")
        self.tabs.addTab(self._build_fonts_tab(), "Fonts && Labels")
        self.tabs.addTab(self._build_polish_tab(), "Layout && Polish")
        self.ref_tab = None
        if spec.pie is None and not (spec.x_ticks and spec.y_ticks):
            self.ref_tab = self._build_refs_tab()
            self.tabs.addTab(self.ref_tab, "Reference Lines")
        body.addWidget(self.tabs, 0)

        # Right side: Live Matplotlib preview card
        prev_card = QFrame()
        prev_card.setObjectName("card")
        pv = QVBoxLayout(prev_card)
        pv.setContentsMargins(12, 10, 12, 12)
        plab = QLabel("LIVE PREVIEW")
        plab.setObjectName("section")
        pv.addWidget(plab)
        self.fig = Figure(figsize=(5.4, 3.8), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        pv.addWidget(self.canvas, 1)
        body.addWidget(prev_card, 1)
        root.addLayout(body, 1)

        # Footer buttons
        foot = QHBoxLayout()
        reset_btn = QPushButton("Reset to Theme Defaults")
        reset_btn.clicked.connect(self._reset_defaults)
        foot.addWidget(reset_btn)

        if sibling_count > 1:
            self.apply_all_cb = QCheckBox(f"Apply palette && font style to all {sibling_count} graphs in this card")
            self.apply_all_cb.toggled.connect(lambda on: setattr(self, "apply_all", on))
            foot.addSpacing(8)
            foot.addWidget(self.apply_all_cb)

        foot.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        foot.addWidget(cancel_btn)

        apply_btn = QPushButton("Apply Changes  ▸")
        apply_btn.setObjectName("primary")
        apply_btn.setDefault(True)
        apply_btn.clicked.connect(self.accept)
        foot.addWidget(apply_btn)
        root.addLayout(foot)

        self._refresh_preview()

    @property
    def st(self) -> O.GraphStyle:
        return self.work_spec.style

    # ------------------------------------------------------------------ Tab 1: Colors & Palette
    def _build_refs_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        hint = QLabel("Use displayed axis units, separated by spaces or commas. Clear a field to remove its lines. Only this graph changes.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.limit_fields = {}
        self.limit_sources = {}
        self.limit_sheet = getattr(self.orig_spec, '_limit_sheet', lambda: None)()
        spec = self.work_spec
        if spec.x_ticks:
            order = QLabel("One shared value or one per group, left to right. Use * to skip.\n" +
                           " → ".join(str(name) for _, name in spec.x_ticks))
            order.setWordWrap(True)
            order.setMaximumHeight(75)
            order.setToolTip(order.text())
            layout.addWidget(order)
        for key, title in (("lower_limit", "Lower limit"), ("upper_limit", "Upper limit")):
            field = QLineEdit(getattr(spec, key))
            field.setClearButtonEnabled(True)
            field.setPlaceholderText("Optional")
            self.limit_fields[key] = field
            layout.addWidget(QLabel(f"{title} ({spec.limit_axis}):"))
            row = QHBoxLayout()
            if self.limit_sheet is not None:
                combo = limit_source(self.limit_sheet, bool(getattr(spec, '_limit_groups', ())))
                self.limit_sources[key] = combo
                combo.currentIndexChanged.connect(self._update_refs)
                row.addWidget(combo, 1)
            row.addWidget(field, 1)
            layout.addLayout(row)
            field.textChanged.connect(self._update_refs)
        self.ref_fields = {}
        for axis, direction, ticks in (("X", "vertical", self.work_spec.x_ticks),
                                       ("Y", "horizontal", self.work_spec.y_ticks)):
            if ticks:
                continue
            attr = "ref_" + axis.lower()
            values = getattr(self.work_spec, attr)
            field = QLineEdit(", ".join(map(str, values)))
            field.setPlaceholderText("e.g. 9.5, 10, 10.5")
            field.setClearButtonEnabled(True)
            self.ref_fields[attr] = field
            layout.addWidget(QLabel(f"{axis} ({direction}):"))
            layout.addWidget(field)
            field.textChanged.connect(self._update_refs)
        self.ref_error = QLabel()
        self.ref_error.setWordWrap(True)
        layout.addWidget(self.ref_error)
        layout.addStretch(1)
        return tab

    def _update_refs(self):
        try:
            parsed = {key: O.reference_values(field.text(), key[-1].upper())
                      for key, field in self.ref_fields.items()}
            from dataclasses import replace
            limits = {key: field.text() for key, field in self.limit_fields.items()}
            for key, combo in self.limit_sources.items():
                col, ordered = combo.currentData()
                self.limit_fields[key].setVisible(col is None)
                if col is not None:
                    limits[key] = column_limit(self.limit_sheet, self.work_spec, col, ordered)
            replace(self.work_spec, **limits).limit_segments()
            parsed.update(limits)
        except ValueError as exc:
            self.ref_error.setText(str(exc))
            return
        self.ref_error.clear()
        for key, values in parsed.items():
            setattr(self.work_spec, key, values)
        self._refresh_preview()

    def accept(self):
        if self.ref_tab is not None and self.ref_error.text():
            self.tabs.setCurrentWidget(self.ref_tab)
            return
        super().accept()

    def _build_colors_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("optScrollContent")
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        self.preset_cb = QComboBox()
        keys = list(O.COLOR_PRESETS.keys())
        for k in keys:
            self.preset_cb.addItem(O.COLOR_PRESETS[k][0], k)
        if self.st.palette_name in keys:
            self.preset_cb.setCurrentIndex(keys.index(self.st.palette_name))
        self.preset_cb.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("Color scheme:", self.preset_cb)
        v.addLayout(form)

        # Quick canvas theme buttons
        qrow = QHBoxLayout()
        pub_btn = QPushButton("Publication White Canvas")
        pub_btn.clicked.connect(self._set_publication_white)
        dark_btn = QPushButton("Deep Slate Canvas")
        dark_btn.clicked.connect(self._set_deep_slate)
        auto_btn = QPushButton("Follow App Theme")
        auto_btn.clicked.connect(self._set_auto_canvas)
        for b in (pub_btn, dark_btn, auto_btn):
            qrow.addWidget(b)
        v.addLayout(qrow)

        # Series swatches
        slab = QLabel("SERIES COLORS (CLICK TO CUSTOMIZE)")
        slab.setObjectName("section")
        v.addWidget(slab)

        sgrid = QGridLayout()
        sgrid.setSpacing(6)
        self.series_swatches: dict[int, ColorSwatchButton] = {}
        indices = plotting.used_series_indices(self.work_spec)
        if len(indices) < 4:
            for extra in range(4):
                if extra not in indices:
                    indices.append(extra)
        indices = sorted(indices)[:8]
        resolved = plotting._resolve_colors(self.work_spec, self.pal)
        for pos, sidx in enumerate(indices):
            r, c = divmod(pos, 2)
            cell = QHBoxLayout()
            lbl = QLabel(f"Series {sidx + 1}:")
            fb = resolved["series"][sidx % len(resolved["series"])]
            sw = ColorSwatchButton(
                self.st.custom_colors.get(sidx, ""),
                fb,
                f"Series {sidx + 1} Color",
                lambda hx, i=sidx: self._set_series_color(i, hx),
            )
            self.series_swatches[sidx] = sw
            clr = QPushButton("↺")
            clr.setFixedWidth(26)
            clr.setToolTip("Reset this series to scheme color")
            clr.clicked.connect(lambda _=False, i=sidx: self._clear_series_color(i))
            cell.addWidget(lbl)
            cell.addStretch(1)
            cell.addWidget(sw)
            cell.addWidget(clr)
            sgrid.addLayout(cell, r, c)
        v.addLayout(sgrid)

        # Canvas & Reference swatches
        clab = QLabel("CANVAS, TEXT && REFERENCE COLORS")
        clab.setObjectName("section")
        v.addWidget(clab)

        cgrid = QGridLayout()
        cgrid.setSpacing(6)
        self.custom_swatches: dict[str, ColorSwatchButton] = {}
        color_fields = [
            ("bg_color", "Canvas Bg", resolved["bg"]),
            ("plot_bg_color", "Plot Fill", resolved["plot_bg"]),
            ("text_color", "Title / Text", resolved["text"]),
            ("grid_color", "Gridlines", resolved["grid"]),
            ("accent_color", "Accent / Fit", self.pal.accent),
            ("danger_color", "Limits / Spec", self.pal.danger),
        ]
        for pos, (attr, label, fb) in enumerate(color_fields):
            r, c = divmod(pos, 2)
            cell = QHBoxLayout()
            cell.addWidget(QLabel(f"{label}:"))
            cell.addStretch(1)
            sw = ColorSwatchButton(
                getattr(self.st, attr),
                fb,
                label,
                lambda hx, a=attr: self._set_attr_color(a, hx),
            )
            self.custom_swatches[attr] = sw
            clr = QPushButton("↺")
            clr.setFixedWidth(26)
            clr.setToolTip(f"Reset {label} to auto")
            clr.clicked.connect(lambda _=False, a=attr: self._set_attr_color(a, ""))
            cell.addWidget(sw)
            cell.addWidget(clr)
            cgrid.addLayout(cell, r, c)
        v.addLayout(cgrid)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------------ Tab 2: Fonts & Labels
    def _build_fonts_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("optScrollContent")
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        tlab = QLabel("TITLES && AXIS LABELS")
        tlab.setObjectName("section")
        v.addWidget(tlab)

        lform = QFormLayout()
        lform.setSpacing(8)
        self.ed_title = QLineEdit(self.work_spec.title)
        self.ed_title.textChanged.connect(lambda t: (setattr(self.work_spec, "title", t), self._refresh_preview()))
        lform.addRow("Graph title:", self.ed_title)

        self.ed_sub = QLineEdit(self.st.subtitle)
        self.ed_sub.setPlaceholderText("Optional subtitle / study note…")
        self.ed_sub.textChanged.connect(lambda t: (setattr(self.st, "subtitle", t), self._refresh_preview()))
        lform.addRow("Subtitle:", self.ed_sub)

        self.ed_xlab = QLineEdit(self.work_spec.x_label)
        self.ed_xlab.textChanged.connect(lambda t: (setattr(self.work_spec, "x_label", t), self._refresh_preview()))
        lform.addRow("X-axis label:", self.ed_xlab)

        self.ed_ylab = QLineEdit(self.work_spec.y_label)
        self.ed_ylab.textChanged.connect(lambda t: (setattr(self.work_spec, "y_label", t), self._refresh_preview()))
        lform.addRow("Y-axis label:", self.ed_ylab)
        v.addLayout(lform)

        flab = QLabel("TYPOGRAPHY && SIZES")
        flab.setObjectName("section")
        v.addWidget(flab)

        fform = QFormLayout()
        fform.setSpacing(8)
        self.font_cb = QComboBox()
        self.font_cb.setEditable(True)
        for fam in O.FONT_FAMILIES:
            self.font_cb.addItem(fam)
        if self.st.font_family in O.FONT_FAMILIES:
            self.font_cb.setCurrentIndex(O.FONT_FAMILIES.index(self.st.font_family))
        else:
            self.font_cb.setEditText(self.st.font_family)
        self.font_cb.currentTextChanged.connect(lambda f: (setattr(self.st, "font_family", f), self._refresh_preview()))
        fform.addRow("Font family:", self.font_cb)

        # Title size + Bold + Italic + Align
        trow = QHBoxLayout()
        self.sp_tsize = self._dspin(self.st.title_size, 8.0, 28.0, 0.5, 1, " pt", "title_size")
        trow.addWidget(self.sp_tsize)
        self.cb_tbold = QCheckBox("Bold")
        self.cb_tbold.setChecked(self.st.title_bold)
        self.cb_tbold.toggled.connect(lambda on: (setattr(self.st, "title_bold", on), self._refresh_preview()))
        trow.addWidget(self.cb_tbold)
        self.cb_tital = QCheckBox("Italic")
        self.cb_tital.setChecked(self.st.title_italic)
        self.cb_tital.toggled.connect(lambda on: (setattr(self.st, "title_italic", on), self._refresh_preview()))
        trow.addWidget(self.cb_tital)
        fform.addRow("Title font:", trow)

        self.align_cb = QComboBox()
        for label, val in (("Left", "left"), ("Center", "center"), ("Right", "right")):
            self.align_cb.addItem(label, val)
        align_vals = ["left", "center", "right"]
        if self.st.title_align in align_vals:
            self.align_cb.setCurrentIndex(align_vals.index(self.st.title_align))
        self.align_cb.currentIndexChanged.connect(
            lambda i: (setattr(self.st, "title_align", self.align_cb.itemData(i)), self._refresh_preview())
        )
        fform.addRow("Title alignment:", self.align_cb)

        arow = QHBoxLayout()
        self.sp_lsize = self._dspin(self.st.label_size, 6.5, 22.0, 0.5, 1, " pt", "label_size")
        arow.addWidget(self.sp_lsize)
        self.cb_lbold = QCheckBox("Bold")
        self.cb_lbold.setChecked(self.st.label_bold)
        self.cb_lbold.toggled.connect(lambda on: (setattr(self.st, "label_bold", on), self._refresh_preview()))
        arow.addWidget(self.cb_lbold)
        self.cb_lital = QCheckBox("Italic")
        self.cb_lital.setChecked(self.st.label_italic)
        self.cb_lital.toggled.connect(lambda on: (setattr(self.st, "label_italic", on), self._refresh_preview()))
        arow.addWidget(self.cb_lital)
        fform.addRow("Axis label font:", arow)

        self.sp_ksize = self._dspin(self.st.tick_size, 6.0, 18.0, 0.5, 1, " pt", "tick_size")
        fform.addRow("Tick & value size:", self.sp_ksize)
        v.addLayout(fform)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------------ Tab 3: Layout & Polish
    def _toggle_mean(self, enabled):
        self.work_spec.show_mean = enabled
        self._refresh_preview()

    def _build_polish_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("optScrollContent")
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        glab = QLabel("GEOMETRY && STROKE WEIGHTS")
        glab.setObjectName("section")
        v.addWidget(glab)

        form = QFormLayout()
        form.setSpacing(8)
        if self.work_spec.box_mean is not None:
            self.cb_mean = QCheckBox("Show mean")
            self.cb_mean.setChecked(self.work_spec.show_mean)
            self.cb_mean.toggled.connect(self._toggle_mean)
            form.addRow(self.cb_mean)
        self.sp_line = self._dspin(self.st.line_scale, 0.4, 3.0, 0.1, 2, " ×", "line_scale")
        form.addRow("Line thickness:", self.sp_line)

        self.sp_mark = self._dspin(self.st.marker_scale, 0.4, 3.0, 0.1, 2, " ×", "marker_scale")
        form.addRow("Point / marker size:", self.sp_mark)

        self.sp_alpha = self._dspin(self.st.bar_alpha, 0.20, 1.00, 0.05, 2, "", "bar_alpha")
        form.addRow("Bar / fill opacity:", self.sp_alpha)

        self.grid_cb = QComboBox()
        grid_opts = [("Dashed (subtle)", "dashed"), ("Dotted", "dotted"), ("Solid", "solid"), ("Hidden (no grid)", "none")]
        for t, val in grid_opts:
            self.grid_cb.addItem(t, val)
        for idx, (_, val) in enumerate(grid_opts):
            if val == self.st.grid_style:
                self.grid_cb.setCurrentIndex(idx)
        self.grid_cb.currentIndexChanged.connect(
            lambda i: (setattr(self.st, "grid_style", self.grid_cb.itemData(i)), self._refresh_preview())
        )
        form.addRow("Gridlines:", self.grid_cb)

        self.spine_cb = QComboBox()
        spine_opts = [("Clean modern (bottom & left)", "clean"), ("Full box (all 4 borders)", "box")]
        for t, val in spine_opts:
            self.spine_cb.addItem(t, val)
        for idx, (_, val) in enumerate(spine_opts):
            if val == self.st.spine_style:
                self.spine_cb.setCurrentIndex(idx)
        self.spine_cb.currentIndexChanged.connect(
            lambda i: (setattr(self.st, "spine_style", self.spine_cb.itemData(i)), self._refresh_preview())
        )
        form.addRow("Axes border frame:", self.spine_cb)

        self.leg_cb = QComboBox()
        leg_opts = [
            ("Auto (Best)", "best"),
            ("Upper Right", "upper right"),
            ("Upper Left", "upper left"),
            ("Lower Right", "lower right"),
            ("Lower Left", "lower left"),
            ("Outside Right", "outside right"),
            ("Hidden", "none"),
        ]
        for t, val in leg_opts:
            self.leg_cb.addItem(t, val)
        for idx, (_, val) in enumerate(leg_opts):
            if val == self.st.legend_pos:
                self.leg_cb.setCurrentIndex(idx)
        self.leg_cb.currentIndexChanged.connect(
            lambda i: (setattr(self.st, "legend_pos", self.leg_cb.itemData(i)), self._refresh_preview())
        )
        form.addRow("Legend placement:", self.leg_cb)

        self.sp_height = QSpinBox()
        self.sp_height.setRange(220, 680)
        self.sp_height.setSingleStep(20)
        self.sp_height.setSuffix(" px")
        self.sp_height.setValue(int(self.work_spec.height))
        self.sp_height.valueChanged.connect(lambda h: setattr(self.work_spec, "height", float(h)))
        form.addRow("Display height:", self.sp_height)
        v.addLayout(form)
        v.addStretch(1)
        return w

    # ------------------------------------------------------------------ Helpers & Live Sync
    def _dspin(self, val, lo, hi, step, dec, suffix, attr):
        sb = QDoubleSpinBox()
        sb.setRange(lo, hi)
        sb.setSingleStep(step)
        sb.setDecimals(dec)
        if suffix:
            sb.setSuffix(suffix)
        sb.setValue(float(val))
        sb.valueChanged.connect(lambda v: (setattr(self.st, attr, float(v)), self._refresh_preview()))
        return sb

    def _on_preset_changed(self, idx):
        self.st.palette_name = self.preset_cb.itemData(idx)
        self._sync_swatches()
        self._refresh_preview()

    def _set_series_color(self, idx: int, hex_val: str):
        self.st.custom_colors[idx] = hex_val
        self._refresh_preview()

    def _clear_series_color(self, idx: int):
        self.st.custom_colors.pop(idx, None)
        self._sync_swatches()
        self._refresh_preview()

    def _set_attr_color(self, attr: str, hex_val: str):
        setattr(self.st, attr, hex_val)
        self._sync_swatches()
        self._refresh_preview()

    def _set_publication_white(self):
        self.st.bg_color = "#ffffff"
        self.st.plot_bg_color = "#ffffff"
        self.st.text_color = "#181d2e"
        self.st.grid_color = "#dde3ee"
        self._sync_swatches()
        self._refresh_preview()

    def _set_deep_slate(self):
        self.st.bg_color = "#131726"
        self.st.plot_bg_color = "#181d30"
        self.st.text_color = "#e6eaf5"
        self.st.grid_color = "#2d3550"
        self._sync_swatches()
        self._refresh_preview()

    def _set_auto_canvas(self):
        self.st.bg_color = ""
        self.st.plot_bg_color = ""
        self.st.text_color = ""
        self.st.grid_color = ""
        self._sync_swatches()
        self._refresh_preview()

    def _sync_swatches(self):
        resolved = plotting._resolve_colors(self.work_spec, self.pal)
        for sidx, sw in self.series_swatches.items():
            sw.refresh(self.st.custom_colors.get(sidx, ""), resolved["series"][sidx % len(resolved["series"])])
        fallbacks = {
            "bg_color": resolved["bg"],
            "plot_bg_color": resolved["plot_bg"],
            "text_color": resolved["text"],
            "grid_color": resolved["grid"],
            "accent_color": self.pal.accent,
            "danger_color": self.pal.danger,
        }
        for attr, sw in self.custom_swatches.items():
            sw.refresh(getattr(self.st, attr), fallbacks[attr])

    def _reset_defaults(self):
        self.work_spec.style = O.GraphStyle()
        self.preset_cb.setCurrentIndex(0)
        self.ed_sub.setText("")
        self.font_cb.setCurrentIndex(0)
        self.sp_tsize.setValue(11.5)
        self.cb_tbold.setChecked(True)
        self.cb_tital.setChecked(False)
        self.align_cb.setCurrentIndex(0)
        self.sp_lsize.setValue(9.5)
        self.cb_lbold.setChecked(False)
        self.cb_lital.setChecked(False)
        self.sp_ksize.setValue(8.5)
        self.sp_line.setValue(1.0)
        self.sp_mark.setValue(1.0)
        self.sp_alpha.setValue(0.86)
        self.grid_cb.setCurrentIndex(0)
        self.spine_cb.setCurrentIndex(0)
        self.leg_cb.setCurrentIndex(0)
        self._sync_swatches()
        self._refresh_preview()

    def _refresh_preview(self):
        plotting.render(self.work_spec, self.fig, self.pal)
        self.canvas.draw_idle()

    def apply_to(self, target: O.PlotSpec, style_only: bool = False) -> None:
        """Copy customized properties onto target PlotSpec."""
        if not style_only:
            target.title = self.work_spec.title
            target.x_label = self.work_spec.x_label
            target.y_label = self.work_spec.y_label
            target.height = self.work_spec.height
            target.show_mean = self.work_spec.show_mean
            target.lower_limit = self.work_spec.lower_limit
            target.upper_limit = self.work_spec.upper_limit
            target.ref_x = self.work_spec.ref_x
            target.ref_y = self.work_spec.ref_y
        st = self.work_spec.style.clone()
        if style_only:
            st.subtitle = target.style.subtitle if target.style else ""
        target.style = st
