"""Spreadsheet widget: type to edit, Enter/Tab/arrows, copy / cut / paste (TSV), column & row menus."""
from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QEvent, QItemSelectionModel, QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QGuiApplication, QKeySequence
from PyQt6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QHeaderView, QInputDialog, QMenu,
                             QMessageBox, QStyledItemDelegate, QTableView)

from ..data import Worksheet, fmt_num, parse_number


class WorksheetModel(QAbstractTableModel):
    edited = pyqtSignal()

    def __init__(self, app):
        super().__init__()
        self.app = app  # MainWindow: provides .ws(), .push_history(), .palette
        self.ws: Worksheet | None = None

    def set_sheet(self, ws: Worksheet) -> None:
        self.beginResetModel()
        self.ws = ws
        self.endResetModel()

    def refresh(self) -> None:
        self.beginResetModel()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if self.ws is None or parent.isValid() else self.ws.rows

    def columnCount(self, parent=QModelIndex()):
        return 0 if self.ws is None or parent.isValid() else len(self.ws.cols)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self.ws is None:
            return None
        col = self.ws.cols[index.column()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return col.display(index.row())
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int((Qt.AlignmentFlag.AlignRight if col.numeric else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if self.ws is None:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                if section >= len(self.ws.cols):
                    return None
                c = self.ws.cols[section]
                return f"C{section + 1}{'' if c.numeric else '-T'}\n{c.name}"
            return str(section + 1)
        if role == Qt.ItemDataRole.ForegroundRole and orientation == Qt.Orientation.Horizontal:
            pal = self.app.pal
            if section < len(self.ws.cols):
                return QBrush(QColor(pal.text if self.ws.cols[section].numeric else pal.warn))
        if role == Qt.ItemDataRole.ToolTipRole and orientation == Qt.Orientation.Horizontal and section < len(self.ws.cols):
            c = self.ws.cols[section]
            return f"{c.name} — {'numeric' if c.numeric else 'text'}\nDouble-click to rename · right-click for options"
        return None

    def flags(self, index):
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        col = self.ws.cols[index.column()]
        if col.display(index.row()) == str(value):
            return False
        self.app.push_history()
        was_numeric = col.numeric
        col.set_str(index.row(), str(value))
        if index.row() >= self.ws.rows - 2:
            self.beginInsertRows(QModelIndex(), self.ws.rows, self.ws.rows + 19)
            self.ws.ensure_rows(self.ws.rows + 20)
            self.endInsertRows()
        if was_numeric != col.numeric:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, index.column(), index.column())
            self.dataChanged.emit(self.index(0, index.column()), self.index(self.ws.rows - 1, index.column()))
        else:
            self.dataChanged.emit(index, index)
        self.edited.emit()
        return True


class CellDelegate(QStyledItemDelegate):
    """Enter commits and moves down, like a spreadsheet."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def eventFilter(self, editor, ev):
        if ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commitData.emit(editor)
            self.closeEditor.emit(editor, QAbstractItemDelegate.EndEditHint.NoHint)
            self.view.move_cursor(-1 if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1, 0)
            return True
        return super().eventFilter(editor, ev)


class Grid(QTableView):
    selection_stats = pyqtSignal(object)  # (count, sum, mean) or None
    changed = pyqtSignal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.model_ = WorksheetModel(app)
        self.setModel(self.model_)
        self.selectionModel().selectionChanged.connect(self._emit_stats)
        self.model_.edited.connect(self.changed)
        self.setItemDelegate(CellDelegate(self))
        self.setAlternatingRowColors(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.AnyKeyPressed | QAbstractItemView.EditTrigger.DoubleClicked
                             | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        hh = self.horizontalHeader()
        hh.setDefaultSectionSize(110)
        hh.setMinimumHeight(42)
        hh.setSectionsClickable(True)
        hh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._col_menu)
        hh.sectionDoubleClicked.connect(self.rename_column)
        vh = self.verticalHeader()
        vh.setDefaultSectionSize(24)
        vh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        vh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        vh.customContextMenuRequested.connect(self._row_menu)
        self.setCornerButtonEnabled(True)

    # ------------------------------------------------------------------ plumbing
    def set_sheet(self, ws):
        self.model_.set_sheet(ws)
        self._emit_stats()

    @property
    def ws(self) -> Worksheet:
        return self.model_.ws

    def refresh(self):
        cur = self.currentIndex()
        self.model_.refresh()
        if cur.isValid():
            self.setCurrentIndex(self.model_.index(min(cur.row(), self.ws.rows - 1), min(cur.column(), max(len(self.ws.cols) - 1, 0))))
        self.changed.emit()

    def _mutate(self, fn):
        self.app.push_history()
        fn()
        self.refresh()

    def move_cursor(self, dr, dc):
        cur = self.currentIndex()
        r = max(0, min(self.ws.rows - 1, (cur.row() if cur.isValid() else 0) + dr))
        c = max(0, min(len(self.ws.cols) - 1, (cur.column() if cur.isValid() else 0) + dc))
        self.setCurrentIndex(self.model_.index(r, c))

    def selected_rect(self):
        idx = self.selectedIndexes()
        if not idx:
            cur = self.currentIndex()
            return (cur.row(), cur.column(), cur.row(), cur.column()) if cur.isValid() else None
        rs = [i.row() for i in idx]
        cs = [i.column() for i in idx]
        return min(rs), min(cs), max(rs), max(cs)

    def _emit_stats(self, *_):
        if self.ws is None:
            return
        idx = self.selectedIndexes()
        vals = []
        if len(idx) > 1:
            for i in idx[:200000]:
                c = self.ws.cols[i.column()]
                if c.numeric and i.row() < len(c.values) and c.values[i.row()] is not None:
                    vals.append(c.values[i.row()])
        self.selection_stats.emit((len(vals), sum(vals), sum(vals) / len(vals)) if vals else None)

    def address(self) -> tuple[str, str]:
        cur = self.currentIndex()
        if not cur.isValid() or self.ws is None or not self.ws.cols:
            return "", ""
        c = self.ws.cols[cur.column()]
        return f"{c.name} · row {cur.row() + 1}", c.display(cur.row())

    # ------------------------------------------------------------------ keyboard
    def keyPressEvent(self, ev):
        if ev.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            return
        if ev.matches(QKeySequence.StandardKey.Cut):
            self.copy()
            self.clear_selection()
            return
        if ev.matches(QKeySequence.StandardKey.Paste):
            self.paste()
            return
        if ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.state() != QAbstractItemView.State.EditingState:
            self.clear_selection()
            return
        if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.state() != QAbstractItemView.State.EditingState:
            self.move_cursor(-1 if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1, 0)
            return
        super().keyPressEvent(ev)

    def copy(self):
        r = self.selected_rect()
        if not r:
            return
        r0, c0, r1, c1 = r
        lines = ["\t".join(self.ws.cols[c].display(rr) for c in range(c0, c1 + 1)) for rr in range(r0, r1 + 1)]
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.app.notify(f"Copied {r1 - r0 + 1} × {c1 - c0 + 1} cells")

    def clear_selection(self):
        r = self.selected_rect()
        if not r:
            return
        r0, c0, r1, c1 = r
        sel = {(i.row(), i.column()) for i in self.selectedIndexes()} or {(r0, c0)}

        def go():
            for rr, cc in sel:
                self.ws.cols[cc].clear(rr)
        self._mutate(go)

    def paste(self):
        text = QGuiApplication.clipboard().text()
        if not text:
            return
        cur = self.currentIndex()
        r0, c0 = (cur.row(), cur.column()) if cur.isValid() else (0, 0)
        rows = [ln.split("\t") for ln in text.rstrip("\r\n").replace("\r\n", "\n").split("\n")]

        def go():
            ws = self.ws
            ws.ensure_rows(r0 + len(rows) + 10)
            need = c0 + max(len(r) for r in rows)
            while len(ws.cols) < need:
                ws.add_col()
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    ws.cols[c0 + j].set_str(r0 + i, v)
        self._mutate(go)
        self.app.notify(f"Pasted {len(rows)} × {max(len(r) for r in rows)} cells")

    def select_all_cells(self):
        self.selectAll()

    # ------------------------------------------------------------------ menus
    def rename_column(self, c):
        if not (0 <= c < len(self.ws.cols)):
            return
        name, ok = QInputDialog.getText(self, "Rename column", "Column name:", text=self.ws.cols[c].name)
        name = name.strip()
        if ok and name and name != self.ws.cols[c].name:
            if any(i != c and col.name.lower() == name.lower() for i, col in enumerate(self.ws.cols)):
                QMessageBox.warning(self, "Rename column", f"A column named “{name}” already exists.")
                return
            self._mutate(lambda: setattr(self.ws.cols[c], "name", name))

    def _col_menu(self, pos):
        c = self.horizontalHeader().logicalIndexAt(pos)
        m = QMenu(self)
        if 0 <= c < len(self.ws.cols):
            col = self.ws.cols[c]
            m.addAction("Rename…", lambda: self.rename_column(c))
            m.addSeparator()
            m.addAction("Sort ascending", lambda: self._mutate(lambda: self.ws.sort_by(c, False)))
            m.addAction("Sort descending", lambda: self._mutate(lambda: self.ws.sort_by(c, True)))
            m.addSeparator()
            if col.numeric:
                m.addAction("Convert to text", lambda: self._mutate(col.to_text))
            else:
                m.addAction("Convert to numeric", lambda: self._convert_numeric(c))
            m.addAction("Insert column", lambda: self._mutate(lambda: self.ws.insert_col(c)))
            m.addAction("Clear column", lambda: self._mutate(lambda: [col.clear(r) for r in range(len(col.values))]))
            m.addAction("Delete column", lambda: self._mutate(lambda: self.ws.delete_col(c)))
            m.addSeparator()
        m.addAction("Add column", lambda: self._mutate(self.ws.add_col))
        m.exec(self.horizontalHeader().mapToGlobal(pos))

    def _convert_numeric(self, c):
        bad = []
        self._mutate(lambda: bad.append(self.ws.cols[c].to_numeric()))
        if bad and bad[0]:
            self.app.notify(f"Converted to numeric — {bad[0]} cell(s) could not be parsed and are now missing")

    def _row_menu(self, pos):
        r = self.verticalHeader().logicalIndexAt(pos)
        if r < 0:
            return
        m = QMenu(self)
        m.addAction("Insert row above", lambda: self._mutate(lambda: self.ws.insert_row(r)))
        m.addAction("Delete row", lambda: self._mutate(lambda: self.ws.delete_row(r)))
        m.exec(self.verticalHeader().mapToGlobal(pos))
