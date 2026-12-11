"""Client-neutral AI & Model Context Protocol (MCP) server + Live Desktop Bridge for OpenTab.

Allows OpenTab to work in two ways:
1. 100% standalone native desktop statistical workbench (no AI required).
2. Connected to Claude Code, Claude Desktop, OpenAI Codex, Cursor, Windsurf, or scripts via:
   - Stdio MCP Server (`python main.py --mcp`) — auto-attaches to a live OpenTab GUI window if its
     Live Bridge is enabled, or runs headlessly in-memory to compute stats and render PNG/SVG/PDF graphs.
   - Live HTTP MCP / JSON-RPC Bridge (`http://127.0.0.1:<port>/mcp`) toggled from the Desktop UI.
   - Token-saving one-shot CLI (`python main.py --cli ...`).
"""
from __future__ import annotations

import base64
import datetime as _dt
import io
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from . import __version__
from . import analysis as A
from . import calc
from . import output as O
from . import plotting
from . import stats as S
from .analysis import AnalysisError, Kind, Params
from .analysis.common import slots as kind_slots
from .data import (
    Project,
    Worksheet,
    fmt_num,
    is_missing_token,
    make_factorial_2level,
    parse_delimited,
    parse_excel,
    parse_number,
    sample_data,
    sniff_delimiter,
    to_csv,
    to_excel,
)
from .theme import DARK, LIGHT

MCP_PROTOCOL_VERSION = "2024-11-05"
SUPPORTED_PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18"}


def state_dir() -> Path:
    d = Path(os.environ.get("OPENTAB_HOME", Path.home() / ".opentab"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings_file() -> Path:
    return state_dir() / "settings.json"


def bridge_file() -> Path:
    return state_dir() / "bridge.json"


def default_export_dir() -> Path:
    d = Path.cwd() / "opentab_graphs"
    return d


def load_ai_settings() -> dict[str, Any]:
    defaults = {
        "auto_start_bridge": False,
        "bridge_port": 8765,
        "export_dir": str((Path.home() / "OpenTab_Exports")),
        "ollama_host": "",
        "ollama_model": "",
        "ollama_tools": True,
    }
    p = settings_file()
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_ai_settings(cfg: dict[str, Any]) -> None:
    cur = load_ai_settings()
    cur.update(cfg)
    settings_file().write_text(json.dumps(cur, indent=2), encoding="utf-8")


def project_entrypoint() -> tuple[str, str]:
    py = str(Path(sys.executable).resolve())
    root = Path(__file__).resolve().parent.parent
    main_py = root / "main.py"
    if main_py.exists():
        return py, str(main_py)
    return py, "-m opentab"


def build_client_configs(port: int = 8765) -> dict[str, str]:
    """Generate ready-to-copy configuration snippets for Claude Code, Claude Desktop, Codex, and Cursor/HTTP."""
    py, entry = project_entrypoint()
    args_list = [entry, "--mcp"] if entry != "-m opentab" else ["-m", "opentab", "--mcp"]
    cmd_parts = " ".join(f'"{x}"' if " " in x else x for x in [py, *args_list])

    claude_code = (
        f"# Register OpenTab MCP server in Claude Code (works live with GUI or headlessly):\n"
        f"claude mcp add opentab -- {cmd_parts}\n\n"
        f"# Verify registration:\n"
        f"claude mcp list"
    )

    claude_desktop_obj = {
        "mcpServers": {
            "opentab": {
                "command": py,
                "args": args_list,
            }
        }
    }
    claude_desktop = json.dumps(claude_desktop_obj, indent=2)

    toml_args = ", ".join(json.dumps(x) for x in args_list)
    codex_cfg = (
        f"# Option A — CLI command for OpenAI Codex:\n"
        f"codex mcp add opentab -- {cmd_parts}\n\n"
        f"# Option B — Add to ~/.codex/config.toml:\n"
        f"[mcp_servers.opentab]\n"
        f"command = {json.dumps(py)}\n"
        f"args = [{toml_args}]\n"
    )

    generic_obj = {
        "mcpServers": {
            "opentab-stdio": {
                "command": py,
                "args": args_list,
            },
            "opentab-live-http": {
                "url": f"http://127.0.0.1:{port}/mcp",
            },
        }
    }
    cli_entry = f'"{py}" "{entry}"' if entry != "-m opentab" else f'"{py}" -m opentab'
    generic_cfg = (
        f"// Cursor (.cursor/mcp.json) / Windsurf / HTTP MCP clients:\n"
        f"{json.dumps(generic_obj, indent=2)}\n\n"
        f"# Token-saving direct CLI one-liner (no MCP setup needed):\n"
        f"{cli_entry} --cli run --data sample --sheet Manufacturing "
        f"--kind CapabilitySixpack --a Diameter --lsl 9.6 --usl 10.4 --scheme minitab --out ./graphs"
    )

    return {
        "claude_code": claude_code,
        "claude_desktop": claude_desktop,
        "codex": codex_cfg,
        "generic": generic_cfg,
    }


# ============================================================================== Column & Param Helpers
def _resolve_col(ws: Worksheet, ref: Any) -> int:
    if isinstance(ref, int):
        if 0 <= ref < len(ws.cols):
            return ref
        raise ValueError(f"Column index {ref} out of range (0..{len(ws.cols) - 1}).")
    s = str(ref).strip()
    if not s:
        raise ValueError("Empty column reference.")
    idx = ws.find(s)
    if idx is not None:
        return idx
    m = re.match(r"^[cC](\d+)(?:-[tT])?$", s)
    if m:
        ci = int(m.group(1)) - 1
        if 0 <= ci < len(ws.cols):
            return ci
    if s.isdigit():
        ci = int(s)
        if 0 <= ci < len(ws.cols):
            return ci
    avail = ", ".join(f"C{i + 1} ({c.name})" for i, c in enumerate(ws.cols))
    raise ValueError(f"Unknown column '{s}' in worksheet '{ws.name}'. Available: {avail}")


def _resolve_col_list(ws: Worksheet, val: Any) -> list[int]:
    if val is None or val == "":
        return []
    if isinstance(val, (list, tuple)):
        return [_resolve_col(ws, x) for x in val]
    if isinstance(val, str) and "," in val and ws.find(val) is None:
        return [_resolve_col(ws, part.strip()) for part in val.split(",") if part.strip()]
    return [_resolve_col(ws, val)]


def _safe_slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_")
    return s[:64] or "graph"


def _apply_style_args(spec: O.PlotSpec, args: dict[str, Any]) -> None:
    if spec.style is None:
        spec.style = O.GraphStyle()
    st = spec.style
    scheme = args.get("color_scheme") or args.get("palette_name")
    if scheme:
        key = str(scheme).strip().lower()
        if key in O.COLOR_PRESETS:
            st.palette_name = key
    custom = args.get("custom_colors")
    if isinstance(custom, dict):
        for k, v in custom.items():
            st.custom_colors[int(k)] = str(v)
    elif isinstance(custom, list):
        for idx, v in enumerate(custom):
            if v:
                st.custom_colors[idx] = str(v)
    if args.get("font_family"):
        st.font_family = str(args["font_family"])
    if args.get("title"):
        spec.title = str(args["title"])
    if args.get("subtitle") is not None:
        st.subtitle = str(args["subtitle"])
    if args.get("xlabel"):
        spec.xlabel = str(args["xlabel"])
    if args.get("ylabel"):
        spec.ylabel = str(args["ylabel"])
    for key in ("bg_color", "plot_bg_color", "text_color", "grid_color", "accent_color", "danger_color", "title_align", "grid_style", "legend_loc"):
        if key in args and args[key] is not None:
            setattr(st, key, str(args[key]))
    for key in ("title_size", "label_size", "tick_size", "line_scale", "marker_scale", "bar_alpha"):
        if key in args and args[key] is not None:
            setattr(st, key, float(args[key]))
    for key in ("title_bold", "title_italic", "label_bold", "label_italic", "show_grid", "box_frame"):
        if key in args and args[key] is not None:
            setattr(st, key, bool(args[key]))
    if args.get("height"):
        spec.height = max(180, min(900, int(args["height"])))


# ============================================================================== Core Stateful Engine
class OpenTabEngine:
    """Executes worksheet, calculator, statistical analysis, and native graph rendering operations."""

    def __init__(self, win=None):
        self.win = win
        self.project = Project.new_empty() if win is None else None
        self.sheet_idx = 0
        self.entries: list[O.OutputEntry] = []
        self.next_id = 1
        self.dark = False  # Headless defaults to clean publication Light palette unless dark requested

    @property
    def is_gui(self) -> bool:
        return self.win is not None

    def _proj(self) -> Project:
        return self.win.project if self.is_gui else self.project

    def _active_sheet_index(self) -> int:
        proj = self._proj()
        if self.is_gui:
            self.win.sheet = min(self.win.sheet, len(proj.sheets) - 1)
            return self.win.sheet
        self.sheet_idx = min(self.sheet_idx, len(proj.sheets) - 1)
        return self.sheet_idx

    def _select_ws(self, sheet: str | int | None = None) -> Worksheet:
        proj = self._proj()
        if sheet is None or sheet == "":
            return proj.sheets[self._active_sheet_index()]
        if isinstance(sheet, int) or (isinstance(sheet, str) and sheet.isdigit()):
            idx = int(sheet)
            if 0 <= idx < len(proj.sheets):
                if self.is_gui:
                    self.win.set_view(self.win.view, idx)
                else:
                    self.sheet_idx = idx
                return proj.sheets[idx]
        s_low = str(sheet).strip().lower()
        for i, ws in enumerate(proj.sheets):
            if ws.name.lower() == s_low:
                if self.is_gui:
                    self.win.set_view(self.win.view, i)
                else:
                    self.sheet_idx = i
                return ws
        names = ", ".join(f"{i}: {w.name}" for i, w in enumerate(proj.sheets))
        raise ValueError(f"Worksheet '{sheet}' not found. Available worksheets: {names}")

    def _entries(self) -> list[O.OutputEntry]:
        return self.win.session.entries if self.is_gui else self.entries

    def _palette(self, theme_override: str | None = None):
        if theme_override:
            return DARK if str(theme_override).lower() == "dark" else LIGHT
        if self.is_gui:
            return self.win.pal
        return DARK if self.dark else LIGHT

    def _sync_gui_sheet(self, msg: str | None = None):
        if self.is_gui:
            self.win.sheet_changed()
            self.win.refresh_all()
            if msg:
                self.win.notify(msg)

    # ------------------------------------------------------------------ Tool implementations
    def tool_status(self, args: dict[str, Any]) -> dict[str, Any]:
        proj = self._proj()
        active = self._active_sheet_index()
        sheets_info = []
        for i, ws in enumerate(proj.sheets):
            sheets_info.append({
                "index": i,
                "name": ws.name,
                "active": i == active,
                "rows": ws.used_rows(),
                "columns": [
                    {"tag": f"C{ci + 1}" if c.numeric else f"C{ci + 1}-T", "name": c.name, "type": "numeric" if c.numeric else "text", "n": c.used_len()}
                    for ci, c in enumerate(ws.cols)
                ],
            })
        return {
            "version": __version__,
            "mode": "live_gui" if self.is_gui else "headless",
            "active_sheet": proj.sheets[active].name if proj.sheets else None,
            "worksheets": sheets_info,
            "session_entries": [{"id": e.id, "title": e.title, "graphs": sum(1 for b in e.blocks if isinstance(b, O.PlotSpec))} for e in self._entries()],
            "color_schemes": {k: v[0] for k, v in O.COLOR_PRESETS.items()},
            "font_families": O.FONT_FAMILIES,
        }

    def tool_list_analyses(self, args: dict[str, Any]) -> dict[str, Any]:
        q = str(args.get("search", "")).strip().lower()
        cat_filter = str(args.get("category", "")).strip().lower()
        groups = (
            ("Basic Statistics", A.BASIC),
            ("Regression", A.REGR),
            ("ANOVA", A.ANOVA),
            ("DOE (Factorial)", A.DOE),
            ("Multivariate", A.MULTIVAR),
            ("Reliability / Survival", A.RELIAB),
            ("Nonparametrics", A.NONPAR),
            ("Time Series", A.TSERIES),
            ("Graph", A.GRAPHS),
            ("Control Charts", A.CONTROL),
            ("Quality Tools & MSA", A.QUALITY),
            ("Power & Sample Size", [Kind.SampleSize]),
            ("Calc", [Kind.ColumnStats]),
        )
        items = []
        for cat, kinds in groups:
            if cat_filter and cat_filter not in cat.lower():
                continue
            for k in kinds:
                hay = f"{k.value} {k.title} {cat} {k.description}".lower()
                if q and q not in hay:
                    continue
                p0 = Params.new(k)
                sl = [
                    {"slot": s.which, "label": s.label, "multi": s.multi, "numeric": s.numeric}
                    for s in kind_slots(k, p0)
                ]
                entry = {"kind": k.value, "title": k.title, "category": cat, "slots": sl}
                if k.variants:
                    entry["variants"] = [{"index": vi, "name": vn} for vi, (vn, _) in enumerate(k.variants)]
                items.append(entry)
        return {"count": len(items), "analyses": items}

    def tool_load_data(self, args: dict[str, Any]) -> dict[str, Any]:
        proj = self._proj()
        if self.is_gui:
            self.win.push_history()
        replace = bool(args.get("replace_empty", True))
        if replace and len(proj.sheets) == 1 and proj.sheets[0].used_rows() == 0:
            proj.sheets.clear()

        added: list[Worksheet] = []
        source = args.get("source") or args.get("file_path") or ""
        if str(source).lower() == "sample" or args.get("load_sample"):
            added = sample_data()
        elif args.get("columns") and isinstance(args["columns"], dict):
            sname = str(args.get("sheet_name") or "AI Data")
            cols_spec = []
            for cname, vals in args["columns"].items():
                vlist = list(vals)
                non_null = [v for v in vlist if v is not None and not is_missing_token(str(v))]
                is_num = bool(non_null) and all(isinstance(v, (int, float)) or parse_number(str(v)) is not None for v in non_null)
                if is_num:
                    parsed = [None if (v is None or is_missing_token(str(v))) else (float(v) if isinstance(v, (int, float)) else parse_number(str(v))) for v in vlist]
                    cols_spec.append((str(cname), True, parsed))
                else:
                    cols_spec.append((str(cname), False, ["" if v is None else str(v) for v in vlist]))
            added = [Worksheet.from_columns(sname, cols_spec)]
        elif args.get("csv_text"):
            txt = str(args["csv_text"])
            sname = str(args.get("sheet_name") or "Imported")
            added = [parse_delimited(txt, sname, sniff_delimiter(txt, "inline.csv"))]
        elif source:
            p = Path(str(source)).expanduser().resolve()
            if not p.exists():
                raise ValueError(f"File does not exist: {p}")
            ext = p.suffix.lower()
            if ext == ".otp":
                loaded = Project.from_json(p.read_text(encoding="utf-8"))
                added = loaded.sheets
            elif ext == ".xlsx":
                added = parse_excel(str(p))
            else:
                txt = p.read_text(encoding="utf-8-sig")
                added = [parse_delimited(txt, args.get("sheet_name") or p.stem, sniff_delimiter(txt, str(p)))]
        else:
            raise ValueError("Provide 'source' ('sample' or file path), 'columns' dict, or 'csv_text'.")

        first_idx = len(proj.sheets)
        proj.sheets.extend(added)
        if self.is_gui:
            self.win.sheet = first_idx
            self._sync_gui_sheet(f"AI loaded {len(added)} worksheet(s)")
        else:
            self.sheet_idx = first_idx

        return {
            "loaded_worksheets": [
                {
                    "name": w.name,
                    "rows": w.used_rows(),
                    "columns": [f"{'C' + str(i + 1) if c.numeric else 'C' + str(i + 1) + '-T'}: {c.name}" for i, c in enumerate(w.cols)],
                }
                for w in added
            ],
            "active_sheet": proj.sheets[self._active_sheet_index()].name,
        }

    def tool_get_worksheet(self, args: dict[str, Any]) -> dict[str, Any]:
        ws = self._select_ws(args.get("sheet"))
        offset = max(0, int(args.get("offset", 0)))
        limit = max(0, min(500, int(args.get("limit", 25))))
        used = ws.used_rows()
        col_summaries = []
        for i, c in enumerate(ws.cols):
            info: dict[str, Any] = {
                "index": i,
                "tag": f"C{i + 1}" if c.numeric else f"C{i + 1}-T",
                "name": c.name,
                "type": "numeric" if c.numeric else "text",
                "n_used": c.used_len(),
            }
            if c.numeric:
                nums = ws.nums(i)
                if nums:
                    info["mean"] = fmt_num(S.mean(nums))
                    info["stdev"] = fmt_num(S.sd(nums)) if len(nums) > 1 else "*"
                    info["min"] = fmt_num(min(nums))
                    info["max"] = fmt_num(max(nums))
            col_summaries.append(info)
        rows_preview = []
        end = min(used, offset + limit)
        for r in range(offset, end):
            rows_preview.append([c.display(r) for c in ws.cols])
        return {
            "sheet": ws.name,
            "total_rows": used,
            "columns": col_summaries,
            "preview_offset": offset,
            "preview_rows": rows_preview,
        }

    def tool_edit_worksheet(self, args: dict[str, Any]) -> dict[str, Any]:
        op = str(args.get("operation", "formula")).strip().lower()
        proj = self._proj()
        if self.is_gui:
            self.win.push_history()

        if op == "create_doe":
            factors_in = args.get("factors") or [
                {"name": "Temp", "low": -1, "high": 1},
                {"name": "Pressure", "low": -1, "high": 1},
                {"name": "Time", "low": -1, "high": 1},
            ]
            f_tuples = [(str(f["name"]), float(f.get("low", -1)), float(f.get("high", 1))) for f in factors_in]
            reps = max(1, int(args.get("replicates", 1)))
            center = max(0, int(args.get("center_points", 0)))
            randomize = bool(args.get("randomize", False))
            sname = str(args.get("sheet_name") or f"DOE 2^{len(f_tuples)} Factorial")
            new_ws = make_factorial_2level(f_tuples, replicates=reps, center_pts=center, randomize=randomize, name=sname)
            proj.sheets.append(new_ws)
            idx = len(proj.sheets) - 1
            if self.is_gui:
                self.win.sheet = idx
            else:
                self.sheet_idx = idx
            self._sync_gui_sheet(f"Created {sname} factorial design")
            return {"created_sheet": new_ws.name, "rows": new_ws.used_rows(), "columns": [c.name for c in new_ws.cols]}

        ws = self._select_ws(args.get("sheet"))
        if op == "formula":
            target = str(args.get("target_column") or "Result").strip()
            expr = str(args.get("expression") or "").strip()
            if not expr:
                raise ValueError("'expression' is required for operation='formula'.")
            vals = calc.eval_column(expr, ws)
            ws.set_column(target, True, vals)
            self._sync_gui_sheet(f"Computed {target} = {expr}")
            return {"sheet": ws.name, "updated_column": target, "rows": ws.used_rows()}

        if op == "set_columns":
            cols = args.get("columns") or {}
            for cname, vlist in cols.items():
                vals = list(vlist)
                non_null = [v for v in vals if v is not None and not is_missing_token(str(v))]
                is_num = bool(non_null) and all(isinstance(v, (int, float)) or parse_number(str(v)) is not None for v in non_null)
                if is_num:
                    ws.set_column(str(cname), True, [None if (v is None or is_missing_token(str(v))) else float(v) for v in vals])
                else:
                    ws.set_column(str(cname), False, ["" if v is None else str(v) for v in vals])
            self._sync_gui_sheet(f"Updated {len(cols)} column(s)")
            return {"sheet": ws.name, "columns": [c.name for c in ws.cols], "rows": ws.used_rows()}

        if op == "subset":
            cond = str(args.get("condition") or "").strip()
            mask = calc.eval_column(cond, ws)
            n = ws.used_rows()
            keep = [r for r in range(n) if r < len(mask) and mask[r] is not None and mask[r] != 0.0]
            cols_out = [(c.name, c.numeric, [c.values[r] if r < len(c.values) else (None if c.numeric else "") for r in keep]) for c in ws.cols]
            sub_ws = Worksheet.from_columns(str(args.get("sheet_name") or f"{ws.name} (Subset)"), cols_out)
            proj.sheets.append(sub_ws)
            idx = len(proj.sheets) - 1
            if self.is_gui:
                self.win.sheet = idx
            else:
                self.sheet_idx = idx
            self._sync_gui_sheet(f"Subset created ({len(keep)} rows)")
            return {"created_sheet": sub_ws.name, "kept_rows": len(keep)}

        if op == "sort":
            ci = _resolve_col(ws, args.get("by_column", 0))
            ws.sort_by(ci, bool(args.get("descending", False)))
            self._sync_gui_sheet(f"Sorted {ws.name} by {ws.cols[ci].name}")
            return {"sheet": ws.name, "sorted_by": ws.cols[ci].name}

        if op == "export":
            out_path = Path(str(args["output_path"])).expanduser().resolve()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            if out_path.suffix.lower() == ".xlsx":
                to_excel(ws, str(out_path))
            elif out_path.suffix.lower() == ".otp":
                out_path.write_text(proj.to_json(), encoding="utf-8")
            else:
                out_path.write_text(to_csv(ws), encoding="utf-8")
            return {"exported_path": str(out_path)}

        raise ValueError(f"Unsupported worksheet operation '{op}'. Expected: formula, set_columns, create_doe, subset, sort, export.")

    def tool_run_analysis(self, args: dict[str, Any]) -> dict[str, Any]:
        kind_str = str(args.get("kind") or "").strip()
        try:
            kind = Kind(kind_str)
        except ValueError:
            matches = [k for k in Kind if k.value.lower() == kind_str.lower() or k.title.lower() == kind_str.lower()]
            if not matches:
                raise ValueError(f"Unknown analysis kind '{kind_str}'. Call opentab_list_analyses to see all 52 valid kinds.")
            kind = matches[0]

        ws = self._select_ws(args.get("sheet"))
        p = Params.new(kind)

        # Scalar options before resolving slots (since stacked/flag1/variant can affect slot layout)
        for attr in ("variant", "bins", "subgroup", "degree", "window", "lags", "dist", "ss_mode"):
            if attr in args and args[attr] is not None:
                setattr(p, attr, int(args[attr]))
        for attr in ("conf", "mu0", "alpha", "events1", "trials1", "events2", "trials2", "p0", "effect", "sigma", "power", "nsample"):
            if attr in args and args[attr] is not None:
                setattr(p, attr, float(args[attr]))
        for attr in ("equal_var", "stacked", "flag1", "flag2", "overlay", "bars_fn"):
            if attr in args and args[attr] is not None:
                setattr(p, attr, bool(args[attr]))
        for attr in ("alt", "lsl", "usl", "target", "comparison", "stat", "tolerance"):
            if attr in args and args[attr] is not None:
                setattr(p, attr, str(args[attr]))

        # Column slots + friendly aliases
        a_in = args.get("a") if "a" in args else (args.get("variables") or args.get("y") or args.get("response") or args.get("columns"))
        b_in = args.get("b") if "b" in args else (args.get("x") or args.get("predictors") or args.get("factors") or args.get("sample2"))
        c_in = args.get("c") if "c" in args else (args.get("group") or args.get("factor") or args.get("part") or args.get("by"))
        d_in = args.get("d") if "d" in args else (args.get("factor2") or args.get("operator"))

        if a_in is not None:
            p.a = _resolve_col_list(ws, a_in)
        if b_in is not None:
            p.b = _resolve_col_list(ws, b_in)
        if c_in is not None and c_in != "":
            p.c = _resolve_col(ws, c_in)
        if d_in is not None and d_in != "":
            p.d = _resolve_col(ws, d_in)

        blocks = A.run(kind, ws, p)

        # Apply optional GraphStyle customization to all PlotSpec blocks immediately
        plot_specs = [b for b in blocks if isinstance(b, O.PlotSpec)]
        for sp in plot_specs:
            _apply_style_args(sp, args)

        # Record in live GUI Session or headless entries
        if self.is_gui:
            self.win.add_output(kind.title, blocks)
            entry = self.win.session.entries[-1]
            self.win.notify(f"AI ran {kind.title}")
        else:
            entry = O.OutputEntry(self.next_id, kind.title, f"Worksheet: {ws.name}", blocks)
            self.next_id += 1
            self.entries.append(entry)

        # Export native graphs to disk (no browser needed!)
        pal = self._palette(args.get("theme"))
        fmt = str(args.get("graph_format") or "png").lower().lstrip(".")
        if fmt not in ("png", "svg", "pdf"):
            fmt = "png"

        saved_graphs: list[dict[str, Any]] = []
        save_graphs = bool(args.get("save_graphs", True))
        if plot_specs and (save_graphs or args.get("output_dir") or args.get("graph_path")):
            cfg = load_ai_settings()
            out_dir = Path(str(args.get("output_dir") or cfg.get("export_dir") or default_export_dir())).expanduser().resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            explicit_path = Path(str(args["graph_path"])).expanduser().resolve() if args.get("graph_path") else None
            for gi, sp in enumerate(plot_specs):
                if explicit_path and len(plot_specs) == 1:
                    explicit_path.parent.mkdir(parents=True, exist_ok=True)
                    gpath = explicit_path
                else:
                    slug = _safe_slug(f"{entry.id:02d}_{kind.value}_{gi + 1}_{sp.title}")
                    gpath = out_dir / f"{slug}.{fmt}"
                plotting.export(sp, str(gpath), pal)
                saved_graphs.append({"graph_index": gi, "title": sp.title, "path": str(gpath), "format": gpath.suffix.lstrip(".")})

        # Compact, token-efficient structured output
        stats_out = {k: v for b in blocks if isinstance(b, O.Stats) for k, v in b.items}
        tables_out = [{"headers": b.headers, "rows": b.rows} for b in blocks if isinstance(b, O.Table)]
        notes_out = [b.text for b in blocks if isinstance(b, (O.Text, O.Note))]

        res: dict[str, Any] = {
            "entry_id": entry.id,
            "kind": kind.value,
            "title": kind.title,
            "worksheet": ws.name,
            "mode": "live_gui" if self.is_gui else "headless",
            "stats": stats_out,
            "tables": tables_out,
            "notes": notes_out,
            "graphs": saved_graphs,
        }

        if args.get("return_base64_png") and plot_specs:
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from matplotlib.figure import Figure

            images_b64 = []
            for sp in plot_specs:
                fig = Figure(figsize=(7.5, max(3.4, sp.height / 76)), dpi=150)
                FigureCanvasAgg(fig)
                plotting.render(sp, fig, pal)
                buf = io.BytesIO()
                bg = sp.style.bg_color if (sp.style and sp.style.bg_color) else pal.card
                fig.savefig(buf, format="png", dpi=150, facecolor=bg, bbox_inches="tight")
                images_b64.append({"title": sp.title, "mimeType": "image/png", "data": base64.b64encode(buf.getvalue()).decode("ascii")})
            res["_mcp_images"] = images_b64

        return res

    def tool_style_or_export_graph(self, args: dict[str, Any]) -> dict[str, Any]:
        entries = self._entries()
        if not entries:
            raise ValueError("Session has no output entries yet. Run opentab_run_analysis first.")

        # Optional full HTML report export
        if args.get("export_html_path"):
            hpath = Path(str(args["export_html_path"])).expanduser().resolve()
            hpath.parent.mkdir(parents=True, exist_ok=True)
            pal = self._palette(args.get("theme"))
            hpath.write_text(plotting.entries_to_html(entries, pal), encoding="utf-8")
            return {"exported_html_report": str(hpath), "entry_count": len(entries)}

        eid = args.get("entry_id")
        entry = next((e for e in entries if e.id == int(eid)), entries[-1]) if eid is not None else entries[-1]
        plots = [b for b in entry.blocks if isinstance(b, O.PlotSpec)]
        if not plots:
            raise ValueError(f"Entry #{entry.id} ({entry.title}) contains no graphs.")

        g_idx = args.get("graph_index")
        targets = [plots[int(g_idx)]] if g_idx is not None else plots
        for sp in targets:
            _apply_style_args(sp, args)

        if self.is_gui:
            for card in self.win.session.cards:
                if card.entry.id == entry.id:
                    for cv in card.plot_canvases:
                        cv.refresh_plot()
            self.win.notify(f"AI restyled graph(s) in #{entry.id} {entry.title}")

        pal = self._palette(args.get("theme"))
        fmt = str(args.get("graph_format") or "png").lower().lstrip(".")
        cfg = load_ai_settings()
        out_dir = Path(str(args.get("output_dir") or cfg.get("export_dir") or default_export_dir())).expanduser().resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        exported = []
        for idx, sp in enumerate(targets):
            if args.get("output_path") and len(targets) == 1:
                gpath = Path(str(args["output_path"])).expanduser().resolve()
                gpath.parent.mkdir(parents=True, exist_ok=True)
            else:
                slug = _safe_slug(f"{entry.id:02d}_styled_{idx + 1}_{sp.title}")
                gpath = out_dir / f"{slug}.{fmt}"
            plotting.export(sp, str(gpath), pal)
            exported.append({"title": sp.title, "path": str(gpath)})

        return {"entry_id": entry.id, "updated_graphs": exported}

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments or {}
        dispatch = {
            "opentab_status": self.tool_status,
            "opentab_list_analyses": self.tool_list_analyses,
            "opentab_load_data": self.tool_load_data,
            "opentab_get_worksheet": self.tool_get_worksheet,
            "opentab_edit_worksheet": self.tool_edit_worksheet,
            "opentab_run_analysis": self.tool_run_analysis,
            "opentab_style_or_export_graph": self.tool_style_or_export_graph,
        }
        fn = dispatch.get(name)
        if fn is None:
            raise ValueError(f"Unknown tool '{name}'. Available tools: {', '.join(dispatch)}")
        return fn(args)


# ============================================================================== MCP Tool Schemas
MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "opentab_status",
        "description": "Get OpenTab workspace status (live_gui vs headless mode), worksheets, columns, session outputs, and supported graph color schemes & fonts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "opentab_list_analyses",
        "description": "List all 52 Minitab-style statistical analyses, SPC control charts, Capability Sixpack, Gage R&R, DOE, PCA, Weibull, and graphs with their column slots.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string", "description": "Optional keyword filter (e.g. 'anova', 'capability', 'spc', 'weibull', 'scatter')."},
                "category": {"type": "string", "description": "Optional category filter (e.g. 'Quality', 'Control Charts', 'Graph', 'Regression')."},
            },
        },
    },
    {
        "name": "opentab_load_data",
        "description": "Load data into OpenTab from a CSV/TSV/Excel (.xlsx)/OpenTab (.otp) file, built-in 'sample' datasets, inline columns dict, or raw csv_text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "File path (.csv, .tsv, .xlsx, .otp) or 'sample' to load Manufacturing/Defects/MSA datasets."},
                "sheet_name": {"type": "string", "description": "Optional worksheet name when creating from inline columns or CSV."},
                "columns": {"type": "object", "description": "Inline dict mapping column names to arrays of numbers or strings, e.g. {'Diameter': [10.1, 9.9], 'Machine': ['A', 'B']}."},
                "csv_text": {"type": "string", "description": "Raw CSV/TSV text with header row."},
                "replace_empty": {"type": "boolean", "description": "Replace initial blank worksheet if empty (default true)."},
            },
        },
    },
    {
        "name": "opentab_get_worksheet",
        "description": "Inspect a worksheet's column names, types, summary statistics (N, Mean, StDev, Min, Max), and a compact slice of rows.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sheet": {"type": "string", "description": "Worksheet name or index (defaults to active worksheet)."},
                "offset": {"type": "integer", "description": "Starting row index (default 0)."},
                "limit": {"type": "integer", "description": "Max rows to preview (default 25, max 500)."},
            },
        },
    },
    {
        "name": "opentab_edit_worksheet",
        "description": "Manipulate worksheet data: evaluate Minitab calculator formula, set columns, generate 2^k factorial DOE design, subset rows, sort, or export (.csv/.xlsx/.otp).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "enum": ["formula", "set_columns", "create_doe", "subset", "sort", "export"]},
                "sheet": {"type": "string", "description": "Target worksheet name or index."},
                "target_column": {"type": "string", "description": "Column name to store formula result."},
                "expression": {"type": "string", "description": "Calculator formula, e.g. 'Weight / Hours' or 'zscore(Diameter)'."},
                "columns": {"type": "object", "description": "Columns dict for operation='set_columns'."},
                "factors": {"type": "array", "description": "List of {'name', 'low', 'high'} dicts for operation='create_doe'."},
                "replicates": {"type": "integer"},
                "center_points": {"type": "integer"},
                "condition": {"type": "string", "description": "Row filter formula for operation='subset', e.g. 'Diameter > 10.0'."},
                "by_column": {"type": "string", "description": "Column name/tag for operation='sort'."},
                "descending": {"type": "boolean"},
                "output_path": {"type": "string", "description": "File path (.csv, .xlsx, .otp) for operation='export'."},
            },
            "required": ["operation"],
        },
    },
    {
        "name": "opentab_run_analysis",
        "description": (
            "Run any of OpenTab's 52 Minitab statistical analyses or graphs and natively render publication-ready PNG/SVG/PDF charts "
            "(and push live editable cards to the OpenTab Desktop UI when Live Bridge is active) without using a browser."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "description": "Analysis or Graph ID (e.g. 'Descriptive', 'TwoSampleT', 'OneWayAnova', 'Regression', 'IMR', 'XbarR', 'CapabilitySixpack', 'GageRR', 'FactorialAnova', 'PCA', 'WeibullAnalysis', 'Scatter', 'Histogram', 'Boxplot', 'Pareto')."},
                "sheet": {"type": "string", "description": "Worksheet name or index (defaults to active worksheet)."},
                "a": {"description": "Primary column(s) by name or C1 tag (e.g. 'Diameter' or ['Diameter', 'Weight'])."},
                "b": {"description": "Secondary/X/Predictor column(s) by name or tag (e.g. ['Hours'] for Regression/Scatter)."},
                "c": {"type": "string", "description": "Grouping / Factor 1 / Part column name or tag (e.g. 'Machine' or 'Part')."},
                "d": {"type": "string", "description": "Factor 2 / Operator column name or tag (e.g. 'Operator' for GageRR / TwoWayAnova)."},
                "variant": {"type": "integer", "description": "Graph variant index (e.g. Scatter: 0=Simple, 1=Groups, 2=Regression, 3=Regression+Groups; Histogram: 1=With Fit)."},
                "lsl": {"type": "string", "description": "Lower specification limit (for Capability / CapabilitySixpack)."},
                "usl": {"type": "string", "description": "Upper specification limit (for Capability / CapabilitySixpack)."},
                "target": {"type": "string", "description": "Process target (optional)."},
                "tolerance": {"type": "string", "description": "Process tolerance USL-LSL (optional, for GageRR %Tolerance)."},
                "subgroup": {"type": "integer", "description": "Subgroup size (for XbarR, XbarS, Capability, CapabilitySixpack, PChart, NPChart)."},
                "conf": {"type": "number", "description": "Confidence level in percent (default 95.0)."},
                "mu0": {"type": "number", "description": "Hypothesized mean/median (for OneSampleT, OneSampleZ, Wilcoxon)."},
                "alt": {"type": "string", "enum": ["two", "less", "greater"]},
                "stacked": {"type": "boolean", "description": "True if 2-sample data are stacked in column 'a' with group column 'c'."},
                "degree": {"type": "integer", "description": "Polynomial degree (1, 2, or 3) for FittedLine."},
                "color_scheme": {"type": "string", "enum": ["theme", "minitab", "vibrant", "ocean", "sunset", "emerald", "pastel", "mono"], "description": "Built-in graph color palette."},
                "custom_colors": {"type": "array", "items": {"type": "string"}, "description": "Optional list of custom hex colors ['#0054a6', '#e04e39', ...] overriding series colors."},
                "font_family": {"type": "string", "description": "Graph font family (e.g. 'DejaVu Sans', 'DejaVu Serif', 'Inter', 'Arial')."},
                "title": {"type": "string", "description": "Optional custom graph title override."},
                "subtitle": {"type": "string", "description": "Optional graph subtitle."},
                "xlabel": {"type": "string"},
                "ylabel": {"type": "string"},
                "theme": {"type": "string", "enum": ["light", "dark"], "description": "Render exported graph in 'light' (publication white) or 'dark' palette."},
                "graph_format": {"type": "string", "enum": ["png", "svg", "pdf"], "description": "Export file format (default 'png')."},
                "output_dir": {"type": "string", "description": "Directory to save rendered graph files."},
                "graph_path": {"type": "string", "description": "Exact output file path when rendering a single graph."},
                "return_base64_png": {"type": "boolean", "description": "If true, also attach rendered PNG image blocks directly in the MCP tool response."},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "opentab_style_or_export_graph",
        "description": "Restyle an existing Session graph (palette, custom hex colors, font family, title, subtitle, axis labels, gridlines) or export a full self-contained HTML report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "entry_id": {"type": "integer", "description": "Session output entry ID (defaults to latest entry)."},
                "graph_index": {"type": "integer", "description": "0-based graph index within the entry (omit to style all graphs in the entry)."},
                "color_scheme": {"type": "string", "enum": ["theme", "minitab", "vibrant", "ocean", "sunset", "emerald", "pastel", "mono"]},
                "custom_colors": {"type": "array", "items": {"type": "string"}},
                "bg_color": {"type": "string"},
                "plot_bg_color": {"type": "string"},
                "text_color": {"type": "string"},
                "font_family": {"type": "string"},
                "title": {"type": "string"},
                "subtitle": {"type": "string"},
                "xlabel": {"type": "string"},
                "ylabel": {"type": "string"},
                "title_size": {"type": "number"},
                "line_scale": {"type": "number"},
                "box_frame": {"type": "boolean"},
                "show_grid": {"type": "boolean"},
                "theme": {"type": "string", "enum": ["light", "dark"]},
                "graph_format": {"type": "string", "enum": ["png", "svg", "pdf"]},
                "output_path": {"type": "string"},
                "output_dir": {"type": "string"},
                "export_html_path": {"type": "string", "description": "If set, exports the entire Session with embedded vector SVG charts to an HTML report."},
            },
        },
    },
]


def _format_mcp_tool_result(raw: dict[str, Any]) -> dict[str, Any]:
    imgs = raw.pop("_mcp_images", None)
    content: list[dict[str, Any]] = [{"type": "text", "text": json.dumps(raw, ensure_ascii=False)}]
    if imgs:
        for im in imgs:
            content.append({"type": "image", "data": im["data"], "mimeType": im["mimeType"]})
    return {"content": content, "isError": False}


def handle_mcp_jsonrpc(msg: dict[str, Any], executor: Callable[[str, dict[str, Any]], dict[str, Any]]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return a response dict (or None for notifications)."""
    method = msg.get("method", "")
    req_id = msg.get("id")

    # Notifications have no id
    if req_id is None:
        return None

    def ok(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    def err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

    if method == "initialize":
        params = msg.get("params") or {}
        client_proto = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSION)
        proto = client_proto if client_proto in SUPPORTED_PROTOCOLS else MCP_PROTOCOL_VERSION
        return ok({
            "protocolVersion": proto,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
                "prompts": {"listChanged": False},
            },
            "serverInfo": {"name": "opentab", "version": __version__},
            "instructions": (
                "OpenTab is a native Minitab-style statistical workbench and graph engine. "
                "Use opentab_load_data / opentab_run_analysis to compute exact statistics and render PNG/SVG/PDF graphs "
                "(and update the live OpenTab desktop window if active) instead of writing custom browser/chart scripts."
            ),
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": MCP_TOOLS})
    if method == "resources/list":
        return ok({
            "resources": [
                {
                    "uri": "opentab://status",
                    "name": "OpenTab Workspace Status",
                    "description": "Current worksheets, columns, session outputs, and graph style presets.",
                    "mimeType": "application/json",
                }
            ]
        })
    if method == "resources/read":
        uri = (msg.get("params") or {}).get("uri", "opentab://status")
        st = executor("opentab_status", {})
        return ok({"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(st, indent=2)}]})
    if method == "prompts/list":
        return ok({"prompts": []})
    if method == "tools/call":
        params = msg.get("params") or {}
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        try:
            res = executor(tname, targs)
            return ok(_format_mcp_tool_result(res))
        except (AnalysisError, ValueError, calc.CalcError, KeyError, OSError) as exc:
            return ok({"content": [{"type": "text", "text": f"OpenTab error: {exc}"}], "isError": True})
        except Exception as exc:
            return ok({"content": [{"type": "text", "text": f"Unexpected OpenTab error: {type(exc).__name__}: {exc}"}], "isError": True})

    return err(-32601, f"Method not found: {method}")


# ============================================================================== Live Desktop Bridge (HTTP + Discovery)
def try_call_live_bridge(name: str, arguments: dict[str, Any] | None, timeout: float = 15.0) -> dict[str, Any] | None:
    """If a live OpenTab Desktop GUI bridge is running on localhost, execute the tool there; else return None."""
    bfile = bridge_file()
    if not bfile.exists():
        return None
    try:
        info = json.loads(bfile.read_text(encoding="utf-8"))
        host = info.get("host", "127.0.0.1")
        port = int(info["port"])
        token = str(info.get("token", ""))
    except Exception:
        return None

    payload = json.dumps({"name": name, "arguments": arguments or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"http://{host}:{port}/api/call",
        data=payload,
        headers={"Content-Type": "application/json", "X-OpenTab-Token": token},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if not body.get("ok"):
                raise ValueError(body.get("error", "Live bridge error"))
            return body["result"]
    except urllib.error.URLError:
        # Stale bridge file (e.g. previous process exited abnormally)
        return None


class DesktopBridgeServer:
    """Thread-safe localhost HTTP MCP + JSON bridge hosted inside the running OpenTab Desktop application."""

    def __init__(self, invoke_on_main_thread: Callable[[Callable[[], Any]], Any], on_log: Callable[[str], None] | None = None):
        self._invoke = invoke_on_main_thread
        self._on_log = on_log
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int = 0
        self.token: str = secrets.token_hex(16)
        self.call_count: int = 0
        self.logs: list[str] = []

    @property
    def running(self) -> bool:
        return self.httpd is not None

    def _record(self, text: str) -> None:
        ts = _dt.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {text}"
        self.logs.append(line)
        if len(self.logs) > 200:
            del self.logs[: len(self.logs) - 200]
        if self._on_log is not None:
            try:
                self._on_log(line)
            except Exception:
                pass

    def start(self, preferred_port: int = 8765, engine: OpenTabEngine | None = None) -> int:
        if self.httpd is not None:
            return self.port
        if engine is None:
            raise ValueError("OpenTabEngine instance is required")

        bridge = self

        def run_tool_main(name: str, args: dict[str, Any]) -> dict[str, Any]:
            bridge.call_count += 1
            detail = args.get("kind") or args.get("operation") or args.get("source") or ""
            bridge._record(f"{name}" + (f" ({detail})" if detail else ""))
            return bridge._invoke(lambda: engine.call_tool(name, args))

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *a: Any) -> None:
                return  # Keep stdout/stderr clean

            def _send_json(self, status: int, obj: Any) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path.startswith("/api/ping") or self.path == "/health":
                    self._send_json(200, {"ok": True, "app": "OpenTab", "version": __version__, "port": bridge.port})
                else:
                    self._send_json(404, {"ok": False, "error": "Not found"})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": f"Invalid JSON: {exc}"})
                    return

                # 1) Direct Streamable HTTP MCP endpoint (/mcp)
                if self.path.startswith("/mcp"):
                    if isinstance(body, list):
                        resps = [r for m in body if (r := handle_mcp_jsonrpc(m, run_tool_main)) is not None]
                        self._send_json(200, resps)
                    else:
                        resp = handle_mcp_jsonrpc(body, run_tool_main)
                        if resp is None:
                            self.send_response(202)
                            self.end_headers()
                        else:
                            self._send_json(200, resp)
                    return

                # 2) Local authenticated proxy endpoint (/api/call) used by `--mcp` stdio & `--cli`
                if self.path.startswith("/api/call"):
                    tok = self.headers.get("X-OpenTab-Token", "")
                    if tok != bridge.token:
                        self._send_json(403, {"ok": False, "error": "Invalid bridge token"})
                        return
                    try:
                        result = run_tool_main(str(body.get("name", "")), body.get("arguments") or {})
                        self._send_json(200, {"ok": True, "result": result})
                    except Exception as exc:
                        self._send_json(200, {"ok": False, "error": str(exc)})
                    return

                self._send_json(404, {"ok": False, "error": "Unknown endpoint"})

        last_err = None
        for candidate in range(preferred_port, preferred_port + 25):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", candidate), Handler)
                self.httpd = srv
                self.port = candidate
                break
            except OSError as exc:
                last_err = exc
        if self.httpd is None:
            raise RuntimeError(f"Could not bind localhost AI bridge near port {preferred_port}: {last_err}")

        info = {"host": "127.0.0.1", "port": self.port, "token": self.token, "pid": os.getpid()}
        bf = bridge_file()
        bf.write_text(json.dumps(info, indent=2), encoding="utf-8")
        try:
            os.chmod(bf, 0o600)
        except OSError:
            pass

        self.thread = threading.Thread(target=self.httpd.serve_forever, name="OpenTabMCPBridge", daemon=True)
        self.thread.start()
        self._record(f"Live AI / MCP Bridge started on http://127.0.0.1:{self.port}/mcp")
        return self.port

    def stop(self) -> None:
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
            self.httpd = None
        bf = bridge_file()
        if bf.exists():
            try:
                info = json.loads(bf.read_text(encoding="utf-8"))
                if info.get("pid") == os.getpid():
                    bf.unlink(missing_ok=True)
            except Exception:
                pass
        self._record("Live AI / MCP Bridge stopped")


# ============================================================================== Stdio MCP Server & One-Shot CLI
def _configure_headless_matplotlib() -> None:
    import matplotlib
    matplotlib.use("Agg", force=False)


def run_stdio_mcp_server(headless_only: bool = False) -> int:
    """Run a standard JSON-RPC 2.0 MCP server over stdin/stdout (supports both line-JSON and Content-Length framing)."""
    _configure_headless_matplotlib()
    local_engine = OpenTabEngine(win=None)

    def execute_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not headless_only:
            live = try_call_live_bridge(name, arguments)
            if live is not None:
                return live
        return local_engine.call_tool(name, arguments)

    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer

    def send_message(payload: Any, framed: bool) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if framed:
            header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
            stdout_buf.write(header + raw)
        else:
            stdout_buf.write(raw + b"\n")
        stdout_buf.flush()

    while True:
        line = stdin_buf.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue

        framed = False
        if stripped.lower().startswith(b"content-length:"):
            framed = True
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until blank line
            while True:
                hline = stdin_buf.readline()
                if not hline or hline in (b"\r\n", b"\n"):
                    break
            body_bytes = stdin_buf.read(length)
        else:
            body_bytes = stripped

        try:
            msg = json.loads(body_bytes.decode("utf-8"))
        except Exception as exc:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            send_message(err_resp, framed)
            continue

        if isinstance(msg, list):
            out_batch = [r for item in msg if (r := handle_mcp_jsonrpc(item, execute_tool)) is not None]
            if out_batch:
                send_message(out_batch, framed)
        else:
            resp = handle_mcp_jsonrpc(msg, execute_tool)
            if resp is not None:
                send_message(resp, framed)
    return 0


def run_cli(cli_args: list[str], headless_only: bool = False) -> int:
    """Token-saving one-shot CLI for Claude Code, Codex, and shell automation."""
    import argparse

    _configure_headless_matplotlib()
    ap = argparse.ArgumentParser(prog="opentab --cli", description="OpenTab AI / automation CLI")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    sub.add_parser("status", help="Show workspace status (queries Live GUI Bridge if active)")

    p_list = sub.add_parser("list-analyses", help="List all 52 analyses and graph kinds")
    p_list.add_argument("--search", default="", help="Filter keyword")
    p_list.add_argument("--category", default="", help="Filter category")

    p_cfg = sub.add_parser("configs", help="Print ready-to-paste MCP configs for Claude Code, Claude Desktop, and Codex")
    p_cfg.add_argument("--port", type=int, default=8765)

    p_call = sub.add_parser("call", help="Invoke any OpenTab MCP tool directly with JSON arguments")
    p_call.add_argument("--tool", required=True, help="MCP tool name (e.g. opentab_run_analysis)")
    p_call.add_argument("--args", default="{}", help="JSON object string of tool arguments")

    p_run = sub.add_parser("run", help="Load data, run a Minitab analysis/graph, and export native PNG/SVG/PDF charts in one shot")
    p_run.add_argument("--data", default="", help="File path (.csv/.tsv/.xlsx/.otp) or 'sample'")
    p_run.add_argument("--sheet", default="", help="Worksheet name or index")
    p_run.add_argument("--kind", required=True, help="Analysis kind (e.g. CapabilitySixpack, GageRR, IMR, Regression, Scatter)")
    p_run.add_argument("--a", default="", help="Primary column(s), comma-separated")
    p_run.add_argument("--b", default="", help="Secondary/X column(s), comma-separated")
    p_run.add_argument("--c", default="", help="Group / Factor 1 / Part column")
    p_run.add_argument("--d", default="", help="Factor 2 / Operator column")
    p_run.add_argument("--variant", type=int, default=None)
    p_run.add_argument("--lsl", default=None)
    p_run.add_argument("--usl", default=None)
    p_run.add_argument("--tolerance", default=None)
    p_run.add_argument("--subgroup", type=int, default=None)
    p_run.add_argument("--scheme", default=None, help="Color scheme: theme, minitab, vibrant, ocean, sunset, emerald, pastel, mono")
    p_run.add_argument("--font", default=None, help="Font family (e.g. 'DejaVu Sans', 'DejaVu Serif')")
    p_run.add_argument("--title", default=None)
    p_run.add_argument("--theme", choices=["light", "dark"], default="light")
    p_run.add_argument("--format", choices=["png", "svg", "pdf"], default="png")
    p_run.add_argument("--out", default="", help="Output directory for rendered graph files")

    ns = ap.parse_args(cli_args)

    if ns.subcmd == "configs":
        print(json.dumps(build_client_configs(ns.port), indent=2))
        return 0

    engine = OpenTabEngine(win=None)

    def dispatch(tname: str, targs: dict[str, Any]) -> dict[str, Any]:
        if not headless_only:
            live = try_call_live_bridge(tname, targs)
            if live is not None:
                return live
        return engine.call_tool(tname, targs)

    try:
        if ns.subcmd == "status":
            out = dispatch("opentab_status", {})
        elif ns.subcmd == "list-analyses":
            out = dispatch("opentab_list_analyses", {"search": ns.search, "category": ns.category})
        elif ns.subcmd == "call":
            out = dispatch(ns.tool, json.loads(ns.args))
        elif ns.subcmd == "run":
            if ns.data:
                dispatch("opentab_load_data", {"source": ns.data})
            run_args: dict[str, Any] = {
                "kind": ns.kind,
                "theme": ns.theme,
                "graph_format": ns.format,
            }
            if ns.sheet:
                run_args["sheet"] = ns.sheet
            if ns.a:
                run_args["a"] = [x.strip() for x in ns.a.split(",") if x.strip()]
            if ns.b:
                run_args["b"] = [x.strip() for x in ns.b.split(",") if x.strip()]
            if ns.c:
                run_args["c"] = ns.c
            if ns.d:
                run_args["d"] = ns.d
            for k_src, k_dst in (("variant", "variant"), ("lsl", "lsl"), ("usl", "usl"), ("tolerance", "tolerance"), ("subgroup", "subgroup"), ("scheme", "color_scheme"), ("font", "font_family"), ("title", "title"), ("out", "output_dir")):
                val = getattr(ns, k_src)
                if val is not None and val != "":
                    run_args[k_dst] = val
            out = dispatch("opentab_run_analysis", run_args)
        else:
            return 1
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
