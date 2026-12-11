"""Local LLM support through Ollama (https://ollama.com).

OpenTab talks to the Ollama REST API on the user's machine (default http://127.0.0.1:11434) using only the
standard library. Models that support tool calling (llama3.1+, qwen2.5/3, mistral-nemo, …) are given the same
tools the MCP server exposes, so they can load data, run analyses and style graphs in the open window. Models
without tool support still work as a plain chat that sees a summary of the worksheets.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from .mcp_server import MCP_TOOLS

DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_MODEL = "llama3.1"
MAX_TOOL_STEPS = 8
MAX_TOOL_RESULT_CHARS = 12_000

SYSTEM_PROMPT = (
    "You are the OpenTab assistant, built into a Minitab-style statistics desktop app. "
    "Use the opentab_* tools to inspect worksheets, load data, run analyses and change graphs instead of guessing "
    "numbers. Call opentab_status first when you do not know the worksheet columns, and opentab_list_analyses to "
    "find the right analysis kind and its column slots. After a tool runs, explain the key results briefly and "
    "in plain language (state p-values, estimates and what they mean). Results and graphs appear in the OpenTab "
    "session window automatically, so do not repeat whole tables. "
    "Always perform actions by calling a tool; never just write the tool call as JSON text for the user. "
    "opentab_run_analysis needs its column slots filled with real column names from the worksheet "
    "(for example a Pareto chart needs 'a' = the defect/category column and optionally 'b' = a counts column). "
    "If a tool returns an error, read it, fix the arguments and call the tool again."
)


# Used when tools are switched off (or the model has none): no tool talk, so the model doesn't fake calls.
PLAIN_PROMPT = (
    "You are the OpenTab assistant, built into a Minitab-style statistics desktop app. In this chat you cannot run "
    "analyses, draw graphs or change worksheets: OpenTab tools are switched off. Answer from the worksheet summary "
    "below and your statistics knowledge. If the user asks you to run an analysis or draw a graph, tell them to tick "
    "'Let the model use OpenTab tools' in this chat window (and use a model that supports tool calling), or to use the "
    "Stat / Graph menus. Never write tool calls or JSON commands."
)

TOOLS_OFF_NOTICE = (
    "The model tried to run an OpenTab action, but OpenTab tools are switched off for this chat. "
    "Tick “Let the model use OpenTab tools” to let it draw graphs and run analyses."
)


class OllamaError(RuntimeError):
    """Raised when Ollama is unreachable or returns an error."""


def default_host() -> str:
    """Honour OLLAMA_HOST like the Ollama CLI does (it may omit the scheme or the port)."""
    raw = os.environ.get("OLLAMA_HOST", "").strip()
    if not raw:
        return DEFAULT_HOST
    if "://" not in raw:
        raw = "http://" + raw
    scheme, rest = raw.split("://", 1)
    if ":" not in rest.split("/", 1)[0]:
        rest = rest.split("/", 1)[0] + ":11434"
    host = f"{scheme}://{rest}".rstrip("/")
    return host.replace("://0.0.0.0", "://127.0.0.1")


def _request(host: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 300.0) -> dict[str, Any]:
    url = host.rstrip("/") + path
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode("utf-8")).get("error", "")
        except Exception:
            pass
        raise OllamaError(detail or f"Ollama returned HTTP {e.code} for {path}") from e
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise OllamaError(f"Cannot reach Ollama at {host} ({reason}). Is `ollama serve` running?") from e


def list_models(host: str, timeout: float = 5.0) -> list[str]:
    """Return the names of locally pulled models (GET /api/tags)."""
    data = _request(host, "/api/tags", timeout=timeout)
    names = []
    for m in data.get("models", []):
        name = m.get("name") or m.get("model")
        caps = m.get("capabilities")
        if name and not (isinstance(caps, list) and "embedding" in caps and "completion" not in caps):
            names.append(name)  # skip embedding-only models: they cannot chat
    return sorted(names)


def ollama_tools() -> list[dict[str, Any]]:
    """MCP tool schemas converted to Ollama / OpenAI-style function definitions."""
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
        for t in MCP_TOOLS
    ]


def chat(host: str, model: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
         temperature: float | None = None, timeout: float = 300.0, think: bool | None = None) -> dict[str, Any]:
    """One non-streaming POST /api/chat call. Returns the assistant message dict."""
    payload: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
    if think is not None:
        payload["think"] = think
    if tools:
        payload["tools"] = tools
    if temperature is not None:
        payload["options"] = {"temperature": temperature}
    data = _request(host, "/api/chat", payload, timeout=timeout)
    msg = data.get("message")
    if not isinstance(msg, dict):
        raise OllamaError(data.get("error") or "Ollama returned no message.")
    return msg


def _compact_result(result: Any) -> str:
    if isinstance(result, dict):
        result = {k: v for k, v in result.items() if k != "_mcp_images"}
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > MAX_TOOL_RESULT_CHARS:
        text = text[:MAX_TOOL_RESULT_CHARS] + f"… [truncated {len(text) - MAX_TOOL_RESULT_CHARS} chars]"
    return text


def _parse_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            val = json.loads(raw)
            return val if isinstance(val, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


_TOOL_NAMES = {t["name"] for t in MCP_TOOLS}
_FENCE_RE = re.compile(r"```(?:json|tool_call|tool)?\s*(.*?)```", re.S | re.I)
_TAG_RE = re.compile(r"<(?:tool_call|function_call)>\s*(.*?)\s*</(?:tool_call|function_call)>", re.S | re.I)


def _json_objects(text: str) -> list[Any]:
    """Every top-level JSON value that can be decoded from `text` (fenced, tagged or bare)."""
    chunks = _TAG_RE.findall(text) + _FENCE_RE.findall(text) or [text]
    found: list[Any] = []
    dec = json.JSONDecoder()
    for chunk in chunks:
        i = 0
        while i < len(chunk):
            j = min((k for k in (chunk.find("{", i), chunk.find("[", i)) if k >= 0), default=-1)
            if j < 0:
                break
            try:
                val, end = dec.raw_decode(chunk, j)
            except json.JSONDecodeError:
                i = j + 1
                continue
            found.append(val)
            i = end
    return found


def extract_text_tool_calls(content: str) -> list[dict[str, Any]]:
    """Small or older models often write a tool call as JSON text instead of using Ollama's `tool_calls`
    field (e.g. ```json {"name": "opentab_run_analysis", "arguments": {...}} ```). Recover those calls,
    accepting only names of real OpenTab tools so ordinary JSON in an answer is left alone."""
    if not content or not any(n in content for n in _TOOL_NAMES):
        return []
    calls: list[dict[str, Any]] = []

    def visit(obj: Any) -> None:
        if isinstance(obj, list):
            for x in obj:
                visit(x)
            return
        if not isinstance(obj, dict):
            return
        if isinstance(obj.get("function"), dict):
            obj = obj["function"]
        name = obj.get("name") or obj.get("tool") or obj.get("tool_name")
        if name in _TOOL_NAMES:
            args = obj.get("arguments", obj.get("parameters", obj.get("args", {})))
            calls.append({"function": {"name": name, "arguments": _parse_args(args)}})

    for val in _json_objects(content):
        visit(val)
    return calls


ChatFn = Callable[..., dict[str, Any]]
Executor = Callable[[str, dict[str, Any]], Any]


@dataclass
class OllamaAgent:
    """Conversation with a local model that can call OpenTab tools.

    `executor(name, args)` runs a tool (on the GUI thread in the desktop app). `on_event(kind, payload)` receives
    progress: ("tool_call", {"name", "arguments"}), ("tool_result", {"name", "ok", "text"}), ("notice", str).
    """

    host: str = field(default_factory=default_host)
    model: str = DEFAULT_MODEL
    system_prompt: str = SYSTEM_PROMPT
    use_tools: bool = True
    temperature: float | None = 0.2
    messages: list[dict[str, Any]] = field(default_factory=list)
    chat_fn: ChatFn = chat

    def reset(self) -> None:
        self.messages = []

    def _context_note(self, executor: Executor) -> str:
        try:
            st = executor("opentab_status", {})
        except Exception:
            return ""
        lines = []
        for ws in st.get("worksheets", []):
            cols = ", ".join(f"{c['name']} ({c['type']}, n={c['n']})" for c in ws.get("columns", []) if c.get("n"))
            lines.append(f"- {ws['name']}{' [active]' if ws.get('active') else ''}: {ws.get('rows', 0)} rows; {cols or 'empty'}")
        if not lines:
            return ""
        return ("Current OpenTab worksheets (use these exact names; columns marked text are categories):\n"
                + "\n".join(lines))

    def _recover_empty_answer(self, msg: dict[str, Any], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        """Thinking models (qwen3, deepseek-r1, …) sometimes leave `content` empty and put the answer in
        `thinking`. Ask once more with thinking off; failing that, show the reasoning text as the answer."""
        try:
            retry = self.chat_fn(self.host, self.model, self.messages, tools=tools, temperature=self.temperature, think=False)
            if (retry.get("content") or "").strip() or retry.get("tool_calls"):
                return retry
        except (OllamaError, TypeError):
            pass
        thinking = (msg.get("thinking") or "").strip()
        return {**msg, "content": thinking or "(The model returned an empty answer.)"}

    def send(self, user_text: str, executor: Executor, on_event: Callable[[str, Any], None] | None = None,
             should_stop: Callable[[], bool] | None = None) -> str:
        """Add a user message, run the model/tool loop, and return the final assistant text."""
        emit = on_event or (lambda *_: None)
        stop = should_stop or (lambda: False)
        # The system message always carries the current worksheets and columns, refreshed every turn, so even
        # small models use real sheet/column names instead of guessing.
        note = self._context_note(executor)
        prompt = self.system_prompt if self.use_tools else PLAIN_PROMPT
        system = {"role": "system", "content": f"{prompt}\n\n{note}".strip()}
        if self.messages and self.messages[0].get("role") == "system":
            self.messages[0] = system
        else:
            self.messages.insert(0, system)
        turn_start = len(self.messages)
        self.messages.append({"role": "user", "content": user_text})

        tools = ollama_tools() if self.use_tools else None
        for _ in range(MAX_TOOL_STEPS + 1):
            if stop():
                return ""
            try:
                msg = self.chat_fn(self.host, self.model, self.messages, tools=tools, temperature=self.temperature)
            except OllamaError as e:
                if tools and "does not support tools" in str(e).lower():
                    emit("notice", f"{self.model} does not support tool calling — continuing as plain chat with a worksheet summary.")
                    self.use_tools = False
                    tools = None
                    self.messages[0]["content"] = f"{PLAIN_PROMPT}\n\n{note}".strip()
                    continue
                del self.messages[turn_start:]  # leave history as it was before this turn
                raise

            calls = msg.get("tool_calls") or []
            if not calls and not tools and extract_text_tool_calls(msg.get("content") or ""):
                emit("notice", TOOLS_OFF_NOTICE)
            if not calls and tools:
                calls = extract_text_tool_calls(msg.get("content") or "")
                if calls:  # store as a real tool call so the history doesn't teach the model the text form
                    msg = {**msg, "content": "", "tool_calls": calls}
            if not calls and not (msg.get("content") or "").strip():
                msg = self._recover_empty_answer(msg, tools)
            entry: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
            if calls:
                entry["tool_calls"] = calls
            self.messages.append(entry)
            if not calls:
                return entry["content"]

            for call in calls:
                if stop():
                    return ""
                fn = call.get("function") or {}
                name = str(fn.get("name") or "")
                args = _parse_args(fn.get("arguments"))
                emit("tool_call", {"name": name, "arguments": args})
                try:
                    text = _compact_result(executor(name, args))
                    ok = True
                except Exception as e:  # surface the error to the model so it can correct itself
                    text = json.dumps({"error": str(e)})
                    ok = False
                emit("tool_result", {"name": name, "ok": ok, "text": text})
                self.messages.append({"role": "tool", "content": text, "tool_name": name})

        final = "Stopped after the maximum number of tool steps. Ask me to continue if needed."
        self.messages.append({"role": "assistant", "content": final})
        return final
