import sys
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QPushButton, 
    QLabel, QComboBox, QMessageBox, QGroupBox, QListWidget,
    QLineEdit, QAbstractItemView
)
from PyQt6.QtCore import Qt

class ScatterPlotWithGroupsDialog(QDialog):
    """Professional Configuration Dialog for Scatterplots using Variable Routing."""
    def __init__(self, available_columns: list, current_config: dict = None, parent=None):
        super().__init__(parent)
        self.columns = available_columns
        self.config = current_config or {}
        
        self.setWindowTitle("Scatterplot with Groups - Setup")
        self.setFixedSize(680, 520)
        
        # Apply a sleek, modern stylesheet to make it feel like a premium tool
        self.setStyleSheet("""
            QDialog {
                background-color: #f8fafc;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                margin-top: 10px;
                background-color: #ffffff;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                color: #0f172a;
            }
            QListWidget, QLineEdit, QComboBox {
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 4px;
                background-color: #ffffff;
            }
            QPushButton {
                background-color: #f1f5f9;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 6px 12px;
                font-weight: bold;
                color: #334155;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
            }
            QPushButton.action-btn {
                background-color: #3b82f6;
                color: white;
                border: none;
            }
            QPushButton.action-btn:hover {
                background-color: #2563eb;
            }
        """)
        
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        
        # --- TOP SECTION: Variable Routing (SPSS/Minitab Style) ---
        var_layout = QHBoxLayout()
        
        # Left: All Columns
        col_container = QVBoxLayout()
        col_container.addWidget(QLabel("Available Columns:"))
        self.list_all_cols = QListWidget()
        self.list_all_cols.addItems(self.columns)
        self.list_all_cols.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        col_container.addWidget(self.list_all_cols)
        var_layout.addLayout(col_container, stretch=1)
        
        # Right: Target Buckets
        bucket_container = QVBoxLayout()
        
        # Y-Axis (Multiple support)
        y_layout = QHBoxLayout()
        self.btn_send_y = QPushButton("Y-Axis ➔")
        self.btn_send_y.clicked.connect(self.assign_y)
        self.list_y = QListWidget()
        
        y_layout.addWidget(self.btn_send_y)
        y_layout.addWidget(self.list_y)
        bucket_container.addWidget(QLabel("Response Variables (Multiple Y allowed):"))
        bucket_container.addLayout(y_layout)
        
        # X-Axis (Single)
        x_layout = QHBoxLayout()
        self.btn_send_x = QPushButton("X-Axis ➔")
        self.btn_send_x.clicked.connect(self.assign_x)
        self.txt_x = QLineEdit()
        self.txt_x.setReadOnly(True)
        self.txt_x.setPlaceholderText("Select one predictor...")
        
        x_layout.addWidget(self.btn_send_x)
        x_layout.addWidget(self.txt_x)
        bucket_container.addWidget(QLabel("Predictor Variable (Single X):"))
        bucket_container.addLayout(x_layout)
        
        # Grouping (Single)
        g_layout = QHBoxLayout()
        self.btn_send_g = QPushButton("Group  ➔")
        self.btn_send_g.clicked.connect(self.assign_g)
        self.txt_group = QLineEdit()
        self.txt_group.setReadOnly(True)
        self.txt_group.setPlaceholderText("Categorical variable...")
        
        g_layout.addWidget(self.btn_send_g)
        g_layout.addWidget(self.txt_group)
        bucket_container.addWidget(QLabel("Grouping Variable:"))
        bucket_container.addLayout(g_layout)
        
        # Clear Button
        btn_clear = QPushButton("↺ Clear Assignments")
        btn_clear.clicked.connect(self.clear_assignments)
        bucket_container.addWidget(btn_clear, alignment=Qt.AlignmentFlag.AlignRight)
        
        var_layout.addLayout(bucket_container, stretch=2)
        main_layout.addLayout(var_layout)
        
        # --- BOTTOM SECTION: Aesthetics ---
        style_group = QGroupBox("Aesthetics & Styling")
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
        
        main_layout.addWidget(style_group)
        
        # --- ACTION BUTTONS ---
        btn_layout = QHBoxLayout()
        btn_ok = QPushButton("Generate Graph")
        btn_ok.setProperty("class", "action-btn") # Hooks into the stylesheet for the blue look
        btn_cancel = QPushButton("Cancel")
        
        btn_ok.clicked.connect(self.validate_and_accept)
        btn_cancel.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_ok)
        main_layout.addLayout(btn_layout)

    # --- Routing Logic Methods ---
    def assign_y(self):
        for item in self.list_all_cols.selectedItems():
            if not self.list_y.findItems(item.text(), Qt.MatchFlag.MatchExactly):
                self.list_y.addItem(item.text())

    def assign_x(self):
        items = self.list_all_cols.selectedItems()
        if items:
            self.txt_x.setText(items[-1].text()) # Takes the last clicked item if multiple selected

    def assign_g(self):
        items = self.list_all_cols.selectedItems()
        if items:
            self.txt_group.setText(items[-1].text())

    def clear_assignments(self):
        self.list_y.clear()
        self.txt_x.clear()
        self.txt_group.clear()

    # --- Validation & Output ---
    def validate_and_accept(self):
        if not self.txt_x.text():
            QMessageBox.warning(self, "Error", "An X-Axis variable is required.")
            return
        if not self.txt_group.text():
            QMessageBox.warning(self, "Error", "A Grouping variable is required.")
            return
        if self.list_y.count() == 0:
            QMessageBox.warning(self, "Error", "At least one Y-Axis variable is required.")
            return
            
        x_val = self.txt_x.text()
        g_val = self.txt_group.text()
        y_vals = [self.list_y.item(i).text() for i in range(self.list_y.count())]
        
        if x_val == g_val or x_val in y_vals or g_val in y_vals:
            QMessageBox.warning(self, "Logic Error", "Variables cannot overlap. X, Y, and Group must be unique.")
            return
            
        self.accept()

    def get_selections(self) -> dict:
        return {
            "type": "With Groups",
            "x": self.txt_x.text(),
            "y": [self.list_y.item(i).text() for i in range(self.list_y.count())],
            "group": self.txt_group.text(),
            "dot_shape": self.shape_options[self.combo_shape.currentText()],
            "palette": self.combo_palette.currentText()
        }


# ==============================================================================
# MAIN TEST RUNNER
# ==============================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Mock worksheet columns for testing
    mock_columns = ["Sales", "Advertising", "Region", "Year", "Cost", "Profit", "MarketShare"]

    dialog = ScatterPlotWithGroupsDialog(available_columns=mock_columns)
    
    if dialog.exec():
        config = dialog.get_selections()
        print("\n--- Output Configuration Dictionary ---")
        for key, value in config.items():
            print(f"  {key}: {value}")
        
    sys.exit(0)