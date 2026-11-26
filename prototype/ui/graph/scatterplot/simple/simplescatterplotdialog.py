from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, 
    QLabel, QComboBox, QMessageBox, QGridLayout, QGroupBox, QColorDialog
)
from PyQt6.QtGui import QColor

class SimpleScatterplotDialog(QDialog):
    """Step 2 / Edit Mode: Select X-axis, Y-axis, Dot Shape, and Color."""
    def __init__(self, available_columns: list, current_config: dict = None, parent=None):
        super().__init__(parent)
        self.columns = available_columns
        self.config = current_config or {}
        
        # Load existing config if editing, otherwise defaults
        self.selected_color = self.config.get("dot_color", "#38bdf8")
        self.selected_shape = self.config.get("dot_shape", "o")
        self.selected_x = self.config.get("x", "-- Select X --")
        self.selected_y = self.config.get("y", "-- Select Y --")
        
        self.setWindowTitle("Simple Scatterplot Configuration")
        self.setFixedSize(420, 320)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # 1. Variables
        var_group = QGroupBox("1. Select Axes Variables")
        var_layout = QGridLayout(var_group)

        var_layout.addWidget(QLabel("X-Axis Variable (Predictor):"), 0, 0)
        self.combo_x = QComboBox()
        self.combo_x.addItems(["-- Select X --"] + self.columns)
        if self.selected_x in self.columns:
            self.combo_x.setCurrentText(self.selected_x)
        var_layout.addWidget(self.combo_x, 0, 1)

        var_layout.addWidget(QLabel("Y-Axis Variable (Response):"), 1, 0)
        self.combo_y = QComboBox()
        self.combo_y.addItems(["-- Select Y --"] + self.columns)
        if self.selected_y in self.columns:
            self.combo_y.setCurrentText(self.selected_y)
        var_layout.addWidget(self.combo_y, 1, 1)

        layout.addWidget(var_group)

        # 2. Aesthetics
        style_group = QGroupBox("2. Scatter Dot Aesthetics")
        style_layout = QGridLayout(style_group)

        style_layout.addWidget(QLabel("Shape of Scatter Dots:"), 0, 0)
        self.combo_shape = QComboBox()
        self.shape_options = {
            "Circle (●)": "o", "Square (■)": "s", "Triangle (▲)": "^",
            "Diamond (◆)": "D", "Cross (x)": "x", "Plus (+)": "+"
        }
        self.combo_shape.addItems(list(self.shape_options.keys()))
        
        # Pre-select shape if editing
        for text, shape_val in self.shape_options.items():
            if shape_val == self.selected_shape:
                self.combo_shape.setCurrentText(text)
                
        style_layout.addWidget(self.combo_shape, 0, 1)

        style_layout.addWidget(QLabel("Dot Color:"), 1, 0)
        self.btn_color = QPushButton("🎨 Pick Color")
        self.update_color_button_style()
        self.btn_color.clicked.connect(self.choose_color)
        style_layout.addWidget(self.btn_color, 1, 1)

        layout.addWidget(style_group)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_ok = QPushButton("OK")
        btn_cancel = QPushButton("Cancel")
        btn_ok.clicked.connect(self.validate_and_accept)
        btn_cancel.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_ok)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.selected_color), self, "Select Dot Color")
        if color.isValid():
            self.selected_color = color.name()
            self.update_color_button_style()

    def update_color_button_style(self):
        self.btn_color.setStyleSheet(
            f"background-color: {self.selected_color}; color: #000000; "
            f"font-weight: bold; border-radius: 4px; padding: 6px 12px;"
        )

    def validate_and_accept(self):
        if self.combo_x.currentIndex() == 0 or self.combo_y.currentIndex() == 0:
            QMessageBox.warning(self, "Selection Error", "Please select both X and Y variables.")
            return
        if self.combo_x.currentText() == self.combo_y.currentText():
            QMessageBox.warning(self, "Selection Error", "X-axis and Y-axis cannot be the same column.")
            return
        self.accept()

    def get_selections(self) -> dict:
        return {
            "type": "Simple",
            "x": self.combo_x.currentText(),
            "y": self.combo_y.currentText(),
            "dot_shape": self.shape_options[self.combo_shape.currentText()],
            "dot_color": self.selected_color
        }