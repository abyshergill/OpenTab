from PyQt6.QtWidgets import QSplashScreen
from PyQt6.QtGui import QPixmap, QColor, QPainter, QFont

def get_splash_screen() -> QSplashScreen:
    pixmap = QPixmap(480, 260)
    pixmap.fill(QColor(30, 41, 59))  # Dark slate palette
    
    painter = QPainter(pixmap)
    painter.setPen(QColor(255, 255, 255))
    
    painter.setFont(QFont("Arial", 22, QFont.Weight.Bold))
    painter.drawText(30, 80, "OpenTab Workbench")
    
    painter.setFont(QFont("Arial", 11))
    painter.setPen(QColor(148, 163, 184))
    painter.drawText(30, 115, "AI-Native Statistical Engine")
    
    painter.setFont(QFont("Arial", 9))
    painter.setPen(QColor(56, 189, 248))
    painter.drawText(30, 220, "Loading OOP architecture & plugins...")
    painter.end()
    
    return QSplashScreen(pixmap)