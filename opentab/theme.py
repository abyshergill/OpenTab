"""Dark / light palettes shared by the Qt stylesheet and the plot renderer."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    dark: bool
    bg: str
    panel: str
    card: str
    card_alt: str
    border: str
    text: str
    muted: str
    accent: str
    accent_soft: str
    danger: str
    warn: str
    good: str
    series: tuple

    def tone(self, t) -> str:
        if isinstance(t, tuple):
            return self.series[t[1] % len(self.series)]
        return {"danger": self.danger, "warn": self.warn, "good": self.good, "muted": self.muted, "accent": self.accent}[t]


DARK = Palette(
    True, "#0f111a", "#151824", "#1b1f2e", "#212638", "#30364e", "#e4e7f2", "#8b93ae", "#818cf8", "#313569",
    "#f87171", "#fbbf24", "#34d399",
    ("#818cf8", "#2dd4bf", "#fb923c", "#f472b6", "#a3e635", "#38bdf8", "#facc15", "#c084fc"),
)

LIGHT = Palette(
    False, "#f3f5fa", "#fafbfe", "#ffffff", "#f1f4fb", "#dee3f0", "#1c2033", "#6c748f", "#4f46e5", "#e0e2ff",
    "#dc2626", "#d97706", "#059669",
    ("#4f46e5", "#0d9488", "#ea580c", "#db2777", "#65a30d", "#0284c7", "#ca8a04", "#9333ea"),
)


def stylesheet(p: Palette) -> str:
    return f"""
    QWidget {{ background: {p.bg}; color: {p.text}; font-size: 13px; }}
    QMainWindow, QDialog {{ background: {p.bg}; }}
    QLabel {{ background: transparent; }}
    QToolBar QWidget#spacer {{ background: transparent; }}
    QMenuBar {{ background: {p.panel}; border-bottom: 1px solid {p.border}; padding: 2px; }}
    QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
    QMenuBar::item:selected {{ background: {p.card_alt}; }}
    QMenu {{ background: {p.card}; border: 1px solid {p.border}; padding: 6px; border-radius: 8px; }}
    QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
    QMenu::item:disabled {{ color: {p.muted}; }}
    QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 6px; }}
    QToolBar {{ background: {p.panel}; border: none; border-bottom: 1px solid {p.border}; spacing: 2px; padding: 4px; }}
    QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 6px 8px; }}
    QToolButton:hover {{ background: {p.card_alt}; }}
    QToolButton:checked {{ background: {p.accent_soft}; }}
    QStatusBar {{ background: {p.panel}; border-top: 1px solid {p.border}; color: {p.muted}; }}
    QStatusBar QLabel {{ background: transparent; color: {p.muted}; }}
    QPushButton {{ background: {p.card_alt}; border: 1px solid {p.border}; border-radius: 8px; padding: 6px 14px; }}
    QPushButton:hover {{ border-color: {p.accent}; }}
    QPushButton:disabled {{ color: {p.muted}; }}
    QPushButton#primary {{ background: {p.accent}; color: white; border: none; font-weight: 600; padding: 8px 18px; }}
    QPushButton#primary:hover {{ background: {p.accent}; border: 1px solid {p.text}; }}
    QPushButton#flat {{ background: transparent; border: none; text-align: left; padding: 4px 8px; }}
    QPushButton#flat:hover {{ background: {p.card_alt}; }}
    QPushButton#chip {{ border-radius: 11px; padding: 2px 10px; background: {p.accent_soft}; border: none; }}
    QPushButton#pill {{ border-radius: 14px; padding: 4px 14px; background: transparent; border: none; font-weight: 600; }}
    QPushButton#pill:checked {{ background: {p.accent}; color: white; }}
    QPushButton#search {{ border-radius: 14px; color: {p.muted}; padding: 4px 14px; text-align: left; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {p.card}; border: 1px solid {p.border}; border-radius: 7px; padding: 4px 6px;
        selection-background-color: {p.accent}; selection-color: white; }}
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {p.accent}; }}
    QComboBox QAbstractItemView {{ background: {p.card}; border: 1px solid {p.border}; selection-background-color: {p.accent_soft}; }}
    QCheckBox, QRadioButton {{ background: transparent; spacing: 7px; }}
    QGroupBox {{ border: 1px solid {p.border}; border-radius: 10px; margin-top: 14px; padding: 10px 8px 8px 8px; background: {p.card}; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {p.muted}; font-weight: 600; }}
    QListWidget, QTreeWidget {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; padding: 4px; outline: none; }}
    QListWidget::item, QTreeWidget::item {{ padding: 4px 6px; border-radius: 6px; }}
    QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
    QListWidget::item:hover, QTreeWidget::item:hover {{ background: {p.card_alt}; }}
    QListWidget::item:disabled {{ color: {p.border}; }}
    QTableView {{ background: {p.card}; alternate-background-color: {p.card_alt}; gridline-color: {p.border};
        border: 1px solid {p.border}; border-radius: 8px; selection-background-color: {p.accent_soft}; selection-color: {p.text}; }}
    QHeaderView::section {{ background: {p.panel}; color: {p.muted}; border: none; border-right: 1px solid {p.border};
        border-bottom: 1px solid {p.border}; padding: 4px 6px; font-weight: 600; }}
    QTableCornerButton::section {{ background: {p.panel}; border: none; }}
    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 5px; min-height: 30px; }}
    QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
    QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 5px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QSplitter::handle {{ background: {p.border}; }}
    QToolTip {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; padding: 5px; border-radius: 6px; }}
    QFrame#card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 14px; }}
    QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}
    QFrame#slot {{ background: {p.card_alt}; border: 1px solid {p.border}; border-radius: 10px; }}
    QFrame#slot[active="true"] {{ background: {p.accent_soft}; border: 1.5px solid {p.accent}; }}
    QFrame#slot QLabel, QFrame#slot QWidget {{ background: transparent; }}
    QFrame#error {{ background: {p.danger}33; border-radius: 8px; }}
    QFrame#error QLabel {{ color: {p.danger}; background: transparent; }}
    QFrame#stats {{ background: {p.accent_soft}; border-radius: 10px; }}
    QFrame#stats QLabel {{ background: transparent; }}
    QFrame#nav {{ background: {p.panel}; border-right: 1px solid {p.border}; }}
    QFrame#nav QLabel, QFrame#nav QPushButton {{ background: transparent; }}
    QFrame#cellbar {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; }}
    QFrame#cellbar QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {p.muted}; background: transparent; }}
    QLabel#section {{ color: {p.muted}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; background: transparent; }}
    QLabel#h1 {{ font-size: 17px; font-weight: 700; background: transparent; }}
    QLabel#h2 {{ font-size: 14px; font-weight: 700; background: transparent; }}
    QLabel#accent {{ color: {p.accent}; font-weight: 700; background: transparent; }}
    """
