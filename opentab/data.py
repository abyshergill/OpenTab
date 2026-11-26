"""Worksheet data model: columns of numbers (with missing values) or text."""
from __future__ import annotations

import copy
import csv
import io
import json
import math
from dataclasses import dataclass, field

import numpy as np


def fmt_num(x: float) -> str:
    """Format a number compactly (up to 6 significant digits, no trailing zeros)."""
    if x is None:
        return ""
    x = float(x)
    if math.isnan(x):
        return "*"
    if math.isinf(x):
        return "∞" if x > 0 else "-∞"
    if x == 0.0:
        return "0"
    a = abs(x)
    if not (1e-4 <= a < 1e9):
        return f"{x:.5e}"
    digits = max(0, min(12, 5 - math.floor(math.log10(a))))
    s = f"{x:.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s == "-0":
        s = "0"
    return s


def parse_number(s: str) -> float | None:
    t = s.strip().replace(",", "")
    if not t:
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return v


@dataclass
class Column:
    name: str
    numeric: bool = True
    # numeric: list[float | None]; text: list[str]
    values: list = field(default_factory=list)

    def __len__(self) -> int:
        return len(self.values)

    def display(self, r: int) -> str:
        if r >= len(self.values):
            return ""
        v = self.values[r]
        if self.numeric:
            return "" if v is None else fmt_num(v)
        return v

    def is_blank(self, r: int) -> bool:
        if r >= len(self.values):
            return True
        v = self.values[r]
        return v is None if self.numeric else v == ""

    def resize(self, n: int) -> None:
        if len(self.values) < n:
            self.values.extend([None if self.numeric else ""] * (n - len(self.values)))
        else:
            del self.values[n:]

    def used_len(self) -> int:
        for r in range(len(self.values) - 1, -1, -1):
            if not self.is_blank(r):
                return r + 1
        return 0

    def to_text(self) -> None:
        if self.numeric:
            self.values = ["" if v is None else fmt_num(v) for v in self.values]
            self.numeric = False

    def to_numeric(self) -> int:
        """Convert to numeric; unparseable cells become missing. Returns count of failures."""
        bad = 0
        if not self.numeric:
            out = []
            for s in self.values:
                t = s.strip()
                if not t:
                    out.append(None)
                    continue
                v = parse_number(t)
                if v is None:
                    bad += 1
                out.append(v)
            self.values = out
            self.numeric = True
        return bad

    def set_str(self, r: int, s: str) -> None:
        t = s.strip()
        if r >= len(self.values):
            self.resize(r + 1)
        if self.numeric:
            if not t:
                self.values[r] = None
                return
            v = parse_number(t)
            if v is not None:
                self.values[r] = v
                return
            self.to_text()
        self.values[r] = s

    def clear(self, r: int) -> None:
        self.set_str(r, "")


@dataclass
class Worksheet:
    name: str
    cols: list[Column] = field(default_factory=list)
    rows: int = 60

    @staticmethod
    def new(name: str, ncols: int = 8, rows: int = 60) -> "Worksheet":
        ws = Worksheet(name, [], rows)
        for _ in range(ncols):
            ws.add_col()
        return ws

    @staticmethod
    def from_columns(name: str, cols: list[tuple[str, bool, list]]) -> "Worksheet":
        rows = max((len(v) for _, _, v in cols), default=0)
        ws = Worksheet(name, [Column(n, num, list(v)) for n, num, v in cols], max(rows, 30) + 10)
        for c in ws.cols:
            c.resize(ws.rows)
        return ws

    def clone(self) -> "Worksheet":
        return copy.deepcopy(self)

    def used_rows(self) -> int:
        return max((c.used_len() for c in self.cols), default=0)

    def add_col(self) -> int:
        i = len(self.cols) + 1
        names = {c.name for c in self.cols}
        while f"C{i}" in names:
            i += 1
        self.cols.append(Column(f"C{i}", True, [None] * self.rows))
        return len(self.cols) - 1

    def insert_col(self, at: int) -> None:
        self.add_col()
        c = self.cols.pop()
        self.cols.insert(at, c)

    def add_named(self, name: str, numeric: bool, values: list) -> int:
        want = max(self.rows, len(values) + 5)
        self.ensure_rows(want)
        col = Column(name, numeric, list(values))
        col.resize(self.rows)
        self.cols.append(col)
        return len(self.cols) - 1

    def set_column(self, name: str, numeric: bool, values: list) -> None:
        """Replace an existing column (by name) or append a new one."""
        name = name.strip()
        if len(values) + 3 > self.rows:
            self.ensure_rows(len(values) + 20)
        i = self.find(name)
        if i is None:
            self.add_named(name, numeric, values)
        else:
            c = Column(self.cols[i].name, numeric, list(values))
            c.resize(self.rows)
            self.cols[i] = c

    def ensure_rows(self, n: int) -> None:
        if n > self.rows:
            self.rows = n
            for c in self.cols:
                c.resize(n)

    def delete_col(self, c: int) -> None:
        if 0 <= c < len(self.cols):
            self.cols.pop(c)

    def delete_row(self, r: int) -> None:
        for c in self.cols:
            if r < len(c.values):
                c.values.pop(r)
                c.values.append(None if c.numeric else "")

    def insert_row(self, r: int) -> None:
        self.rows += 1
        for c in self.cols:
            c.values.insert(min(r, len(c.values)), None if c.numeric else "")

    def find(self, name: str) -> int | None:
        t = name.strip().lower()
        for i, c in enumerate(self.cols):
            if c.name.lower() == t:
                return i
        return None

    def col_label(self, c: int) -> str:
        return self.cols[c].name if 0 <= c < len(self.cols) else ""

    def nums(self, c: int) -> list[float]:
        """Non-missing numeric values of a column."""
        col = self.cols[c]
        if not col.numeric:
            return []
        return [v for v in col.values if v is not None]

    def num_opt(self, c: int) -> list[float | None]:
        """Optional numeric values over the used row range."""
        n = self.used_rows()
        col = self.cols[c]
        if col.numeric:
            return list(col.values[:n])
        return [parse_number(s) if s.strip() else None for s in col.values[:n]]

    def cats(self, c: int) -> list[str | None]:
        """Category labels over the used row range (None where blank)."""
        n = self.used_rows()
        col = self.cols[c]
        return [None if col.is_blank(r) else col.display(r) for r in range(n)]

    def sort_by(self, key: int, desc: bool = False, others: list[int] | None = None) -> None:
        n = self.used_rows()
        col = self.cols[key]
        if col.numeric:
            present = [r for r in range(n) if col.values[r] is not None]
            missing = [r for r in range(n) if col.values[r] is None]
            present.sort(key=lambda r: col.values[r], reverse=desc)
            idx = present + missing if not desc else present + missing
        else:
            idx = sorted(range(n), key=lambda r: col.values[r].lower(), reverse=desc)
        targets = list(range(len(self.cols))) if not others else sorted(set(others) | {key})
        for t in targets:
            v = self.cols[t].values
            old = v[:n]
            for i, j in enumerate(idx):
                v[i] = old[j]


@dataclass
class Project:
    sheets: list[Worksheet] = field(default_factory=list)

    @staticmethod
    def new_empty() -> "Project":
        return Project([Worksheet.new("Worksheet 1", 8, 60)])

    def clone(self) -> "Project":
        return copy.deepcopy(self)

    # ---- .otp files (JSON; same layout as the Rust build's serde output) ----
    def to_json(self) -> str:
        sheets = []
        for ws in self.sheets:
            cols = [{"name": c.name, "values": {"Num" if c.numeric else "Text": c.values}} for c in ws.cols]
            sheets.append({"name": ws.name, "cols": cols, "rows": ws.rows})
        return json.dumps({"sheets": sheets})

    @staticmethod
    def from_json(text: str) -> "Project":
        d = json.loads(text)
        sheets = []
        for s in d.get("sheets", []):
            cols = []
            for c in s.get("cols", []):
                vals = c.get("values", {})
                if "Num" in vals:
                    cols.append(Column(c["name"], True, [None if v is None else float(v) for v in vals["Num"]]))
                else:
                    cols.append(Column(c["name"], False, [str(v) for v in vals.get("Text", [])]))
            rows = int(s.get("rows", max((len(c.values) for c in cols), default=60)))
            ws = Worksheet(s.get("name", "Worksheet"), cols, rows)
            for c in ws.cols:
                c.resize(rows)
            sheets.append(ws)
        return Project(sheets)


def parse_delimited(text: str, name: str, delim: str = ",") -> Worksheet:
    """Parse CSV/TSV text into a worksheet. First row is the header."""
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if r is not None]
    if not rows:
        raise ValueError("File is empty")
    header = rows.pop(0)
    ncol = max(len(header), max((len(r) for r in rows), default=0))
    cols = []
    for c in range(ncol):
        cells = [r[c] if c < len(r) else "" for r in rows]
        numeric = all((not s.strip()) or parse_number(s) is not None for s in cells) and any(s.strip() for s in cells)
        nm = header[c].strip() if c < len(header) and header[c].strip() else f"C{c + 1}"
        if numeric:
            cols.append((nm, True, [parse_number(s) if s.strip() else None for s in cells]))
        else:
            cols.append((nm, False, cells))
    return Worksheet.from_columns(name, cols)


def sniff_delimiter(text: str, path: str = "") -> str:
    first = text.splitlines()[0] if text else ""
    if path.lower().endswith(".tsv") or first.count("\t") > first.count(","):
        return "\t"
    if first.count(";") > first.count(","):
        return ";"
    return ","


def to_csv(ws: Worksheet) -> str:
    n = ws.used_rows()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([c.name for c in ws.cols])
    for r in range(n):
        w.writerow([c.display(r) for c in ws.cols])
    return buf.getvalue()


def sample_data() -> list[Worksheet]:
    rng = np.random.default_rng(2024)
    n = 60
    groups = ["Machine A", "Machine B", "Machine C"]
    grp, diam, hrs, weight, batch = [], [], [], [], []
    for i in range(n):
        g = i % 3
        grp.append(groups[g])
        batch.append(float(i // 5 + 1))
        d = 10.0 + [0.0, 0.08, -0.05][g] + 0.15 * rng.standard_normal()
        diam.append(round(d * 1000.0) / 1000.0)
        h = 20.0 + i * 0.8 + 4.0 * rng.standard_normal()
        hrs.append(round(h * 10.0) / 10.0)
        weight.append(round((45.0 + 1.6 * h + 5.0 * rng.standard_normal()) * 10.0) / 10.0)
    manuf = Worksheet.from_columns("Manufacturing", [
        ("Machine", False, grp), ("Batch", True, batch), ("Diameter", True, diam),
        ("Hours", True, hrs), ("Weight", True, weight),
    ])
    defects = [("Scratch", 42.0), ("Dent", 27.0), ("Crack", 14.0), ("Discolor", 9.0), ("Misprint", 5.0), ("Other", 3.0)]
    defect_ws = Worksheet.from_columns("Defects", [
        ("Defect", False, [d[0] for d in defects]), ("Count", True, [d[1] for d in defects]),
    ])
    before = [float(round(120.0 + 10.0 * rng.standard_normal())) for _ in range(20)]
    after = [float(round(b - 6.0 + 5.0 * rng.standard_normal())) for b in before]
    bp = Worksheet.from_columns("Blood Pressure", [("Before", True, before), ("After", True, after)])
    return [manuf, defect_ws, bp]
