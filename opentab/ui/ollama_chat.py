"""Built-in chat with a local Ollama model that can drive OpenTab through its MCP tools."""
from __future__ import annotations

import html
import json
from typing import Any

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from ..mcp_server import load_ai_settings, save_ai_settings
from ..ollama_client import DEFAULT_MODEL, TOOLS_OFF_NOTICE, OllamaAgent, OllamaError, default_host, list_models


class _ModelsWorker(QThread):
    done = pyqtSignal(object, str)  # (list[str] | None, error)

    def __init__(self, host: str, parent=None):
        super().__init__(parent)
        self.host = host

    def run(self):
        try:
            self.done.emit(list_models(self.host), "")
        except OllamaError as e:
            self.done.emit(None, str(e))


class _ChatWorker(QThread):
    event = pyqtSignal(str, object)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, agent: OllamaAgent, text: str, executor, parent=None):
        super().__init__(parent)
        self.agent, self.text, self.executor = agent, text, executor
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            reply = self.agent.send(self.text, self.executor, lambda k, p: self.event.emit(k, p), lambda: self._stop)
            self.finished_ok.emit(reply)
        except OllamaError as e:
            self.failed.emit(str(e))
        except Exception as e:  # keep the window alive on unexpected errors
            self.failed.emit(f"{type(e).__name__}: {e}")


class OllamaChatDialog(QDialog):
    """Non-modal chat panel: the model's tool calls update worksheets and the session live."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Ollama — Local AI Chat")
        self.resize(720, 680)
        self.setMinimumSize(560, 480)
        self.worker: _ChatWorker | None = None
        self._models_worker: _ModelsWorker | None = None

        cfg = load_ai_settings()
        self.agent = OllamaAgent(host=str(cfg.get("ollama_host") or default_host()),
                                 model=str(cfg.get("ollama_model") or DEFAULT_MODEL),
                                 use_tools=bool(cfg.get("ollama_tools", True)))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        h1 = QLabel("Local AI Chat (Ollama)")
        h1.setObjectName("h1")
        root.addWidget(h1)
        sub = QLabel("Runs entirely on this computer. Models with tool calling (e.g. llama3.1, qwen2.5, qwen3, "
                     "mistral-nemo) can load data, run analyses and restyle graphs in this window.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        root.addWidget(sub)

        row = QHBoxLayout()
        row.addWidget(QLabel("Server:"))
        self.host_edit = QLineEdit(self.agent.host)
        self.host_edit.setPlaceholderText("http://127.0.0.1:11434")
        self.host_edit.editingFinished.connect(self._host_changed)
        row.addWidget(self.host_edit, 1)
        row.addWidget(QLabel("Model:"))
        self.model_box = QComboBox()
        self.model_box.setEditable(True)
        self.model_box.setMinimumWidth(190)
        self.model_box.setEditText(self.agent.model)
        self.model_box.currentTextChanged.connect(self._model_changed)
        row.addWidget(self.model_box)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("List models pulled into Ollama (ollama pull <model>)")
        self.refresh_btn.clicked.connect(self.refresh_models)
        row.addWidget(self.refresh_btn)
        root.addLayout(row)

        opt = QHBoxLayout()
        self.tools_cb = QCheckBox("Let the model use OpenTab tools")
        self.tools_cb.setChecked(self.agent.use_tools)
        self.tools_cb.toggled.connect(self._tools_toggled)
        opt.addWidget(self.tools_cb)
        opt.addStretch(1)
        self.conn_lbl = QLabel("")
        self.conn_lbl.setObjectName("muted")
        opt.addWidget(self.conn_lbl)
        root.addLayout(opt)

        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        root.addWidget(self.view, 1)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Ask about your data, e.g. “Load the sample data and run a capability analysis on "
                                      "Diameter with LSL 9.6 and USL 10.4”   (Ctrl/⌘+Enter to send)")
        self.input.setFixedHeight(84)
        root.addWidget(self.input)
        QShortcut(QKeySequence("Ctrl+Return"), self.input, activated=self.send)
        QShortcut(QKeySequence("Ctrl+Enter"), self.input, activated=self.send)

        bot = QHBoxLayout()
        self.clear_btn = QPushButton("New chat")
        self.clear_btn.clicked.connect(self.new_chat)
        bot.addWidget(self.clear_btn)
        bot.addStretch(1)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        bot.addWidget(self.stop_btn)
        self.send_btn = QPushButton("Send  ▸")
        self.send_btn.setObjectName("primary")
        self.send_btn.clicked.connect(self.send)
        bot.addWidget(self.send_btn)
        root.addLayout(bot)

        self._html: list[str] = []
        self._append("muted", "Start Ollama (<code>ollama serve</code>) and pull a model, e.g. "
                              "<code>ollama pull llama3.1</code>.", raw=True)
        self.refresh_models()

    # ------------------------------------------------------------------ settings
    def _save(self):
        save_ai_settings({"ollama_host": self.agent.host, "ollama_model": self.agent.model, "ollama_tools": self.agent.use_tools})

    def _host_changed(self):
        host = self.host_edit.text().strip().rstrip("/") or default_host()
        if "://" not in host:
            host = "http://" + host
        if host != self.agent.host:
            self.agent.host = host
            self.host_edit.setText(host)
            self._save()
            self.refresh_models()

    def _model_changed(self, name: str):
        name = name.strip()
        if name and name != self.agent.model:
            self.agent.model = name
            self._save()

    def _tools_toggled(self, on: bool):
        self.agent.use_tools = on
        self._save()

    def refresh_models(self):
        if self._models_worker and self._models_worker.isRunning():
            return
        self.conn_lbl.setText("Connecting…")
        self._models_worker = _ModelsWorker(self.agent.host, self)
        self._models_worker.done.connect(self._models_loaded)
        self._models_worker.start()

    def _models_loaded(self, models, err: str):
        if models is None:
            self.conn_lbl.setText("○ Ollama not reachable")
            self.conn_lbl.setToolTip(err)
            return
        current = self.agent.model
        self.model_box.blockSignals(True)
        self.model_box.clear()
        self.model_box.addItems(models)
        # Ollama names carry a tag (llama3.1:latest); match a bare saved name to it.
        match = next((m for m in models if m == current or m.split(":")[0] == current), None)
        if match is None and models:
            match = models[0]  # saved/default model is not pulled: use one that is
            self._append("muted", f"“{current}” is not installed in Ollama; using {match}.")
        self.model_box.setEditText(match or current)
        self.model_box.blockSignals(False)
        self._model_changed(self.model_box.currentText())
        self.conn_lbl.setText(f"● Connected · {len(models)} model(s)" if models else "● Connected · no models pulled yet")
        self.conn_lbl.setToolTip(self.agent.host)

    # ------------------------------------------------------------------ transcript
    def _append(self, who: str, text: str, raw: bool = False):
        body = text if raw else html.escape(text).replace("\n", "<br>")
        pal = self.win.pal
        styles = {
            "user": (f"color:{pal.accent}; font-weight:600;", "You"),
            "assistant": ("font-weight:600;", self.agent.model),
            "tool": (f"color:{pal.muted};", "⚙"),
            "error": (f"color:{pal.danger}; font-weight:600;", "Error"),
            "muted": (f"color:{pal.muted};", ""),
        }
        css, label = styles.get(who, ("", who))
        head = f"<span style='{css}'>{html.escape(label)}</span> " if label else ""
        small = " font-size:small;" if who in ("tool", "muted") else ""
        self._html.append(f"<p style='margin:6px 0;{small}'>{head}{body}</p>")
        self.view.setHtml("".join(self._html))
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def new_chat(self):
        self.stop()
        self.agent.reset()
        self._html.clear()
        self._append("muted", "New conversation.")

    # ------------------------------------------------------------------ running
    def _execute_tool(self, name: str, args: dict[str, Any]) -> Any:
        return self.win._mcp_invoker.invoke(lambda: self.win.mcp_engine.call_tool(name, args))

    def _busy(self, on: bool):
        self.send_btn.setEnabled(not on)
        self.stop_btn.setEnabled(on)
        self.clear_btn.setEnabled(not on)
        self.input.setReadOnly(on)

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or (self.worker and self.worker.isRunning()):
            return
        self._model_changed(self.model_box.currentText())
        self.input.clear()
        self._append("user", text)
        self._append("muted", "Thinking…")
        self._busy(True)
        self.worker = _ChatWorker(self.agent, text, self._execute_tool, self)
        self.worker.event.connect(self._on_event)
        self.worker.finished_ok.connect(self._on_reply)
        self.worker.failed.connect(self._on_error)
        self.worker.finished.connect(lambda: self._busy(False))
        self.worker.start()

    def stop(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self._append("muted", "Stopping after the current step…")

    def _drop_thinking(self):
        if self._html and "Thinking…" in self._html[-1]:
            self._html.pop()

    def _on_event(self, kind: str, payload: Any):
        self._drop_thinking()
        if kind == "tool_call":
            args = json.dumps(payload["arguments"], ensure_ascii=False)
            if len(args) > 220:
                args = args[:220] + "…"
            self._append("tool", f"{payload['name']}({args})")
            self.win.notify(f"Ollama ran {payload['name']}")
        elif kind == "tool_result" and not payload["ok"]:
            self._append("tool", f"{payload['name']} failed: {payload['text'][:300]}")
        elif kind == "notice" and payload == TOOLS_OFF_NOTICE:
            self._append("error", str(payload))
        elif kind == "notice":
            self._append("muted", str(payload))
            self.tools_cb.blockSignals(True)
            self.tools_cb.setChecked(False)
            self.tools_cb.blockSignals(False)
        self._append("muted", "Thinking…")

    def _on_reply(self, text: str):
        self._drop_thinking()
        if text:
            self._append("assistant", text)
        else:
            self._append("muted", "Stopped.")

    def _on_error(self, msg: str):
        self._drop_thinking()
        self._append("error", msg)
