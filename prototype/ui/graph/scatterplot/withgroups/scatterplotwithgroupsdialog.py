from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, 
    QLabel, QComboBox, QMessageBox, QGroupBox, QListWidget,
    QLineEdit, QAbstractItemView, QCheckBox
)
from PyQt6.QtCore import Qt

class ScatterPlotWithGroupsDialog(QDialog):
    def __init__(self, sheets_columns: dict, current_sheet: str, current_config: dict = None, parent=None):
        super().__init__(parent)
        self.sheets_columns = sheets_columns
        self.current_sheet = current_sheet
        self.config = current_config or {}
        
        # Load existing config if editing
        self.selected_x = self.config.get("x", "")
        self.selected_y = self.config.get("y", [])
        self.selected_group = self.config.get("group", "")
        self.selected_shape = self.config.get("dot_shape", "o")
        self.selected_palette = self.config.get("palette", "tab10")
        self.selected_sheet = self.config.get("worksheet", self.current_sheet)
        
        self.setWindowTitle("Scatterplot Setup (Multiple Y & Optional Groups)")
        self.setFixedSize(720, 580)
        
        
        self.init_ui()
        self.populate_existing_config()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        var_layout = QHBoxLayout()
        
        # Left: Worksheet Selection and All Columns
        col_container = QVBoxLayout()
        
        col_container.addWidget(QLabel("Select Worksheet:"))
        self.combo_sheet = QComboBox()
        self.combo_sheet.addItems(list(self.sheets_columns.keys()))
        self.combo_sheet.setCurrentText(self.selected_sheet)
        self.combo_sheet.currentTextChanged.connect(self.on_sheet_changed)
        col_container.addWidget(self.combo_sheet)
        
        col_container.addWidget(QLabel("Available Columns:"))
        self.list_all_cols = QListWidget()
        self.list_all_cols.addItems(self.sheets_columns.get(self.selected_sheet, []))
        self.list_all_cols.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        col_container.addWidget(self.list_all_cols)
        var_layout.addLayout(col_container, stretch=1)
        
        bucket_container = QVBoxLayout()
        
        # Y-Axis
        y_layout = QHBoxLayout()
        y_btn_layout = QVBoxLayout()
        self.btn_send_y = QPushButton("Y-Axis >>")
        self.btn_remove_y = QPushButton("<< Remove")
        self.btn_remove_y.setProperty("class", "remove-btn")
        self.btn_send_y.clicked.connect(self.assign_y)
        self.btn_remove_y.clicked.connect(self.remove_y)
        y_btn_layout.addWidget(self.btn_send_y)
        y_btn_layout.addWidget(self.btn_remove_y)
        y_btn_layout.addStretch()
        
        self.list_y = QListWidget()
        self.list_y.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        y_layout.addLayout(y_btn_layout)
        y_layout.addWidget(self.list_y)
        bucket_container.addWidget(QLabel("Response Variables (Multiple Y allowed):"))
        bucket_container.addLayout(y_layout)
        
        # X-Axis
        x_layout = QHBoxLayout()
        x_btn_layout = QVBoxLayout()
        self.btn_send_x = QPushButton("X-Axis >>")
        self.btn_remove_x = QPushButton("<< Clear")
        self.btn_remove_x.setProperty("class", "remove-btn")
        self.btn_send_x.clicked.connect(self.assign_x)
        self.btn_remove_x.clicked.connect(lambda: self.txt_x.clear())
        x_btn_layout.addWidget(self.btn_send_x)
        x_btn_layout.addWidget(self.btn_remove_x)
        
        self.txt_x = QLineEdit()
        self.txt_x.setReadOnly(True)
        self.txt_x.setPlaceholderText("Select one predictor...")
        x_layout.addLayout(x_btn_layout)
        x_layout.addWidget(self.txt_x)
        bucket_container.addWidget(QLabel("Predictor Variable (Single X):"))
        bucket_container.addLayout(x_layout)
        
        # Grouping
        g_layout = QHBoxLayout()
        g_btn_layout = QVBoxLayout()
        self.btn_send_g = QPushButton("Group  >>")
        self.btn_remove_g = QPushButton("<< Clear")
        self.btn_remove_g.setProperty("class", "remove-btn")
        self.btn_send_g.clicked.connect(self.assign_g)
        self.btn_remove_g.clicked.connect(lambda: self.txt_group.clear())
        g_btn_layout.addWidget(self.btn_send_g)
        g_btn_layout.addWidget(self.btn_remove_g)
        
        self.txt_group = QLineEdit()
        self.txt_group.setReadOnly(True)
        self.txt_group.setPlaceholderText("Categorical variable (Optional)...")
        g_layout.addLayout(g_btn_layout)
        g_layout.addWidget(self.txt_group)
        bucket_container.addWidget(QLabel("Grouping Variable:"))
        bucket_container.addLayout(g_layout)
        
        btn_clear = QPushButton("↺ Clear All Assignments")
        btn_clear.clicked.connect(self.clear_assignments)
        bucket_container.addWidget(btn_clear, alignment=Qt.AlignmentFlag.AlignRight)
        
        var_layout.addLayout(bucket_container, stretch=2)
        main_layout.addLayout(var_layout)
        
        # Aesthetics & Layout
        style_group = QGroupBox("Aesthetics & Layout")
        style_layout = QHBoxLayout(style_group)
        
        style_layout.addWidget(QLabel("Dot Shape:"))
        self.combo_shape = QComboBox()
        self.shape_options = {"Circle (●)": "o", "Square (■)": "s", "Triangle (▲)": "^", "Diamond (◆)": "D"}
        self.combo_shape.addItems(list(self.shape_options.keys()))
        style_layout.addWidget(self.combo_shape)
        
        style_layout.addWidget(QLabel("Color Palette:"))
        self.combo_palette = QComboBox()
        self.combo_palette.addItems(["tab10", "Set1", "Set2", "Dark2", "viridis"])
        style_layout.addWidget(self.combo_palette)

        chk_layout = QVBoxLayout()
        self.chk_overlay = QCheckBox("Overlay Multiple Ys on 1 Graph")
        self.chk_vary_shape = QCheckBox("Vary Shape by Group")
        self.chk_grid = QCheckBox("Show Grid Lines") 
        chk_layout.addWidget(self.chk_overlay)
        chk_layout.addWidget(self.chk_vary_shape)
        chk_layout.addWidget(self.chk_grid)
        style_layout.addLayout(chk_layout)
        
        main_layout.addWidget(style_group)
        
        btn_layout = QHBoxLayout()
        btn_ok = QPushButton("OK")
        btn_ok.setProperty("class", "action-btn") 
        btn_cancel = QPushButton("Cancel")
        btn_ok.clicked.connect(self.validate_and_accept)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_ok)
        main_layout.addLayout(btn_layout)

    def on_sheet_changed(self, sheet_name: str):
        """Update columns and clear assignments when a new sheet is selected."""
        self.list_all_cols.clear()
        self.list_all_cols.addItems(self.sheets_columns.get(sheet_name, []))
        self.clear_assignments()

    def populate_existing_config(self):
        if self.selected_x: self.txt_x.setText(self.selected_x)
        if self.selected_group: self.txt_group.setText(self.selected_group)
        if self.selected_y: self.list_y.addItems(self.selected_y)
        for text, shape_val in self.shape_options.items():
            if shape_val == self.selected_shape: self.combo_shape.setCurrentText(text)
        if self.selected_palette: self.combo_palette.setCurrentText(self.selected_palette)
        self.chk_overlay.setChecked(self.config.get("overlay", False))
        self.chk_vary_shape.setChecked(self.config.get("vary_shape", False))
        self.chk_grid.setChecked(self.config.get("show_grid", True))

    def assign_y(self):
        for item in self.list_all_cols.selectedItems():
            if not self.list_y.findItems(item.text(), Qt.MatchFlag.MatchExactly): self.list_y.addItem(item.text())
    def remove_y(self):
        for item in self.list_y.selectedItems(): self.list_y.takeItem(self.list_y.row(item))
    def assign_x(self):
        items = self.list_all_cols.selectedItems()
        if items: self.txt_x.setText(items[-1].text())
    def assign_g(self):
        items = self.list_all_cols.selectedItems()
        if items: self.txt_group.setText(items[-1].text())
    def clear_assignments(self):
        self.list_y.clear(); self.txt_x.clear(); self.txt_group.clear()

    def validate_and_accept(self):
        if not self.txt_x.text() or self.list_y.count() == 0:
            QMessageBox.warning(self, "Error", "X-Axis and at least one Y-Axis required.")
            return
        self.accept()

    def get_selections(self) -> dict:
        return {
            "type": "With Groups",
            "worksheet": self.combo_sheet.currentText(), # Capture selected sheet!
            "x": self.txt_x.text(),
            "y": [self.list_y.item(i).text() for i in range(self.list_y.count())],
            "group": self.txt_group.text(),
            "dot_shape": self.shape_options[self.combo_shape.currentText()],
            "palette": self.combo_palette.currentText(),
            "overlay": self.chk_overlay.isChecked(),
            "vary_shape": self.chk_vary_shape.isChecked(),
            "show_grid": self.chk_grid.isChecked()
        }