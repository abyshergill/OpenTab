"""Render a PlotSpec onto a matplotlib Figure using the active palette."""
from __future__ import annotations

import math

from matplotlib.figure import Figure

from . import output as O
from .data import fmt_num
from .theme import Palette


def _clean(pts):
    return [(float(x), float(y)) for x, y in pts if x is not None and y is not None and math.isfinite(x) and math.isfinite(y)]


def render(spec: O.PlotSpec, fig: Figure, pal: Palette) -> None:
    fig.clear()
    fig.set_facecolor(pal.card)
    ax = fig.add_subplot(111)
    ax.set_facecolor(pal.card)
    for s in ax.spines.values():
        s.set_color(pal.border)
    ax.tick_params(colors=pal.muted, labelsize=8.5)
    ax.set_title(spec.title, color=pal.text, fontsize=10.5, fontweight="bold", loc="left", pad=8)

    if spec.pie is not None:
        vals = [(l, v) for l, v in spec.pie if v > 0]
        tot = sum(v for _, v in vals) or 1.0
        colors = [pal.series[i % len(pal.series)] for i in range(len(vals))]
        wedges, _ = ax.pie([v for _, v in vals], colors=colors, startangle=90, counterclock=False,
                           wedgeprops=dict(edgecolor=pal.card, linewidth=2, width=0.62))
        for w, (l, v) in zip(wedges, vals):
            ang = math.radians((w.theta1 + w.theta2) / 2)
            if v / tot >= 0.04:
                ax.text(0.69 * math.cos(ang), 0.69 * math.sin(ang), f"{100 * v / tot:.0f}%", ha="center", va="center",
                        color="white", fontsize=8.5, fontweight="bold")
        leg = ax.legend(wedges, [f"{l}  ({fmt_num(v)})" for l, v in vals], loc="center left", bbox_to_anchor=(1.0, 0.5),
                        frameon=False, fontsize=8.5)
        for t in leg.get_texts():
            t.set_color(pal.text)
        ax.set_aspect("equal")
        fig.subplots_adjust(left=0.03, right=0.6, top=0.9, bottom=0.05)  # leave room for the legend on the right
        return

    ax.grid(True, color=pal.border, linewidth=0.6, alpha=0.6)
    ax.set_axisbelow(True)
    ax.set_xlabel(spec.x_label, color=pal.muted, fontsize=9)
    ax.set_ylabel(spec.y_label, color=pal.muted, fontsize=9)
    labelled = set()

    def lab(name):
        # one legend entry per (name); blank names stay out of the legend
        if not name or name in labelled:
            return "_nolegend_"
        labelled.add(name)
        return name

    for it in spec.items:
        if isinstance(it, O.Band):
            ax.fill_between(it.xs, it.lo, it.hi, color=pal.tone(it.tone), alpha=0.18, linewidth=0, label=lab(it.name))
    for it in spec.items:
        if isinstance(it, O.Bars):
            c = pal.tone(it.tone)
            ax.bar([b[0] for b in it.bars], [b[1] for b in it.bars], width=[b[2] for b in it.bars], color=c, alpha=0.85,
                   edgecolor=c, linewidth=0.8, label=lab(it.name) if spec.legend else "_nolegend_")
        elif isinstance(it, O.StackBars):
            c = pal.tone(it.tone)
            ax.bar([b[0] for b in it.bars], [b[2] - b[1] for b in it.bars], bottom=[b[1] for b in it.bars],
                   width=[b[3] for b in it.bars], color=c, alpha=0.88, edgecolor=pal.card, linewidth=0.8, label=lab(it.name))
        elif isinstance(it, O.Boxes):
            c = pal.tone(it.tone)
            for x, (lo, q1, med, q3, hi) in it.boxes:
                w = it.w
                ax.add_patch(_rect(x - w / 2, q1, w, q3 - q1, c, lab(it.name) if spec.legend else "_nolegend_"))
                ax.plot([x - w / 2, x + w / 2], [med, med], color=c, linewidth=2.4, solid_capstyle="butt")
                ax.plot([x, x], [q3, hi], color=c, linewidth=1.3)
                ax.plot([x, x], [lo, q1], color=c, linewidth=1.3)
                ax.plot([x - w / 4, x + w / 4], [hi, hi], color=c, linewidth=1.3)
                ax.plot([x - w / 4, x + w / 4], [lo, lo], color=c, linewidth=1.3)
        elif isinstance(it, O.Line):
            pts = _clean(it.pts)
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], color=pal.tone(it.tone), linewidth=it.width * 0.75,
                        linestyle="--" if it.dashed else "-", label=lab(it.name))
        elif isinstance(it, O.Points):
            pts = _clean(it.pts)
            if pts:
                ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=(it.radius * 1.5) ** 2, color=pal.tone(it.tone),
                           edgecolors=pal.card, linewidths=0.6, zorder=3, label=lab(it.name))
        elif isinstance(it, O.HLine):
            ax.axhline(it.y, color=pal.tone(it.tone), linestyle="--" if it.dashed else "-", linewidth=1.3, label=lab(it.name))
        elif isinstance(it, O.VLine):
            ax.axvline(it.x, color=pal.tone(it.tone), linestyle="--" if it.dashed else "-", linewidth=1.5, label=lab(it.name))
        elif isinstance(it, O.TextItem):
            ax.annotate(it.text, (it.x, it.y), textcoords="offset points", xytext=(0, 7), ha="center", color=pal.tone(it.tone), fontsize=8)

    if spec.x_ticks:
        ax.set_xticks([t[0] for t in spec.x_ticks])
        labels = [t[1] for t in spec.x_ticks]
        rot = 30 if len(labels) > 6 or max((len(l) for l in labels), default=0) * len(labels) > 70 else 0
        ax.set_xticklabels(labels, rotation=rot, ha="right" if rot else "center")
        xs = [t[0] for t in spec.x_ticks]
        ax.set_xlim(min(xs) - 0.6, max(xs) + 0.6)
    if spec.legend and labelled:
        leg = ax.legend(fontsize=8, frameon=True, facecolor=pal.card, edgecolor=pal.border, loc="best")
        for t in leg.get_texts():
            t.set_color(pal.text)
    fig.tight_layout()


def _rect(x, y, w, h, color, label):
    from matplotlib.patches import Rectangle
    return Rectangle((x, y), w, h, facecolor=color + "59", edgecolor=color, linewidth=1.3, label=label, zorder=2)


def export(spec: O.PlotSpec, path: str, pal: Palette, width_in=8.0) -> None:
    """Save a graph as SVG / PNG / PDF (chosen by file extension)."""
    fig = Figure(figsize=(width_in, max(spec.height, 260) / 340 * 4.6))
    render(spec, fig, pal)
    fig.savefig(path, facecolor=fig.get_facecolor(), dpi=160)
