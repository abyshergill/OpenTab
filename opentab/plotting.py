"""Render a PlotSpec onto a matplotlib Figure using the active palette + GraphStyle, plus SVG/HTML export."""
from __future__ import annotations

import html
import io
import math

from matplotlib.figure import Figure

from . import output as O
from .data import fmt_num
from .theme import Palette


def _clean(pts):
    return [
        (float(x), float(y))
        for x, y in pts
        if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)
    ]


_INSTALLED_FONTS: set[str] | None = None


def _installed_fonts() -> set[str]:
    global _INSTALLED_FONTS
    if _INSTALLED_FONTS is None:
        from matplotlib import font_manager
        _INSTALLED_FONTS = {f.name for f in font_manager.fontManager.ttflist}
    return _INSTALLED_FONTS


def _srgb_chan(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) >= 6:
        r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0
        return 0.2126 * _srgb_chan(r) + 0.7152 * _srgb_chan(g) + 0.0722 * _srgb_chan(b)
    return 0.5


def _contrast_text_for_hex(hex_color: str) -> str:
    return "#141824" if _luminance(hex_color) > 0.56 else "#ffffff"


def _resolve_colors(spec: O.PlotSpec, pal: Palette) -> dict:
    """Merge active Dark/Light theme Palette with user's per-graph GraphStyle overrides."""
    st = spec.style or O.GraphStyle()
    bg = st.bg_color or pal.card
    plot_bg = st.plot_bg_color or bg
    bg_is_light = _luminance(bg) > 0.52

    if st.bg_color and not st.text_color:
        text = "#181d2e" if bg_is_light else "#e6eaf5"
        muted = "#5a637d" if bg_is_light else "#949eb8"
        border = "#d4dce9" if bg_is_light else "#303750"
    else:
        text = st.text_color or pal.text
        muted = st.text_color or pal.muted
        border = pal.border

    grid = st.grid_color or border
    preset_colors = O.COLOR_PRESETS.get(st.palette_name, ("", ()))[1]
    base_series = list(preset_colors) if preset_colors else list(pal.series)
    series_colors = [st.custom_colors.get(i, base_series[i % len(base_series)]) for i in range(max(len(base_series), 12))]

    accent = st.accent_color or (series_colors[0] if st.palette_name != "theme" else pal.accent)
    danger = st.danger_color or pal.danger

    def tone(t) -> str:
        if isinstance(t, str) and t.startswith("#"):
            return t
        if isinstance(t, tuple):
            idx = int(t[1])
            if idx in st.custom_colors:
                return st.custom_colors[idx]
            return series_colors[idx % len(series_colors)]
        return {
            "danger": danger,
            "warn": pal.warn,
            "good": pal.good,
            "muted": muted,
            "accent": accent,
        }.get(t, accent)

    return {
        "bg": bg,
        "plot_bg": plot_bg,
        "text": text,
        "muted": muted,
        "border": border,
        "grid": grid,
        "series": series_colors,
        "tone": tone,
    }


def _font_list(st: O.GraphStyle) -> list[str]:
    fam = (st.font_family or "DejaVu Sans").strip()
    avail = _installed_fonts()
    generic = {"sans-serif", "serif", "monospace", "cursive", "fantasy"}
    out = []
    if fam in avail or fam.lower() in generic:
        out.append(fam)
    elif "mono" in fam.lower() or "consolas" in fam.lower():
        out.append("DejaVu Sans Mono")
    elif "serif" in fam.lower() or fam.lower() in ("georgia", "times new roman", "times"):
        out.append("DejaVu Serif")
    if "DejaVu Sans" not in out:
        out.append("DejaVu Sans")
    return out


def used_series_indices(spec: O.PlotSpec) -> list[int]:
    """Return sorted list of distinct series indices used in a PlotSpec (for per-series color pickers)."""
    if spec.pie is not None:
        return list(range(min(len([1 for _, v in spec.pie if v > 0]), 8)))
    found = set()
    for it in spec.items:
        t = getattr(it, "tone", None)
        if isinstance(t, tuple) and len(t) == 2 and t[0] == "series":
            found.add(int(t[1]))
    return sorted(found) if found else [0]


def render(spec: O.PlotSpec, fig: Figure, pal: Palette) -> None:
    st = spec.style or O.GraphStyle()
    cols = _resolve_colors(spec, pal)
    fonts = _font_list(st)
    tone = cols["tone"]

    fig.clear()
    fig.set_facecolor(cols["bg"])
    ax = fig.add_subplot(111)
    ax.set_facecolor(cols["plot_bg"])

    # Spines polish
    for name, s in ax.spines.items():
        s.set_color(cols["border"])
        s.set_linewidth(0.85)
        if st.spine_style == "clean" and name in ("top", "right"):
            s.set_visible(False)
        else:
            s.set_visible(True)

    ax.tick_params(colors=cols["muted"], labelsize=st.tick_size)

    title_weight = "bold" if st.title_bold else "normal"
    title_style = "italic" if st.title_italic else "normal"
    title_pad = 18 if st.subtitle.strip() else 10
    ax.set_title(
        spec.title,
        color=cols["text"],
        fontsize=st.title_size,
        fontweight=title_weight,
        fontstyle=title_style,
        fontfamily=fonts,
        loc=st.title_align if st.title_align in ("left", "center", "right") else "left",
        pad=title_pad,
    )
    if st.subtitle.strip():
        hx = {"left": 0.0, "center": 0.5, "right": 1.0}.get(st.title_align, 0.0)
        ha = st.title_align if st.title_align in ("left", "center", "right") else "left"
        ax.text(
            hx, 1.02, st.subtitle.strip(), transform=ax.transAxes,
            ha=ha, va="bottom", color=cols["muted"],
            fontsize=max(st.title_size - 2.2, 8.0), fontfamily=fonts,
        )

    if spec.pie is not None:
        vals = [(l, v) for l, v in spec.pie if v > 0]
        if not vals:
            ax.text(
                0.5, 0.5, "No positive values to chart",
                ha="center", va="center", color=cols["muted"],
                fontfamily=fonts, transform=ax.transAxes,
            )
            ax.axis("off")
            return
        tot = sum(v for _, v in vals) or 1.0
        colors = [st.custom_colors.get(i, cols["series"][i % len(cols["series"])]) for i in range(len(vals))]
        wedges, _ = ax.pie(
            [v for _, v in vals], colors=colors, startangle=90, counterclock=False,
            wedgeprops=dict(edgecolor=cols["bg"], linewidth=2.0, width=0.62, alpha=st.bar_alpha),
        )
        for w, (l, v), col in zip(wedges, vals, colors):
            ang = math.radians((w.theta1 + w.theta2) / 2)
            if v / tot >= 0.045:
                ax.text(
                    0.69 * math.cos(ang), 0.69 * math.sin(ang), f"{100 * v / tot:.0f}%",
                    ha="center", va="center", color=_contrast_text_for_hex(col),
                    fontsize=st.tick_size, fontweight="bold", fontfamily=fonts,
                )
        ncol = 2 if len(vals) > 9 else 1
        if st.legend_pos != "none":
            leg = ax.legend(
                wedges, [f"{l}  ({fmt_num(v)})" for l, v in vals],
                loc="center left", bbox_to_anchor=(1.0, 0.5),
                frameon=False, prop={"family": fonts, "size": st.tick_size}, ncol=ncol,
            )
            for t in leg.get_texts():
                t.set_color(cols["text"])
        ax.set_aspect("equal")
        fig.subplots_adjust(left=0.03, right=0.58 if ncol == 1 else 0.50, top=0.86, bottom=0.05)
        return

    # Grid styling
    if st.grid_style != "none":
        ls = {"dashed": "--", "dotted": ":", "solid": "-"}.get(st.grid_style, "--")
        alpha = 0.55 if st.grid_style in ("dashed", "dotted") else 0.45
        ax.grid(True, color=cols["grid"], linestyle=ls, linewidth=0.65, alpha=alpha)
    else:
        ax.grid(False)
    ax.set_axisbelow(True)

    lbl_weight = "bold" if st.label_bold else "normal"
    lbl_style = "italic" if st.label_italic else "normal"
    ax.set_xlabel(
        spec.x_label, color=cols["muted"], fontsize=st.label_size,
        fontweight=lbl_weight, fontstyle=lbl_style, fontfamily=fonts,
    )
    ax.set_ylabel(
        spec.y_label, color=cols["muted"], fontsize=st.label_size,
        fontweight=lbl_weight, fontstyle=lbl_style, fontfamily=fonts,
    )

    labelled = set()
    text_ys: list[float] = []
    lw_scale = max(0.3, float(st.line_scale))
    mk_scale = max(0.3, float(st.marker_scale))
    bar_alpha = max(0.15, min(1.0, float(st.bar_alpha)))

    def lab(name):
        if not name or name in labelled:
            return "_nolegend_"
        labelled.add(name)
        return name

    for it in spec.items:
        if isinstance(it, O.Band):
            ax.fill_between(it.xs, it.lo, it.hi, color=tone(it.tone), alpha=0.18, linewidth=0, label=lab(it.name))

    items = spec.items
    if spec.show_mean and spec.box_mean is not None:
        items = [*items, spec.box_mean]
    for it in items:
        if isinstance(it, O.Bars):
            c = tone(it.tone)
            ax.bar(
                [b[0] for b in it.bars], [b[1] for b in it.bars], width=[b[2] for b in it.bars],
                color=c, alpha=bar_alpha, edgecolor=c, linewidth=0.85,
                label=lab(it.name) if spec.legend else "_nolegend_",
            )
        elif isinstance(it, O.HBars):
            c = tone(it.tone)
            ax.barh(
                [b[0] for b in it.bars], [b[1] for b in it.bars], height=[b[2] for b in it.bars],
                color=c, alpha=bar_alpha, edgecolor=c, linewidth=0.85,
                label=lab(it.name) if spec.legend else "_nolegend_",
            )
        elif isinstance(it, O.StackBars):
            c = tone(it.tone)
            ax.bar(
                [b[0] for b in it.bars], [b[2] - b[1] for b in it.bars], bottom=[b[1] for b in it.bars],
                width=[b[3] for b in it.bars], color=c, alpha=bar_alpha, edgecolor=cols["plot_bg"],
                linewidth=0.85, label=lab(it.name),
            )
        elif isinstance(it, O.Boxes):
            c = tone(it.tone)
            for x, (lo, q1, med, q3, hi) in it.boxes:
                w = it.w
                ax.add_patch(_rect(x - w / 2, q1, w, q3 - q1, c, lab(it.name) if spec.legend else "_nolegend_", lw_scale))
                ax.plot([x - w / 2, x + w / 2], [med, med], color=c, linewidth=2.4 * lw_scale, solid_capstyle="butt")
                ax.plot([x, x], [q3, hi], color=c, linewidth=1.35 * lw_scale)
                ax.plot([x, x], [lo, q1], color=c, linewidth=1.35 * lw_scale)
                ax.plot([x - w / 4, x + w / 4], [hi, hi], color=c, linewidth=1.35 * lw_scale)
                ax.plot([x - w / 4, x + w / 4], [lo, lo], color=c, linewidth=1.35 * lw_scale)
        elif isinstance(it, O.Line):
            pts = _clean(it.pts)
            if pts:
                ax.plot(
                    [p[0] for p in pts], [p[1] for p in pts], color=tone(it.tone),
                    linewidth=it.width * 0.85 * lw_scale, linestyle="--" if it.dashed else "-",
                    solid_capstyle="round", label=lab(it.name),
                )
        elif isinstance(it, O.Points):
            pts = _clean(it.pts)
            if pts:
                ax.scatter(
                    [p[0] for p in pts], [p[1] for p in pts], s=(it.radius * 1.55 * mk_scale) ** 2,
                    color=tone(it.tone), edgecolors=cols["plot_bg"], linewidths=0.65, zorder=3, label=lab(it.name),
                )
        elif isinstance(it, O.HLine):
            if math.isfinite(it.y):
                ax.axhline(
                    it.y, color=tone(it.tone), linestyle="--" if it.dashed else "-",
                    linewidth=1.35 * lw_scale, label=lab(it.name),
                )
        elif isinstance(it, O.VLine):
            if math.isfinite(it.x):
                ax.axvline(
                    it.x, color=tone(it.tone), linestyle="--" if it.dashed else "-",
                    linewidth=1.45 * lw_scale, label=lab(it.name),
                )
        elif isinstance(it, O.TextItem):
            if math.isfinite(it.x) and math.isfinite(it.y):
                text_ys.append(float(it.y))
                ax.annotate(
                    it.text, (it.x, it.y), textcoords="offset points", xytext=(0, 6),
                    ha="center", color=tone(it.tone), fontsize=max(st.tick_size - 0.5, 7.0), fontfamily=fonts,
                )

    # Draw separately from statistical items so editing cannot remove built-in limits.
    line_kw = dict(color=tone(O.DANGER), linestyle="--", linewidth=1.25 * lw_scale,
                   zorder=3.5, label="_nolegend_")
    label_kw = dict(color=tone(O.DANGER), fontsize=st.tick_size, fontfamily=fonts,
                    textcoords="offset points", zorder=4,
                    bbox=dict(facecolor=cols["plot_bg"], edgecolor="none", alpha=.85, pad=.6))
    limit_values = []
    for center, width, value, name in spec.limit_strokes():
        if name == 'Upper Limit':
            color = '#ef4444' if pal.dark else '#d82930'
        elif name == 'Lower Limit':
            color = '#42ce84' if pal.dark else '#168344'
        else:
            color = '#c4a7ff' if pal.dark else '#7243ad'
        limit_values.append(value)
        style = dict(line_kw, color=color, label=lab(name), zorder=3.6)
        text = str(value).removesuffix(".0")
        kw = dict(label_kw, color=color)
        if center is not None:
            end = center + width / 2
            ax.plot([center - width / 2, end], [value, value], **style)
            ax.annotate(text, (end, value), xytext=(3, 0), ha="left", va="center", **kw)
        elif spec.limit_axis == "X":
            ax.axvline(value, **style)
            ax.annotate(text, (value, 1), xycoords=ax.get_xaxis_transform(),
                        xytext=(0, -3), ha="center", va="top", **kw)
        else:
            ax.axhline(value, **style)
            ax.annotate(text, (1, value), xycoords=ax.get_yaxis_transform(),
                        xytext=(-3, 0), ha="right", va="center", **kw)
    if not spec.x_ticks:
        for x in spec.ref_x:
            ax.axvline(x, **line_kw)
            ax.annotate(str(x).removesuffix(".0"), (x, 1), xycoords=ax.get_xaxis_transform(),
                        xytext=(0, -3), va="top", ha="center", **label_kw)
    if not spec.y_ticks:
        for y in spec.ref_y:
            ax.axhline(y, **line_kw)
            ax.annotate(str(y).removesuffix(".0"), (1, y), xycoords=ax.get_yaxis_transform(),
                        xytext=(-3, 0), va="center", ha="right", **label_kw)

    if spec.x_ticks:
        ax.set_xticks([t[0] for t in spec.x_ticks])
        labels = [t[1] for t in spec.x_ticks]
        rot = 30 if len(labels) > 6 or max((len(l) for l in labels), default=0) * len(labels) > 70 else 0
        ax.set_xticklabels(labels, rotation=rot, ha="right" if rot else "center", fontfamily=fonts, fontsize=st.tick_size)
        xs = [t[0] for t in spec.x_ticks]
        ax.set_xlim(min(xs) - 0.6, max(xs) + 0.6)
    else:
        for lbl in ax.get_xticklabels():
            lbl.set_fontfamily(fonts)

    if spec.y_ticks:
        ax.set_yticks([t[0] for t in spec.y_ticks])
        ax.set_yticklabels([t[1] for t in spec.y_ticks], fontfamily=fonts, fontsize=st.tick_size)
    else:
        for lbl in ax.get_yticklabels():
            lbl.set_fontfamily(fonts)

    # Add headroom when TextItem annotations sit near top of Y axis (e.g. Pareto 100%)
    if text_ys:
        ylo, yhi = ax.get_ylim()
        span = max(yhi - ylo, 1e-9)
        top_txt = max(text_ys)
        if top_txt > yhi - 0.10 * span:
            ax.set_ylim(ylo, top_txt + 0.13 * span)

    # Minitab Pareto secondary percentage Y-axis (0% - 100%)
    if spec.pareto_total and spec.pareto_total > 0:
        total = spec.pareto_total
        y_values = [*spec.ref_y, *limit_values]
        bottom = min(0.0, min(y_values, default=0.0) * 1.05)
        top = max(total * 1.12, max(y_values, default=0.0) * 1.05)
        ax.set_ylim(bottom, top)
        ax2 = ax.twinx()
        ax2.set_ylim(100 * bottom / total, 100 * top / total)
        ax2.set_yticks([0, 20, 40, 60, 80, 100])
        ax2.set_yticklabels(["0%", "20%", "40%", "60%", "80%", "100%"], fontfamily=fonts, fontsize=st.tick_size)
        ax2.tick_params(colors=cols["muted"], labelsize=st.tick_size)
        ax2.set_ylabel("Cumulative %", color=cols["muted"], fontsize=st.label_size, fontweight=lbl_weight, fontfamily=fonts)
        for name, s in ax2.spines.items():
            s.set_color(cols["border"])
            if st.spine_style == "clean" and name == "top":
                s.set_visible(False)
        ax2.grid(False)

    show_legend = (bool(limit_values) or spec.legend or st.legend_pos != "best") and st.legend_pos != "none" and bool(labelled)
    if show_legend:
        if st.legend_pos == "outside right":
            leg = ax.legend(
                prop={"family": fonts, "size": max(st.tick_size - 0.3, 7.5)},
                frameon=True, facecolor=cols["bg"], edgecolor=cols["border"],
                loc="center left", bbox_to_anchor=(1.02, 0.5),
            )
        else:
            loc = st.legend_pos if st.legend_pos in ("best", "upper right", "upper left", "lower right", "lower left") else "best"
            leg = ax.legend(
                prop={"family": fonts, "size": max(st.tick_size - 0.3, 7.5)},
                frameon=True, facecolor=cols["bg"], edgecolor=cols["border"], loc=loc,
            )
        for t in leg.get_texts():
            t.set_color(cols["text"])

    fig.tight_layout(pad=0.95)


def _rect(x, y, w, h, color, label, lw_scale=1.0):
    from matplotlib.patches import Rectangle
    fill = color + "52" if len(color) == 7 and color.startswith("#") else color
    return Rectangle((x, y), w, h, facecolor=fill, edgecolor=color, linewidth=1.35 * lw_scale, label=label, zorder=2)


def export(spec: O.PlotSpec, path: str, pal: Palette, width_in: float = 8.0) -> None:
    """Save a graph as SVG / PNG / PDF (chosen by file extension), preserving all custom colors & fonts."""
    fig = Figure(figsize=(width_in, max(spec.height, 260) / 340 * 4.6))
    render(spec, fig, pal)
    fig.savefig(path, facecolor=fig.get_facecolor(), dpi=180, bbox_inches="tight")


def spec_to_svg(spec: O.PlotSpec, pal: Palette, width_in: float = 7.4) -> str:
    """Render a PlotSpec directly to an inline SVG string for HTML session reports."""
    fig = Figure(figsize=(width_in, max(spec.height, 260) / 340 * 4.2))
    render(spec, fig, pal)
    buf = io.StringIO()
    fig.savefig(buf, format="svg", facecolor=fig.get_facecolor(), bbox_inches="tight")
    svg = buf.getvalue()
    idx = svg.find("<svg")
    return svg[idx:] if idx >= 0 else svg


def entries_to_html(entries: list[O.OutputEntry], pal: Palette, project_title: str = "OpenTab Session Report") -> str:
    """Export the Minitab Session Window as a self-contained HTML report with styled SVG charts."""
    esc = html.escape
    parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        f"<title>{esc(project_title)}</title>",
        f"""<style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
               background: {pal.bg}; color: {pal.text}; margin: 0; padding: 28px 36px; line-height: 1.5; }}
        .header {{ max-width: 1080px; margin: 0 auto 24px auto; display: flex; justify-content: space-between; align-items: baseline; border-bottom: 1px solid {pal.border}; padding-bottom: 12px; }}
        .card {{ max-width: 1080px; margin: 0 auto 20px auto; background: {pal.card}; border: 1px solid {pal.border}; border-radius: 12px; padding: 20px 24px; }}
        .card-title {{ font-size: 18px; font-weight: 700; margin: 0 0 2px 0; }}
        .card-sub {{ font-size: 12px; color: {pal.muted}; margin-bottom: 14px; }}
        h3 {{ font-size: 13.5px; color: {pal.accent}; margin: 16px 0 6px 0; }}
        .note {{ font-size: 12.5px; color: {pal.muted}; font-style: italic; margin: 6px 0; }}
        .stats {{ display: flex; flex-wrap: wrap; gap: 14px; background: {pal.card_alt}; border: 1px solid {pal.border}; border-radius: 8px; padding: 10px 14px; margin: 10px 0; }}
        .stat {{ min-width: 110px; }}
        .stat-k {{ font-size: 11px; color: {pal.muted}; }}
        .stat-v {{ font-size: 15px; font-weight: 700; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
        table {{ border-collapse: collapse; margin: 10px 0; font-size: 12.5px; width: auto; min-width: 340px; border: 1px solid {pal.border}; }}
        th {{ background: {pal.panel}; color: {pal.muted}; font-weight: 600; padding: 6px 12px; border-bottom: 1px solid {pal.border}; text-align: right; }}
        td {{ padding: 5px 12px; border-bottom: 1px solid {pal.border}; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; text-align: right; }}
        th:first-child, td:first-child {{ text-align: left; font-family: inherit; }}
        .plot {{ margin: 12px 0; overflow-x: auto; }}
        .plot svg {{ max-width: 100%; height: auto; border-radius: 8px; }}
        </style></head><body>""",
        f"<div class='header'><h1 style='margin:0;font-size:22px;'>{esc(project_title)}</h1>"
        f"<span style='color:{pal.muted};font-size:13px;'>{len(entries)} analysis output(s)</span></div>",
    ]
    for idx, e in enumerate(entries, 1):
        parts.append("<div class='card'>")
        parts.append(f"<div class='card-title'>#{idx} &middot; {esc(e.title)}</div>")
        if e.subtitle:
            parts.append(f"<div class='card-sub'>{esc(e.subtitle)}</div>")
        for b in e.blocks:
            if isinstance(b, O.Heading):
                parts.append(f"<h3>{esc(b.text)}</h3>")
            elif isinstance(b, O.Text):
                parts.append(f"<p style='margin:6px 0;font-size:13px;'>{esc(b.text)}</p>")
            elif isinstance(b, O.Note):
                parts.append(f"<div class='note'>{esc(b.text)}</div>")
            elif isinstance(b, O.Stats):
                parts.append("<div class='stats'>")
                for k, v in b.items:
                    parts.append(f"<div class='stat'><div class='stat-k'>{esc(k)}</div><div class='stat-v'>{esc(v)}</div></div>")
                parts.append("</div>")
            elif isinstance(b, O.Table):
                parts.append("<table><thead><tr>")
                for h in b.headers:
                    parts.append(f"<th>{esc(h)}</th>")
                parts.append("</tr></thead><tbody>")
                for r in b.rows:
                    parts.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>")
                parts.append("</tbody></table>")
            elif isinstance(b, O.PlotSpec):
                parts.append(f"<div class='plot'>{spec_to_svg(b, pal)}</div>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)
