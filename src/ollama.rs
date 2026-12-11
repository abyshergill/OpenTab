//! Local LLM support through Ollama (https://ollama.com), using only the standard library.
//!
//! Tool-calling models (llama3.1+, qwen2.5 / qwen3, mistral-nemo, …) get the tools in `ai_tools`, so they can load
//! data, run analyses and restyle graphs in the open window. Models without tool support still chat, with a
//! summary of the worksheets in their instructions.
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::time::Duration;

pub const DEFAULT_HOST: &str = "http://127.0.0.1:11434";
pub const DEFAULT_MODEL: &str = "llama3.1";
pub const MAX_TOOL_STEPS: usize = 8;
const MAX_TOOL_RESULT_CHARS: usize = 12_000;

pub const SYSTEM_PROMPT: &str = "You are the OpenTab assistant, built into a Minitab-style statistics desktop app. \
Use the opentab_* tools to inspect worksheets, load data, run analyses and change graphs instead of guessing numbers. \
Call opentab_list_analyses to find the right analysis kind and its column slots. After a tool runs, explain the key \
results briefly and in plain language (state p-values, estimates and what they mean). Results and graphs appear in \
the OpenTab session window automatically, so do not repeat whole tables. \
Always perform actions by calling a tool; never just write the tool call as JSON text for the user. \
opentab_run_analysis needs its column slots filled with real column names from the worksheet (for example a Pareto \
chart needs 'a' = the defect/category column and optionally 'b' = a counts column). \
If a tool returns an error, read it, fix the arguments and call the tool again.";

/// Used when the user switched tools off (or the model has none): no tool talk, so the model doesn't fake calls.
pub const PLAIN_PROMPT: &str = "You are the OpenTab assistant, built into a Minitab-style statistics desktop app. \
In this chat you cannot run analyses, draw graphs or change worksheets: OpenTab tools are switched off. Answer from \
the worksheet summary below and your statistics knowledge. If the user asks you to run an analysis or draw a graph, \
tell them to tick 'Let the model use OpenTab tools' in this chat window (and use a model that supports tool calling), \
or to use the Stat / Graph menus. Never write tool calls or JSON commands.";

pub const TOOLS_OFF_NOTICE: &str = "The model tried to run an OpenTab action, but OpenTab tools are switched off for this chat. \
Tick “Let the model use OpenTab tools” to let it draw graphs and run analyses.";

// ------------------------------------------------------------------------------------------ host & HTTP
/// Normalise an Ollama address the way the Ollama CLI reads OLLAMA_HOST: the scheme and port may be omitted.
pub fn normalize_host(raw: &str) -> String {
    let raw = raw.trim().trim_end_matches('/');
    if raw.is_empty() { return DEFAULT_HOST.into(); }
    let (scheme, rest) = raw.split_once("://").unwrap_or(("http", raw));
    let (hostport, path) = rest.split_once('/').map(|(h, p)| (h, format!("/{p}"))).unwrap_or((rest, String::new()));
    let hostport = if hostport.contains(':') && !hostport.ends_with(']') { hostport.to_string() } else { format!("{hostport}:11434") };
    format!("{scheme}://{}{path}", hostport.replace("0.0.0.0", "127.0.0.1"))
}

pub fn default_host() -> String { normalize_host(&std::env::var("OLLAMA_HOST").unwrap_or_default()) }

fn http(host: &str, method: &str, path: &str, body: Option<&Value>, timeout: Duration) -> Result<Value, String> {
    let host = normalize_host(host);
    let Some(rest) = host.strip_prefix("http://") else {
        return Err(format!("Only http:// Ollama addresses are supported (got {host})."));
    };
    let (hostport, base) = rest.split_once('/').map(|(h, p)| (h, format!("/{p}"))).unwrap_or((rest, String::new()));
    let unreachable = |e: &dyn std::fmt::Display| format!("Cannot reach Ollama at {host} ({e}). Is `ollama serve` running?");
    let addrs: Vec<_> = hostport.to_socket_addrs().map_err(|e| unreachable(&e))?.collect();
    let mut stream = None;
    let mut last_err = String::from("no address");
    for addr in addrs {
        match TcpStream::connect_timeout(&addr, Duration::from_secs(5)) {
            Ok(s) => { stream = Some(s); break; }
            Err(e) => last_err = e.to_string(),
        }
    }
    let mut stream = stream.ok_or_else(|| unreachable(&last_err))?;
    stream.set_read_timeout(Some(timeout)).ok();
    stream.set_write_timeout(Some(Duration::from_secs(30))).ok();
    let payload = body.map(|b| b.to_string()).unwrap_or_default();
    let req = format!("{method} {base}{path} HTTP/1.1\r\nHost: {hostport}\r\nAccept: application/json\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{payload}", payload.len());
    stream.write_all(req.as_bytes()).map_err(|e| unreachable(&e))?;
    let mut raw = vec![];
    stream.read_to_end(&mut raw).map_err(|e| if e.kind() == std::io::ErrorKind::WouldBlock || e.kind() == std::io::ErrorKind::TimedOut {
        format!("Ollama did not answer within {} s.", timeout.as_secs())
    } else { unreachable(&e) })?;

    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").ok_or("Malformed HTTP response from Ollama.")?;
    let head = String::from_utf8_lossy(&raw[..split]).to_string();
    let mut body = raw[split + 4..].to_vec();
    let status: u16 = head.split_whitespace().nth(1).and_then(|s| s.parse().ok()).unwrap_or(0);
    if head.lines().any(|l| l.to_ascii_lowercase().starts_with("transfer-encoding:") && l.to_ascii_lowercase().contains("chunked")) {
        body = dechunk(&body);
    }
    let parsed: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
    if !(200..300).contains(&status) {
        let msg = parsed.get("error").and_then(|e| e.as_str()).map(str::to_string).unwrap_or_else(|| format!("Ollama returned HTTP {status} for {path}"));
        return Err(msg);
    }
    if parsed.is_null() { return Err("Ollama returned a response that is not JSON.".into()); }
    Ok(parsed)
}

fn dechunk(mut b: &[u8]) -> Vec<u8> {
    let mut out = vec![];
    while let Some(eol) = b.windows(2).position(|w| w == b"\r\n") {
        let size = usize::from_str_radix(String::from_utf8_lossy(&b[..eol]).split(';').next().unwrap_or("0").trim(), 16).unwrap_or(0);
        if size == 0 { break; }
        let start = eol + 2;
        let end = (start + size).min(b.len());
        out.extend_from_slice(&b[start..end]);
        b = &b[(end + 2).min(b.len())..];
    }
    out
}

/// Names of the locally pulled models that can chat (embedding-only models are left out).
pub fn list_models(host: &str) -> Result<Vec<String>, String> {
    let data = http(host, "GET", "/api/tags", None, Duration::from_secs(5))?;
    let mut names: Vec<String> = data["models"].as_array().cloned().unwrap_or_default().iter().filter_map(|m| {
        let name = m["name"].as_str().or_else(|| m["model"].as_str())?.to_string();
        let caps: Vec<&str> = m["capabilities"].as_array().map(|c| c.iter().filter_map(|x| x.as_str()).collect()).unwrap_or_default();
        (!(caps.contains(&"embedding") && !caps.contains(&"completion"))).then_some(name)
    }).collect();
    names.sort();
    Ok(names)
}

/// One non-streaming POST /api/chat. Returns the assistant message object.
pub fn chat(host: &str, model: &str, messages: &[Value], tools: Option<&[Value]>, temperature: Option<f64>, think: Option<bool>) -> Result<Value, String> {
    let mut payload = json!({"model": model, "messages": messages, "stream": false});
    if let Some(t) = tools { payload["tools"] = json!(t); }
    if let Some(t) = temperature { payload["options"] = json!({"temperature": t}); }
    if let Some(t) = think { payload["think"] = json!(t); }
    let data = http(host, "POST", "/api/chat", Some(&payload), Duration::from_secs(600))?;
    match data.get("message") {
        Some(m) if m.is_object() => Ok(m.clone()),
        _ => Err(data["error"].as_str().unwrap_or("Ollama returned no message.").to_string()),
    }
}

// ------------------------------------------------------------------------------------------ tool calls written as text
fn json_values(chunk: &str) -> Vec<Value> {
    let mut out = vec![];
    let mut i = 0;
    while i < chunk.len() {
        let Some(off) = chunk[i..].find(['{', '[']) else { break };
        let j = i + off;
        let mut it = serde_json::Deserializer::from_str(&chunk[j..]).into_iter::<Value>();
        match it.next() {
            Some(Ok(v)) => { out.push(v); i = j + it.byte_offset().max(1); }
            _ => i = j + 1,
        }
    }
    out
}

fn between<'a>(text: &'a str, open: &str, close: &str) -> Vec<&'a str> {
    let mut out = vec![];
    let mut rest = text;
    while let Some(s) = rest.find(open) {
        let after = &rest[s + open.len()..];
        let Some(e) = after.find(close) else { break };
        out.push(&after[..e]);
        rest = &after[e + close.len()..];
    }
    out
}

/// Small or older models often print a tool call as JSON (```json {"name": "opentab_run_analysis", "arguments": {...}}```)
/// instead of using Ollama's `tool_calls` field. Recover those, accepting only real tool names.
pub fn extract_text_tool_calls(content: &str, tool_names: &[&str]) -> Vec<Value> {
    if !tool_names.iter().any(|n| content.contains(n)) { return vec![]; }
    let mut chunks: Vec<String> = vec![];
    for (o, c) in [("<tool_call>", "</tool_call>"), ("<function_call>", "</function_call>")] {
        chunks.extend(between(content, o, c).into_iter().map(str::to_string));
    }
    for block in between(content, "```", "```") {
        let body = block.trim_start_matches(|ch: char| ch.is_ascii_alphabetic() || ch == '_');
        chunks.push(body.to_string());
    }
    if chunks.is_empty() { chunks.push(content.to_string()); }

    fn visit(v: &Value, names: &[&str], out: &mut Vec<Value>) {
        match v {
            Value::Array(xs) => xs.iter().for_each(|x| visit(x, names, out)),
            Value::Object(_) => {
                let v = if v["function"].is_object() { &v["function"] } else { v };
                let name = v["name"].as_str().or_else(|| v["tool"].as_str()).or_else(|| v["tool_name"].as_str()).unwrap_or("");
                if names.contains(&name) {
                    let raw = [&v["arguments"], &v["parameters"], &v["args"]].into_iter().find(|x| !x.is_null()).cloned().unwrap_or(json!({}));
                    out.push(json!({"function": {"name": name, "arguments": parse_args(&raw)}}));
                }
            }
            _ => {}
        }
    }
    let mut out = vec![];
    for ch in chunks { for v in json_values(&ch) { visit(&v, tool_names, &mut out); } }
    out
}

fn parse_args(raw: &Value) -> Value {
    match raw {
        Value::Object(_) => raw.clone(),
        Value::String(s) => serde_json::from_str::<Value>(s).ok().filter(|v| v.is_object()).unwrap_or(json!({})),
        _ => json!({}),
    }
}

fn compact(v: &Value) -> String {
    let mut t = v.to_string();
    if t.len() > MAX_TOOL_RESULT_CHARS {
        let mut cut = MAX_TOOL_RESULT_CHARS;
        while !t.is_char_boundary(cut) { cut -= 1; }
        let extra = t.len() - cut;
        t.truncate(cut);
        t.push_str(&format!("… [truncated {extra} chars]"));
    }
    t
}

// ------------------------------------------------------------------------------------------ agent
#[derive(Clone, Debug, PartialEq)]
pub enum AgentEvent {
    ToolCall { name: String, args: Value },
    ToolResult { name: String, ok: bool, text: String },
    Notice(String),
}

pub type ChatFn = Box<dyn FnMut(&str, &str, &[Value], Option<&[Value]>, Option<f64>, Option<bool>) -> Result<Value, String> + Send>;

/// A conversation with a local model that can call OpenTab tools.
pub struct Agent {
    pub host: String,
    pub model: String,
    pub system_prompt: String,
    pub use_tools: bool,
    pub temperature: Option<f64>,
    pub messages: Vec<Value>,
    pub tools: Vec<Value>,
    pub chat_fn: ChatFn,
}

impl Agent {
    pub fn new(host: &str, model: &str, tools: Vec<Value>) -> Self {
        Agent { host: normalize_host(host), model: model.into(), system_prompt: SYSTEM_PROMPT.into(), use_tools: true, temperature: Some(0.2),
            messages: vec![], tools, chat_fn: Box::new(chat) }
    }

    pub fn reset(&mut self) { self.messages.clear(); }

    fn tool_names(&self) -> Vec<String> { self.tools.iter().filter_map(|t| t["function"]["name"].as_str().map(str::to_string)).collect() }

    fn context_note(executor: &mut dyn FnMut(&str, &Value) -> Result<Value, String>) -> String {
        let Ok(st) = executor("opentab_status", &json!({})) else { return String::new() };
        let lines: Vec<String> = st["worksheets"].as_array().cloned().unwrap_or_default().iter().map(|ws| {
            let cols: Vec<String> = ws["columns"].as_array().cloned().unwrap_or_default().iter().filter(|c| c["n"].as_u64().unwrap_or(0) > 0)
                .map(|c| format!("{} ({}, n={})", c["name"].as_str().unwrap_or(""), c["type"].as_str().unwrap_or(""), c["n"])).collect();
            format!("- {}{}: {} rows; {}", ws["name"].as_str().unwrap_or(""), if ws["active"] == true { " [active]" } else { "" }, ws["rows"],
                if cols.is_empty() { "empty".to_string() } else { cols.join(", ") })
        }).collect();
        if lines.is_empty() { return String::new(); }
        format!("Current OpenTab worksheets (use these exact names; columns marked text are categories):\n{}", lines.join("\n"))
    }

    fn call_model(&mut self, tools: Option<&[Value]>, think: Option<bool>) -> Result<Value, String> {
        let (host, model, temp) = (self.host.clone(), self.model.clone(), self.temperature);
        (self.chat_fn)(&host, &model, &self.messages, tools, temp, think)
    }

    /// Thinking models (qwen3, deepseek-r1, …) sometimes leave `content` empty and put the answer in `thinking`.
    /// Ask once more with thinking off; failing that, show the reasoning as the answer.
    fn recover_empty(&mut self, msg: Value, tools: Option<&[Value]>) -> Value {
        if let Ok(retry) = self.call_model(tools, Some(false)) {
            let has_text = retry["content"].as_str().is_some_and(|c| !c.trim().is_empty());
            if has_text || retry["tool_calls"].as_array().is_some_and(|c| !c.is_empty()) { return retry; }
        }
        let thinking = msg["thinking"].as_str().unwrap_or("").trim().to_string();
        let mut m = msg;
        m["content"] = json!(if thinking.is_empty() { "(The model returned an empty answer.)".to_string() } else { thinking });
        m
    }

    /// Add a user message, run the model / tool loop and return the final assistant text.
    pub fn send(&mut self, user_text: &str, executor: &mut dyn FnMut(&str, &Value) -> Result<Value, String>,
                on_event: &mut dyn FnMut(AgentEvent), should_stop: &dyn Fn() -> bool) -> Result<String, String> {
        // The system message carries the current worksheets, refreshed every turn, so models use real names.
        let note = Self::context_note(executor);
        let prompt = if self.use_tools { self.system_prompt.as_str() } else { PLAIN_PROMPT };
        let system = json!({"role": "system", "content": format!("{prompt}\n\n{note}").trim().to_string()});
        if self.messages.first().is_some_and(|m| m["role"] == "system") { self.messages[0] = system; } else { self.messages.insert(0, system); }
        let turn_start = self.messages.len();
        self.messages.push(json!({"role": "user", "content": user_text}));
        let names = self.tool_names();
        let names: Vec<&str> = names.iter().map(String::as_str).collect();

        for _ in 0..=MAX_TOOL_STEPS {
            if should_stop() { return Ok(String::new()); }
            let tools = if self.use_tools { Some(self.tools.clone()) } else { None };
            let mut msg = match self.call_model(tools.as_deref(), None) {
                Ok(m) => m,
                Err(e) if tools.is_some() && e.to_lowercase().contains("does not support tools") => {
                    on_event(AgentEvent::Notice(format!("{} does not support tool calling — continuing as plain chat with a worksheet summary.", self.model)));
                    self.use_tools = false;
                    self.messages[0]["content"] = json!(format!("{PLAIN_PROMPT}\n\n{note}").trim().to_string());
                    continue;
                }
                Err(e) => { self.messages.truncate(turn_start); return Err(e); }
            };
            let mut calls = msg["tool_calls"].as_array().cloned().unwrap_or_default();
            let content = msg["content"].as_str().unwrap_or("").to_string();
            if calls.is_empty() {
                let text_calls = extract_text_tool_calls(&content, &names);
                if tools.is_some() {
                    calls = text_calls;
                    if !calls.is_empty() { msg["content"] = json!(""); } // keep history in the structured form
                } else if !text_calls.is_empty() {
                    on_event(AgentEvent::Notice(TOOLS_OFF_NOTICE.into()));
                }
            }
            if calls.is_empty() && content.trim().is_empty() {
                msg = self.recover_empty(msg, tools.as_deref());
                calls = msg["tool_calls"].as_array().cloned().unwrap_or_default();
            }
            let mut entry = json!({"role": "assistant", "content": msg["content"].as_str().unwrap_or("")});
            if !calls.is_empty() { entry["tool_calls"] = json!(calls); }
            self.messages.push(entry.clone());
            if calls.is_empty() { return Ok(entry["content"].as_str().unwrap_or("").to_string()); }

            for call in calls {
                if should_stop() { return Ok(String::new()); }
                let name = call["function"]["name"].as_str().unwrap_or("").to_string();
                let args = parse_args(&call["function"]["arguments"]);
                on_event(AgentEvent::ToolCall { name: name.clone(), args: args.clone() });
                let (ok, text) = match executor(&name, &args) {
                    Ok(v) => (true, compact(&v)),
                    Err(e) => (false, json!({"error": e}).to_string()), // the model reads the error and can retry
                };
                on_event(AgentEvent::ToolResult { name: name.clone(), ok, text: text.clone() });
                self.messages.push(json!({"role": "tool", "content": text, "tool_name": name}));
            }
        }
        let fin = "Stopped after the maximum number of tool steps. Ask me to continue if needed.".to_string();
        self.messages.push(json!({"role": "assistant", "content": fin}));
        Ok(fin)
    }
}

// ------------------------------------------------------------------------------------------ settings
/// `~/.opentab/settings.json` (or `$OPENTAB_HOME/settings.json`), shared with the Python build.
pub fn settings_path() -> Option<std::path::PathBuf> {
    if cfg!(test) { return None; } // tests never read or write the user's settings
    let dir = std::env::var_os("OPENTAB_HOME").map(std::path::PathBuf::from)
        .or_else(|| std::env::var_os("HOME").or_else(|| std::env::var_os("USERPROFILE")).map(|h| std::path::PathBuf::from(h).join(".opentab")))?;
    Some(dir.join("settings.json"))
}

pub fn load_settings() -> Value {
    settings_path().and_then(|p| std::fs::read_to_string(p).ok()).and_then(|t| serde_json::from_str(&t).ok()).filter(Value::is_object).unwrap_or(json!({}))
}

pub fn save_settings(update: Value) {
    let Some(path) = settings_path() else { return };
    let mut cur = load_settings();
    if let (Some(c), Some(u)) = (cur.as_object_mut(), update.as_object()) { for (k, v) in u { c.insert(k.clone(), v.clone()); } }
    if let Some(dir) = path.parent() { let _ = std::fs::create_dir_all(dir); }
    let _ = std::fs::write(path, serde_json::to_string_pretty(&cur).unwrap_or_default());
}

#[cfg(test)]
pub mod test_server {
    //! A scripted fake Ollama server on a random localhost port.
    use serde_json::{json, Value};
    use std::io::{BufRead, BufReader, Read, Write};
    use std::net::TcpListener;
    use std::sync::{Arc, Mutex};

    pub struct FakeOllama { pub host: String, pub requests: Arc<Mutex<Vec<Value>>> }

    impl FakeOllama {
        pub fn start(replies: Vec<Value>, reject_tools: bool) -> Self {
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            let host = format!("http://{}", listener.local_addr().unwrap());
            let requests = Arc::new(Mutex::new(vec![]));
            let reqs = requests.clone();
            let replies = Arc::new(Mutex::new(replies));
            std::thread::spawn(move || {
                for stream in listener.incoming() {
                    let Ok(mut stream) = stream else { continue };
                    let mut reader = BufReader::new(stream.try_clone().unwrap());
                    let mut first = String::new();
                    reader.read_line(&mut first).ok();
                    let mut len = 0;
                    loop {
                        let mut l = String::new();
                        reader.read_line(&mut l).ok();
                        if l.trim().is_empty() { break; }
                        if let Some(v) = l.to_ascii_lowercase().strip_prefix("content-length:") { len = v.trim().parse().unwrap_or(0); }
                    }
                    let mut body = vec![0; len];
                    reader.read_exact(&mut body).ok();
                    let (status, resp) = if first.starts_with("GET /api/tags") {
                        (200, json!({"models": [{"name": "llama3.1:latest", "capabilities": ["completion", "tools"]}, {"name": "qwen2.5:7b"},
                            {"name": "nomic-embed-text", "capabilities": ["embedding"]}]}))
                    } else {
                        let req: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
                        reqs.lock().unwrap().push(req.clone());
                        if reject_tools && req.get("tools").is_some() {
                            (400, json!({"error": format!("registry.ollama.ai/library/{} does not support tools", req["model"].as_str().unwrap_or(""))}))
                        } else {
                            let mut r = replies.lock().unwrap();
                            let msg = if r.is_empty() { json!({"role": "assistant", "content": "done"}) } else { r.remove(0) };
                            (200, json!({"model": req["model"], "message": msg, "done": true}))
                        }
                    };
                    let b = resp.to_string();
                    // Send the body chunked, as Ollama may, to exercise the decoder.
                    let (half1, half2) = b.split_at(b.len() / 2);
                    let _ = write!(stream, "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n{:x}\r\n{half1}\r\n{:x}\r\n{half2}\r\n0\r\n\r\n", half1.len(), half2.len());
                }
            });
            FakeOllama { host, requests }
        }
        pub fn last(&self) -> Value { self.requests.lock().unwrap().last().cloned().unwrap() }
        pub fn count(&self) -> usize { self.requests.lock().unwrap().len() }
    }
}

#[cfg(test)]
mod tests {
    use super::test_server::FakeOllama;
    use super::*;
    use crate::ai_tools::{self, ToolHost, TOOL_NAMES};
    use crate::data::Project;
    use crate::grid::History;
    use crate::output::OutputEntry;

    struct State { project: Project, sheet: usize, hist: History, outputs: Vec<OutputEntry>, next_id: usize }
    impl State {
        fn sample() -> Self {
            let mut s = State { project: Project::new_empty(), sheet: 0, hist: History::default(), outputs: vec![], next_id: 1 };
            s.exec("opentab_load_data", &json!({"sheet_name": "abc", "columns": {"Defect": ["Scratch", "Dent", "Scratch", "Crack", "Scratch", "Dent"]}})).unwrap();
            s
        }
        fn exec(&mut self, name: &str, args: &Value) -> Result<Value, String> {
            let mut h = ToolHost { project: &mut self.project, sheet: &mut self.sheet, hist: &mut self.hist, outputs: &mut self.outputs, next_id: &mut self.next_id };
            ai_tools::call(&mut h, name, args)
        }
    }

    fn tool_call(name: &str, args: Value) -> Value { json!({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}) }

    fn run(agent: &mut Agent, st: &mut State, text: &str) -> (Result<String, String>, Vec<AgentEvent>) {
        let mut events = vec![];
        let r = agent.send(text, &mut |n, a| st.exec(n, a), &mut |e| events.push(e), &|| false);
        (r, events)
    }

    #[test]
    fn host_normalisation() {
        assert_eq!(normalize_host(""), DEFAULT_HOST);
        assert_eq!(normalize_host("0.0.0.0"), "http://127.0.0.1:11434");
        assert_eq!(normalize_host("box.local:9000/"), "http://box.local:9000");
        assert_eq!(normalize_host("https://gpu.lan"), "https://gpu.lan:11434");
    }

    #[test]
    fn unreachable_and_https_errors_are_clear() {
        assert!(list_models("http://127.0.0.1:1").unwrap_err().contains("Cannot reach Ollama"));
        assert!(list_models("https://example.com").unwrap_err().contains("Only http://"));
    }

    #[test]
    fn text_tool_calls_are_recognised() {
        let names = TOOL_NAMES;
        for content in [
            "```json\n{\"name\": \"opentab_run_analysis\", \"arguments\": {\"kind\": \"Pareto\", \"a\": \"Defect\"}}\n```",
            "<tool_call>{\"name\": \"opentab_run_analysis\", \"arguments\": {\"kind\": \"Pareto\", \"a\": \"Defect\"}}</tool_call>",
            "Sure! {\"function\": {\"name\": \"opentab_run_analysis\", \"parameters\": {\"kind\": \"Pareto\", \"a\": \"Defect\"}}}",
            "[{\"name\": \"opentab_run_analysis\", \"arguments\": \"{\\\"kind\\\": \\\"Pareto\\\", \\\"a\\\": \\\"Defect\\\"}\"}]",
        ] {
            let calls = extract_text_tool_calls(content, names);
            assert_eq!(calls.len(), 1, "{content}");
            assert_eq!(calls[0]["function"]["arguments"]["kind"], "Pareto");
        }
        assert!(extract_text_tool_calls("{\"name\": \"Diameter\", \"mean\": 10}", names).is_empty());
        assert!(extract_text_tool_calls("{\"name\": \"rm_rf\", \"arguments\": {}} opentab_status", names).is_empty());
    }

    #[test]
    fn models_list_skips_embedding_models() {
        let fake = FakeOllama::start(vec![], false);
        assert_eq!(list_models(&fake.host).unwrap(), vec!["llama3.1:latest", "qwen2.5:7b"]);
    }

    #[test]
    fn real_http_tool_loop_draws_pareto() {
        let fake = FakeOllama::start(vec![
            tool_call("opentab_run_analysis", json!({"kind": "Pareto", "sheet": "abc", "a": "Defect"})),
            json!({"role": "assistant", "content": "Scratch is the biggest category."}),
        ], false);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "llama3.1", ai_tools::tool_schemas());
        let (r, events) = run(&mut agent, &mut st, "Draw the pareto chart on this data");
        assert_eq!(r.unwrap(), "Scratch is the biggest category.");
        assert_eq!(st.outputs.len(), 1);
        assert!(events.iter().any(|e| matches!(e, AgentEvent::ToolResult { ok: true, .. })));
        let last = fake.last();
        assert_eq!(last["stream"], false);
        assert!(last["tools"].as_array().unwrap().len() == TOOL_NAMES.len());
        assert!(last["messages"][0]["content"].as_str().unwrap().contains("- abc [active]"), "worksheet summary in the system prompt");
        assert_eq!(last["messages"].as_array().unwrap().iter().filter(|m| m["role"] == "tool").count(), 1);
    }

    #[test]
    fn json_text_tool_call_is_executed_and_stored_structured() {
        // What qwen2.5-coder:3b actually returns.
        let fake = FakeOllama::start(vec![
            json!({"role": "assistant", "content": "```json\n{\n  \"name\": \"opentab_run_analysis\",\n  \"arguments\": {\"kind\": \"Pareto\", \"sheet\": \"abc\", \"a\": \"Defect\"}\n}\n```"}),
            json!({"role": "assistant", "content": "Drawn."}),
        ], false);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "qwen2.5-coder:3b", ai_tools::tool_schemas());
        assert_eq!(run(&mut agent, &mut st, "Draw the pareto chart").0.unwrap(), "Drawn.");
        assert_eq!(st.outputs[0].title, "Pareto Chart");
        let stored = agent.messages.iter().find(|m| m.get("tool_calls").is_some()).unwrap();
        assert_eq!(stored["content"], "");
    }

    #[test]
    fn tool_errors_go_back_to_the_model() {
        let fake = FakeOllama::start(vec![tool_call("opentab_run_analysis", json!({"kind": "Pareto", "sheet": "Defects"})),
            json!({"role": "assistant", "content": "Sorry."})], false);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "m", ai_tools::tool_schemas());
        let (r, events) = run(&mut agent, &mut st, "go");
        assert_eq!(r.unwrap(), "Sorry.");
        assert!(events.iter().any(|e| matches!(e, AgentEvent::ToolResult { ok: false, text, .. } if text.contains("not found"))));
    }

    #[test]
    fn model_without_tools_falls_back_to_plain_chat() {
        let fake = FakeOllama::start(vec![json!({"role": "assistant", "content": "Plain answer"})], true);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "gemma", ai_tools::tool_schemas());
        let (r, events) = run(&mut agent, &mut st, "hi");
        assert_eq!(r.unwrap(), "Plain answer");
        assert!(!agent.use_tools && events.iter().any(|e| matches!(e, AgentEvent::Notice(_))));
        assert!(fake.last().get("tools").is_none());
    }

    #[test]
    fn tools_switched_off_uses_plain_prompt_and_explains_fake_calls() {
        let fake = FakeOllama::start(vec![json!({"role": "assistant", "content": "```json\n{\"name\": \"opentab_run_analysis\", \"arguments\": {\"kind\": \"Pareto\"}}\n```"})], false);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "m", ai_tools::tool_schemas());
        agent.use_tools = false;
        let (_, events) = run(&mut agent, &mut st, "draw a pareto chart");
        assert!(st.outputs.is_empty(), "nothing runs while tools are off");
        assert!(events.contains(&AgentEvent::Notice(TOOLS_OFF_NOTICE.into())));
        let req = fake.last();
        assert!(req.get("tools").is_none());
        assert!(req["messages"][0]["content"].as_str().unwrap().starts_with(PLAIN_PROMPT));
    }

    #[test]
    fn empty_answer_from_thinking_model_is_recovered() {
        let fake = FakeOllama::start(vec![json!({"role": "assistant", "content": "", "thinking": "reasoning"}),
            json!({"role": "assistant", "content": "Final answer"})], false);
        let mut st = State::sample();
        let mut agent = Agent::new(&fake.host, "qwen3", ai_tools::tool_schemas());
        assert_eq!(run(&mut agent, &mut st, "hi").0.unwrap(), "Final answer");
        assert_eq!(fake.last()["think"], false);
        assert_eq!(fake.count(), 2);

        let mut agent = Agent::new("http://unused", "m", vec![]);
        agent.chat_fn = Box::new(|_, _, _, _, _, _| Ok(json!({"role": "assistant", "content": "", "thinking": "Cpk is 0.9"})));
        assert_eq!(run(&mut agent, &mut st, "hi").0.unwrap(), "Cpk is 0.9");
    }

    #[test]
    fn failed_turn_leaves_history_and_step_limit_stops_loops() {
        let mut st = State::sample();
        let mut agent = Agent::new("http://unused", "m", ai_tools::tool_schemas());
        agent.chat_fn = Box::new(|_, _, _, _, _, _| Err("boom".into()));
        assert!(run(&mut agent, &mut st, "hello").0.is_err());
        assert_eq!(agent.messages.len(), 1, "only the system message remains");

        agent.chat_fn = Box::new(|_, _, _, _, _, _| Ok(json!({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "opentab_status", "arguments": {}}}]})));
        assert!(run(&mut agent, &mut st, "loop").0.unwrap().contains("maximum number of tool steps"));
    }

    /// Against a real local Ollama: `OPENTAB_LIVE_MODEL=qwen3.5:9b cargo test live_ollama -- --ignored --nocapture`
    #[test]
    #[ignore]
    fn live_ollama_draws_pareto() {
        let model = std::env::var("OPENTAB_LIVE_MODEL").unwrap_or_else(|_| DEFAULT_MODEL.into());
        let mut st = State::sample();
        let mut agent = Agent::new(&default_host(), &model, ai_tools::tool_schemas());
        let t = std::time::Instant::now();
        let (r, events) = run(&mut agent, &mut st, "Draw the pareto chart on this data");
        for e in &events { println!("  {e:?}"); }
        println!("{model}: {:.0} s\n{}", t.elapsed().as_secs_f64(), r.clone().unwrap_or_else(|e| e));
        assert_eq!(st.outputs.iter().map(|e| e.title.as_str()).collect::<Vec<_>>(), ["Pareto Chart"]);
    }
}
