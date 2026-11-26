import sys
import time
from PyQt6.QtWidgets import QApplication
from ui.splash import get_splash_screen
from ui.main_window import OpenTabMainWindow

def main():
    app = QApplication(sys.argv)

    # Boot splash screen
    splash = get_splash_screen()
    splash.show()
    app.processEvents()

    # Simulate plugin initialization load time
    time.sleep(1.2)

    # Launch app
    window = OpenTabMainWindow()
    window.show()
    splash.finish(window)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()