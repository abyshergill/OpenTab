use serde::{Deserialize, Serialize};

#[derive(Clone, Serialize, Deserialize, PartialEq)]
pub enum Values {
    Num(Vec<Option<f64>>),
    Text(Vec<String>),
}

#[derive(Clone, Serialize, Deserialize, PartialEq)]
pub struct Column {
    pub name: String,
    pub values: Values,
}

#[derive(Clone, Serialize, Deserialize, PartialEq)]
pub struct Worksheet {
    pub name: String,
    pub cols: Vec<Column>,
    pub rows: usize,
}

#[derive(Clone, Serialize, Deserialize, Default)]
pub struct Project {
    pub sheets: Vec<Worksheet>,
}

/// Format a number compactly (up to 6 significant digits, no trailing zeros).
pub fn fmt_num(x: f64) -> String {
    if x.is_nan() { return "*".into(); }
    if x.is_infinite() { return if x > 0.0 { "∞".into() } else { "-∞".into() }; }
    if x == 0.0 { return "0".into(); }
    let a = x.abs();
    if !(1e-4..1e9).contains(&a) {
        return format!("{:.5e}", x);
    }
    let digits = (5 - a.log10().floor() as i32).clamp(0, 12) as usize;
    let s = format!("{:.*}", digits, x);
    if s.contains('.') { s.trim_end_matches('0').trim_end_matches('.').to_string() } else { s }
}

impl Column {
    pub fn is_numeric(&self) -> bool { matches!(self.values, Values::Num(_)) }
    pub fn len(&self) -> usize {
        match &self.values { Values::Num(v) => v.len(), Values::Text(v) => v.len() }
    }
    pub fn display(&self, r: usize) -> String {
        match &self.values {
            Values::Num(v) => v.get(r).copied().flatten().map(fmt_num).unwrap_or_default(),
            Values::Text(v) => v.get(r).cloned().unwrap_or_default(),
        }
    }
    pub fn is_blank(&self, r: usize) -> bool {
        match &self.values {
            Values::Num(v) => v.get(r).copied().flatten().is_none(),
            Values::Text(v) => v.get(r).map(|s| s.is_empty()).unwrap_or(true),
        }
    }
    pub fn resize(&mut self, n: usize) {
        match &mut self.values {
            Values::Num(v) => v.resize(n, None),
            Values::Text(v) => v.resize(n, String::new()),
        }
    }
    pub fn used_len(&self) -> usize {
        (0..self.len()).rev().find(|&r| !self.is_blank(r)).map(|r| r + 1).unwrap_or(0)
    }
    pub fn to_text(&mut self) {
        if let Values::Num(v) = &self.values {
            let t = v.iter().map(|x| x.map(fmt_num).unwrap_or_default()).collect();
            self.values = Values::Text(t);
        }
    }
    /// Convert to numeric; unparseable cells become missing. Returns count of failures.
    pub fn to_numeric(&mut self) -> usize {
        let mut bad = 0;
        if let Values::Text(v) = &self.values {
            let n = v.iter().map(|s| {
                let t = s.trim();
                if t.is_empty() { None } else { match t.parse::<f64>() { Ok(x) => Some(x), Err(_) => { bad += 1; None } } }
            }).collect();
            self.values = Values::Num(n);
        }
        bad
    }
    pub fn set_str(&mut self, r: usize, s: &str) {
        let t = s.trim();
        if let Values::Num(v) = &mut self.values {
            if r >= v.len() { v.resize(r + 1, None); }
            if t.is_empty() { v[r] = None; return; }
            if let Ok(x) = t.replace(',', "").parse::<f64>() { v[r] = Some(x); return; }
            self.to_text();
        }
        if let Values::Text(v) = &mut self.values {
            if r >= v.len() { v.resize(r + 1, String::new()); }
            v[r] = s.to_string();
        }
    }
    pub fn clear(&mut self, r: usize) { self.set_str(r, ""); }
}

impl Worksheet {
    pub fn new(name: &str, ncols: usize, rows: usize) -> Self {
        let mut ws = Worksheet { name: name.into(), cols: vec![], rows };
        for _ in 0..ncols { ws.add_col(); }
        ws
    }
    pub fn from_columns(name: &str, cols: Vec<(String, Values)>) -> Self {
        let rows = cols.iter().map(|(_, v)| match v { Values::Num(x) => x.len(), Values::Text(x) => x.len() }).max().unwrap_or(0);
        let mut ws = Worksheet { name: name.into(), cols: cols.into_iter().map(|(name, values)| Column { name, values }).collect(), rows: rows.max(30) + 10 };
        let r = ws.rows;
        for c in &mut ws.cols { c.resize(r); }
        ws
    }
    pub fn used_rows(&self) -> usize { self.cols.iter().map(|c| c.used_len()).max().unwrap_or(0) }
    pub fn add_col(&mut self) -> usize {
        let mut i = self.cols.len() + 1;
        let name = loop {
            let n = format!("C{i}");
            if !self.cols.iter().any(|c| c.name == n) { break n; }
            i += 1;
        };
        self.cols.push(Column { name, values: Values::Num(vec![None; self.rows]) });
        self.cols.len() - 1
    }
    pub fn add_named(&mut self, name: &str, values: Values) -> usize {
        let mut v = values;
        let want = self.rows.max(match &v { Values::Num(x) => x.len(), Values::Text(x) => x.len() } + 5);
        if want > self.rows { self.ensure_rows(want); }
        let rows = self.rows;
        let mut col = Column { name: name.into(), values: std::mem::replace(&mut v, Values::Num(vec![])) };
        col.resize(rows);
        self.cols.push(col);
        self.cols.len() - 1
    }
    pub fn ensure_rows(&mut self, n: usize) {
        if n > self.rows {
            self.rows = n;
            for c in &mut self.cols { c.resize(n); }
        }
    }
    pub fn delete_col(&mut self, c: usize) { if c < self.cols.len() { self.cols.remove(c); } }
    pub fn delete_row(&mut self, r: usize) {
        for c in &mut self.cols {
            match &mut c.values { Values::Num(v) => { if r < v.len() { v.remove(r); v.push(None); } } Values::Text(v) => { if r < v.len() { v.remove(r); v.push(String::new()); } } }
        }
    }
    pub fn insert_row(&mut self, r: usize) {
        self.rows += 1;
        for c in &mut self.cols {
            match &mut c.values { Values::Num(v) => v.insert(r.min(v.len()), None), Values::Text(v) => v.insert(r.min(v.len()), String::new()) }
        }
    }
    pub fn find(&self, name: &str) -> Option<usize> {
        let t = name.trim();
        if let Some(i) = self.cols.iter().position(|c| c.name.eq_ignore_ascii_case(t)) { return Some(i); }
        None
    }
    pub fn col_label(&self, c: usize) -> String {
        self.cols.get(c).map(|x| x.name.clone()).unwrap_or_default()
    }
    /// Non-missing numeric values of a column.
    pub fn nums(&self, c: usize) -> Vec<f64> {
        match &self.cols[c].values { Values::Num(v) => v.iter().flatten().copied().collect(), Values::Text(_) => vec![] }
    }
    /// Optional numeric values over the used row range.
    pub fn num_opt(&self, c: usize) -> Vec<Option<f64>> {
        let n = self.used_rows();
        match &self.cols[c].values {
            Values::Num(v) => v.iter().take(n).copied().collect(),
            Values::Text(v) => v.iter().take(n).map(|s| s.trim().parse::<f64>().ok()).collect(),
        }
    }
    /// Category labels over the used row range (None where blank).
    pub fn cats(&self, c: usize) -> Vec<Option<String>> {
        let n = self.used_rows();
        (0..n).map(|r| if self.cols[c].is_blank(r) { None } else { Some(self.cols[c].display(r)) }).collect()
    }
    pub fn sort_by(&mut self, key: usize, desc: bool, others: &[usize]) {
        let n = self.used_rows();
        let mut idx: Vec<usize> = (0..n).collect();
        let col = &self.cols[key];
        idx.sort_by(|&a, &b| {
            let ord = match &col.values {
                Values::Num(v) => match (v[a], v[b]) {
                    (Some(x), Some(y)) => x.partial_cmp(&y).unwrap_or(std::cmp::Ordering::Equal),
                    (None, None) => std::cmp::Ordering::Equal,
                    (None, _) => std::cmp::Ordering::Greater,
                    (_, None) => std::cmp::Ordering::Less,
                },
                Values::Text(v) => v[a].to_lowercase().cmp(&v[b].to_lowercase()),
            };
            if desc { ord.reverse() } else { ord }
        });
        let targets: Vec<usize> = if others.is_empty() { (0..self.cols.len()).collect() } else { let mut t = others.to_vec(); if !t.contains(&key) { t.push(key); } t };
        for c in targets {
            match &mut self.cols[c].values {
                Values::Num(v) => { let old = v.clone(); for (i, &j) in idx.iter().enumerate() { v[i] = old[j]; } }
                Values::Text(v) => { let old = v.clone(); for (i, &j) in idx.iter().enumerate() { v[i] = old[j].clone(); } }
            }
        }
    }
}

impl Project {
    pub fn new_empty() -> Self {
        Project { sheets: vec![Worksheet::new("Worksheet 1", 8, 60)] }
    }
}

/// Parse CSV/TSV text into a worksheet. First row is the header.
pub fn parse_delimited(text: &str, name: &str, delim: u8) -> Result<Worksheet, String> {
    let mut rdr = csv::ReaderBuilder::new().delimiter(delim).has_headers(false).flexible(true).from_reader(text.as_bytes());
    let mut rows: Vec<Vec<String>> = vec![];
    for rec in rdr.records() {
        let rec = rec.map_err(|e| e.to_string())?;
        rows.push(rec.iter().map(|s| s.to_string()).collect());
    }
    if rows.is_empty() { return Err("File is empty".into()); }
    let header = rows.remove(0);
    let ncol = header.len().max(rows.iter().map(|r| r.len()).max().unwrap_or(0));
    let mut cols = vec![];
    for c in 0..ncol {
        let cells: Vec<String> = rows.iter().map(|r| r.get(c).cloned().unwrap_or_default()).collect();
        let numeric = cells.iter().all(|s| s.trim().is_empty() || s.trim().replace(',', "").parse::<f64>().is_ok())
            && cells.iter().any(|s| !s.trim().is_empty());
        let nm = header.get(c).map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).unwrap_or(format!("C{}", c + 1));
        let values = if numeric {
            Values::Num(cells.iter().map(|s| { let t = s.trim().replace(',', ""); if t.is_empty() { None } else { t.parse().ok() } }).collect())
        } else { Values::Text(cells) };
        cols.push((nm, values));
    }
    Ok(Worksheet::from_columns(name, cols))
}

pub fn to_csv(ws: &Worksheet) -> String {
    let n = ws.used_rows();
    let mut w = csv::Writer::from_writer(vec![]);
    let _ = w.write_record(ws.cols.iter().map(|c| c.name.as_str()));
    for r in 0..n {
        let _ = w.write_record(ws.cols.iter().map(|c| c.display(r)));
    }
    String::from_utf8(w.into_inner().unwrap_or_default()).unwrap_or_default()
}

pub fn sample_data() -> Vec<Worksheet> {
    let mut rng = crate::rng::Rng::new(2024);
    let n = 60;
    let groups = ["Machine A", "Machine B", "Machine C"];
    let mut grp = vec![]; let mut diam = vec![]; let mut hrs = vec![]; let mut weight = vec![]; let mut batch = vec![];
    for i in 0..n {
        let g = i % 3;
        grp.push(groups[g].to_string());
        batch.push(Some((i / 5 + 1) as f64));
        let d = 10.0 + [0.0, 0.08, -0.05][g] + 0.15 * rng.normal();
        diam.push(Some((d * 1000.0).round() / 1000.0));
        let h = 20.0 + i as f64 * 0.8 + 4.0 * rng.normal();
        hrs.push(Some((h * 10.0).round() / 10.0));
        weight.push(Some(((45.0 + 1.6 * h + 5.0 * rng.normal()) * 10.0).round() / 10.0));
    }
    let manuf = Worksheet::from_columns("Manufacturing", vec![
        ("Machine".into(), Values::Text(grp)),
        ("Batch".into(), Values::Num(batch)),
        ("Diameter".into(), Values::Num(diam)),
        ("Hours".into(), Values::Num(hrs)),
        ("Weight".into(), Values::Num(weight)),
    ]);
    let defects = [("Scratch", 42.0), ("Dent", 27.0), ("Crack", 14.0), ("Discolor", 9.0), ("Misprint", 5.0), ("Other", 3.0)];
    let defect_ws = Worksheet::from_columns("Defects", vec![
        ("Defect".into(), Values::Text(defects.iter().map(|d| d.0.to_string()).collect())),
        ("Count".into(), Values::Num(defects.iter().map(|d| Some(d.1)).collect())),
    ]);
    let before: Vec<Option<f64>> = (0..20).map(|_| Some((120.0 + 10.0 * rng.normal()).round())).collect();
    let after: Vec<Option<f64>> = before.iter().map(|b| Some((b.unwrap() - 6.0 + 5.0 * rng.normal()).round())).collect();
    let bp = Worksheet::from_columns("Blood Pressure", vec![
        ("Before".into(), Values::Num(before)), ("After".into(), Values::Num(after)),
    ]);
    vec![manuf, defect_ws, bp]
}
