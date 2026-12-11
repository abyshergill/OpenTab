//! "Local AI Chat (Ollama)" window. The model runs on a worker thread; each tool call it makes is sent to the UI
//! thread (see `poll`), executed against the live project by the app, and the result sent back.
use crate::ollama::{self, Agent, AgentEvent, DEFAULT_MODEL};
use crate::theme::Palette;
use egui::{Key, Modifiers, RichText};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::Arc;

pub type ToolReply = Sender<Result<Value, String>>;

/// A tool call waiting for the app to run it on the UI thread.
pub struct ToolRequest { pub name: String, pub args: Value, pub reply: ToolReply }

enum Msg {
    Event(AgentEvent),
    Tool(ToolRequest),
    Done(Box<Agent>, Result<String, String>),
    Models(Result<Vec<String>, String>),
}

#[derive(Clone, Copy, PartialEq)]
enum Who { User, Assistant, Tool, Error, Muted }

pub struct ChatWindow {
    pub open: bool,
    host: String,
    model: String,
    models: Vec<String>,
    use_tools: bool,
    conn: String,
    transcript: Vec<(Who, String)>,
    input: String,
    /// `None` while the worker thread owns the agent.
    agent: Option<Box<Agent>>,
    tx: Sender<Msg>,
    rx: Receiver<Msg>,
    stop: Arc<AtomicBool>,
    refreshing: bool,
    ctx: Option<egui::Context>,
}

impl ChatWindow {
    pub fn new() -> Self {
        let cfg = ollama::load_settings();
        let host = cfg["ollama_host"].as_str().filter(|s| !s.is_empty()).map(ollama::normalize_host).unwrap_or_else(ollama::default_host);
        let model = cfg["ollama_model"].as_str().filter(|s| !s.is_empty()).unwrap_or(DEFAULT_MODEL).to_string();
        let use_tools = cfg["ollama_tools"].as_bool().unwrap_or(true);
        let (tx, rx) = channel();
        let mut agent = Agent::new(&host, &model, crate::ai_tools::tool_schemas());
        agent.use_tools = use_tools;
        ChatWindow {
            open: false, host, model, models: vec![], use_tools, conn: String::new(),
            transcript: vec![(Who::Muted, "Start Ollama (ollama serve) and pull a model, e.g. ollama pull llama3.1".into())],
            input: String::new(), agent: Some(Box::new(agent)), tx, rx, stop: Arc::new(AtomicBool::new(false)), refreshing: false, ctx: None,
        }
    }

    pub fn busy(&self) -> bool { self.agent.is_none() }

    #[cfg(test)]
    pub fn set_host(&mut self, host: &str) { self.host = host.into(); }
    #[cfg(test)]
    pub fn transcript_text(&self) -> String { self.transcript.iter().map(|(_, t)| t.as_str()).collect::<Vec<_>>().join("\n") }
    #[cfg(test)]
    pub fn model(&self) -> &str { &self.model }

    pub fn open(&mut self) {
        self.open = true;
        if self.models.is_empty() { self.refresh_models(); }
    }

    fn save(&self) { ollama::save_settings(json!({"ollama_host": self.host, "ollama_model": self.model, "ollama_tools": self.use_tools})); }

    pub fn refresh_models(&mut self) {
        if self.refreshing { return; }
        self.refreshing = true;
        self.conn = "Connecting…".into();
        let (host, tx, ctx) = (self.host.clone(), self.tx.clone(), self.ctx.clone());
        std::thread::spawn(move || {
            let _ = tx.send(Msg::Models(ollama::list_models(&host)));
            if let Some(c) = ctx { c.request_repaint(); }
        });
    }

    fn push(&mut self, who: Who, text: impl Into<String>) {
        if self.transcript.last().is_some_and(|(_, t)| t == "Thinking…") { self.transcript.pop(); }
        self.transcript.push((who, text.into()));
    }

    pub fn new_chat(&mut self) {
        if let Some(a) = &mut self.agent { a.reset(); }
        self.transcript.clear();
        self.push(Who::Muted, "New conversation.");
    }

    pub fn send(&mut self, text: &str) {
        let text = text.trim().to_string();
        if text.is_empty() { return; }
        let Some(mut agent) = self.agent.take() else { return };
        agent.host = self.host.clone();
        agent.model = self.model.trim().to_string();
        agent.use_tools = self.use_tools;
        self.push(Who::User, text.clone());
        self.push(Who::Muted, "Thinking…");
        self.stop.store(false, Ordering::SeqCst);
        let (tx, stop, ctx) = (self.tx.clone(), self.stop.clone(), self.ctx.clone());
        std::thread::spawn(move || {
            let repaint = || if let Some(c) = &ctx { c.request_repaint(); };
            let mut exec = |name: &str, args: &Value| -> Result<Value, String> {
                let (rtx, rrx) = channel();
                if tx.send(Msg::Tool(ToolRequest { name: name.into(), args: args.clone(), reply: rtx })).is_err() { return Err("OpenTab closed.".into()); }
                repaint();
                rrx.recv().unwrap_or_else(|_| Err("OpenTab closed.".into()))
            };
            let tx2 = tx.clone();
            let mut on_event = |e: AgentEvent| { let _ = tx2.send(Msg::Event(e)); repaint(); };
            let r = agent.send(&text, &mut exec, &mut on_event, &|| stop.load(Ordering::SeqCst));
            let _ = tx.send(Msg::Done(agent, r));
            repaint();
        });
    }

    /// Drain worker messages; returns tool calls the app must execute now (on the UI thread).
    pub fn poll(&mut self) -> Vec<ToolRequest> {
        let mut reqs = vec![];
        while let Ok(m) = self.rx.try_recv() {
            match m {
                Msg::Tool(r) => reqs.push(r),
                Msg::Event(AgentEvent::ToolCall { name, args }) => {
                    let mut a = args.to_string();
                    if a.len() > 220 { let mut cut = 220; while !a.is_char_boundary(cut) { cut -= 1; } a.truncate(cut); a.push('…'); }
                    self.push(Who::Tool, format!("⚙ {name}({a})"));
                    self.push(Who::Muted, "Thinking…");
                }
                Msg::Event(AgentEvent::ToolResult { name, ok: false, text }) => {
                    self.push(Who::Tool, format!("⚙ {name} failed: {}", text.chars().take(300).collect::<String>()));
                    self.push(Who::Muted, "Thinking…");
                }
                Msg::Event(AgentEvent::ToolResult { .. }) => {}
                Msg::Event(AgentEvent::Notice(n)) => {
                    let tools_off = n == ollama::TOOLS_OFF_NOTICE;
                    if !tools_off { self.use_tools = false; }
                    self.push(if tools_off { Who::Error } else { Who::Muted }, n);
                    self.push(Who::Muted, "Thinking…");
                }
                Msg::Done(agent, r) => {
                    self.use_tools = agent.use_tools;
                    self.agent = Some(agent);
                    match r {
                        Ok(t) if t.is_empty() => self.push(Who::Muted, "Stopped."),
                        Ok(t) => { let m = self.model.clone(); self.push(Who::Assistant, format!("{m}\n{t}")); }
                        Err(e) => self.push(Who::Error, e),
                    }
                }
                Msg::Models(r) => {
                    self.refreshing = false;
                    match r {
                        Err(e) => self.conn = format!("○ Ollama not reachable — {e}"),
                        Ok(models) => {
                            let cur = self.model.clone();
                            let found = models.iter().find(|m| **m == cur || m.split(':').next() == Some(cur.as_str())).cloned();
                            match (found, models.first()) {
                                (Some(m), _) => self.model = m,
                                (None, Some(first)) => {
                                    self.push(Who::Muted, format!("“{cur}” is not installed in Ollama; using {first}."));
                                    self.model = first.clone();
                                }
                                _ => {}
                            }
                            self.conn = if models.is_empty() { "● Connected · no models pulled yet".into() } else { format!("● Connected · {} model(s)", models.len()) };
                            self.models = models;
                        }
                    }
                }
            }
        }
        reqs
    }

    pub fn show(&mut self, ctx: &egui::Context, pal: &Palette) {
        self.ctx = Some(ctx.clone());
        if !self.open { return; }
        let mut open = true;
        let busy = self.busy();
        egui::Window::new("Local AI Chat (Ollama)").open(&mut open).default_size([640.0, 600.0]).min_size([480.0, 420.0]).resizable(true).collapsible(false)
            .show(ctx, |ui| {
                ui.label(RichText::new("Runs entirely on this computer. Models with tool calling (e.g. llama3.1, qwen2.5, qwen3, mistral-nemo) can load data, run analyses and restyle graphs in this window.").color(pal.muted));
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    ui.label("Server:");
                    let r = ui.add_enabled(!busy, egui::TextEdit::singleline(&mut self.host).desired_width(200.0));
                    if r.lost_focus() {
                        self.host = ollama::normalize_host(&self.host);
                        self.save();
                        self.refresh_models();
                    }
                    ui.label("Model:");
                    let before = self.model.clone();
                    ui.add_enabled_ui(!busy, |ui| {
                        egui::ComboBox::from_id_salt("ollama_model").selected_text(self.model.clone()).width(170.0).show_ui(ui, |ui| {
                            for m in &self.models { ui.selectable_value(&mut self.model, m.clone(), m); }
                        });
                    });
                    if self.model != before { self.save(); }
                    if ui.add_enabled(!busy && !self.refreshing, egui::Button::new("Refresh")).on_hover_text("List models pulled into Ollama (ollama pull <model>)").clicked() { self.refresh_models(); }
                });
                ui.horizontal(|ui| {
                    if ui.add_enabled(!busy, egui::Checkbox::new(&mut self.use_tools, "Let the model use OpenTab tools")).changed() { self.save(); }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| { ui.label(RichText::new(&self.conn).color(pal.muted).small()); });
                });
                ui.separator();
                let input_h = 70.0;
                let avail = ui.available_height() - input_h - 44.0;
                egui::ScrollArea::vertical().max_height(avail.max(120.0)).min_scrolled_height(avail.max(120.0)).stick_to_bottom(true).auto_shrink([false, false]).show(ui, |ui| {
                    for (who, text) in &self.transcript {
                        let rt = match who {
                            Who::User => RichText::new(format!("You  {text}")).color(pal.accent).strong(),
                            Who::Assistant => RichText::new(text).color(pal.text),
                            Who::Tool => RichText::new(text).color(pal.muted).small().monospace(),
                            Who::Error => RichText::new(format!("Error  {text}")).color(pal.danger),
                            Who::Muted => RichText::new(text).color(pal.muted).small(),
                        };
                        ui.add(egui::Label::new(rt).wrap());
                        ui.add_space(5.0);
                    }
                });
                ui.add_space(6.0);
                let te = ui.add_sized([ui.available_width(), input_h], egui::TextEdit::multiline(&mut self.input)
                    .hint_text("Ask about your data, e.g. “Draw the pareto chart of Defect”   (⌘/Ctrl+Enter to send)"));
                let mut send = te.has_focus() && ui.input_mut(|i| i.consume_key(Modifiers::COMMAND, Key::Enter));
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    if ui.add_enabled(!busy, egui::Button::new("New chat")).clicked() { self.new_chat(); }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        send |= ui.add_enabled(!busy, egui::Button::new(RichText::new("Send  ▸").strong()).fill(pal.accent_soft)).clicked();
                        if ui.add_enabled(busy, egui::Button::new("Stop")).clicked() {
                            self.stop.store(true, Ordering::SeqCst);
                            self.push(Who::Muted, "Stopping after the current step…");
                        }
                    });
                });
                if send && !busy {
                    let text = std::mem::take(&mut self.input);
                    self.send(&text);
                }
            });
        self.open = open;
    }
}
