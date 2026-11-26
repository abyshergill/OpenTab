from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, 
    QLabel, QMessageBox, QGridLayout, QToolButton, QButtonGroup
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QBrush

def create_plot_icon(plot_type: str) -> QIcon:
    """Draws miniature thumbnail icons customized for each scatterplot type."""
    pixmap = QPixmap(80, 80)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    
    # Draw Axes
    painter.setPen(QPen(QColor("#94a3b8"), 2))
    painter.drawLine(10, 10, 10, 70)
    painter.drawLine(10, 70, 70, 70)

    pts_g1 = [(20, 55), (35, 45), (50, 25), (65, 15)]
    pts_g2 = [(25, 65), (40, 55), (55, 40), (70, 30)]

    blue_brush = QBrush(QColor("#3b82f6"))
    orange_brush = QBrush(QColor("#f97316"))
    
    has_groups = "Groups" in plot_type
    has_reg = "Regression" in plot_type
    has_conn = "Connect" in plot_type

    # Group 1 Points
    painter.setPen(QPen(Qt.PenStyle.NoPen))
    painter.setBrush(blue_brush)
    for x, y in pts_g1:
        painter.drawEllipse(x - 3, y - 3, 6, 6)

    # Group 2 Points (if Groups variant)
    if has_groups:
        painter.setBrush(orange_brush)
        for x, y in pts_g2:
            painter.drawEllipse(x - 3, y - 3, 6, 6)

    # Regression Line(s)
    if has_reg:
        painter.setPen(QPen(QColor("#2563eb"), 2))
        painter.drawLine(15, 60, 70, 10)
        if has_groups:
            painter.setPen(QPen(QColor("#ea580c"), 2))
            painter.drawLine(20, 70, 75, 25)

    # Connect Line(s)
    if has_conn:
        painter.setPen(QPen(QColor("#3b82f6"), 1))
        for i in range(len(pts_g1) - 1):
            painter.drawLine(pts_g1[i][0], pts_g1[i][1], pts_g1[i+1][0], pts_g1[i+1][1])
        if has_groups:
            painter.setPen(QPen(QColor("#f97316"), 1))
            for i in range(len(pts_g2) - 1):
                painter.drawLine(pts_g2[i][0], pts_g2[i][1], pts_g2[i+1][0], pts_g2[i+1][1])

    painter.end()
    return QIcon(pixmap)


class ScatterplotTypeDialog(QDialog):
    """Step 1: Choose Scatterplot Variant."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Scatterplots - Choose Type")
        self.setFixedSize(480, 410)
        
        layout = QVBoxLayout(self)
        
        header = QLabel("Select a Scatterplot type:")
        header.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 5px;")
        layout.addWidget(header)
        
        grid = QGridLayout()
        grid.setSpacing(10)
        
        self.button_group = QButtonGroup(self)
        self.options = [
            "Simple", "With Groups", "With Regression",
            "With Regression\nand Groups", "With Connect Line", "With Connect Line\nand Groups"
        ]
        
        # Style tool buttons to highlight visually when selected
        button_style = """
            QToolButton {
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                background-color: #f8fafc;
                padding: 6px;
            }
            QToolButton:hover {
                border-color: #3b82f6;
                background-color: #eff6ff;
            }
            QToolButton:checked {
                border: 2px solid #2563eb;
                background-color: #dbeafe;
            }
        """

        for idx, option_text in enumerate(self.options):
            btn = QToolButton()
            btn.setText(option_text)
            btn.setIcon(create_plot_icon(option_text))
            btn.setIconSize(QSize(80, 80))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            btn.setCheckable(True)
            btn.setFixedSize(130, 120)
            btn.setStyleSheet(button_style)
            
            if idx == 0:
                btn.setChecked(True)
                
            self.button_group.addButton(btn, idx)
            grid.addWidget(btn, idx // 3, idx % 3)
            
        layout.addLayout(grid)
        layout.addStretch()
            
        btn_layout = QHBoxLayout()
        self.btn_ok = QPushButton("OK")
        self.btn_cancel = QPushButton("Cancel")
        
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_ok)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

    def get_selected_type(self) -> str:
        return self.options[self.button_group.checkedId()].replace("\n", " ")