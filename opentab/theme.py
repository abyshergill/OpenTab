"""Dark / light palettes, Fusion QPalette synchronizer, and Qt stylesheet."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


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
    disabled_text: str = "#7b849e"

    def tone(self, t) -> str:
        if isinstance(t, tuple):
            return self.series[t[1] % len(self.series)]
        return {
            "danger": self.danger,
            "warn": self.warn,
            "good": self.good,
            "muted": self.muted,
            "accent": self.accent,
        }[t]


DARK = Palette(
    True, "#0f111a", "#151824", "#1b1f2e", "#212638", "#30364e", "#e4e7f2", "#949db8", "#818cf8", "#313569",
    "#f87171", "#fbbf24", "#34d399",
    ("#818cf8", "#2dd4bf", "#fb923c", "#f472b6", "#a3e635", "#38bdf8", "#facc15", "#c084fc"),
    disabled_text="#58617d",
)

LIGHT = Palette(
    False, "#f3f5fa", "#fafbfe", "#ffffff", "#f1f4fb", "#d5dceb", "#1c2033", "#5c647d", "#4f46e5", "#e0e4ff",
    "#dc2626", "#d97706", "#059669",
    ("#4f46e5", "#0d9488", "#ea580c", "#db2777", "#65a30d", "#0284c7", "#ca8a04", "#9333ea"),
    disabled_text="#969fb7",
)


def build_qpalette(p: Palette):
    """Build a matching QPalette so Fusion native subcontrols (CheckBox, SpinBox, ComboBox, ColorDialog, MessageBox) match Dark & Light mode."""
    from PyQt6.QtGui import QColor, QPalette

    qp = QPalette()
    c_bg = QColor(p.bg)
    c_panel = QColor(p.panel)
    c_card = QColor(p.card)
    c_alt = QColor(p.card_alt)
    c_border = QColor(p.border)
    c_text = QColor(p.text)
    c_muted = QColor(p.muted)
    c_dis = QColor(p.disabled_text)
    c_accent = QColor(p.accent)
    c_white = QColor("#ffffff")

    qp.setColor(QPalette.ColorRole.Window, c_bg)
    qp.setColor(QPalette.ColorRole.WindowText, c_text)
    qp.setColor(QPalette.ColorRole.Base, c_card)
    qp.setColor(QPalette.ColorRole.AlternateBase, c_alt)
    qp.setColor(QPalette.ColorRole.ToolTipBase, c_card)
    qp.setColor(QPalette.ColorRole.ToolTipText, c_text)
    qp.setColor(QPalette.ColorRole.PlaceholderText, c_muted)
    qp.setColor(QPalette.ColorRole.Text, c_text)
    qp.setColor(QPalette.ColorRole.Button, c_card)
    qp.setColor(QPalette.ColorRole.ButtonText, c_text)
    qp.setColor(QPalette.ColorRole.BrightText, QColor(p.danger))
    qp.setColor(QPalette.ColorRole.Light, c_panel)
    qp.setColor(QPalette.ColorRole.Midlight, c_alt)
    qp.setColor(QPalette.ColorRole.Mid, c_border)
    qp.setColor(QPalette.ColorRole.Dark, c_border)
    qp.setColor(QPalette.ColorRole.Highlight, c_accent)
    qp.setColor(QPalette.ColorRole.HighlightedText, c_white)
    qp.setColor(QPalette.ColorRole.Link, c_accent)

    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        qp.setColor(QPalette.ColorGroup.Disabled, role, c_dis)
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, c_panel)
    qp.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, c_panel)
    return qp


def stylesheet(p: Palette) -> str:
    icons = (Path(__file__).resolve().parent.parent / "assets" / "icons").as_posix()
    check_fill = "#4f46e5" if p.dark else p.accent
    return f"""
    QWidget {{ color: {p.text}; font-size: 13px; }}
    QMainWindow, QDialog {{ background: {p.bg}; }}
    QDialog#commandPalette {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 12px; }}
    QWidget#centralHost, QWidget#sheetPanel, QWidget#sessionInner, QScrollArea#sessionScroll {{ background: {p.bg}; }}
    QWidget#navScrollContent {{ background: {p.panel}; }}
    QWidget#slotScrollContent, QWidget#optScrollContent, QWidget#cardBody, QWidget#transparentHost {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {p.muted}; background: transparent; }}
    QLabel#section {{ color: {p.muted}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; background: transparent; }}
    QLabel#h1 {{ font-size: 17px; font-weight: 700; color: {p.text}; background: transparent; }}
    QLabel#h2 {{ font-size: 14px; font-weight: 700; color: {p.text}; background: transparent; }}
    QLabel#accent {{ color: {p.accent}; font-weight: 700; background: transparent; }}
    QLabel#brandTitle {{ font-size: 16px; font-weight: 700; color: {p.text}; background: transparent; }}
    QLabel#heroTitle {{ font-size: 26px; font-weight: 700; color: {p.text}; background: transparent; }}
    QLabel#statKey {{ color: {p.muted}; font-size: 11px; background: transparent; }}
    QLabel#statVal {{ font-size: 17px; font-weight: 700; color: {p.text}; background: transparent; }}
    QLabel#slotTitle {{ color: {p.muted}; font-size: 11.5px; font-weight: 700; background: transparent; }}
    QLabel#slotTitleActive {{ color: {p.accent}; font-size: 11.5px; font-weight: 700; background: transparent; }}
    QLabel#slotEmpty {{ color: {p.muted}; font-style: italic; background: transparent; }}
    QLabel#colBadge {{ background: {p.accent_soft}; color: {p.text}; border-radius: 5px; padding: 2px 7px; font-size: 11px; font-weight: 600; }}
    QToolBar QWidget#spacer {{ background: transparent; }}
    QMenuBar {{ background: {p.panel}; border-bottom: 1px solid {p.border}; padding: 2px 6px; }}
    QMenuBar::item {{ padding: 5px 10px; border-radius: 6px; background: transparent; color: {p.text}; }}
    QMenuBar::item:selected {{ background: {p.card_alt}; color: {p.text}; }}
    QMenu {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 26px 6px 12px; border-radius: 5px; color: {p.text}; background: transparent; }}
    QMenu::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
    QMenu::item:disabled {{ color: {p.disabled_text}; }}
    QMenu::separator {{ height: 1px; background: {p.border}; margin: 4px 8px; }}
    QToolBar {{ background: {p.panel}; border: none; border-bottom: 1px solid {p.border}; spacing: 3px; padding: 4px 8px; }}
    QToolButton {{ background: transparent; color: {p.text}; border: 1px solid transparent; border-radius: 7px; padding: 5px 8px; }}
    QToolButton:hover {{ background: {p.card_alt}; border-color: {p.border}; }}
    QToolButton:checked {{ background: {p.accent_soft}; color: {p.text}; border-color: {p.accent}; }}
    QToolButton::menu-indicator {{ image: none; width: 0px; }}
    QStatusBar {{ background: {p.panel}; color: {p.muted}; border-top: 1px solid {p.border}; }}
    QStatusBar QLabel {{ background: transparent; color: {p.muted}; }}
    QPushButton {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; border-radius: 7px; padding: 6px 13px; }}
    QPushButton:hover {{ background: {p.card_alt}; border-color: {p.accent}; }}
    QPushButton:disabled {{ color: {p.disabled_text}; background: {p.panel}; border-color: {p.border}; }}
    QPushButton#primary {{ background: {p.accent}; color: #ffffff; border: 1px solid {p.accent}; font-weight: 600; padding: 7px 16px; }}
    QPushButton#primary:hover {{ background: {p.accent}; border-color: {p.text}; }}
    QPushButton#flat {{ background: transparent; border: none; text-align: left; padding: 4px 8px; border-radius: 6px; color: {p.text}; }}
    QPushButton#flat:hover {{ background: {p.card_alt}; }}
    QPushButton#flat[selected="true"] {{ background: {p.accent_soft}; color: {p.text}; font-weight: 600; }}
    QPushButton#flat[muted="true"] {{ color: {p.muted}; }}
    QPushButton#chip {{ background: {p.accent_soft}; color: {p.text}; border: 1px solid {p.accent}; border-radius: 11px; padding: 2px 10px; font-size: 12px; font-weight: 600; }}
    QPushButton#chip:hover {{ background: {p.accent}; color: #ffffff; }}
    QPushButton#pill {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 7px; padding: 4px 12px; color: {p.muted}; font-weight: 600; }}
    QPushButton#pill:hover {{ background: {p.card_alt}; color: {p.text}; }}
    QPushButton#pill:checked {{ background: {p.accent_soft}; border-color: {p.accent}; color: {p.text}; font-weight: 600; }}
    QPushButton#search {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 14px; color: {p.muted}; padding: 4px 14px; text-align: left; }}
    QPushButton#search:hover {{ border-color: {p.accent}; color: {p.text}; }}
    QPushButton#welcomeCard {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; padding: 10px 14px; text-align: left; color: {p.text}; }}
    QPushButton#welcomeCard:hover {{ background: {p.card_alt}; border-color: {p.accent}; }}
    QPushButton#graphAction {{ background: {p.panel}; color: {p.muted}; border: 1px solid {p.border}; border-radius: 6px; padding: 3px 9px; font-size: 11.5px; font-weight: 600; }}
    QPushButton#graphAction:hover {{ background: {p.accent_soft}; color: {p.text}; border-color: {p.accent}; }}
    QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {p.card}; color: {p.text}; border: 1px solid {p.border}; border-radius: 7px; padding: 4px 7px;
        selection-background-color: {p.accent}; selection-color: #ffffff; }}
    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border-color: {p.accent}; }}
    QLineEdit#paletteSearch {{ font-size: 15px; padding: 8px 10px; background: {p.card_alt}; }}
    QLineEdit#formulaEdit {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 6px; padding: 3px 8px; font-family: monospace; }}
    QComboBox QAbstractItemView {{
        background: {p.card}; color: {p.text}; border: 1px solid {p.border};
        selection-background-color: {p.accent_soft}; selection-color: {p.text}; outline: none; padding: 2px; }}
    QCheckBox, QRadioButton {{ background: transparent; color: {p.text}; spacing: 7px; padding: 2px 0px; }}
    QCheckBox:disabled, QRadioButton:disabled {{ color: {p.disabled_text}; }}
    /* Do not rely on the platform drawing a native checkbox on a transparent panel. */
    QCheckBox::indicator {{
        width: 14px; height: 14px; border-radius: 4px;
        border: 2px solid {p.muted}; background-color: {p.card};
    }}
    QCheckBox::indicator:unchecked:hover, QCheckBox::indicator:unchecked:focus {{
        border-color: {p.accent}; background-color: {p.accent_soft};
    }}
    QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate {{
        border-color: {p.accent}; background-color: {check_fill};
    }}
    QCheckBox::indicator:checked {{ image: url("{icons}/checkbox-tick.png"); }}
    QCheckBox::indicator:indeterminate {{ image: url("{icons}/checkbox-dash.png"); }}
    QCheckBox::indicator:checked:hover, QCheckBox::indicator:checked:focus {{ border-color: {p.text}; }}
    QCheckBox::indicator:disabled {{ border-color: {p.disabled_text}; }}
    QCheckBox::indicator:unchecked:disabled {{ background-color: {p.panel}; }}
    QCheckBox::indicator:checked:disabled, QCheckBox::indicator:indeterminate:disabled {{ background-color: #58617d; }}
    QGroupBox {{
        background: {p.panel}; border: 1px solid {p.border}; border-radius: 10px;
        margin-top: 10px; padding: 12px 10px 10px 10px; font-weight: 600; color: {p.text}; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 5px; color: {p.muted}; background: transparent; }}
    QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: 8px; background: {p.panel}; top: -1px; }}
    QTabBar::tab {{
        background: {p.card}; color: {p.muted}; border: 1px solid {p.border}; border-bottom: none;
        border-top-left-radius: 7px; border-top-right-radius: 7px; padding: 6px 14px; margin-right: 2px; font-weight: 600; }}
    QTabBar::tab:selected {{ background: {p.panel}; color: {p.text}; border-color: {p.accent}; }}
    QTabBar::tab:hover {{ color: {p.text}; background: {p.card_alt}; }}
    QListWidget, QTreeWidget {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; border-radius: 8px; padding: 3px; outline: none; }}
    QListWidget::item, QTreeWidget::item {{ padding: 5px 8px; border-radius: 5px; color: {p.text}; }}
    QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
    QListWidget::item:hover, QTreeWidget::item:hover {{ background: {p.card_alt}; }}
    QListWidget::item:disabled, QTreeWidget::item:disabled {{ color: {p.disabled_text}; }}
    QTableView {{
        background: {p.card}; alternate-background-color: {p.panel}; gridline-color: {p.border};
        border: 1px solid {p.border}; border-radius: 6px;
        selection-background-color: {p.accent_soft}; selection-color: {p.text}; }}
    QHeaderView {{ background: {p.panel}; border: none; }}
    QHeaderView::section {{
        background: {p.panel}; color: {p.muted}; border: none;
        border-right: 1px solid {p.border}; border-bottom: 1px solid {p.border};
        padding: 4px 8px; font-weight: 600; }}
    QHeaderView::section:hover {{ background: {p.card_alt}; color: {p.text}; }}
    QTableCornerButton::section {{
        background: {p.panel}; border: none;
        border-right: 1px solid {p.border}; border-bottom: 1px solid {p.border}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {p.muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; width: 0; }}
    QSplitter {{ background: {p.bg}; }}
    QSplitter::handle {{ background: {p.border}; }}
    QSplitter::handle:horizontal {{ width: 2px; }}
    QSplitter::handle:vertical {{ height: 3px; }}
    QSplitter::handle:hover {{ background: {p.accent}; }}
    QFrame#card {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 12px; }}
    QFrame#card QLabel, QFrame#card QCheckBox {{ background: transparent; }}
    QFrame#graphWrap {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 10px; }}
    QFrame#stats {{ background: {p.card_alt}; border: 1px solid {p.border}; border-radius: 9px; }}
    QFrame#stats QLabel {{ background: transparent; }}
    QFrame#slot {{ background: {p.card}; border: 1px solid {p.border}; border-radius: 8px; }}
    QFrame#slot[active="true"] {{ background: {p.card_alt}; border: 1.5px solid {p.accent}; }}
    QFrame#slot QLabel {{ background: transparent; }}
    QFrame#error {{ background: {p.card_alt}; border: 1px solid {p.danger}; border-radius: 8px; }}
    QFrame#error QLabel {{ color: {p.danger}; background: transparent; }}
    QFrame#nav {{ background: {p.panel}; border-right: 1px solid {p.border}; }}
    QFrame#nav QLabel {{ background: transparent; }}
    QFrame#cellbar {{ background: {p.panel}; border: 1px solid {p.border}; border-radius: 8px; }}
    QFrame#cellbar QLabel {{ background: transparent; }}
    QToolTip {{ background: {p.card}; color: {p.text}; border: 1px solid {p.border}; padding: 4px 8px; border-radius: 5px; }}
    """
