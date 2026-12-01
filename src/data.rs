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

/// Cell text Minitab treats as a missing value.
pub const MISSING_TOKENS: [&str; 6] = ["", "*", "na", "n/a", "nan", "null"];

pub fn is_missing_token(s: &str) -> bool {
    let t = s.trim().to_lowercase();
    MISSING_TOKENS.contains(&t.as_str())
}

/// Parse a cell as a finite number (thousands separators allowed); `*` and blanks are missing.
pub fn parse_number(s: &str) -> Option<f64> {
    let t = s.trim().replace(',', "");
    if t.is_empty() || t == "*" { return None; }
    t.parse::<f64>().ok().filter(|v| v.is_finite())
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
                if is_missing_token(t) { None } else { match parse_number(t) { Some(x) => Some(x), None => { bad += 1; None } } }
            }).collect();
            self.values = Values::Num(n);
        }
        bad
    }
    pub fn set_str(&mut self, r: usize, s: &str) {
        let t = s.trim();
        if let Values::Num(v) = &mut self.values {
            if r >= v.len() { v.resize(r + 1, None); }
            // Minitab convention: blank or '*' is a missing numeric value
            if t.is_empty() || t == "*" { v[r] = None; return; }
            if let Some(x) = parse_number(t) { v[r] = Some(x); return; }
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
        for _ in 0..ncols.max(1) { ws.add_col(); }
        ws
    }
    pub fn from_columns(name: &str, cols: Vec<(String, Values)>) -> Self {
        let rows = cols.iter().map(|(_, v)| match v { Values::Num(x) => x.len(), Values::Text(x) => x.len() }).max().unwrap_or(0);
        let mut ws = Worksheet { name: name.into(), cols: cols.into_iter().map(|(name, values)| Column { name, values }).collect(), rows: rows.max(30) + 10 };
        ws.ensure_non_empty();
        let r = ws.rows;
        for c in &mut ws.cols { c.resize(r); }
        ws
    }
    /// A worksheet always keeps at least one column.
    pub fn ensure_non_empty(&mut self) {
        if self.rows == 0 { self.rows = 1; }
        if self.cols.is_empty() { self.add_col(); }
    }
    /// Insert a new blank column at position `at` (clamped to the valid range).
    pub fn insert_col(&mut self, at: usize) {
        let i = self.add_col();
        let col = self.cols.remove(i);
        let at = at.min(self.cols.len());
        self.cols.insert(at, col);
    }
    /// Replace an existing column (by name) or append a new one.
    pub fn set_column(&mut self, name: &str, values: Values) {
        let name = match name.trim() { "" => format!("C{}", self.cols.len() + 1), t => t.to_string() };
        let len = match &values { Values::Num(x) => x.len(), Values::Text(x) => x.len() };
        if len + 3 > self.rows { self.ensure_rows(len + 20); }
        let rows = self.rows;
        let mut col = Column { name: name.clone(), values };
        col.resize(rows);
        match self.find(&name) { Some(i) => self.cols[i].values = col.values, None => self.cols.push(col) }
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
    pub fn ensure_rows(&mut self, n: usize) {
        if n > self.rows {
            self.rows = n;
            for c in &mut self.cols { c.resize(n); }
        }
    }
    pub fn delete_col(&mut self, c: usize) { if c < self.cols.len() { self.cols.remove(c); } self.ensure_non_empty(); }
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
        match self.cols.get(c).map(|c| &c.values) { Some(Values::Num(v)) => v.iter().flatten().copied().collect(), _ => vec![] }
    }
    /// Optional numeric values over the used row range.
    pub fn num_opt(&self, c: usize) -> Vec<Option<f64>> {
        let n = self.used_rows();
        match &self.cols[c].values {
            Values::Num(v) => v.iter().take(n).copied().collect(),
            Values::Text(v) => v.iter().take(n).map(|s| if is_missing_token(s) { None } else { parse_number(s) }).collect(),
        }
    }
    /// Category labels over the used row range (None where blank).
    pub fn cats(&self, c: usize) -> Vec<Option<String>> {
        let n = self.used_rows();
        (0..n).map(|r| if self.cols[c].is_blank(r) { None } else { Some(self.cols[c].display(r)) }).collect()
    }
    pub fn sort_by(&mut self, key: usize, desc: bool, others: &[usize]) {
        let n = self.used_rows();
        if n == 0 || key >= self.cols.len() { return; }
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
                Values::Text(v) => match (v[a].is_empty(), v[b].is_empty()) {
                    // blanks always sort last, like missing numbers
                    (true, true) => std::cmp::Ordering::Equal,
                    (true, false) => return std::cmp::Ordering::Greater,
                    (false, true) => return std::cmp::Ordering::Less,
                    _ => v[a].to_lowercase().cmp(&v[b].to_lowercase()),
                },
            };
            let missing = match &col.values { Values::Num(v) => v[a].is_none() || v[b].is_none(), _ => false };
            if desc && !missing { ord.reverse() } else { ord }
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

impl Worksheet {
    /// Minitab Data › Unstack: split a column into one column per subscript level. Returns the new column names.
    pub fn unstack_by(&mut self, val_col: usize, sub_col: usize, prefix: &str) -> Vec<String> {
        let n = self.used_rows();
        let subs = self.cats(sub_col);
        let vcol = self.cols[val_col].clone();
        let mut order: Vec<String> = vec![];
        let mut groups: Vec<(Vec<Option<f64>>, Vec<String>)> = vec![];
        for r in 0..n {
            let Some(g) = subs[r].clone() else { continue };
            let gi = match order.iter().position(|o| *o == g) { Some(i) => i, None => { order.push(g); groups.push((vec![], vec![])); order.len() - 1 } };
            match &vcol.values {
                Values::Num(v) => groups[gi].0.push(v.get(r).copied().flatten()),
                Values::Text(_) => groups[gi].1.push(vcol.display(r)),
            }
        }
        let base = match prefix.trim() { "" => vcol.name.clone(), p => p.to_string() };
        let mut created = vec![];
        for (g, (nums, texts)) in order.iter().zip(groups) {
            let name = format!("{base}_{g}");
            self.set_column(&name, if vcol.is_numeric() { Values::Num(nums) } else { Values::Text(texts) });
            created.push(name);
        }
        created
    }

    /// Transpose the selected columns (all when empty) into a new worksheet: rows become columns.
    pub fn transpose_sheet(&self, cols: &[usize], name: &str) -> Worksheet {
        let idx: Vec<usize> = if cols.is_empty() { (0..self.cols.len()).collect() } else { cols.to_vec() };
        let n = idx.iter().map(|&i| self.cols[i].used_len()).max().unwrap_or(0);
        let all_numeric = idx.iter().all(|&i| self.cols[i].is_numeric());
        let mut out = vec![("Variable".to_string(), Values::Text(idx.iter().map(|&i| self.cols[i].name.clone()).collect()))];
        for r in 0..n {
            let v = if all_numeric {
                Values::Num(idx.iter().map(|&i| match &self.cols[i].values { Values::Num(v) => v.get(r).copied().flatten(), _ => None }).collect())
            } else { Values::Text(idx.iter().map(|&i| self.cols[i].display(r)).collect()) };
            out.push((format!("Row_{}", r + 1), v));
        }
        Worksheet::from_columns(name, out)
    }

    /// New worksheet keeping only the rows where `mask[r]` is true.
    pub fn subset_sheet(&self, mask: &[bool], name: &str) -> Worksheet {
        let n = mask.len().min(self.rows);
        let keep: Vec<usize> = (0..n).filter(|&r| mask[r]).collect();
        let cols = self.cols.iter().map(|c| {
            let v = match &c.values {
                Values::Num(v) => Values::Num(keep.iter().map(|&r| v.get(r).copied().flatten()).collect()),
                Values::Text(v) => Values::Text(keep.iter().map(|&r| v.get(r).cloned().unwrap_or_default()).collect()),
            };
            (c.name.clone(), v)
        }).collect();
        Worksheet::from_columns(name, cols)
    }
}

/// Minitab-style 2^k full factorial design (2–7 factors) with replicates, center points and optional randomization.
pub fn make_factorial_2level(factors: &[(String, f64, f64)], replicates: usize, center_pts: usize, randomize: bool, seed: u64, name: &str) -> Result<Worksheet, String> {
    let k = factors.len();
    if !(2..=7).contains(&k) { return Err("2-level factorial design supports 2 to 7 factors.".into()); }
    let mut rows: Vec<(f64, f64, f64, Vec<f64>)> = vec![];
    let mut std = 1.0;
    for _ in 0..replicates.max(1) {
        for mask in 0..(1usize << k) {
            let vals = factors.iter().enumerate().map(|(j, (_, lo, hi))| if mask & (1 << j) != 0 { *hi } else { *lo }).collect();
            rows.push((std, 1.0, 1.0, vals));
            std += 1.0;
        }
    }
    for _ in 0..center_pts {
        rows.push((std, 0.0, 1.0, factors.iter().map(|(_, lo, hi)| 0.5 * (lo + hi)).collect()));
        std += 1.0;
    }
    let mut order: Vec<usize> = (0..rows.len()).collect();
    if randomize {
        let mut rng = crate::rng::Rng::new(seed);
        for i in (1..order.len()).rev() { let j = (rng.uniform() * (i + 1) as f64) as usize; order.swap(i, j.min(i)); }
    }
    let col = |f: &dyn Fn(&(f64, f64, f64, Vec<f64>)) -> f64| Values::Num(order.iter().map(|&i| Some(f(&rows[i]))).collect());
    let mut cols = vec![
        ("StdOrder".to_string(), col(&|r| r.0)),
        ("RunOrder".to_string(), Values::Num((1..=order.len()).map(|i| Some(i as f64)).collect())),
        ("CenterPt".to_string(), col(&|r| r.1)),
        ("Blocks".to_string(), col(&|r| r.2)),
    ];
    for (j, (fname, _, _)) in factors.iter().enumerate() { cols.push((fname.clone(), col(&|r| r.3[j]))); }
    cols.push(("Response".to_string(), Values::Num(vec![None; order.len()])));
    Ok(Worksheet::from_columns(name, cols))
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
        let nm = header.get(c).map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).unwrap_or(format!("C{}", c + 1));
        cols.push((nm, infer_column(cells)));
    }
    Ok(Worksheet::from_columns(name, cols))
}

/// Numeric when every non-missing cell parses as a number ('*', NA, NaN stay missing); otherwise text.
fn infer_column(cells: Vec<String>) -> Values {
    let present: Vec<&String> = cells.iter().filter(|s| !is_missing_token(s)).collect();
    if !present.is_empty() && present.iter().all(|s| parse_number(s).is_some()) {
        Values::Num(cells.iter().map(|s| if is_missing_token(s) { None } else { parse_number(s) }).collect())
    } else { Values::Text(cells) }
}

/// Import every non-empty sheet of an Excel workbook (.xlsx / .xls / .ods). First row is the header.
pub fn parse_excel(path: &std::path::Path) -> Result<Vec<Worksheet>, String> {
    use calamine::{open_workbook_auto, Data, Reader};
    let mut wb = open_workbook_auto(path).map_err(|e| e.to_string())?;
    let mut out = vec![];
    for name in wb.sheet_names().to_vec() {
        let range = wb.worksheet_range(&name).map_err(|e| e.to_string())?;
        let mut rows: Vec<Vec<String>> = range.rows().map(|r| r.iter().map(|d| match d {
            Data::Empty => String::new(),
            Data::Float(f) => fmt_cell(*f),
            Data::Int(i) => i.to_string(),
            other => other.to_string(),
        }).collect()).filter(|r: &Vec<String>| r.iter().any(|c| !c.trim().is_empty())).collect();
        if rows.is_empty() { continue; }
        let header = rows.remove(0);
        let ncol = header.len().max(rows.iter().map(|r| r.len()).max().unwrap_or(0));
        let cols = (0..ncol).map(|c| {
            let nm = header.get(c).map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).unwrap_or(format!("C{}", c + 1));
            (nm, infer_column(rows.iter().map(|r| r.get(c).cloned().unwrap_or_default()).collect()))
        }).collect();
        out.push(Worksheet::from_columns(&name, cols));
    }
    if out.is_empty() { return Err("Excel workbook contains no data rows.".into()); }
    Ok(out)
}

fn fmt_cell(f: f64) -> String { if f.fract() == 0.0 && f.abs() < 1e15 { format!("{}", f as i64) } else { f.to_string() } }

/// Export a worksheet to an Excel (.xlsx) workbook.
pub fn to_excel(ws: &Worksheet, path: &std::path::Path) -> Result<(), String> {
    let mut wb = rust_xlsxwriter::Workbook::new();
    let sh = wb.add_worksheet();
    let title: String = ws.name.chars().filter(|c| !"[]:*?/\\".contains(*c)).take(31).collect();
    sh.set_name(if title.trim().is_empty() { "Worksheet" } else { title.as_str() }).map_err(|e| e.to_string())?;
    for (c, col) in ws.cols.iter().enumerate() { sh.write_string(0, c as u16, &col.name).map_err(|e| e.to_string())?; }
    for r in 0..ws.used_rows() {
        for (c, col) in ws.cols.iter().enumerate() {
            match &col.values {
                Values::Num(v) => if let Some(x) = v.get(r).copied().flatten() { sh.write_number(r as u32 + 1, c as u16, x).map_err(|e| e.to_string())?; },
                Values::Text(v) => if let Some(t) = v.get(r).filter(|t| !t.is_empty()) { sh.write_string(r as u32 + 1, c as u16, t).map_err(|e| e.to_string())?; },
            }
        }
    }
    wb.save(path).map_err(|e| e.to_string())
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
    // Gage R&R (crossed MSA) demo: 10 parts × 3 operators × 2 trials = 60 measurements
    let part_true = [10.00, 10.42, 9.75, 10.18, 9.60, 10.55, 9.88, 10.31, 10.09, 9.94];
    let ops = ["Op A", "Op B", "Op C"];
    let op_bias = [0.0, 0.02, -0.015];
    let mut msa = crate::rng::Rng::new(77);
    let (mut pc, mut oc, mut mc) = (vec![], vec![], vec![]);
    for _rep in 0..2 {
        for (oi, op) in ops.iter().enumerate() {
            for (pi, pt) in part_true.iter().enumerate() {
                pc.push(format!("Part {:02}", pi + 1));
                oc.push(op.to_string());
                mc.push(Some(((pt + op_bias[oi] + 0.028 * msa.normal()) * 1e4).round() / 1e4));
            }
        }
    }
    let gage = Worksheet::from_columns("Gage R&R (MSA)", vec![
        ("Part".into(), Values::Text(pc)), ("Operator".into(), Values::Text(oc)), ("Measurement".into(), Values::Num(mc)),
    ]);
    vec![manuf, defect_ws, bp, gage]
}
