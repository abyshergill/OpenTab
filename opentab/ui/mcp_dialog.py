"""Native Desktop UI for AI & Model Context Protocol (MCP) integration (Claude Code, Claude Desktop, Codex, Cursor, CLI)."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..mcp_server import (
    MCP_TOOLS,
    build_client_configs,
    load_ai_settings,
    save_ai_settings,
)
from .common import icon


class QtMainThreadInvoker(QObject):
    """Safely marshals background MCP HTTP bridge calls onto the PyQt6 main GUI thread."""

    _call_sig = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._call_sig.connect(self._execute, Qt.ConnectionType.QueuedConnection)

    def _execute(self, box: dict[str, Any]) -> None:
        try:
            box["result"] = box["fn"]()
        except Exception as exc:
            box["error"] = exc
        finally:
            box["done"].set()

    def invoke(self, fn: Callable[[], Any]) -> Any:
        app = QApplication.instance()
        if app is None or QThread.currentThread() == app.thread():
            return fn()
        box: dict[str, Any] = {"fn": fn, "done": threading.Event()}
        self._call_sig.emit(box)
        box["done"].wait(timeout=30.0)
        if "error" in box:
            raise box["error"]
        return box.get("result")


class AIMcpDialog(QDialog):
    """Control center for OpenTab's client-neutral MCP server, Live Desktop Bridge, and CLI integration."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("AI & MCP Integration — Claude Code · Claude Desktop · Codex · CLI")
        self.resize(840, 660)
        self.setMinimumSize(720, 560)

        cfg = load_ai_settings()
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        h1 = QLabel("AI & MCP Integration Hub")
        h1.setObjectName("h1")
        sub = QLabel(
            "Use OpenTab 100% standalone as a desktop Minitab workbench, or connect Claude Code, Claude Desktop, "
            "OpenAI Codex, Cursor, or scripts to run exact statistics & render native PNG/SVG/PDF graphs without a browser."
        )
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        title_box.addWidget(h1)
        title_box.addWidget(sub)
        hdr.addLayout(title_box, 1)
        root.addLayout(hdr)

        # Live Bridge Control Card
        card = QFrame()
        card.setObjectName("card")
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 12, 14, 12)
        cv.setSpacing(8)

        top_row = QHBoxLayout()
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("h2")
        top_row.addWidget(self.status_lbl, 1)

        top_row.addWidget(QLabel("Localhost port:"))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(int(cfg.get("bridge_port", 8765)))
        self.port_spin.valueChanged.connect(self._port_changed)
        top_row.addWidget(self.port_spin)

        self.toggle_btn = QPushButton("Start Live Bridge")
        self.toggle_btn.setObjectName("primary")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.clicked.connect(self._toggle_bridge)
        top_row.addWidget(self.toggle_btn)

        test_btn = QPushButton("Self-Test")
        test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        test_btn.setToolTip("Run a local MCP status check to verify worksheet & graph engine readiness")
        test_btn.clicked.connect(self._self_test)
        top_row.addWidget(test_btn)
        cv.addLayout(top_row)

        opts_row = QHBoxLayout()
        self.auto_cb = QCheckBox("Auto-start Live Desktop Bridge when OpenTab launches")
        self.auto_cb.setChecked(bool(cfg.get("auto_start_bridge", False)))
        self.auto_cb.toggled.connect(self._save_prefs)
        opts_row.addWidget(self.auto_cb)
        opts_row.addStretch(1)
        cv.addLayout(opts_row)

        dir_row = QHBoxLayout()
        dir_row.addWidget(QLabel("Default AI graph export folder:"))
        self.dir_edit = QLineEdit(str(cfg.get("export_dir", "")))
        self.dir_edit.editingFinished.connect(self._save_prefs)
        dir_row.addWidget(self.dir_edit, 1)
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._pick_dir)
        dir_row.addWidget(browse_btn)
        cv.addLayout(dir_row)

        note = QLabel(
            "How it works: `--mcp` works even when OpenTab is closed (headless mode). When Live Bridge is ON, "
            "AI tool calls attach directly to THIS open window — updating worksheets and adding interactive graphs live."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        cv.addWidget(note)
        root.addWidget(card)

        # Client Configuration Tabs
        self.tabs = QTabWidget()
        self._cfg_editors: dict[str, QPlainTextEdit] = {}
        tab_specs = [
            ("claude_code", "Claude Code", "Run in terminal once to register OpenTab with Claude Code:"),
            ("claude_desktop", "Claude Desktop", "Add inside claude_desktop_config.json:"),
            ("codex", "OpenAI Codex", "Register via Codex CLI or add to ~/.codex/config.toml:"),
            ("generic", "Cursor / HTTP / Direct CLI", "MCP JSON / Streamable HTTP endpoint & token-saving CLI one-liner:"),
        ]
        mono = QFont("DejaVu Sans Mono", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)

        for key, tab_title, caption in tab_specs:
            page = QWidget()
            page.setObjectName("transparentHost")
            pv = QVBoxLayout(page)
            pv.setContentsMargins(10, 10, 10, 10)
            pv.setSpacing(6)
            bar = QHBoxLayout()
            cap = QLabel(caption)
            cap.setObjectName("muted")
            bar.addWidget(cap, 1)
            copy_b = QPushButton("Copy snippet")
            copy_b.setObjectName("graphAction")
            copy_b.setIcon(icon("copy", self.win.pal.accent, 13))
            copy_b.setCursor(Qt.CursorShape.PointingHandCursor)
            copy_b.clicked.connect(lambda _=False, k=key: self._copy_cfg(k))
            bar.addWidget(copy_b)
            pv.addLayout(bar)

            ed = QPlainTextEdit()
            ed.setReadOnly(True)
            ed.setFont(mono)
            pv.addWidget(ed, 1)
            self._cfg_editors[key] = ed
            self.tabs.addTab(page, tab_title)

        # Tools summary tab
        tools_page = QWidget()
        tools_page.setObjectName("transparentHost")
        tv = QVBoxLayout(tools_page)
        tv.setContentsMargins(10, 10, 10, 10)
        tools_txt = QPlainTextEdit()
        tools_txt.setReadOnly(True)
        tools_txt.setFont(mono)
        lines = []
        for t in MCP_TOOLS:
            lines.append(f"• {t['name']}\n  {t['description']}\n")
        tools_txt.setPlainText("\n".join(lines))
        tv.addWidget(tools_txt, 1)
        self.tabs.addTab(tools_page, f"MCP Tools ({len(MCP_TOOLS)})")

        root.addWidget(self.tabs, 1)

        # Live Activity Log
        log_hdr = QHBoxLayout()
        ll = QLabel("LIVE AI / MCP ACTIVITY LOG")
        ll.setObjectName("section")
        log_hdr.addWidget(ll, 1)
        self.calls_lbl = QLabel("0 tool calls")
        self.calls_lbl.setObjectName("muted")
        log_hdr.addWidget(self.calls_lbl)
        root.addLayout(log_hdr)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFont(mono)
        self.log_box.setFixedHeight(105)
        self.log_box.setPlaceholderText("No AI tool calls received in this session yet.")
        root.addWidget(self.log_box)

        # Bottom Close row
        bot = QHBoxLayout()
        bot.addStretch(1)
        close_b = QPushButton("Close")
        close_b.clicked.connect(self.accept)
        bot.addWidget(close_b)
        root.addLayout(bot)

        self._refresh_snippets()
        self._refresh_state()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_state)
        self._timer.start(800)

    def _port_changed(self):
        self._save_prefs()
        self._refresh_snippets()

    def _save_prefs(self):
        save_ai_settings({
            "auto_start_bridge": self.auto_cb.isChecked(),
            "bridge_port": self.port_spin.value(),
            "export_dir": self.dir_edit.text().strip(),
        })

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Choose default AI graph export folder", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)
            self._save_prefs()

    def _refresh_snippets(self):
        port = self.win.mcp_bridge.port if self.win.mcp_bridge.running else self.port_spin.value()
        cfgs = build_client_configs(port)
        for k, ed in self._cfg_editors.items():
            ed.setPlainText(cfgs[k])

    def _copy_cfg(self, key: str):
        QGuiApplication.clipboard().setText(self._cfg_editors[key].toPlainText())
        self.win.notify(f"Copied {key.replace('_', ' ').title()} MCP configuration to clipboard")

    def _toggle_bridge(self):
        self._save_prefs()
        if self.win.mcp_bridge.running:
            self.win.stop_mcp_bridge()
        else:
            self.win.start_mcp_bridge(self.port_spin.value())
        self._refresh_snippets()
        self._refresh_state()

    def _self_test(self):
        res = self.win.mcp_engine.call_tool("opentab_status", {})
        msg = (
            f"Self-test OK · Mode={res['mode']} · Active sheet='{res['active_sheet']}' "
            f"({len(res['worksheets'])} sheet(s), {len(res['session_entries'])} output card(s))"
        )
        self.win.mcp_bridge._record(msg)
        self._refresh_state()
        self.win.notify(msg)

    def _refresh_state(self):
        running = self.win.mcp_bridge.running
        if running:
            p = self.win.mcp_bridge.port
            self.status_lbl.setText(f"● Live Bridge Running on 127.0.0.1:{p}  (/mcp)")
            self.toggle_btn.setText("Stop Live Bridge")
            self.port_spin.setEnabled(False)
        else:
            self.status_lbl.setText("○ Live Bridge Off  (Standalone Desktop Mode)")
            self.toggle_btn.setText("Start Live Bridge")
            self.port_spin.setEnabled(True)
        self.calls_lbl.setText(f"{self.win.mcp_bridge.call_count} tool call(s)")
        txt = "\n".join(self.win.mcp_bridge.logs)
        if txt != self.log_box.toPlainText():
            self.log_box.setPlainText(txt)
            sb = self.log_box.verticalScrollBar()
            sb.setValue(sb.maximum())
