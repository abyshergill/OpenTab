//! Tools a local AI model (Ollama) can call to drive OpenTab: inspect and load worksheets, run any analysis or
//! graph, edit columns and restyle graphs. Names and arguments match the Python build's MCP tools.
use crate::analysis::{self, Alt, Kind, Params};
use crate::app::{ANOVA, BASIC, CONTROL, DOE, GRAPHS, MULTIVAR, NONPAR, QUALITY, REGR, RELIAB, TSERIES};
use crate::data::{self, fmt_num, Project, Values, Worksheet};
use crate::grid::History;
use crate::output::{entry_to_text, Block, OutputEntry, COLOR_PRESETS, FONT_FAMILIES};
use serde_json::{json, Map, Value};

const MAX_RESULT_TEXT: usize = 6000;

/// The parts of the application state a tool may read or change.
pub struct ToolHost<'a> {
    pub project: &'a mut Project,
    pub sheet: &'a mut usize,
    pub hist: &'a mut History,
    pub outputs: &'a mut Vec<OutputEntry>,
    pub next_id: &'a mut usize,
}

/// Every analysis kind with its menu category, in menu order.
pub fn all_kinds() -> Vec<(Kind, &'static str)> {
    let mut v = vec![];
    for (cat, list) in [("Basic Statistics", BASIC), ("Regression", REGR), ("ANOVA", ANOVA), ("DOE (Factorial)", DOE), ("Multivariate", MULTIVAR),
        ("Reliability / Survival", RELIAB), ("Nonparametrics", NONPAR), ("Time Series", TSERIES), ("Graph", GRAPHS), ("Control Charts", CONTROL),
        ("Quality Tools & MSA", QUALITY)] {
        for k in list { v.push((*k, cat)); }
    }
    v.push((Kind::SampleSize, "Power & Sample Size"));
    v.push((Kind::ColumnStats, "Calc"));
    v
}

pub fn kind_id(k: Kind) -> String { format!("{k:?}") }

fn find_kind(s: &str) -> Result<Kind, String> {
    let s = s.trim();
    all_kinds().into_iter().map(|(k, _)| k)
        .find(|k| kind_id(*k).eq_ignore_ascii_case(s) || k.title().eq_ignore_ascii_case(s))
        .ok_or_else(|| format!("Unknown analysis kind '{s}'. Call opentab_list_analyses to see the valid kinds."))
}

// ------------------------------------------------------------------------------------------ argument helpers
fn arg_str(a: &Value, k: &str) -> Option<String> {
    match a.get(k)? {
        Value::String(s) if !s.trim().is_empty() => Some(s.trim().to_string()),
        Value::Number(n) => Some(n.to_string()),
        _ => None,
    }
}
fn arg_f64(a: &Value, k: &str) -> Option<f64> {
    match a.get(k)? { Value::Number(n) => n.as_f64(), Value::String(s) => s.trim().parse().ok(), _ => None }
}
fn arg_usize(a: &Value, k: &str) -> Option<usize> { arg_f64(a, k).filter(|x| *x >= 0.0).map(|x| x.round() as usize) }
fn arg_bool(a: &Value, k: &str) -> Option<bool> {
    match a.get(k)? { Value::Bool(b) => Some(*b), Value::String(s) => Some(matches!(s.to_lowercase().as_str(), "true" | "yes" | "1")), _ => None }
}

fn select_sheet(h: &mut ToolHost, sheet: Option<String>) -> Result<usize, String> {
    let n = h.project.sheets.len();
    let Some(s) = sheet else { return Ok((*h.sheet).min(n - 1)) };
    let idx = h.project.sheets.iter().position(|w| w.name.eq_ignore_ascii_case(&s))
        .or_else(|| s.parse::<usize>().ok().filter(|i| *i < n))
        .ok_or_else(|| {
            let names: Vec<String> = h.project.sheets.iter().enumerate().map(|(i, w)| format!("{i}: {}", w.name)).collect();
            format!("Worksheet '{s}' not found. Available worksheets: {}", names.join(", "))
        })?;
    *h.sheet = idx;
    Ok(idx)
}

fn col_tag(ws: &Worksheet, c: usize) -> String { format!("C{}{}", c + 1, if ws.cols[c].is_numeric() { "" } else { "-T" }) }

/// A column by name (case-insensitive), C-tag (`C3`, `C3-T`) or 0-based index.
fn resolve_col(ws: &Worksheet, v: &Value) -> Result<usize, String> {
    let s = match v { Value::Number(n) => n.to_string(), Value::String(s) => s.trim().to_string(), _ => String::new() };
    if s.is_empty() { return Err("Empty column reference.".into()); }
    if let Some(i) = ws.find(&s) { return Ok(i); }
    let up = s.to_uppercase();
    let tag = up.strip_prefix('C').map(|r| r.trim_end_matches("-T"));
    if let Some(i) = tag.and_then(|t| t.parse::<usize>().ok()).filter(|i| *i >= 1 && *i <= ws.cols.len()) { return Ok(i - 1); }
    if let Some(i) = s.parse::<usize>().ok().filter(|i| *i < ws.cols.len()) { return Ok(i); }
    let avail: Vec<String> = (0..ws.cols.len()).filter(|&c| ws.cols[c].used_len() > 0).map(|c| format!("{} ({})", ws.cols[c].name, col_tag(ws, c))).collect();
    Err(format!("Unknown column '{s}' in worksheet '{}'. Available columns: {}", ws.name, avail.join(", ")))
}

fn resolve_cols(ws: &Worksheet, v: Option<&Value>) -> Result<Vec<usize>, String> {
    match v {
        None | Some(Value::Null) => Ok(vec![]),
        Some(Value::Array(xs)) => xs.iter().map(|x| resolve_col(ws, x)).collect(),
        Some(Value::String(s)) if s.trim().is_empty() => Ok(vec![]),
        Some(Value::String(s)) if s.contains(',') && ws.find(s).is_none() =>
            s.split(',').filter(|p| !p.trim().is_empty()).map(|p| resolve_col(ws, &Value::String(p.into()))).collect(),
        Some(x) => Ok(vec![resolve_col(ws, x)?]),
    }
}

fn summarize_entry(e: &OutputEntry) -> String {
    let mut t = entry_to_text(e);
    if t.len() > MAX_RESULT_TEXT {
        let mut cut = MAX_RESULT_TEXT;
        while !t.is_char_boundary(cut) { cut -= 1; }
        t.truncate(cut);
        t.push_str("\n… [truncated]");
    }
    t
}

fn apply_style(e: &mut OutputEntry, a: &Value) -> Result<usize, String> {
    let scheme = arg_str(a, "color_scheme").map(|s| s.to_lowercase());
    if let Some(s) = &scheme {
        if !COLOR_PRESETS.iter().any(|p| p.0 == s) {
            return Err(format!("Unknown color_scheme '{s}'. Use one of: {}", COLOR_PRESETS.iter().map(|p| p.0).collect::<Vec<_>>().join(", ")));
        }
    }
    let mut n = 0;
    for b in &mut e.blocks {
        let Block::Plot(p) = b else { continue };
        n += 1;
        if let Some(s) = &scheme { p.style.palette_name = s.clone(); }
        if let Some(Value::Array(cols)) = a.get("custom_colors") {
            for (i, c) in cols.iter().enumerate() { if let Some(c) = c.as_str() { p.style.custom_colors.insert(i, c.to_string()); } }
        }
        if let Some(f) = arg_str(a, "font_family") { p.style.font_family = f; }
        if let Some(t) = arg_str(a, "title") { p.title = t; }
        if let Some(t) = a.get("subtitle").and_then(|v| v.as_str()) { p.style.subtitle = t.to_string(); }
        if let Some(t) = arg_str(a, "xlabel") { p.x_label = t; }
        if let Some(t) = arg_str(a, "ylabel") { p.y_label = t; }
        if let Some(g) = arg_bool(a, "show_grid") { p.style.grid_style = if g { "dashed".into() } else { "none".into() }; }
    }
    Ok(n)
}

// ------------------------------------------------------------------------------------------ tools
pub fn call(h: &mut ToolHost, name: &str, args: &Value) -> Result<Value, String> {
    let a = if args.is_object() { args.clone() } else { json!({}) };
    match name {
        "opentab_status" => Ok(status(h)),
        "opentab_list_analyses" => Ok(list_analyses(&a)),
        "opentab_get_worksheet" => get_worksheet(h, &a),
        "opentab_load_data" => load_data(h, &a),
        "opentab_edit_worksheet" => edit_worksheet(h, &a),
        "opentab_run_analysis" => run_analysis(h, &a),
        "opentab_style_graph" => style_graph(h, &a),
        _ => Err(format!("Unknown tool '{name}'. Available tools: {}", TOOL_NAMES.join(", "))),
    }
}

fn status(h: &mut ToolHost) -> Value {
    let active = (*h.sheet).min(h.project.sheets.len() - 1);
    let sheets: Vec<Value> = h.project.sheets.iter().enumerate().map(|(i, ws)| json!({
        "index": i, "name": ws.name, "active": i == active, "rows": ws.used_rows(),
        "columns": (0..ws.cols.len()).map(|c| json!({
            "tag": col_tag(ws, c), "name": ws.cols[c].name,
            "type": if ws.cols[c].is_numeric() { "numeric" } else { "text" }, "n": ws.cols[c].used_len(),
        })).collect::<Vec<_>>(),
    })).collect();
    json!({
        "version": env!("CARGO_PKG_VERSION"), "mode": "live_gui",
        "active_sheet": h.project.sheets[active].name, "worksheets": sheets,
        "session_entries": h.outputs.iter().map(|e| json!({"id": e.id, "title": e.title,
            "graphs": e.blocks.iter().filter(|b| matches!(b, Block::Plot(_))).count()})).collect::<Vec<_>>(),
        "color_schemes": COLOR_PRESETS.iter().map(|p| p.0).collect::<Vec<_>>(),
        "font_families": FONT_FAMILIES,
    })
}

fn list_analyses(a: &Value) -> Value {
    let q = arg_str(a, "search").unwrap_or_default().to_lowercase();
    let cat_f = arg_str(a, "category").unwrap_or_default().to_lowercase();
    let mut items = vec![];
    for (k, cat) in all_kinds() {
        if !cat_f.is_empty() && !cat.to_lowercase().contains(&cat_f) { continue; }
        let hay = format!("{} {} {} {}", kind_id(k), k.title(), cat, k.description()).to_lowercase();
        if !q.is_empty() && !q.split_whitespace().all(|w| hay.contains(w)) { continue; }
        let p = Params::new(k);
        let slots: Vec<Value> = k.slots(&p).iter().map(|s| json!({"slot": s.which.to_string(), "label": s.label, "multi": s.multi, "numeric": s.numeric})).collect();
        let mut e = json!({"kind": kind_id(k), "title": k.title(), "category": cat, "slots": slots});
        if !k.variants().is_empty() {
            e["variants"] = json!(k.variants().iter().enumerate().map(|(i, v)| json!({"index": i, "name": v.0})).collect::<Vec<_>>());
        }
        items.push(e);
    }
    json!({"count": items.len(), "analyses": items})
}

fn get_worksheet(h: &mut ToolHost, a: &Value) -> Result<Value, String> {
    let si = select_sheet(h, arg_str(a, "sheet"))?;
    let ws = &h.project.sheets[si];
    let offset = arg_usize(a, "offset").unwrap_or(0);
    let limit = arg_usize(a, "limit").unwrap_or(25).clamp(1, 500);
    let used = ws.used_rows();
    let cols: Vec<Value> = (0..ws.cols.len()).filter(|&c| ws.cols[c].used_len() > 0).map(|c| {
        let mut m = json!({"index": c, "tag": col_tag(ws, c), "name": ws.cols[c].name,
            "type": if ws.cols[c].is_numeric() { "numeric" } else { "text" }, "n_used": ws.cols[c].used_len()});
        let x = ws.nums(c);
        if ws.cols[c].is_numeric() && !x.is_empty() {
            let mn = x.iter().cloned().fold(f64::INFINITY, f64::min);
            let mx = x.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
            m["mean"] = json!(fmt_num(crate::stats::basic::mean(&x)));
            m["stdev"] = json!(fmt_num(crate::stats::basic::sd(&x)));
            m["min"] = json!(fmt_num(mn));
            m["max"] = json!(fmt_num(mx));
        }
        m
    }).collect();
    let shown: Vec<usize> = (0..ws.cols.len()).filter(|&c| ws.cols[c].used_len() > 0).collect();
    let rows: Vec<Vec<String>> = (offset..used.min(offset + limit)).map(|r| shown.iter().map(|&c| ws.cols[c].display(r)).collect()).collect();
    Ok(json!({"sheet": ws.name, "total_rows": used, "offset": offset, "columns": cols, "rows": rows}))
}

fn sheet_from_columns(name: &str, cols: &Map<String, Value>) -> Result<Worksheet, String> {
    let mut out = vec![];
    for (cname, vals) in cols {
        let Value::Array(vs) = vals else { return Err(format!("Column '{cname}' must be an array of values.")) };
        let present: Vec<&Value> = vs.iter().filter(|v| !v.is_null() && !v.as_str().is_some_and(data::is_missing_token)).collect();
        let numeric = !present.is_empty() && present.iter().all(|v| v.is_number() || v.as_str().and_then(data::parse_number).is_some());
        let values = if numeric {
            Values::Num(vs.iter().map(|v| v.as_f64().or_else(|| v.as_str().and_then(data::parse_number))).collect())
        } else {
            Values::Text(vs.iter().map(|v| match v { Value::String(s) => s.clone(), Value::Null => String::new(), o => o.to_string() }).collect())
        };
        out.push((cname.clone(), values));
    }
    if out.is_empty() { return Err("No columns given.".into()); }
    Ok(Worksheet::from_columns(name, out))
}

fn load_data(h: &mut ToolHost, a: &Value) -> Result<Value, String> {
    let source = arg_str(a, "source").or_else(|| arg_str(a, "file_path")).unwrap_or_default();
    let name = arg_str(a, "sheet_name").unwrap_or_else(|| "AI Data".into());
    let added: Vec<Worksheet> = if source.eq_ignore_ascii_case("sample") {
        data::sample_data()
    } else if let Some(Value::Object(cols)) = a.get("columns") {
        vec![sheet_from_columns(&name, cols)?]
    } else if let Some(text) = arg_str(a, "csv_text") {
        let delim = if text.lines().next().is_some_and(|l| l.contains('\t')) { b'\t' } else { b',' };
        vec![data::parse_delimited(&text, &name, delim)?]
    } else if !source.is_empty() {
        let path = std::path::Path::new(&source);
        let ext = path.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
        if matches!(ext.as_str(), "xlsx" | "xlsm" | "xls" | "ods") { data::parse_excel(path)? } else {
            let text = std::fs::read_to_string(path).map_err(|e| format!("Could not read '{source}': {e}"))?;
            let stem = path.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or(name.clone());
            vec![data::parse_delimited(&text, &stem, if ext == "tsv" { b'\t' } else { b',' })?]
        }
    } else {
        return Err("Give source ('sample' or a file path), columns, or csv_text.".into());
    };
    h.hist.push(h.project);
    let replace = arg_bool(a, "replace_empty").unwrap_or(true);
    if replace && h.project.sheets.len() == 1 && h.project.sheets[0].used_rows() == 0 { h.project.sheets.clear(); }
    let first = h.project.sheets.len();
    let info: Vec<Value> = added.iter().map(|ws| json!({"name": ws.name, "rows": ws.used_rows(),
        "columns": (0..ws.cols.len()).filter(|&c| ws.cols[c].used_len() > 0).map(|c| format!("{}: {}", col_tag(ws, c), ws.cols[c].name)).collect::<Vec<_>>()})).collect();
    h.project.sheets.extend(added);
    *h.sheet = first;
    Ok(json!({"loaded_worksheets": info, "active_sheet": h.project.sheets[first].name}))
}

fn edit_worksheet(h: &mut ToolHost, a: &Value) -> Result<Value, String> {
    let op = arg_str(a, "operation").unwrap_or_default().to_lowercase();
    let si = select_sheet(h, arg_str(a, "sheet"))?;
    match op.as_str() {
        "formula" => {
            let target = arg_str(a, "target_column").ok_or("Give target_column.")?;
            let expr = arg_str(a, "expression").ok_or("Give expression.")?;
            let vals = crate::calc::eval_column(&expr, &h.project.sheets[si])?;
            h.hist.push(h.project);
            h.project.sheets[si].set_column(&target, Values::Num(vals));
            Ok(json!({"sheet": h.project.sheets[si].name, "updated_column": target}))
        }
        "sort" => {
            let c = resolve_col(&h.project.sheets[si], a.get("by_column").ok_or("Give by_column.")?)?;
            h.hist.push(h.project);
            h.project.sheets[si].sort_by(c, arg_bool(a, "descending").unwrap_or(false), &[]);
            Ok(json!({"sheet": h.project.sheets[si].name, "sorted_by": h.project.sheets[si].cols[c].name}))
        }
        "subset" => {
            let cond = arg_str(a, "condition").ok_or("Give condition, e.g. 'Diameter > 10'.")?;
            let mask = crate::calc::eval_mask(&cond, &h.project.sheets[si])?;
            let name = arg_str(a, "sheet_name").unwrap_or_else(|| format!("{} (subset)", h.project.sheets[si].name));
            let sub = h.project.sheets[si].subset_sheet(&mask, &name);
            let kept = mask.iter().filter(|m| **m).count();
            h.hist.push(h.project);
            h.project.sheets.push(sub);
            *h.sheet = h.project.sheets.len() - 1;
            Ok(json!({"created_sheet": name, "kept_rows": kept}))
        }
        "rename" => {
            let c = resolve_col(&h.project.sheets[si], a.get("column").ok_or("Give column.")?)?;
            let new = arg_str(a, "new_name").ok_or("Give new_name.")?;
            if h.project.sheets[si].cols.iter().enumerate().any(|(i, x)| i != c && x.name.eq_ignore_ascii_case(&new)) {
                return Err(format!("A column named '{new}' already exists."));
            }
            h.hist.push(h.project);
            h.project.sheets[si].cols[c].name = new.clone();
            Ok(json!({"sheet": h.project.sheets[si].name, "renamed": new}))
        }
        _ => Err("operation must be one of: formula, sort, subset, rename.".into()),
    }
}

fn run_analysis(h: &mut ToolHost, a: &Value) -> Result<Value, String> {
    let kind = find_kind(&arg_str(a, "kind").ok_or("Give kind, e.g. 'Pareto' or 'Descriptive'.")?)?;
    let si = select_sheet(h, arg_str(a, "sheet"))?;
    let ws = &h.project.sheets[si];
    let mut p = Params::new(kind);
    if let Some(v) = arg_usize(a, "variant") {
        if !kind.variants().is_empty() && v >= kind.variants().len() { return Err(format!("variant must be 0..{}", kind.variants().len() - 1)); }
        p.variant = v;
    }
    if let Some(b) = arg_bool(a, "stacked") { p.stacked = b; }
    p.a = resolve_cols(ws, a.get("a"))?;
    p.b = resolve_cols(ws, a.get("b"))?;
    p.c = resolve_cols(ws, a.get("c"))?.first().copied();
    p.d = resolve_cols(ws, a.get("d"))?.first().copied();
    for (k, field) in [("lsl", &mut p.lsl), ("usl", &mut p.usl), ("target", &mut p.target), ("tolerance", &mut p.tolerance)] {
        if let Some(v) = arg_str(a, k) { *field = v; }
    }
    if let Some(v) = arg_usize(a, "subgroup") { p.subgroup = v.max(1); }
    if let Some(v) = arg_f64(a, "conf") { p.conf = v; }
    if let Some(v) = arg_f64(a, "mu0") { p.mu0 = v; }
    if let Some(v) = arg_usize(a, "degree") { p.degree = v.clamp(1, 5); }
    if let Some(v) = arg_usize(a, "bins") { p.bins = v; }
    if let Some(v) = arg_usize(a, "window") { p.window = v.max(1); }
    if let Some(v) = arg_f64(a, "alpha") { p.alpha = v; }
    if let Some(v) = arg_usize(a, "lags") { p.lags = v.max(1); }
    if let Some(v) = arg_bool(a, "equal_var") { p.equal_var = v; }
    if let Some(s) = arg_str(a, "alt") {
        p.alt = match s.to_lowercase().as_str() { "less" | "<" => Alt::Less, "greater" | ">" => Alt::Greater, _ => Alt::TwoSided };
    }
    // Name the empty required slots so the model can fix its call.
    let missing: Vec<String> = kind.slots(&p).iter().filter(|s| !s.label.contains("optional"))
        .filter(|s| match s.which { 'a' => p.a.is_empty(), 'b' => p.b.is_empty(), 'c' => p.c.is_none(), 'd' => p.d.is_none(), _ => false })
        .map(|s| format!("'{}' = {}{}", s.which, s.label, if s.numeric { " (numeric)" } else { "" })).collect();
    if !missing.is_empty() {
        return Err(format!("{} needs column(s): {}. Columns in '{}': {}", kind.title(), missing.join(", "), ws.name,
            (0..ws.cols.len()).filter(|&c| ws.cols[c].used_len() > 0).map(|c| format!("{} ({})", ws.cols[c].name, if ws.cols[c].is_numeric() { "numeric" } else { "text" })).collect::<Vec<_>>().join(", ")));
    }
    let blocks = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| analysis::run(kind, ws, &p)))
        .map_err(|_| format!("{} failed unexpectedly on this data.", kind.title()))??;
    let id = *h.next_id;
    *h.next_id += 1;
    let mut entry = OutputEntry { id, title: kind.title().into(), subtitle: format!("Worksheet: {}", ws.name), blocks };
    apply_style(&mut entry, a)?;
    let graphs = entry.blocks.iter().filter(|b| matches!(b, Block::Plot(_))).count();
    let result = json!({"entry_id": id, "kind": kind_id(kind), "title": entry.title, "worksheet": ws.name, "graphs": graphs,
        "shown_in_session": true, "results": summarize_entry(&entry)});
    h.outputs.push(entry);
    Ok(result)
}

fn style_graph(h: &mut ToolHost, a: &Value) -> Result<Value, String> {
    let id = arg_usize(a, "entry_id");
    let e = match id {
        Some(id) => h.outputs.iter_mut().find(|e| e.id == id).ok_or(format!("No session entry #{id}."))?,
        None => h.outputs.iter_mut().rev().find(|e| e.blocks.iter().any(|b| matches!(b, Block::Plot(_)))).ok_or("There are no graphs in the session yet.")?,
    };
    let n = apply_style(e, a)?;
    Ok(json!({"entry_id": e.id, "title": e.title, "updated_graphs": n}))
}

// ------------------------------------------------------------------------------------------ schemas
pub const TOOL_NAMES: &[&str] = &["opentab_status", "opentab_list_analyses", "opentab_get_worksheet", "opentab_load_data",
    "opentab_edit_worksheet", "opentab_run_analysis", "opentab_style_graph"];

/// Tool definitions in Ollama / OpenAI function format.
pub fn tool_schemas() -> Vec<Value> {
    let schemes: Vec<&str> = COLOR_PRESETS.iter().map(|p| p.0).collect();
    let style_props = json!({
        "color_scheme": {"type": "string", "enum": schemes, "description": "Built-in graph colour palette."},
        "custom_colors": {"type": "array", "items": {"type": "string"}, "description": "Hex colours overriding series colours, e.g. ['#0054a6', '#e04e39']."},
        "font_family": {"type": "string", "enum": FONT_FAMILIES},
        "title": {"type": "string"}, "subtitle": {"type": "string"}, "xlabel": {"type": "string"}, "ylabel": {"type": "string"},
        "show_grid": {"type": "boolean"},
    });
    let mut run_props = json!({
        "kind": {"type": "string", "description": "Analysis or graph ID, e.g. 'Descriptive', 'TwoSampleT', 'OneWayAnova', 'Regression', 'IMR', 'XbarR', 'Capability', 'CapabilitySixpack', 'GageRR', 'Pareto', 'Scatter', 'Histogram', 'Boxplot'."},
        "sheet": {"type": "string", "description": "Worksheet name (defaults to the active worksheet)."},
        "a": {"description": "Primary column(s) by name, e.g. 'Diameter' or ['Diameter', 'Weight']."},
        "b": {"description": "Secondary / X / predictor / counts column(s) by name."},
        "c": {"type": "string", "description": "Grouping / factor / part column name."},
        "d": {"type": "string", "description": "Second factor / operator column name."},
        "variant": {"type": "integer", "description": "Graph variant index from opentab_list_analyses (e.g. Scatter 1 = With Groups)."},
        "lsl": {"type": "string", "description": "Lower specification limit (Capability)."},
        "usl": {"type": "string", "description": "Upper specification limit (Capability)."},
        "target": {"type": "string"}, "tolerance": {"type": "string"},
        "subgroup": {"type": "integer", "description": "Subgroup size (control charts, capability)."},
        "conf": {"type": "number", "description": "Confidence level in percent (default 95)."},
        "mu0": {"type": "number", "description": "Hypothesized mean / median."},
        "alt": {"type": "string", "enum": ["two", "less", "greater"]},
        "stacked": {"type": "boolean"}, "degree": {"type": "integer"},
    });
    run_props.as_object_mut().unwrap().extend(style_props.as_object().unwrap().clone());
    let mut style_tool_props = json!({"entry_id": {"type": "integer", "description": "Session entry to restyle (default: the latest result with a graph)."}});
    style_tool_props.as_object_mut().unwrap().extend(style_props.as_object().unwrap().clone());
    let f = |name: &str, desc: &str, props: Value, required: &[&str]| json!({"type": "function", "function": {"name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}});
    vec![
        f("opentab_status", "Get the worksheets (names, columns, types), the active worksheet and the session results.", json!({}), &[]),
        f("opentab_list_analyses", "List the statistical analyses, control charts and graphs with the column slots each needs.",
            json!({"search": {"type": "string", "description": "Keyword filter, e.g. 'pareto', 'capability', 'anova'."},
                   "category": {"type": "string", "description": "Category filter, e.g. 'Graph', 'Control Charts'."}}), &[]),
        f("opentab_get_worksheet", "Inspect a worksheet: columns, types, N / mean / stdev / min / max, and a slice of rows.",
            json!({"sheet": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "Rows to show (default 25, max 500)."}}), &[]),
        f("opentab_load_data", "Load data: source 'sample' (Manufacturing, Defects, Blood Pressure, Gage R&R), a CSV/TSV/Excel file path, inline columns, or csv_text.",
            json!({"source": {"type": "string"}, "sheet_name": {"type": "string"},
                   "columns": {"type": "object", "description": "Column name -> array of values, e.g. {'Defect': ['Dent', 'Scratch'], 'Count': [4, 9]}."},
                   "csv_text": {"type": "string"}, "replace_empty": {"type": "boolean"}}), &[]),
        f("opentab_edit_worksheet", "Change worksheet data: calculator formula into a column, sort, subset rows into a new worksheet, or rename a column.",
            json!({"operation": {"type": "string", "enum": ["formula", "sort", "subset", "rename"]}, "sheet": {"type": "string"},
                   "target_column": {"type": "string"}, "expression": {"type": "string", "description": "e.g. 'Weight / Hours' or 'zscore(Diameter)'."},
                   "by_column": {"type": "string"}, "descending": {"type": "boolean"},
                   "condition": {"type": "string", "description": "Row filter, e.g. 'Diameter > 10'."}, "sheet_name": {"type": "string"},
                   "column": {"type": "string"}, "new_name": {"type": "string"}}), &["operation"]),
        f("opentab_run_analysis", "Run an analysis or draw a graph. Results and graphs appear in the OpenTab Session window.", run_props, &["kind"]),
        f("opentab_style_graph", "Restyle graphs already in the Session: colours, font, title and axis labels.", style_tool_props, &[]),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    struct State { project: Project, sheet: usize, hist: History, outputs: Vec<OutputEntry>, next_id: usize }
    impl State {
        fn new() -> Self { State { project: Project::new_empty(), sheet: 0, hist: History::default(), outputs: vec![], next_id: 1 } }
        fn call(&mut self, name: &str, args: Value) -> Result<Value, String> {
            let mut h = ToolHost { project: &mut self.project, sheet: &mut self.sheet, hist: &mut self.hist, outputs: &mut self.outputs, next_id: &mut self.next_id };
            call(&mut h, name, &args)
        }
    }

    #[test]
    fn schemas_cover_every_tool() {
        let names: Vec<String> = tool_schemas().iter().map(|t| t["function"]["name"].as_str().unwrap().to_string()).collect();
        assert_eq!(names, TOOL_NAMES);
        let mut s = State::new();
        for n in TOOL_NAMES { assert!(!s.call(n, json!({})).unwrap_err_or_ok().contains("Unknown tool")); }
    }

    trait ErrOrOk { fn unwrap_err_or_ok(self) -> String; }
    impl ErrOrOk for Result<Value, String> { fn unwrap_err_or_ok(self) -> String { match self { Ok(v) => v.to_string(), Err(e) => e } } }

    #[test]
    fn load_sample_then_pareto_lands_in_session() {
        let mut s = State::new();
        let r = s.call("opentab_load_data", json!({"source": "sample"})).unwrap();
        assert_eq!(r["loaded_worksheets"].as_array().unwrap().len(), 4);
        assert_eq!(s.project.sheets.len(), 4, "the blank starting sheet is replaced");
        let r = s.call("opentab_run_analysis", json!({"kind": "pareto", "sheet": "Defects", "a": "Defect", "b": "Count", "color_scheme": "minitab"})).unwrap();
        assert_eq!(r["graphs"], 1);
        assert!(r["results"].as_str().unwrap().contains("Scratch"));
        assert_eq!(s.outputs.len(), 1);
        let Block::Plot(p) = s.outputs[0].blocks.iter().find(|b| matches!(b, Block::Plot(_))).unwrap() else { unreachable!() };
        assert_eq!(p.style.palette_name, "minitab");
        assert_eq!(s.sheet, 1, "the analysed sheet becomes active");
    }

    #[test]
    fn missing_columns_and_bad_names_give_helpful_errors() {
        let mut s = State::new();
        s.call("opentab_load_data", json!({"sheet_name": "abc", "columns": {"Defect": ["Dent", "Scratch", "Dent"]}})).unwrap();
        let e = s.call("opentab_run_analysis", json!({"kind": "Pareto"})).unwrap_err();
        assert!(e.contains("'a' = Defects / categories") && e.contains("Defect (text)"), "{e}");
        let e = s.call("opentab_run_analysis", json!({"kind": "Pareto", "sheet": "Defects"})).unwrap_err();
        assert!(e.contains("Available worksheets: 0: abc"), "{e}");
        let e = s.call("opentab_run_analysis", json!({"kind": "Paretoo", "a": "Defect"})).unwrap_err();
        assert!(e.contains("opentab_list_analyses"));
        let e = s.call("opentab_run_analysis", json!({"kind": "Pareto", "a": "Defects"})).unwrap_err();
        assert!(e.contains("Unknown column"));
        // C-tags and titles work too
        assert!(s.call("opentab_run_analysis", json!({"kind": "Pareto Chart", "a": "C1-T"})).is_ok());
    }

    #[test]
    fn status_worksheet_edit_and_style() {
        let mut s = State::new();
        s.call("opentab_load_data", json!({"source": "sample"})).unwrap();
        let st = s.call("opentab_status", json!({})).unwrap();
        assert_eq!(st["worksheets"][0]["columns"][2]["name"], "Diameter");
        let ws = s.call("opentab_get_worksheet", json!({"sheet": "Manufacturing", "limit": 3})).unwrap();
        assert_eq!(ws["rows"].as_array().unwrap().len(), 3);
        assert!(ws["columns"][2]["mean"].is_string());
        s.call("opentab_edit_worksheet", json!({"operation": "formula", "target_column": "Ratio", "expression": "Weight / Hours"})).unwrap();
        assert!(s.project.sheets[0].find("Ratio").is_some());
        let undo_depth = s.hist.undo.len();
        s.call("opentab_edit_worksheet", json!({"operation": "subset", "condition": "Diameter > 10"})).unwrap();
        assert_eq!(s.project.sheets.len(), 5);
        assert_eq!(s.hist.undo.len(), undo_depth + 1, "edits are undoable");
        let found = s.call("opentab_list_analyses", json!({"search": "capability"})).unwrap();
        assert!(found["count"].as_u64().unwrap() >= 2);
        s.call("opentab_run_analysis", json!({"kind": "Histogram", "sheet": "Manufacturing", "a": ["Diameter"]})).unwrap();
        let r = s.call("opentab_style_graph", json!({"color_scheme": "ocean", "title": "Diameters"})).unwrap();
        assert_eq!(r["updated_graphs"], 1);
        let e = s.call("opentab_style_graph", json!({"color_scheme": "neon"})).unwrap_err();
        assert!(e.contains("Unknown color_scheme"));
    }
}
