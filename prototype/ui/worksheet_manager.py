from PyQt6.QtWidgets import QTabWidget, QTableWidget, QTableWidgetItem, QMessageBox, QApplication
from PyQt6.QtGui import QKeySequence

class DataTableWidget(QTableWidget):
    """Custom Table Widget supporting Excel-style Copy and Paste."""
    def __init__(self, rows, cols, parent=None):
        super().__init__(rows, cols, parent)

        self.horizontalHeader().setSectionsClickable(True)
        self.horizontalHeader().sectionClicked.connect(self.selectColumn)

    def keyPressEvent(self, event):
        # Handle Copy (Ctrl+C)
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selection()
        # Handle Paste (Ctrl+V)
        elif event.matches(QKeySequence.StandardKey.Paste):
            self.paste_selection()
        # Default behavior for other keys
        else:
            super().keyPressEvent(event)

    def copy_selection(self):
        selection = self.selectedIndexes()
        if not selection:
            return
        
        # Sort by row, then column
        selection.sort(key=lambda index: (index.row(), index.column()))
        
        copy_text = ""
        prev_row = selection[0].row()
        
        for index in selection:
            if index.row() != prev_row:
                copy_text += "\n"
                prev_row = index.row()
            elif index != selection[0]:
                copy_text += "\t"
                
            item = self.item(index.row(), index.column())
            copy_text += item.text() if item else ""
            
        QApplication.clipboard().setText(copy_text)

    def paste_selection(self):
        text = QApplication.clipboard().text()
        if not text:
            return
        
        # Start pasting from the currently selected cell
        current_row = self.currentRow()
        current_col = self.currentColumn()
        
        if current_row < 0 or current_col < 0:
            current_row, current_col = 0, 0
            
        # Parse clipboard text (handles Excel/Minitab tab-separated rows)
        lines = text.strip('\n').split('\n')
        for r, line in enumerate(lines):
            cells = line.split('\t')
            for c, cell_text in enumerate(cells):
                row = current_row + r
                col = current_col + c
                
                # Expand rows if we paste beyond current capacity
                if row >= self.rowCount():
                    self.insertRow(self.rowCount())
                    
                if col < self.columnCount():
                    self.setItem(row, col, QTableWidgetItem(cell_text))


class MultiWorksheetManager(QTabWidget):
    """Tab manager for managing multiple active data spreadsheets."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabsClosable(True)
        self.tabCloseRequested.connect(self.close_tab)

    def add_worksheet(self, title: str = None):
        if not title:
            title = f"Sheet{self.count() + 1}"

        # Use our new DataTableWidget instead of standard QTableWidget
        table = DataTableWidget(50, 12) 
        table.setHorizontalHeaderLabels([f"C{i+1}" for i in range(12)])
        
        self.addTab(table, title)
        self.setCurrentWidget(table)

    def close_tab(self, index: int):
        if self.count() > 1:
            self.removeTab(index)
        else:
            QMessageBox.warning(self, "OpenTab", "At least one active worksheet must remain open.")