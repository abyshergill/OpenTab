"""Worksheet data model: columns of numbers (with missing values) or text."""
from __future__ import annotations

import copy
import csv
import io
import json
import math
import re
from dataclasses import dataclass, field

import numpy as np

MISSING_TOKENS = {"", "*", "na", "n/a", "nan", "null"}

_DEFAULT_COL_RE = re.compile(r"^C\d+(?:-T)?$", re.IGNORECASE)


def is_default_col_name(name: str) -> bool:
    """Return True if `name` is blank or an auto-generated Minitab column tag like C1, C2, C2-T."""
    t = name.strip()
    return (not t) or bool(_DEFAULT_COL_RE.match(t))


def is_missing_token(s: str) -> bool:
    return s.strip().lower() in MISSING_TOKENS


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
    if not t or t == "*":
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


@dataclass
class Column:
    name: str
    numeric: bool = True
    # numeric: list[float | None]; text: list[str]
    values: list = field(default_factory=list)

    explicit_heading: bool = False  # distinguish a literal heading like C1 from an automatic ID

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
        """Convert to numeric; unparseable non-missing cells become missing. Returns count of failures."""
        bad = 0
        if not self.numeric:
            out = []
            for s in self.values:
                t = s.strip()
                if is_missing_token(t):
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
            # Minitab convention: blank or '*' denotes missing numeric value
            if not t or t == "*":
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
        for _ in range(max(1, ncols)):
            ws.add_col()
        return ws

    @staticmethod
    def from_columns(name: str, cols: list[tuple[str, bool, list]]) -> "Worksheet":
        rows = max((len(v) for _, _, v in cols), default=0)
        ws = Worksheet(name, [Column(n, num, list(v)) for n, num, v in cols], max(rows, 30) + 10)
        if not ws.cols:
            ws.add_col()
        for c in ws.cols:
            c.resize(ws.rows)
        return ws

    def clone(self) -> "Worksheet":
        return copy.deepcopy(self)

    def ensure_non_empty(self) -> None:
        if not self.cols:
            self.add_col()

    def used_rows(self) -> int:
        return max((c.used_len() for c in self.cols), default=0)

    def add_col(self) -> int:
        i = len(self.cols) + 1
        names = {c.name for c in self.cols}
        while f"C{i}" in names:
            i += 1
        self.cols.append(Column(f"C{i}", True, [None] * self.rows))
        return len(self.cols) - 1

    def _sync_default_col_names(self) -> None:
        """Keep unnamed default columns labeled C1, C2, ... matching their 1-based position."""
        taken = {c.name.lower() for c in self.cols if c.explicit_heading or not is_default_col_name(c.name)}
        for idx, c in enumerate(self.cols):
            if not c.explicit_heading and is_default_col_name(c.name):
                cand = f"C{idx + 1}"
                n = len(self.cols)+1
                while cand.lower() in taken:
                    cand = f'C{n}'; n += 1
                c.name = cand
                taken.add(cand.lower())

    def insert_col(self, at: int) -> None:
        self.add_col()
        c = self.cols.pop()
        self.cols.insert(max(0, min(at, len(self.cols))), c)
        self._sync_default_col_names()

    def add_named(self, name: str, numeric: bool, values: list) -> int:
        want = max(self.rows, len(values) + 5)
        self.ensure_rows(want)
        col = Column(name, numeric, list(values))
        col.resize(self.rows)
        self.cols.append(col)
        return len(self.cols) - 1

    def set_column(self, name: str, numeric: bool, values: list) -> None:
        """Replace an existing column (by name) or append a new one."""
        name = name.strip() or f"C{len(self.cols) + 1}"
        if len(values) + 3 > self.rows:
            self.ensure_rows(len(values) + 20)
        i = self.find(name)
        if i is None:
            self.add_named(name, numeric, values)
        else:
            c = Column(self.cols[i].name, numeric, list(values), self.cols[i].explicit_heading)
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
        self.ensure_non_empty()
        self._sync_default_col_names()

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

    def col_tag(self, c: int) -> str:
        if not (0 <= c < len(self.cols)):
            return ""
        col = self.cols[c]
        return f"C{c + 1}{'' if col.numeric else '-T'}"

    def custom_col_name(self, c: int) -> str:
        """Return user-defined column name, or '' if the column still uses default C<n> naming."""
        if not (0 <= c < len(self.cols)):
            return ""
        nm = self.cols[c].name.strip()
        return nm if self.cols[c].explicit_heading or not is_default_col_name(nm) else ""

    def col_label(self, c: int) -> str:
        return self.cols[c].name if 0 <= c < len(self.cols) else ""

    def nums(self, c: int) -> list[float]:
        """Non-missing numeric values of a column."""
        if not (0 <= c < len(self.cols)):
            return []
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
        return [parse_number(s) if not is_missing_token(s) else None for s in col.values[:n]]

    def cats(self, c: int) -> list[str | None]:
        """Category labels over the used row range (None where blank)."""
        n = self.used_rows()
        col = self.cols[c]
        return [None if col.is_blank(r) else col.display(r) for r in range(n)]

    def sort_by(self, key: int, desc: bool = False, others: list[int] | None = None) -> None:
        n = self.used_rows()
        if n == 0 or not (0 <= key < len(self.cols)):
            return
        col = self.cols[key]
        if col.numeric:
            present = [r for r in range(n) if col.values[r] is not None]
            missing = [r for r in range(n) if col.values[r] is None]
            present.sort(key=lambda r: col.values[r], reverse=desc)
            idx = present + missing
        else:
            present = [r for r in range(n) if col.values[r] != ""]
            missing = [r for r in range(n) if col.values[r] == ""]
            present.sort(key=lambda r: col.values[r].lower(), reverse=desc)
            idx = present + missing
        targets = list(range(len(self.cols))) if not others else sorted(set(others) | {key})
        for t in targets:
            v = self.cols[t].values
            old = v[:n]
            for i, j in enumerate(idx):
                v[i] = old[j]

    # ---- Minitab Data Operations ----
    def unstack_by(self, val_col: int, sub_col: int, prefix: str = "") -> list[str]:
        """Unstack a column into new columns grouped by subscript column (Minitab Data > Unstack)."""
        n = self.used_rows()
        vcol = self.cols[val_col]
        subs = self.cats(sub_col)
        groups: dict[str, list] = {}
        order: list[str] = []
        for r in range(n):
            g = subs[r]
            if g is None:
                continue
            if g not in groups:
                groups[g] = []
                order.append(g)
            if vcol.numeric:
                groups[g].append(vcol.values[r] if r < len(vcol.values) else None)
            else:
                groups[g].append(vcol.display(r))
        created = []
        base = prefix.strip() or vcol.name
        for g in order:
            cname = f"{base}_{g}"
            self.set_column(cname, vcol.numeric, groups[g])
            created.append(cname)
        return created

    def transpose_sheet(self, col_indices: list[int] | None = None, name: str | None = None) -> "Worksheet":
        """Transpose selected columns so rows become columns and columns become rows."""
        idxs = col_indices if col_indices else list(range(len(self.cols)))
        n = max((self.cols[i].used_len() for i in idxs), default=0)
        col_names = [self.cols[i].name for i in idxs]
        all_numeric = all(self.cols[i].numeric for i in idxs)
        out_cols: list[tuple[str, bool, list]] = [("Variable", False, col_names)]
        for r in range(n):
            if all_numeric:
                vals = [self.cols[i].values[r] if r < len(self.cols[i].values) else None for i in idxs]
                out_cols.append((f"Row_{r + 1}", True, vals))
            else:
                vals = [self.cols[i].display(r) for i in idxs]
                out_cols.append((f"Row_{r + 1}", False, vals))
        return Worksheet.from_columns(name or f"{self.name} (Transposed)", out_cols)

    def subset_sheet(self, mask: list[bool], name: str | None = None) -> "Worksheet":
        """Create a new worksheet containing only rows where mask[r] is True."""
        n = min(len(mask), self.rows)
        out_cols: list[tuple[str, bool, list]] = []
        for c in self.cols:
            vals = [c.values[r] for r in range(n) if r < len(c.values) and mask[r]]
            out_cols.append((c.name, c.numeric, vals))
        return Worksheet.from_columns(name or f"{self.name} (Subset)", out_cols)


def make_factorial_2level(
    factors: list[tuple[str, float, float]],
    replicates: int = 1,
    center_pts: int = 0,
    randomize: bool = False,
    seed: int = 42,
    name: str = "DOE 2-Level",
) -> Worksheet:
    """Create a Minitab-style 2^k full factorial design worksheet."""
    k = len(factors)
    if k < 2 or k > 7:
        raise ValueError("2-level factorial design supports 2 to 7 factors.")
    replicates = max(1, int(replicates))
    center_pts = max(0, int(center_pts))
    base_runs = 1 << k
    rows = []
    std = 1
    for _rep in range(replicates):
        for mask in range(base_runs):
            vals = []
            for j, (_, lo, hi) in enumerate(factors):
                vals.append(float(hi) if (mask & (1 << j)) else float(lo))
            rows.append((float(std), 1.0, 1.0, vals))
            std += 1
    for _ in range(center_pts):
        vals = [0.5 * (float(lo) + float(hi)) for _, lo, hi in factors]
        rows.append((float(std), 0.0, 1.0, vals))
        std += 1
    order = list(range(len(rows)))
    if randomize:
        rng = np.random.default_rng(int(seed))
        rng.shuffle(order)
    std_col = [rows[i][0] for i in order]
    run_col = [float(r + 1) for r in range(len(order))]
    pt_col = [rows[i][1] for i in order]
    blk_col = [rows[i][2] for i in order]
    cols: list[tuple[str, bool, list]] = [
        ("StdOrder", True, std_col),
        ("RunOrder", True, run_col),
        ("CenterPt", True, pt_col),
        ("Blocks", True, blk_col),
    ]
    for j, (fname, _, _) in enumerate(factors):
        cols.append((fname, True, [rows[i][3][j] for i in order]))
    cols.append(("Response", True, [None] * len(order)))
    return Worksheet.from_columns(name, cols)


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
            cols = [{"name": c.name, "explicit_heading": c.explicit_heading, "values": {"Num" if c.numeric else "Text": c.values}} for c in ws.cols]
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
                cols[-1].explicit_heading = bool(c.get("explicit_heading", False))
            rows = int(s.get("rows", max((len(c.values) for c in cols), default=60)))
            ws = Worksheet(s.get("name", "Worksheet"), cols, max(rows, 1))
            ws.ensure_non_empty()
            for c in ws.cols:
                c.resize(ws.rows)
            sheets.append(ws)
        return Project(sheets or [Worksheet.new("Worksheet 1", 8, 60)])


def parse_delimited(text: str, name: str, delim: str = ",") -> Worksheet:
    """Parse CSV/TSV text into a worksheet. First row is the header; '*' / 'NA' / 'NaN' stay missing in numeric columns."""
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if r is not None]
    if not rows:
        raise ValueError("File is empty")
    header = rows.pop(0)
    ncol = max(len(header), max((len(r) for r in rows), default=0))
    cols = []
    for c in range(ncol):
        cells = [r[c] if c < len(r) else "" for r in rows]
        non_missing = [s for s in cells if not is_missing_token(s)]
        numeric = bool(non_missing) and all(parse_number(s) is not None for s in non_missing)
        nm = header[c].strip() if c < len(header) and header[c].strip() else f"C{c + 1}"
        if numeric:
            cols.append((nm, True, [None if is_missing_token(s) else parse_number(s) for s in cells]))
        else:
            cols.append((nm, False, cells))
    return _import_headings(Worksheet.from_columns(name, cols), header)


def _import_headings(ws, header):
    from .automation import headings
    raw = (header + [""] * len(ws.cols))[:len(ws.cols)]
    for c, name, original in zip(ws.cols, headings(ws, 0, raw), raw):
        c.name = name
        c.explicit_heading = bool(original.strip())
    return ws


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

    # Gage R&R (Crossed MSA) demo dataset: 10 Parts × 3 Operators × 2 Trials = 60 measurements
    msa_rng = np.random.default_rng(77)
    part_true = [10.00, 10.42, 9.75, 10.18, 9.60, 10.55, 9.88, 10.31, 10.09, 9.94]
    ops = ["Op A", "Op B", "Op C"]
    op_bias = [0.00, 0.02, -0.015]
    p_col, o_col, m_col = [], [], []
    for rep in range(2):
        for oi, op in enumerate(ops):
            for pi, pt in enumerate(part_true):
                p_col.append(f"Part {pi + 1:02d}")
                o_col.append(op)
                val = pt + op_bias[oi] + 0.028 * msa_rng.standard_normal()
                m_col.append(round(val, 4))
    gage_ws = Worksheet.from_columns("Gage R&R (MSA)", [
        ("Part", False, p_col), ("Operator", False, o_col), ("Measurement", True, m_col),
    ])
    return [manuf, defect_ws, bp, gage_ws]


def parse_excel(path: str) -> list[Worksheet]:
    """Import all non-empty worksheets from an Excel (.xlsx) workbook."""
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("Excel (.xlsx) support requires the 'openpyxl' package (pip install openpyxl).") from exc
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out: list[Worksheet] = []
    try:
        for sheet_name in wb.sheetnames:
            sh = wb[sheet_name]
            rows = [["" if v is None else str(v) for v in row] for row in sh.iter_rows(values_only=True)]
            rows = [r for r in rows if any(c.strip() for c in r)]
            if not rows:
                continue
            header = rows.pop(0)
            ncol = max(len(header), max((len(r) for r in rows), default=0))
            cols = []
            for c in range(ncol):
                cells = [r[c] if c < len(r) else "" for r in rows]
                non_missing = [s for s in cells if not is_missing_token(s)]
                numeric = bool(non_missing) and all(parse_number(s) is not None for s in non_missing)
                nm = header[c].strip() if c < len(header) and header[c].strip() else f"C{c + 1}"
                if numeric:
                    cols.append((nm, True, [None if is_missing_token(s) else parse_number(s) for s in cells]))
                else:
                    cols.append((nm, False, cells))
            out.append(_import_headings(Worksheet.from_columns(sheet_name, cols), header))
    finally:
        wb.close()
    if not out:
        raise ValueError("Excel workbook contains no data rows.")
    return out


def to_excel(ws: Worksheet, path: str) -> None:
    """Export a worksheet to an Excel (.xlsx) file."""
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("Excel (.xlsx) export requires the 'openpyxl' package (pip install openpyxl).") from exc
    wb = openpyxl.Workbook()
    sh = wb.active
    sh.title = (ws.name or "Worksheet")[:31]
    # Force worksheet text (including leading '=') to literal Excel strings.
    def literal(value):
        cell = openpyxl.cell.cell.Cell(sh, value=value)
        cell.data_type = 's'
        return cell
    sh.append([literal(c.name) for c in ws.cols])
    n = ws.used_rows()
    for r in range(n):
        row_vals = []
        for c in ws.cols:
            if c.numeric:
                row_vals.append(c.values[r] if r < len(c.values) else None)
            else:
                row_vals.append(literal(c.display(r)))
        sh.append(row_vals)
    wb.save(path)
