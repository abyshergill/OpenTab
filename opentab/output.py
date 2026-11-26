"""Session-window output model: text, tables, and plot specs (rendered later by `plotting`)."""
from __future__ import annotations

from dataclasses import dataclass, field

# --- semantic colour slots, resolved by the theme at draw time -------------------------------
# A tone is either ("series", i) or one of the names below.
DANGER, WARN, GOOD, MUTED, ACCENT = "danger", "warn", "good", "muted", "accent"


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


# --- plot items ---------------------------------------------------------------------------------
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


@dataclass
class PlotSpec:
    title: str
    x_label: str = ""
    y_label: str = ""
    items: list = field(default_factory=list)
    x_ticks: list = field(default_factory=list)  # (x, label)
    legend: bool = False
    height: float = 340.0
    pie: list | None = None  # [(label, value)]

    def with_(self, item) -> "PlotSpec":
        self.items.append(item)
        return self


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
