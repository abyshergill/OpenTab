"""Spreadsheet widget: Minitab two-band column header (ID + editable name row), '*' missing cells, TSV copy/paste, menus."""
from __future__ import annotations

from PyQt6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetrics, QGuiApplication, QKeySequence, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractItemDelegate,
    QAbstractItemView,
    QHeaderView,
    QInputDialog,
    QLineEdit,
    QMenu,
    QMessageBox,
    QStyledItemDelegate,
    QTableView,
)

from ..automation import COMMANDS, SheetAPI, column_ref
from .. import output as O
from .. import stats as S
from ..data import Worksheet, fmt_num, is_default_col_name


class WorksheetModel(QAbstractTableModel):
    edited = pyqtSignal()

    def __init__(self, app):
        super().__init__()
        self.app = app  # MainWindow: provides .ws(), .push_history(), .pal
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
        r = index.row()
        if role == Qt.ItemDataRole.EditRole:
            return col.display(r)
        if role == Qt.ItemDataRole.DisplayRole:
            val = col.display(r)
            if val == "" and col.numeric and r < col.used_len():
                return "*"
            return val
        if role == Qt.ItemDataRole.ForegroundRole:
            if col.numeric and col.display(r) == "" and r < col.used_len():
                return QBrush(QColor(self.app.pal.muted))
        if role == Qt.ItemDataRole.FontRole:
            if col.numeric and col.display(r) == "" and r < col.used_len():
                f = QFont()
                f.setItalic(True)
                return f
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
                tag = self.ws.col_tag(section)
                cname = self.ws.custom_col_name(section)
                return f"{tag}\n{cname}" if cname else tag
            return str(section + 1)
        if role == Qt.ItemDataRole.ForegroundRole and orientation == Qt.Orientation.Horizontal:
            pal = self.app.pal
            if section < len(self.ws.cols):
                return QBrush(QColor(pal.text if self.ws.cols[section].numeric else pal.warn))
        if role == Qt.ItemDataRole.ToolTipRole and orientation == Qt.Orientation.Horizontal and section < len(self.ws.cols):
            c = self.ws.cols[section]
            tag = self.ws.col_tag(section)
            cname = self.ws.custom_col_name(section)
            title = f"{tag}  ({cname})" if cname else f"{tag}  (unnamed)"
            n = c.used_len()
            extra = ""
            if c.numeric and n:
                x = self.ws.nums(section)
                if x:
                    st = fmt_num(S.sd(x)) if len(x) > 1 else "*"
                    extra = f"\nN = {len(x)}  ·  Missing = {n - len(x)}\nMean = {fmt_num(S.mean(x))}  ·  StDev = {st}"
            return f"{title} — {'numeric' if c.numeric else 'text'}{extra}\nClick the name cell to select it, then type or double-click to name · right-click for options"
        return None

    def flags(self, index):
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        col = self.ws.cols[index.column()]
        sval = str(value)
        if col.display(index.row()) == sval or (col.numeric and col.is_blank(index.row()) and sval.strip() in ("", "*")):
            return False
        self.app.push_history()
        was_numeric = col.numeric
        col.set_str(index.row(), sval)
        if index.row() >= self.ws.rows - 2:
            self.beginInsertRows(QModelIndex(), self.ws.rows, self.ws.rows + 19)
            self.ws.ensure_rows(self.ws.rows + 20)
            self.endInsertRows()
        if was_numeric != col.numeric:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, index.column(), index.column())
        self.dataChanged.emit(self.index(0, index.column()), self.index(self.ws.rows - 1, index.column()))
        self.app.extensions.record("set_cell", index.row()+1, column_ref(self.ws,index.column()), sval)
        self.edited.emit()
        return True


class MinitabHeaderView(QHeaderView):
    """Minitab-style two-band horizontal header:
    - Top band: Column ID tag (`C1`, `C2-T`, `C3`…) — click to select entire column.
    - Bottom band: Dedicated Column Name row (blank when unnamed). It behaves like a worksheet cell: one click
      selects it; double-click, F2 or typing edits it; arrows / Tab move; Delete clears; Ctrl+V pastes.
    """

    def __init__(self, grid: "Grid"):
        super().__init__(Qt.Orientation.Horizontal, grid)
        self.grid = grid
        self._hover_sec = -1
        self._hover_bottom = False
        self._edit_sec: int | None = None
        self._name_sel: int | None = None  # name cell selected (not editing), like a selected worksheet cell
        self._committing = False
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.setSectionsClickable(True)
        self.setHighlightSections(True)
        self.setDefaultSectionSize(112)

        self._editor = QLineEdit(self.viewport())
        self._editor.setObjectName("headerNameEdit")
        self._editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._editor.setPlaceholderText("Column name…")
        self._editor.hide()
        self._editor.installEventFilter(self)
        self._editor.editingFinished.connect(self._finish_inline_edit)

        self.sectionResized.connect(lambda *_: self._reposition_editor())
        self.geometriesChanged.connect(self._reposition_editor)

    def _band_height(self) -> int:
        zoom = getattr(self.grid.app, "zoom", 1.0)
        return max(46, int(round(50 * zoom)))

    def sizeHint(self) -> QSize:
        s = super().sizeHint()
        s.setHeight(self._band_height())
        return s

    def _is_col_selected(self, logical_idx: int) -> bool:
        sm = self.grid.selectionModel()
        if sm is None:
            return False
        if sm.isColumnSelected(logical_idx, QModelIndex()):
            return True
        cur = sm.currentIndex()
        return cur.isValid() and cur.column() == logical_idx

    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        if not rect.isValid():
            return
        ws = self.grid.ws
        pal = self.grid.app.pal
        painter.save()

        mid_y = rect.top() + rect.height() // 2
        top_rect = QRect(rect.left(), rect.top(), rect.width(), mid_y - rect.top())
        bot_rect = QRect(rect.left(), mid_y, rect.width(), rect.bottom() - mid_y + 1)

        selected = self._is_col_selected(logicalIndex)
        hovered = self._hover_sec == logicalIndex

        top_bg = QColor(pal.accent_soft if selected else (pal.card_alt if hovered and not self._hover_bottom else pal.panel))
        bot_bg = QColor(pal.accent_soft if (selected and hovered and self._hover_bottom) else (pal.card if hovered and self._hover_bottom else pal.card_alt))

        painter.fillRect(top_rect, top_bg)
        painter.fillRect(bot_rect, bot_bg)

        border_pen = QPen(QColor(pal.border), 1)
        painter.setPen(border_pen)
        # Horizontal divider between ID row (C1 / C2-T) and Column Name row
        painter.drawLine(rect.left(), mid_y, rect.right(), mid_y)
        # Right column divider and bottom header border
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        if selected:
            acc_pen = QPen(QColor(pal.accent), 2)
            painter.setPen(acc_pen)
            painter.drawLine(rect.left() + 1, rect.top() + 1, rect.right() - 1, rect.top() + 1)

        if ws is not None and 0 <= logicalIndex < len(ws.cols):
            col = ws.cols[logicalIndex]
            tag = ws.col_tag(logicalIndex)
            cname = ws.custom_col_name(logicalIndex)

            # Top band: C1, C2-T, C3...
            f_top = QFont(self.font())
            f_top.setBold(True)
            painter.setFont(f_top)
            painter.setPen(QColor(pal.text if col.numeric else pal.warn))
            painter.drawText(top_rect.adjusted(4, 0, -4, 0), Qt.AlignmentFlag.AlignCenter, tag)

            # Bottom band: user-assigned column name (completely blank if default C1/C2!)
            if cname and self._edit_sec != logicalIndex:
                f_bot = QFont(self.font())
                f_bot.setBold(False)
                painter.setFont(f_bot)
                painter.setPen(QColor(pal.text))
                fm = QFontMetrics(f_bot)
                txt_rect = bot_rect.adjusted(6, 0, -6, -1)
                elided = fm.elidedText(cname, Qt.TextElideMode.ElideRight, max(10, txt_rect.width()))
                painter.drawText(txt_rect, Qt.AlignmentFlag.AlignCenter, elided)

            if self._name_sel == logicalIndex and self._edit_sec != logicalIndex:
                painter.setPen(QPen(QColor(pal.accent), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(bot_rect.adjusted(1, 1, -2, -2))

        painter.restore()

    # ------------------------------------------------------------------ inline name editing & mouse
    def _near_resize_handle(self, pos) -> bool:
        if self.cursor().shape() in (Qt.CursorShape.SplitHCursor, Qt.CursorShape.SizeHorCursor):
            return True
        sec = self.logicalIndexAt(pos)
        if sec < 0:
            return False
        x = self.sectionViewportPosition(sec)
        w = self.sectionSize(sec)
        return abs(pos.x() - (x + w)) <= 5 or (pos.x() - x <= 4 and self.visualIndex(sec) > 0)

    def mouseMoveEvent(self, ev):
        super().mouseMoveEvent(ev)
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        sec = self.logicalIndexAt(pos)
        bot = pos.y() >= self.height() // 2
        if (sec, bot) != (self._hover_sec, self._hover_bottom):
            self._hover_sec, self._hover_bottom = sec, bot
            self.viewport().update()

    def leaveEvent(self, ev):
        super().leaveEvent(ev)
        if self._hover_sec != -1:
            self._hover_sec = -1
            self.viewport().update()

    def mousePressEvent(self, ev):
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        if ev.button() == Qt.MouseButton.LeftButton and not self._near_resize_handle(pos):
            sec = self.logicalIndexAt(pos)
            if sec >= 0 and pos.y() >= self.height() // 2:
                if self._edit_sec is not None and self._edit_sec != sec:
                    self._finish_inline_edit()
                if self._edit_sec != sec:
                    self.select_name_cell(sec)
                ev.accept()
                return
        self._set_name_sel(None)
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        if ev.button() == Qt.MouseButton.LeftButton and not self._near_resize_handle(pos):
            sec = self.logicalIndexAt(pos)
            if sec >= 0:
                self.start_inline_edit(sec)
                ev.accept()
                return
        super().mouseDoubleClickEvent(ev)

    # ------------------------------------------------------------------ name cell selection (single click)
    def _set_name_sel(self, sec: int | None) -> None:
        if sec != self._name_sel:
            self._name_sel = sec
            self.viewport().update()

    def select_name_cell(self, sec: int) -> None:
        ws = self.grid.ws
        if ws is None or not (0 <= sec < len(ws.cols)):
            return
        self.grid.clearSelection()  # only one thing looks selected: this name cell
        self._set_name_sel(sec)
        self.setFocus(Qt.FocusReason.MouseFocusReason)

    def _next_visible(self, sec: int, delta: int) -> int:
        n = len(self.grid.ws.cols) if self.grid.ws is not None else 0
        nxt = sec + delta
        while 0 <= nxt < n and self.grid.isColumnHidden(nxt):
            nxt += delta
        return nxt if 0 <= nxt < n else sec

    def event(self, ev):
        # Qt uses Tab for focus changes before keyPressEvent sees it; a selected name cell needs it to move along.
        if (ev.type() == QEvent.Type.KeyPress and self._name_sel is not None and self._edit_sec is None
                and ev.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)):
            self.keyPressEvent(ev)
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        sec = self._name_sel
        if sec is None or self._edit_sec is not None:
            super().keyPressEvent(ev)
            return
        k, mods = ev.key(), ev.modifiers()
        if ev.matches(QKeySequence.StandardKey.Paste):
            text = QGuiApplication.clipboard().text()
            if any(x in text for x in ("\t", "\n", "\r")):
                self._set_name_sel(None)
                self.grid.paste(True, sec)
            elif text.strip():
                self.grid.apply_column_name(sec, text.strip())
                self.viewport().update()
        elif k == Qt.Key.Key_F2:
            self.start_inline_edit(sec)
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.grid.apply_column_name(sec, "")
            self.viewport().update()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_Backtab) or (k == Qt.Key.Key_Tab and mods & Qt.KeyboardModifier.ShiftModifier):
            self._set_name_sel(self._next_visible(sec, -1))
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Tab):
            self._set_name_sel(self._next_visible(sec, 1))
        elif k in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            self._set_name_sel(None)
            if k != Qt.Key.Key_Escape:
                self.grid.setCurrentIndex(self.grid.model_.index(0, sec))
            self.grid.setFocus()
        elif ev.text() and ev.text().isprintable() and not mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            # Typing replaces the name, exactly like typing into a selected worksheet cell.
            self.start_inline_edit(sec)
            self._editor.setText(ev.text())
        else:
            super().keyPressEvent(ev)
            return
        ev.accept()

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        if self._edit_sec is None and not self._editor.hasFocus():
            self._set_name_sel(None)

    def _editor_rect(self, sec: int) -> QRect:
        mid_y = self.height() // 2
        x = self.sectionViewportPosition(sec)
        w = self.sectionSize(sec)
        return QRect(x + 1, mid_y + 1, max(24, w - 2), max(18, self.height() - mid_y - 2))

    def _reposition_editor(self):
        if self._edit_sec is not None and self._editor.isVisible():
            self._editor.setGeometry(self._editor_rect(self._edit_sec))

    def start_inline_edit(self, sec: int) -> None:
        ws = self.grid.ws
        if ws is None or not (0 <= sec < len(ws.cols)):
            return
        if self._edit_sec is not None and self._edit_sec != sec:
            self._finish_inline_edit()
        self._edit_sec = sec
        self._name_sel = sec
        pal = self.grid.app.pal
        self._editor.setStyleSheet(
            f"QLineEdit#headerNameEdit {{ background: {pal.card}; color: {pal.text}; "
            f"border: 1.5px solid {pal.accent}; border-radius: 3px; padding: 0px 4px; font-weight: 600; }}"
        )
        self._editor.setGeometry(self._editor_rect(sec))
        self._editor.setText(ws.custom_col_name(sec))
        self._editor.show()
        self._editor.raise_()
        self._editor.setFocus()
        self._editor.selectAll()
        self.viewport().update()

    def _cancel_inline_edit(self) -> None:
        self._committing = True
        try:
            self._edit_sec = None
            self._name_sel = None
            self._editor.hide()
            self.viewport().update()
            self.grid.setFocus()
        finally:
            self._committing = False

    def _finish_inline_edit(self, move_delta: int = 0, enter_cell: bool = False) -> None:
        if self._committing or self._edit_sec is None:
            return
        self._committing = True
        sec = self._edit_sec
        txt = self._editor.text().strip()
        self._edit_sec = None
        self._name_sel = None
        self._editor.hide()
        try:
            self.grid.apply_column_name(sec, txt)
        finally:
            self._committing = False
        self.viewport().update()

        if move_delta != 0 and self.grid.ws is not None:
            nxt = sec + move_delta
            while 0 <= nxt < len(self.grid.ws.cols) and self.grid.isColumnHidden(nxt):
                nxt += move_delta
            if 0 <= nxt < len(self.grid.ws.cols):
                self.start_inline_edit(nxt)
                return
        if enter_cell and self.grid.ws is not None and 0 <= sec < len(self.grid.ws.cols):
            self.grid.setCurrentIndex(self.grid.model_.index(0, sec))
            self.grid.setFocus()

    def eventFilter(self, obj, ev):
        if obj is self._editor and ev.type() == QEvent.Type.KeyPress:
            k = ev.key()
            if ev.matches(QKeySequence.StandardKey.Paste) and any(x in QGuiApplication.clipboard().text() for x in ('\t','\n','\r')):
                sec = self._edit_sec
                self._cancel_inline_edit()
                self.grid.paste(True, sec)
                return True
            if k == Qt.Key.Key_Escape:
                self._cancel_inline_edit()
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._finish_inline_edit(enter_cell=True)
                return True
            if k == Qt.Key.Key_Tab:
                self._finish_inline_edit(move_delta=-1 if (ev.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1)
                return True
            if k == Qt.Key.Key_Backtab:
                self._finish_inline_edit(move_delta=-1)
                return True
        return super().eventFilter(obj, ev)


class CellDelegate(QStyledItemDelegate):
    """Enter commits and moves down, Tab commits and moves right, like Minitab / Excel."""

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
        self.header_view = MinitabHeaderView(self)
        self.setHorizontalHeader(self.header_view)

        self.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self.selectionModel().currentChanged.connect(lambda *_: self.header_view.viewport().update())
        self.model_.edited.connect(self.changed)
        self.setItemDelegate(CellDelegate(self))
        self.setAlternatingRowColors(True)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.AnyKeyPressed
            | QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)

        hh = self.horizontalHeader()
        hh.setDefaultSectionSize(112)
        hh.setMinimumHeight(50)
        hh.setSectionsClickable(True)
        hh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._col_menu)

        vh = self.verticalHeader()
        vh.setDefaultSectionSize(25)
        vh.setMinimumWidth(42)
        vh.setDefaultAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        vh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        vh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        vh.customContextMenuRequested.connect(self._row_menu)
        self.setCornerButtonEnabled(True)

        corner = self.findChild(QAbstractButton)
        if corner is not None:
            corner.setToolTip("Select all cells · Minitab downward entry mode (↓)")
            corner.installEventFilter(self)
            self._corner_btn = corner
        else:
            self._corner_btn = None

    def eventFilter(self, obj, ev):
        if getattr(self, "_corner_btn", None) is obj and ev.type() == QEvent.Type.Paint:
            pal = self.app.pal
            r = obj.rect()
            mid_y = r.top() + r.height() // 2
            top_r = QRect(r.left(), r.top(), r.width(), mid_y - r.top())
            bot_r = QRect(r.left(), mid_y, r.width(), r.bottom() - mid_y + 1)
            p = QPainter(obj)
            p.fillRect(top_r, QColor(pal.panel))
            p.fillRect(bot_r, QColor(pal.card_alt))
            p.setPen(QPen(QColor(pal.border), 1))
            p.drawLine(r.left(), mid_y, r.right(), mid_y)
            p.drawLine(r.right(), r.top(), r.right(), r.bottom())
            p.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
            f = QFont(self.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(pal.muted))
            p.drawText(top_r, Qt.AlignmentFlag.AlignCenter, "↓")
            p.end()
            return True
        return super().eventFilter(obj, ev)

    def _on_selection_changed(self, *_):
        self.header_view.viewport().update()
        self._emit_stats()

    # ------------------------------------------------------------------ plumbing
    def set_sheet(self, ws):
        self.header_view._cancel_inline_edit()
        for c in range(self.model_.columnCount()):
            self.setColumnHidden(c, False)
        self.model_.set_sheet(ws)
        self.header_view.viewport().update()
        self._emit_stats()

    def hidden_column_count(self) -> int:
        return sum(1 for i in range(len(self.ws.cols)) if self.isColumnHidden(i))

    def hide_column(self, c: int):
        visible = [i for i in range(len(self.ws.cols)) if not self.isColumnHidden(i)]
        if len(visible) <= 1 and c in visible:
            self.app.notify("At least one column must remain visible")
            return
        self.setColumnHidden(c, True)
        self.app.notify(f"Hidden column {self.ws.col_tag(c)} (right-click any header to show hidden columns)")

    def show_all_columns(self):
        for i in range(len(self.ws.cols)):
            self.setColumnHidden(i, False)
        self.app.notify("All hidden columns restored")

    @property
    def ws(self) -> Worksheet:
        return self.model_.ws

    def refresh(self):
        cur = self.currentIndex()
        self.model_.refresh()
        self.header_view.viewport().update()
        if cur.isValid() and self.ws.cols:
            self.setCurrentIndex(
                self.model_.index(min(cur.row(), self.ws.rows - 1), min(cur.column(), max(len(self.ws.cols) - 1, 0)))
            )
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
        col_idx = cur.column()
        c = self.ws.cols[col_idx]
        tag = self.ws.col_tag(col_idx)
        cname = self.ws.custom_col_name(col_idx)
        addr = f"{tag} ({cname}) · Row {cur.row() + 1}" if cname else f"{tag} · Row {cur.row() + 1}"
        return addr, c.display(cur.row())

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

    def fill_down_selection(self):
        r = self.selected_rect()
        if not r:
            return
        r0, c0, r1, c1 = r
        if r1 <= r0:
            return

        self.app.push_history()
        api = SheetAPI(self.ws)
        for cc in range(c0,c1+1):
            ref = column_ref(self.ws,cc)
            api.fill_down(ref,r0+1,r1+1)
            self.app.extensions.record('fill_down',ref,r0+1,r1+1)
        self.refresh()

    def command(self,name,*args):
        try:
            # Validate on a private copy; one undo restores the entire operation.
            new = self.ws.clone()
            COMMANDS[name](SheetAPI(new), *args)
        except Exception as e:
            QMessageBox.warning(self,'Worksheet unchanged',str(e)); return False
        self.app.push_history()
        self.ws.cols, self.ws.rows = new.cols, new.rows
        self.app.extensions.record(name,*args)
        self.refresh()
        return True

    def promote(self):
        if QMessageBox.question(self,'Use first row as headings?',
                'Replace column names with the first data row and remove that row? Blank cells keep the existing name.') == QMessageBox.StandardButton.Yes:
            self.command('promote_headings')

    def paste(self, with_headings=False, header_col=None):
        text = QGuiApplication.clipboard().text()
        if not text: return
        cur = self.currentIndex()
        row = 1 if header_col is not None or not cur.isValid() else cur.row()+1
        col = header_col if header_col is not None else (cur.column() if cur.isValid() else 0)
        if self.command('paste',row,column_ref(self.ws,col),text,with_headings):
            self.app.notify('Pasted worksheet headings and data' if with_headings else 'Pasted cells')

    def select_all_cells(self):
        self.selectAll()

    # ------------------------------------------------------------------ column naming & menus
    def apply_column_name(self, c: int, raw_name: str) -> bool:
        if self.ws is None or not (0 <= c < len(self.ws.cols)):
            return False
        if raw_name.strip() == self.ws.custom_col_name(c):
            return False
        return self.command('rename',column_ref(self.ws,c),raw_name)

    def rename_column(self, c: int):
        if self.ws is None or not (0 <= c < len(self.ws.cols)):
            return
        cur_custom = self.ws.custom_col_name(c)
        name, ok = QInputDialog.getText(
            self,
            f"Name column {self.ws.col_tag(c)}",
            "Column name (leave blank to clear):",
            text=cur_custom,
        )
        if ok:
            self.apply_column_name(c, name)

    def _quick_col_summary(self, c: int):
        col = self.ws.cols[c]
        label = self.ws.custom_col_name(c) or self.ws.col_tag(c)
        if col.numeric:
            x = self.ws.nums(c)
            if not x:
                self.app.notify(f"Column “{label}” has no numeric observations.")
                return
            n_miss = max(0, self.ws.used_rows() - len(x))
            q1, med, q3 = S.quartiles(x)
            items = [
                ("N", str(len(x))), ("N*", str(n_miss)), ("Mean", fmt_num(S.mean(x))),
                ("StDev", fmt_num(S.sd(x)) if len(x) > 1 else "*"),
                ("Min", fmt_num(min(x))), ("Q1", fmt_num(q1)), ("Median", fmt_num(med)),
                ("Q3", fmt_num(q3)), ("Max", fmt_num(max(x))),
            ]
            self.app.add_output(f"Quick Summary: {label}", [O.Stats(items)])
        else:
            cats = [v for v in self.ws.cats(c) if v is not None]
            uniq = sorted(set(cats))
            rows = [[u, str(cats.count(u)), f"{100.0 * cats.count(u) / max(len(cats), 1):.1f}%"] for u in uniq]
            self.app.add_output(f"Tally: {label}", [O.table([label, "Count", "Percent"], rows)])

    def _col_menu(self, pos):
        c = self.horizontalHeader().logicalIndexAt(pos)
        m = QMenu(self)
        if 0 <= c < len(self.ws.cols):
            col = self.ws.cols[c]
            m.addAction("Edit column name inline", lambda: self.header_view.start_inline_edit(c))
            m.addAction("Rename column…", lambda: self.rename_column(c))
            if self.ws.custom_col_name(c):
                m.addAction("Clear column name", lambda: self.apply_column_name(c, ""))
            m.addAction("Quick column summary → Session", lambda: self._quick_col_summary(c))
            m.addSeparator()
            m.addAction("Sort worksheet ascending", lambda: self.command('sort',column_ref(self.ws,c),False))
            m.addAction("Sort worksheet descending", lambda: self.command('sort',column_ref(self.ws,c),True))
            m.addSeparator()
            if col.numeric:
                m.addAction("Convert to text (C-T)", lambda: self._mutate(col.to_text))
            else:
                m.addAction("Convert to numeric", lambda: self._convert_numeric(c))
            m.addAction("Insert column before", lambda: self._mutate(lambda: self.ws.insert_col(c)))
            m.addAction("Insert column after", lambda: self._mutate(lambda: self.ws.insert_col(c + 1)))
            m.addAction("Hide column", lambda: self.hide_column(c))
            m.addAction("Clear column", lambda: self._mutate(lambda: [col.clear(r) for r in range(len(col.values))]))
            m.addAction("Delete column", lambda: self._mutate(lambda: self.ws.delete_col(c)))
            m.addSeparator()
        n_hid = self.hidden_column_count()
        if n_hid:
            m.addAction(f"Show all hidden columns ({n_hid})", self.show_all_columns)
        m.addAction("Add column at end", lambda: self._mutate(self.ws.add_col))
        m.exec(self.horizontalHeader().mapToGlobal(pos))

    def _convert_numeric(self, c):
        bad = []
        self._mutate(lambda: bad.append(self.ws.cols[c].to_numeric()))
        if bad and bad[0]:
            self.app.notify(f"Converted to numeric — {bad[0]} cell(s) could not be parsed and are now missing (*)")

    def _row_menu(self, pos):
        r = self.verticalHeader().logicalIndexAt(pos)
        if r < 0:
            return
        m = QMenu(self)
        m.addAction("Insert row above", lambda: self._mutate(lambda: self.ws.insert_row(r)))
        m.addAction("Insert 5 rows above", lambda: self._mutate(lambda: [self.ws.insert_row(r) for _ in range(5)]))
        m.addSeparator()
        m.addAction("Delete row", lambda: self._mutate(lambda: self.ws.delete_row(r)))
        m.exec(self.verticalHeader().mapToGlobal(pos))
