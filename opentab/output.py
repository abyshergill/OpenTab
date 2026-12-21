"""Session-window output model: text, tables, and plot specs with customizable GraphStyle."""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, field

# --- semantic colour slots, resolved by the theme + GraphStyle at draw time ------------------
DANGER, WARN, GOOD, MUTED, ACCENT = "danger", "warn", "good", "muted", "accent"

COLOR_PRESETS: dict[str, tuple[str, tuple[str, ...]]] = {
    "theme": ("Theme Default (Auto Dark / Light)", ()),
    "minitab": (
        "Minitab Classic",
        ("#0054a6", "#e04e39", "#008751", "#f29f05", "#7a3e9d", "#0097a7", "#c2185b", "#5d4037"),
    ),
    "vibrant": (
        "Vibrant Studio",
        ("#6366f1", "#ec4899", "#14b8a6", "#f59e0b", "#8b5cf6", "#ef4444", "#10b981", "#3b82f6"),
    ),
    "ocean": (
        "Oceanic Blue & Teal",
        ("#0284c7", "#0d9488", "#2563eb", "#06b6d4", "#4f46e5", "#059669", "#0ea5e9", "#1d4ed8"),
    ),
    "sunset": (
        "Warm Sunset",
        ("#ea580c", "#dc2626", "#d97706", "#db2777", "#9333ea", "#ca8a04", "#e11d48", "#f97316"),
    ),
    "emerald": (
        "Emerald & Slate",
        ("#059669", "#0f766e", "#475569", "#65a30d", "#0284c7", "#b45309", "#334155", "#16a34a"),
    ),
    "pastel": (
        "Soft Pastel",
        ("#5b8bd0", "#e07a5f", "#5fa88d", "#e6a845", "#9d72b3", "#5da5b3", "#cc79a7", "#7c8798"),
    ),
    "mono": (
        "Publication Monochrome",
        ("#1f2937", "#6b7280", "#374151", "#9ca3af", "#111827", "#4b5563", "#64748b", "#334155"),
    ),
}

FONT_FAMILIES: list[str] = [
    "DejaVu Sans",
    "Inter",
    "Segoe UI",
    "Arial",
    "Helvetica",
    "Liberation Sans",
    "DejaVu Serif",
    "Georgia",
    "Times New Roman",
    "DejaVu Sans Mono",
]


def series(i: int):
    return ("series", i)


# --- blocks ------------------------------------------------------------------------------------
@dataclass
class Heading:
    text: str


@dataclass
class Text:
    text: str


@dataclass
class Note:
    text: str


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]


@dataclass
class Stats:
    """Highlighted key results ("Mean", "p-value"…)."""
    items: list[tuple[str, str]]


# --- plot items & interactive GraphStyle -------------------------------------------------------
@dataclass
class GraphStyle:
    """User-customizable post-creation graph appearance (colors, typography, frame, geometry)."""
    palette_name: str = "theme"
    custom_colors: dict[int, str] = field(default_factory=dict)  # series index -> "#rrggbb"
    accent_color: str = ""
    danger_color: str = ""
    bg_color: str = ""
    plot_bg_color: str = ""
    text_color: str = ""
    grid_color: str = ""
    font_family: str = "DejaVu Sans"
    title_size: float = 11.5
    title_bold: bool = True
    title_italic: bool = False
    title_align: str = "left"  # "left" | "center" | "right"
    subtitle: str = ""
    label_size: float = 9.5
    label_bold: bool = False
    label_italic: bool = False
    tick_size: float = 8.5
    line_scale: float = 1.0
    marker_scale: float = 1.0
    bar_alpha: float = 0.86
    grid_style: str = "dashed"  # "dashed" | "dotted" | "solid" | "none"
    spine_style: str = "clean"  # "clean" (hide top/right) | "box" (all 4)
    legend_pos: str = "best"    # "best" | "upper right" | "upper left" | "lower right" | "lower left" | "outside right" | "none"

    def clone(self) -> "GraphStyle":
        return copy.deepcopy(self)

    def to_dict(self) -> dict:
        return {
            "palette_name": self.palette_name,
            "custom_colors": {str(k): v for k, v in self.custom_colors.items()},
            "accent_color": self.accent_color,
            "danger_color": self.danger_color,
            "bg_color": self.bg_color,
            "plot_bg_color": self.plot_bg_color,
            "text_color": self.text_color,
            "grid_color": self.grid_color,
            "font_family": self.font_family,
            "title_size": self.title_size,
            "title_bold": self.title_bold,
            "title_italic": self.title_italic,
            "title_align": self.title_align,
            "subtitle": self.subtitle,
            "label_size": self.label_size,
            "label_bold": self.label_bold,
            "label_italic": self.label_italic,
            "tick_size": self.tick_size,
            "line_scale": self.line_scale,
            "marker_scale": self.marker_scale,
            "bar_alpha": self.bar_alpha,
            "grid_style": self.grid_style,
            "spine_style": self.spine_style,
            "legend_pos": self.legend_pos,
        }

    @staticmethod
    def from_dict(d: dict | None) -> "GraphStyle":
        if not d:
            return GraphStyle()
        st = GraphStyle()
        for k, v in d.items():
            if k == "custom_colors" and isinstance(v, dict):
                st.custom_colors = {int(ik): str(iv) for ik, iv in v.items()}
            elif hasattr(st, k):
                setattr(st, k, v)
        return st


@dataclass
class Line:
    name: str
    pts: list
    tone: object
    dashed: bool = False
    width: float = 1.8


@dataclass
class Points:
    name: str
    pts: list
    tone: object
    radius: float = 3.5


@dataclass
class Bars:
    name: str
    bars: list  # (x, height, width)
    tone: object


@dataclass
class HBars:
    name: str
    bars: list  # (y, width_val, height)
    tone: object


@dataclass
class Boxes:
    name: str
    boxes: list  # (x, [lo, q1, med, q3, hi])
    tone: object
    w: float = 0.55


@dataclass
class StackBars:
    name: str
    bars: list  # (x, base, top, width)
    tone: object


@dataclass
class HLine:
    name: str
    y: float
    tone: object
    dashed: bool = False


@dataclass
class VLine:
    name: str
    x: float
    tone: object
    dashed: bool = False


@dataclass
class TextItem:
    x: float
    y: float
    text: str
    tone: object


@dataclass
class Band:
    name: str
    xs: list
    lo: list
    hi: list
    tone: object


def reference_values(text: str, axis: str) -> tuple[float, ...]:
    """Parse a list in displayed axis units, preserving order and removing duplicates."""
    if not text.strip():
        return ()
    try:
        values = tuple(dict.fromkeys(float(t) for t in re.split(r"[,;\s]+", text.strip())))
        if not all(math.isfinite(v) and abs(v) <= 1e100 for v in values):
            raise ValueError
        return values
    except ValueError:
        raise ValueError(f"{axis} reference lines: enter finite numbers (±1e100 max) separated by spaces or commas.") from None


@dataclass
class PlotSpec:
    title: str
    x_label: str = ""
    y_label: str = ""
    items: list = field(default_factory=list)
    x_ticks: list = field(default_factory=list)  # (x, label)
    y_ticks: list = field(default_factory=list)  # (y, label)
    legend: bool = False
    height: float = 340.0
    pie: list | None = None  # [(label, value)]
    pareto_total: float | None = None  # adds Minitab 0..100% secondary right axis
    style: GraphStyle = field(default_factory=GraphStyle)

    # User annotations are independent of fitted lines, control limits and style resets.
    ref_x: tuple[float, ...] = ()
    ref_y: tuple[float, ...] = ()

    # A category may contain multiple side-by-side measurements.
    limits_on_x: bool = False
    limit_cells: list = field(default_factory=list)  # (center, width, category index)
    lower_limit: str = ""
    upper_limit: str = ""
    # Keep the mean available for editing without changing the box statistics.
    box_mean: Points | None = None
    show_mean: bool = False

    @property
    def limit_axis(self):
        if self.limits_on_x or self.y_ticks or (not self.x_ticks and any(isinstance(i, Bars) for i in self.items)):
            return "X"
        return "Y"

    def limit_segments(self):
        """One pair per displayed category, or per visible cell from left to right."""
        if self.pie is not None or not (self.lower_limit.strip() or self.upper_limit.strip()):
            return []
        ticks = self.x_ticks if self.limit_axis == "Y" else []
        cells = self.limit_cells or [(x, .55, i) for i, (x, _) in enumerate(ticks)]
        if not cells:
            cells = [(None, None, 0)]

        def expand(text, name):
            if not text.strip():
                return [None] * len(cells)
            tokens = re.split(r"[,;\s]+", text.strip())
            vals = [None if t == "*" else reference_values(t, name)[0] for t in tokens]
            if len(vals) == 1:
                return vals * len(cells)
            if len(vals) == len(ticks):
                return [vals[i] for _, _, i in cells]
            if len(vals) == len(cells):
                return vals
            counts = sorted({1, len(cells), len(ticks)} - {0})
            raise ValueError(f"{name}: enter {' or '.join(map(str, counts))} values in display order. Use * to skip.")

        lower = expand(self.lower_limit, "Lower limit")
        upper = expand(self.upper_limit, "Upper limit")
        result = []
        for (x, width, i), lo, hi in zip(cells, lower, upper):
            if lo is not None and hi is not None and lo > hi:
                where = f" for {ticks[i][1]}" if ticks else ""
                raise ValueError(f"Lower limit cannot exceed upper limit{where}.")
            result.append((x, width, lo, hi))
        return result

    def limit_strokes(self):
        """Merge each uniform bound independently; never overdraw coincident limits."""
        rows = self.limit_segments()
        if not rows:
            return
        common_lo = len({r[2] for r in rows}) == 1
        common_hi = len({r[3] for r in rows}) == 1
        _, _, lo, hi = rows[0]
        if common_lo and common_hi and lo == hi:
            if lo is not None:
                yield None, None, lo, 'Upper / Lower Limit'
            return
        if common_hi and hi is not None:
            yield None, None, hi, 'Upper Limit'
        if common_lo and lo is not None:
            yield None, None, lo, 'Lower Limit'
        for x, width, lo, hi in rows:
            if lo == hi:
                if lo is not None and not (common_lo or common_hi):
                    yield x, width, lo, 'Upper / Lower Limit'
                continue
            if not common_hi and hi is not None:
                yield x, width, hi, 'Upper Limit'
            if not common_lo and lo is not None:
                yield x, width, lo, 'Lower Limit'

    def with_(self, item) -> "PlotSpec":
        self.items.append(item)
        return self

    def clone(self) -> "PlotSpec":
        return copy.deepcopy(self)


Plot = PlotSpec  # a PlotSpec is itself an output block


@dataclass
class OutputEntry:
    id: int
    title: str
    subtitle: str
    blocks: list


def table(headers, rows) -> Table:
    return Table([str(h) for h in headers], [[str(c) for c in r] for r in rows])


def entry_to_text(e: OutputEntry) -> str:
    """Plain-text rendering of an entry (for export / copy)."""
    s = f"=== {e.title} ===\n"
    if e.subtitle:
        s += f"({e.subtitle})\n"
    for b in e.blocks:
        if isinstance(b, Heading):
            s += f"\n{b.text}\n{'-' * len(b.text)}\n"
        elif isinstance(b, (Text, Note)):
            s += b.text + "\n"
        elif isinstance(b, Stats):
            for k, v in b.items:
                s += f"{k}: {v}\n"
        elif isinstance(b, Table):
            w = [len(h) for h in b.headers]
            for r in b.rows:
                for i, c in enumerate(r):
                    if i < len(w):
                        w[i] = max(w[i], len(c))
            line = lambda r: "  ".join(c.rjust(w[i] if i < len(w) else 0) for i, c in enumerate(r))
            s += line(b.headers) + "\n"
            for r in b.rows:
                s += line(r) + "\n"
        elif isinstance(b, PlotSpec):
            s += f"[Graph: {b.title}]\n"
    return s
