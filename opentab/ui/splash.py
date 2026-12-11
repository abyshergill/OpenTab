"""Start-up splash: shown as soon as Qt is up, before the heavy imports
(NumPy, SciPy, Matplotlib and the main window), and closed when the main
window appears. Same design as the Rust build's splash."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QSplashScreen

from .. import __version__
from .common import app_pixmap

W, H = 420, 280
BG, TEXT, MUTED, FAINT, ACCENT = "#0f111a", "#e4e7f2", "#8b93ae", "#5a627d", "#818cf8"


class Splash(QSplashScreen):
    def __init__(self):
        screen = QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio() if screen else 2.0
        pm = QPixmap(int(W * ratio), int(H * ratio))
        pm.setDevicePixelRatio(ratio)
        pm.fill(QColor(BG))
        super().__init__(pm, Qt.WindowType.WindowStaysOnTopHint)
        self._status = "Loading…"
        self.setCursor(Qt.CursorShape.BusyCursor)

    def set_status(self, text: str) -> None:
        """Show what is being loaded; repaints at once even though the event loop isn't running yet."""
        self._status = text
        self.repaint()
        QApplication.processEvents()

    def drawContents(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(QRectF(0, 0, W, 4), QColor(ACCENT))
        p.drawPixmap(int((W - 84) / 2), 36, app_pixmap(84))

        def text(y, h, size, weight, color, s):
            f = QFont()
            f.setPixelSize(size)
            f.setWeight(weight)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(QRectF(0, y, W, h), Qt.AlignmentFlag.AlignCenter, s)

        text(128, 40, 26, QFont.Weight.DemiBold, TEXT, "OpenTab")
        text(166, 20, 13, QFont.Weight.Normal, MUTED, f"Version {__version__}")
        text(204, 24, 13, QFont.Weight.Normal, MUTED, self._status)
        text(244, 20, 11, QFont.Weight.Normal, FAINT, "github.com/abyshergill/OpenTab")


def show_splash() -> Splash:
    s = Splash()
    s.show()
    s.raise_()
    s.set_status("Loading…")
    return s
