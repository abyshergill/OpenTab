"""Ollama integration: agent tool loop, HTTP client against a fake Ollama server, and the chat window."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from opentab import ollama_client as oc  # noqa: E402
from opentab.mcp_server import MCP_TOOLS, OpenTabEngine  # noqa: E402


# ------------------------------------------------------------------ fake Ollama server
class FakeOllama:
    """Scripted /api/chat replies; records every request body."""

    def __init__(self, replies, models=("llama3.1:latest", "qwen2.5:7b"), reject_tools=False):
        self.replies = list(replies)
        self.models = models
        self.reject_tools = reject_tools
        self.requests = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/tags":
                    models = [{"name": m} for m in fake.models]
                    models.append({"name": "nomic-embed-text", "capabilities": ["embedding"]})
                    self._send(200, {"models": models})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(body)
                if fake.reject_tools and body.get("tools"):
                    self._send(400, {"error": f"registry.ollama.ai/library/{body['model']} does not support tools"})
                    return
                msg = fake.replies.pop(0) if fake.replies else {"role": "assistant", "content": "done"}
                self._send(200, {"model": body["model"], "message": msg, "done": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.host = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def tool_call(name, args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


@pytest.fixture
def engine():
    eng = OpenTabEngine()
    eng.call_tool("opentab_load_data", {"source": "sample"})
    return eng


# ------------------------------------------------------------------ client
def test_tools_mirror_mcp_schema():
    tools = oc.ollama_tools()
    assert [t["function"]["name"] for t in tools] == [t["name"] for t in MCP_TOOLS]
    assert all(t["type"] == "function" and t["function"]["parameters"]["type"] == "object" for t in tools)


def test_default_host_reads_env(monkeypatch):
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert oc.default_host() == oc.DEFAULT_HOST
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0")
    assert oc.default_host() == "http://127.0.0.1:11434"
    monkeypatch.setenv("OLLAMA_HOST", "https://box.local:9000/")
    assert oc.default_host() == "https://box.local:9000"


def test_unreachable_server_gives_clear_error():
    with pytest.raises(oc.OllamaError, match="Cannot reach Ollama"):
        oc.list_models("http://127.0.0.1:1", timeout=1)


def test_list_models_and_tool_loop_runs_real_analysis(engine):
    status = engine.call_tool("opentab_status", {})
    sheet = next(w for w in status["worksheets"] if any(c["type"] == "numeric" and c["n"] for c in w["columns"]))
    col = next(c["name"] for c in sheet["columns"] if c["type"] == "numeric" and c["n"])
    fake = FakeOllama([
        tool_call("opentab_status", {}),
        tool_call("opentab_run_analysis", {"kind": "Descriptive", "sheet": sheet["name"], "a": [col]}),
        {"role": "assistant", "content": f"The mean of {col} is shown in the session."},
    ])
    try:
        assert oc.list_models(fake.host) == ["llama3.1:latest", "qwen2.5:7b"]
        events = []
        agent = oc.OllamaAgent(host=fake.host, model="llama3.1")
        reply = agent.send("Describe my data", engine.call_tool, lambda k, p: events.append((k, p)))
    finally:
        fake.close()

    assert reply.startswith("The mean of")
    assert [e[1]["name"] for e in events if e[0] == "tool_call"] == ["opentab_status", "opentab_run_analysis"]
    results = [e[1] for e in events if e[0] == "tool_result"]
    assert all(r["ok"] for r in results), results
    assert len(engine.entries) == 1  # analysis really ran
    first = fake.requests[0]
    assert first["stream"] is False and first["tools"] and first["messages"][0]["role"] == "system"
    tool_msgs = [m for m in fake.requests[-1]["messages"] if m["role"] == "tool"]
    assert [m["tool_name"] for m in tool_msgs] == ["opentab_status", "opentab_run_analysis"]


def test_tool_errors_are_returned_to_model(engine):
    fake = FakeOllama([tool_call("opentab_run_analysis", {"kind": "NoSuchThing"}), {"role": "assistant", "content": "Sorry."}])
    try:
        events = []
        reply = oc.OllamaAgent(host=fake.host).send("go", engine.call_tool, lambda k, p: events.append((k, p)))
    finally:
        fake.close()
    assert reply == "Sorry."
    res = next(p for k, p in events if k == "tool_result")
    assert not res["ok"] and "error" in json.loads(res["text"])


def test_model_without_tools_falls_back_to_plain_chat(engine):
    fake = FakeOllama([{"role": "assistant", "content": "Plain answer"}], reject_tools=True)
    try:
        events = []
        agent = oc.OllamaAgent(host=fake.host, model="gemma")
        reply = agent.send("hi", engine.call_tool, lambda k, p: events.append((k, p)))
    finally:
        fake.close()
    assert reply == "Plain answer" and agent.use_tools is False
    assert any(k == "notice" for k, _ in events)
    last = fake.requests[-1]
    assert "tools" not in last and "Current OpenTab worksheets" in last["messages"][0]["content"]


def test_tools_switched_off_uses_plain_prompt_and_explains_fake_calls(engine):
    fake = FakeOllama([{"role": "assistant", "content": '```json\n{"name": "opentab_run_analysis", "arguments": {"kind": "Pareto"}}\n```'}])
    try:
        events = []
        agent = oc.OllamaAgent(host=fake.host, use_tools=False)
        agent.send("draw a pareto chart", engine.call_tool, lambda k, p: events.append((k, p)))
    finally:
        fake.close()
    assert engine.entries == []  # nothing runs while tools are off
    assert ("notice", oc.TOOLS_OFF_NOTICE) in events
    req = fake.requests[-1]
    assert "tools" not in req and req["messages"][0]["content"].startswith(oc.PLAIN_PROMPT)


def test_failed_turn_leaves_history_unchanged(engine):
    agent = oc.OllamaAgent(host="http://127.0.0.1:1")
    agent.chat_fn = lambda *a, **k: (_ for _ in ()).throw(oc.OllamaError("boom"))
    with pytest.raises(oc.OllamaError):
        agent.send("hello", engine.call_tool)
    assert [m["role"] for m in agent.messages] == ["system"]


def test_empty_answer_from_thinking_model_is_recovered(engine):
    fake = FakeOllama([
        {"role": "assistant", "content": "", "thinking": "reasoning"},
        {"role": "assistant", "content": "Final answer"},
    ])
    try:
        reply = oc.OllamaAgent(host=fake.host).send("hi", engine.call_tool)
    finally:
        fake.close()
    assert reply == "Final answer"
    assert fake.requests[-1]["think"] is False


def test_empty_answer_falls_back_to_thinking_text(engine):
    agent = oc.OllamaAgent()
    agent.chat_fn = lambda *a, **k: {"role": "assistant", "content": "", "thinking": "Cpk is 0.9"}
    assert agent.send("hi", engine.call_tool) == "Cpk is 0.9"


@pytest.mark.parametrize("content", [
    '```json\n{"name": "opentab_run_analysis", "arguments": {"kind": "Pareto", "a": "Machine"}}\n```',
    '<tool_call>{"name": "opentab_run_analysis", "arguments": {"kind": "Pareto", "a": "Machine"}}</tool_call>',
    'Sure! {"function": {"name": "opentab_run_analysis", "parameters": {"kind": "Pareto", "a": "Machine"}}}',
    '[{"name": "opentab_run_analysis", "arguments": "{\\"kind\\": \\"Pareto\\", \\"a\\": \\"Machine\\"}"}]',
])
def test_tool_calls_written_as_text_are_executed(engine, content):
    """Small models (e.g. qwen2.5-coder:3b) often print the call as JSON instead of using tool_calls."""
    fake = FakeOllama([{"role": "assistant", "content": content}, {"role": "assistant", "content": "Drawn."}])
    try:
        agent = oc.OllamaAgent(host=fake.host)
        reply = agent.send("Draw a pareto chart", engine.call_tool)
    finally:
        fake.close()
    assert reply == "Drawn."
    assert [e.title for e in engine.entries] == ["Pareto Chart"]
    stored = [m for m in agent.messages if m.get("tool_calls")]
    assert stored and stored[0]["content"] == ""  # history keeps the structured form, not the JSON text


def test_ordinary_json_in_answer_is_not_treated_as_tool_call():
    assert oc.extract_text_tool_calls('Here is JSON: {"name": "Diameter", "mean": 10}') == []
    assert oc.extract_text_tool_calls('{"name": "rm_rf", "arguments": {}} opentab_status') == []


def test_system_prompt_lists_current_worksheets(engine):
    fake = FakeOllama([{"role": "assistant", "content": "ok"}, {"role": "assistant", "content": "ok"}])
    try:
        agent = oc.OllamaAgent(host=fake.host)
        agent.send("hi", engine.call_tool)
        engine.call_tool("opentab_load_data", {"sheet_name": "abc", "columns": {"Defect": ["Dent", "Scratch"]}})
        agent.send("again", engine.call_tool)
    finally:
        fake.close()
    system = fake.requests[-1]["messages"][0]
    assert system["role"] == "system" and "- abc" in system["content"] and "Defect (text" in system["content"]
    assert sum(m["role"] == "system" for m in fake.requests[-1]["messages"]) == 1


def test_step_limit_stops_runaway_loop(engine):
    agent = oc.OllamaAgent()
    agent.chat_fn = lambda *a, **k: tool_call("opentab_status", {})
    reply = agent.send("loop", engine.call_tool)
    assert "maximum number of tool steps" in reply


# ------------------------------------------------------------------ desktop chat window
def test_chat_window_drives_live_gui(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENTAB_HOME", str(tmp_path))
    from PyQt6.QtWidgets import QApplication

    from opentab.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    fake = FakeOllama([tool_call("opentab_load_data", {"source": "sample"}), {"role": "assistant", "content": "Loaded."}])
    monkeypatch.setenv("OLLAMA_HOST", fake.host)
    win = MainWindow()
    win.show()
    try:
        win.open_ollama_chat()
        dlg = win.ollama_dlg
        dlg._models_worker.wait(5000)
        app.processEvents()
        assert dlg.model_box.count() == 2
        dlg.input.setPlainText("load the sample data")
        dlg.send()
        dlg.worker.wait(100)
        for _ in range(200):  # tool calls are executed on the GUI thread, so keep pumping events
            app.processEvents()
            if dlg.worker.isFinished():
                break
            dlg.worker.wait(25)
        app.processEvents()
        assert "Loaded." in dlg.view.toPlainText()
        assert len(win.project.sheets) > 1
        win.open_ollama_chat()
        assert win.ollama_dlg is dlg  # reused, not recreated
    finally:
        fake.close()
        win.close()
