# Theme definition stylesheets for OpenTab

LIGHT_THEME = """
    QMainWindow, QWidget {
        background-color: #f8fafc;
        color: #0f172a;
    }
    
    /* --- MENUS & TOOLBARS --- */
    QMenuBar {
        background-color: #ffffff;
        color: #0f172a;
        border-bottom: 1px solid #cbd5e1;
    }
    QMenuBar::item {
        padding: 6px 12px;
        background-color: transparent;
        color: #0f172a;
    }
    QMenuBar::item:selected {
        background-color: #e2e8f0;
        color: #0f172a;
    }
    QMenu {
        background-color: #ffffff;
        color: #0f172a;
        border: 1px solid #cbd5e1;
        padding: 4px;
    }
    QMenu::item {
        padding: 6px 28px 6px 16px;
        border-radius: 4px;
        color: #0f172a;
    }
    QMenu::item:selected {
        background-color: #2563eb;
        color: #ffffff;
    }
    QToolBar {
        background-color: #ffffff;
        border-bottom: 1px solid #cbd5e1;
    }

    /* --- TABS --- */
    QTabWidget::pane {
        border: 1px solid #cbd5e1;
        background-color: #ffffff;
    }
    QTabBar::tab {
        background-color: #e2e8f0;
        color: #475569;
        padding: 8px 16px;
        border-top-left-radius: 4px;
        border-top-right-radius: 4px;
        border: 1px solid #cbd5e1;
        margin-right: 2px;
    }
    QTabBar::tab:selected {
        background-color: #ffffff;
        color: #0f172a;
        font-weight: bold;
        border-bottom: 2px solid #2563eb;
    }
    QTabBar::close-button {
        background-color: #94a3b8;
        border-radius: 2px;
        margin-right: 4px;
        margin-top: 2px;
    }
    QTabBar::close-button:hover {
        background-color: #ef4444;
    }

    /* --- DATA GRIDS & FULL COLUMN SELECTION --- */
    QTableWidget {
        background-color: #ffffff;
        color: #0f172a;
        gridline-color: #cbd5e1;
        border: 1px solid #cbd5e1;
        selection-background-color: #3b82f6; /* High-contrast blue highlight for full columns */
        selection-color: #ffffff;
    }
    QHeaderView::section {
        background-color: #f1f5f9;
        color: #334155;
        padding: 6px;
        border: 1px solid #cbd5e1;
        font-weight: bold;
    }
    QHeaderView::section:selected {
        background-color: #2563eb;
        color: #ffffff;
    }

    /* --- DIALOGS, COMBOBOXES & TOOLBUTTONS --- */
    QDialog, QDialog QLabel, QDialog QRadioButton {
        background-color: #f8fafc;
        color: #0f172a;
    }
    QComboBox, QListWidget {
        background-color: #ffffff;
        color: #0f172a;
        border: 1px solid #cbd5e1;
        padding: 6px;
        border-radius: 4px;
    }
    QComboBox QAbstractItemView {
        background-color: #ffffff;
        color: #0f172a;
        selection-background-color: #2563eb;
        selection-color: #ffffff;
    }
    QToolButton {
        color: #0f172a;
        border: 2px solid transparent;
        border-radius: 6px;
    }
    QToolButton:checked {
        border: 2px solid #2563eb;
        background-color: rgba(37, 99, 235, 0.15);
    }
"""

DARK_THEME = """
    QMainWindow, QWidget {
        background-color: #0f172a;
        color: #f8fafc;
    }
    
    /* --- MENUS & TOOLBARS (FIXES DARK TEXT ISSUE) --- */
    QMenuBar {
        background-color: #1e293b;
        color: #f8fafc;
        border-bottom: 1px solid #334155;
    }
    QMenuBar::item {
        padding: 6px 12px;
        background-color: transparent;
        color: #f8fafc;
    }
    QMenuBar::item:selected {
        background-color: #334155;
        color: #38bdf8;
    }
    QMenu {
        background-color: #1e293b;
        color: #f8fafc;
        border: 1px solid #334155;
        padding: 4px;
    }
    QMenu::item {
        padding: 6px 28px 6px 16px;
        border-radius: 4px;
        color: #f8fafc;
    }
    QMenu::item:selected {
        background-color: #2563eb;
        color: #ffffff;
    }
    QToolBar {
        background-color: #1e293b;
        border-bottom: 1px solid #334155;
    }

    /* --- TABS --- */
    QTabWidget::pane {
        border: 1px solid #334155;
        background-color: #1e293b;
    }
    QTabBar::tab {
        background-color: #0f172a;
        color: #94a3b8;
        padding: 8px 16px;
        border-top-left-radius: 4px;
        border-top-right-radius: 4px;
        border: 1px solid #334155;
        margin-right: 2px;
    }
    QTabBar::tab:selected {
        background-color: #1e293b;
        color: #f8fafc;
        font-weight: bold;
        border-bottom: 2px solid #38bdf8;
    }
    QTabBar::close-button {
        background-color: #475569;
        border-radius: 2px;
        margin-right: 4px;
        margin-top: 2px;
    }
    QTabBar::close-button:hover {
        background-color: #ef4444;
    }

    /* --- DATA GRIDS & FULL COLUMN SELECTION --- */
    QTableWidget {
        background-color: #1e293b;
        color: #f8fafc;
        gridline-color: #334155;
        border: 1px solid #334155;
        selection-background-color: #2563eb; /* High-contrast blue highlight */
        selection-color: #ffffff;
    }
    QHeaderView::section {
        background-color: #0f172a;
        color: #94a3b8;
        padding: 6px;
        border: 1px solid #334155;
        font-weight: bold;
    }
    QHeaderView::section:selected {
        background-color: #2563eb;
        color: #ffffff;
    }

    /* --- DIALOGS, COMBOBOXES & TOOLBUTTONS --- */
    QDialog, QDialog QLabel, QDialog QRadioButton {
        background-color: #0f172a;
        color: #f8fafc;
    }
    QComboBox, QListWidget {
        background-color: #1e293b;
        color: #f8fafc;
        border: 1px solid #475569;
        padding: 6px;
        border-radius: 4px;
    }
    QComboBox QAbstractItemView {
        background-color: #1e293b;
        color: #f8fafc;
        selection-background-color: #2563eb;
        selection-color: #ffffff;
    }
    QToolButton {
        color: #f8fafc;
        border: 2px solid transparent;
        border-radius: 6px;
    }
    QToolButton:checked {
        border: 2px solid #38bdf8;
        background-color: rgba(56, 189, 248, 0.15);
    }
"""