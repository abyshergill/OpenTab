"""Small shared UI helpers: asset paths, tinted SVG icons, undo history."""
from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"


def svg_pixmap(svg_text: str, size: int, ratio: float = 2.0) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg_text.encode()))
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    r.render(p, QRectF(0, 0, size * ratio, size * ratio))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str, size: int = 18) -> QIcon:
    path = ASSETS / "icons" / f"{name}.svg"
    if not path.exists():
        return QIcon()
    txt = path.read_text().replace("#FFFFFF", color).replace("#ffffff", color)
    return QIcon(svg_pixmap(txt, size))


def app_pixmap(size: int) -> QPixmap:
    path = ASSETS / "icon.svg"
    if not path.exists():
        return QPixmap()
    # Qt's SVG Tiny renderer ignores clip-path, which would let the "shine" overlay spill past the rounded corners.
    svg = re.sub(r"<rect[^>]*clip-path=[^>]*/>", "", path.read_text())
    return svg_pixmap(svg, size)


class History:
    """Unlimited undo / redo of whole-project snapshots."""

    def __init__(self):
        self.undo: list = []
        self.redo: list = []

    def push(self, project) -> None:
        self.undo.append(project.clone())
        self.redo.clear()
        if len(self.undo) > 200:
            self.undo.pop(0)


def clear_layout(layout) -> None:
    """Remove every item from a layout, hiding widgets immediately (deleteLater alone leaves them painted until
    the event loop runs, which shows up as stale widgets drawn at their default geometry)."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def discard(widget) -> None:
    if widget is not None:
        widget.hide()
        widget.deleteLater()
