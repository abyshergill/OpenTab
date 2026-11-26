from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton, QLineEdit
from PyQt6.QtGui import QFont
from PyQt6.QtCore import Qt

class AIAssistantPanel(QWidget):
    """Separate, floating context-aware AI window."""
    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("OpenTab Native AI Assistant")
        self.resize(420, 650)
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)

        # Header
        header = QLabel("🤖 OpenTab Native AI")
        header.setFont(QFont("Arial", 12, QFont.Weight.Bold))
        layout.addWidget(header)

        self.context_label = QLabel("Active Context: Sheet1 (Ready)")
        self.context_label.setStyleSheet("font-style: italic;")
        layout.addWidget(self.context_label)

        # Chat / Intelligence Display
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setPlaceholderText("AI insights, subfunction guidance, and auto-analysis stream here...")
        layout.addWidget(self.chat_display)

        # Quick Action Buttons
        btn_layout = QHBoxLayout()
        self.btn_explain = QPushButton("Explain Data")
        self.btn_suggest = QPushButton("Suggest Tests")
        btn_layout.addWidget(self.btn_explain)
        btn_layout.addWidget(self.btn_suggest)
        layout.addLayout(btn_layout)

        # --- ENLARGED PROMPT INPUT FIELD ---
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Ask AI about current worksheet/subfunction...")
        self.prompt_input.setFont(QFont("Arial", 11))
        self.prompt_input.setMinimumHeight(48)  # Increased height
        self.prompt_input.setStyleSheet("padding: 8px 12px; border-radius: 6px;")
        self.prompt_input.returnPressed.connect(self.send_prompt)
        layout.addWidget(self.prompt_input)

        # Signal bindings
        self.btn_explain.clicked.connect(lambda: self.add_ai_message("AI: Analyzing active worksheet distribution..."))
        self.btn_suggest.clicked.connect(lambda: self.add_ai_message("AI: Recommended tests for numeric data: Normality Test, ANOVA."))

    def send_prompt(self):
        text = self.prompt_input.text().strip()
        if text:
            self.add_user_message(f"You: {text}")
            self.prompt_input.clear()
            self.add_ai_message(f"OpenTab AI: Processing '{text}' on current dataset...")

    def add_user_message(self, msg: str):
        self.chat_display.append(f"<b>{msg}</b>")

    def add_ai_message(self, msg: str):
        self.chat_display.append(f"<span style='color: #0088ff;'>{msg}</span>\n")