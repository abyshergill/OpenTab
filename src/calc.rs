//! Column calculator: a vectorised Minitab-style expression language.
//!   examples:  Weight / Hours^2     ln('My Col') + 3     if(Diameter > 10, 1, 0)
//!              if(Machine = "Machine A", 1, 0)     Diameter > 9.9 and Diameter < 10.1
use crate::data::Worksheet;
use crate::stats::basic;

/// Function buttons offered by the Calculator tool.
pub const FUNCTIONS: &[&str] = &[
    "sqrt", "ln", "log", "exp", "abs", "round", "sin", "cos", "tan", "floor", "ceil", "mean", "sd", "median", "iqr", "sum", "min", "max",
    "count", "if", "cumsum", "lag", "diff", "rank", "zscore", "pnorm", "qnorm", "row()",
];

#[derive(Clone, Debug)]
pub enum Val {
    S(f64),
    V(Vec<f64>),
    /// A text literal ("Machine A").
    Str(String),
    /// A text column.
    T(Vec<String>),
}

#[derive(Debug, Clone, PartialEq)]
enum Tok { Num(f64), Id(String), Str(String), Op(&'static str), Logic(&'static str), LP, RP, Comma }

fn tok_str(t: &Tok) -> String {
    match t {
        Tok::Num(v) => format!("number {v}"), Tok::Id(v) => format!("“{v}”"), Tok::Str(v) => format!("\"{v}\""),
        Tok::Op(v) | Tok::Logic(v) => format!("“{v}”"), Tok::LP => "“(”".into(), Tok::RP => "“)”".into(), Tok::Comma => "“,”".into(),
    }
}

fn lex(src: &str) -> Result<Vec<Tok>, String> {
    let cs: Vec<char> = src.chars().collect();
    let mut i = 0;
    let mut out = vec![];
    while i < cs.len() {
        let c = cs[i];
        if c.is_whitespace() { i += 1; continue; }
        if c.is_ascii_digit() || (c == '.' && i + 1 < cs.len() && cs[i + 1].is_ascii_digit()) {
            let st = i;
            while i < cs.len() && (cs[i].is_ascii_digit() || cs[i] == '.') { i += 1; }
            if i < cs.len() && (cs[i] == 'e' || cs[i] == 'E') && i + 1 < cs.len() && (cs[i + 1].is_ascii_digit() || cs[i + 1] == '-' || cs[i + 1] == '+') {
                i += 2;
                while i < cs.len() && cs[i].is_ascii_digit() { i += 1; }
            }
            let t: String = cs[st..i].iter().collect();
            out.push(Tok::Num(t.parse().map_err(|_| format!("Bad number “{t}”"))?));
            continue;
        }
        if c.is_alphabetic() || c == '_' {
            let st = i;
            while i < cs.len() && (cs[i].is_alphanumeric() || cs[i] == '_' || cs[i] == '.') { i += 1; }
            let w: String = cs[st..i].iter().collect();
            match w.to_lowercase().as_str() {
                "and" => out.push(Tok::Logic("and")),
                "or" => out.push(Tok::Logic("or")),
                _ => out.push(Tok::Id(w)),
            }
            continue;
        }
        if c == '\'' || c == '"' {
            let q = c; i += 1; let st = i;
            while i < cs.len() && cs[i] != q { i += 1; }
            if i >= cs.len() { return Err("Unterminated quoted string or column name".into()); }
            let t: String = cs[st..i].iter().collect();
            out.push(if q == '"' { Tok::Str(t) } else { Tok::Id(t) });
            i += 1;
            continue;
        }
        let two: String = cs[i..(i + 2).min(cs.len())].iter().collect();
        let op: Option<&'static str> = match two.as_str() { "<=" => Some("<="), ">=" => Some(">="), "==" => Some("=="), "!=" => Some("!="), "<>" => Some("!="), _ => None };
        if let Some(o) = op { out.push(Tok::Op(o)); i += 2; continue; }
        if two == "&&" || two == "||" { out.push(Tok::Logic(if two == "&&" { "and" } else { "or" })); i += 2; continue; }
        out.push(match c {
            '&' => Tok::Logic("and"), '|' => Tok::Logic("or"),
            '+' => Tok::Op("+"), '-' => Tok::Op("-"), '*' => Tok::Op("*"), '/' => Tok::Op("/"), '^' => Tok::Op("^"),
            '<' => Tok::Op("<"), '>' => Tok::Op(">"), '=' => Tok::Op("=="),
            '(' => Tok::LP, ')' => Tok::RP, ',' => Tok::Comma,
            _ => return Err(format!("Unexpected character “{c}”")),
        });
        i += 1;
    }
    Ok(out)
}

struct Parser<'a> { t: Vec<Tok>, i: usize, ws: &'a Worksheet, n: usize }

fn num(v: Val) -> Result<Val, String> {
    match v { Val::Str(_) | Val::T(_) => Err("Cannot perform arithmetic on a text column or string".into()), x => Ok(x) }
}
fn zip(a: &Val, b: &Val, f: impl Fn(f64, f64) -> f64) -> Val {
    match (a, b) {
        (Val::S(x), Val::S(y)) => Val::S(f(*x, *y)),
        (Val::S(x), Val::V(v)) => Val::V(v.iter().map(|y| f(*x, *y)).collect()),
        (Val::V(v), Val::S(y)) => Val::V(v.iter().map(|x| f(*x, *y)).collect()),
        (Val::V(u), Val::V(v)) => Val::V(u.iter().zip(v).map(|(x, y)| f(*x, *y)).collect()),
        _ => Val::S(f64::NAN),
    }
}
fn map(a: &Val, f: impl Fn(f64) -> f64) -> Val {
    match a { Val::S(x) => Val::S(f(*x)), Val::V(v) => Val::V(v.iter().map(|x| f(*x)).collect()), _ => Val::S(f64::NAN) }
}
/// Map that leaves missing (NaN) values missing.
fn map_nan(a: &Val, f: impl Fn(f64) -> f64) -> Val { map(a, |x| if x.is_finite() { f(x) } else { f64::NAN }) }
fn clean(a: &Val) -> Vec<f64> {
    match a { Val::S(x) => if x.is_nan() { vec![] } else { vec![*x] }, Val::V(v) => v.iter().cloned().filter(|x| !x.is_nan()).collect(), _ => vec![] }
}
fn truthy(x: f64) -> bool { x.is_finite() && x != 0.0 }

impl<'a> Parser<'a> {
    fn peek(&self) -> Option<&Tok> { self.t.get(self.i) }
    fn next(&mut self) -> Option<Tok> { let t = self.t.get(self.i).cloned(); self.i += 1; t }

    fn expr(&mut self) -> Result<Val, String> {
        let mut l = self.cmp_expr()?;
        while let Some(Tok::Logic(op)) = self.peek().cloned() {
            self.next();
            let r = num(self.cmp_expr()?)?;
            l = zip(&num(l)?, &r, |a, b| { let (a, b) = (truthy(a), truthy(b)); (if op == "and" { a && b } else { a || b }) as i32 as f64 });
        }
        Ok(l)
    }
    fn texts(&self, v: &Val) -> Vec<String> {
        match v {
            Val::Str(s) => vec![s.clone(); self.n],
            Val::T(t) => { let mut t = t.clone(); t.resize(self.n, String::new()); t }
            Val::S(x) => vec![crate::data::fmt_num(*x); self.n],
            Val::V(v) => v.iter().map(|x| if x.is_nan() { String::new() } else { crate::data::fmt_num(*x) }).collect(),
        }
    }
    fn cmp_expr(&mut self) -> Result<Val, String> {
        let l = self.add()?;
        if let Some(Tok::Op(o)) = self.peek().cloned() {
            if ["<", ">", "<=", ">=", "==", "!="].contains(&o) {
                self.next();
                let r = self.add()?;
                if matches!(l, Val::Str(_) | Val::T(_)) || matches!(r, Val::Str(_) | Val::T(_)) {
                    if o != "==" && o != "!=" { return Err("Text comparisons only support '=' and '!='".into()); }
                    let (a, b) = (self.texts(&l), self.texts(&r));
                    return Ok(Val::V(a.iter().zip(&b).map(|(x, y)| ((x.trim() == y.trim()) == (o == "==")) as i32 as f64).collect()));
                }
                return Ok(zip(&l, &r, |a, b| {
                    if a.is_nan() || b.is_nan() { return f64::NAN; }
                    (match o { "<" => a < b, ">" => a > b, "<=" => a <= b, ">=" => a >= b, "==" => (a - b).abs() < 1e-12, _ => (a - b).abs() >= 1e-12 }) as i32 as f64
                }));
            }
        }
        Ok(l)
    }
    fn add(&mut self) -> Result<Val, String> {
        let mut l = self.mul()?;
        while let Some(Tok::Op(o)) = self.peek().cloned() {
            if o == "+" || o == "-" { self.next(); let r = num(self.mul()?)?; l = zip(&num(l)?, &r, if o == "+" { |a, b| a + b } else { |a, b| a - b }); } else { break; }
        }
        Ok(l)
    }
    fn mul(&mut self) -> Result<Val, String> {
        let mut l = self.unary()?;
        while let Some(Tok::Op(o)) = self.peek().cloned() {
            if o == "*" || o == "/" { self.next(); let r = num(self.unary()?)?; l = zip(&num(l)?, &r, if o == "*" { |a, b| a * b } else { |a, b| a / b }); } else { break; }
        }
        Ok(l)
    }
    fn unary(&mut self) -> Result<Val, String> {
        if let Some(Tok::Op("-")) = self.peek() { self.next(); let v = num(self.unary()?)?; return Ok(map(&v, |x| -x)); }
        if let Some(Tok::Op("+")) = self.peek() { self.next(); return num(self.unary()?); }
        self.pow()
    }
    fn pow(&mut self) -> Result<Val, String> {
        let b = self.atom()?;
        if let Some(Tok::Op("^")) = self.peek() { self.next(); let e = num(self.unary()?)?; return Ok(zip(&num(b)?, &e, f64::powf)); }
        Ok(b)
    }
    fn args(&mut self) -> Result<Vec<Val>, String> {
        let mut a = vec![];
        if let Some(Tok::RP) = self.peek() { self.next(); return Ok(a); }
        loop {
            a.push(self.expr()?);
            match self.next() { Some(Tok::Comma) => continue, Some(Tok::RP) => break, _ => return Err("Expected “,” or “)” in function call".into()) }
        }
        Ok(a)
    }
    fn col_value(&self, c: usize) -> Val {
        if !self.ws.cols[c].is_numeric() {
            return Val::T((0..self.n).map(|r| self.ws.cols[c].display(r)).collect());
        }
        let mut v = self.ws.num_opt(c).into_iter().map(|x| x.unwrap_or(f64::NAN)).collect::<Vec<_>>();
        v.resize(self.n, f64::NAN);
        Val::V(v)
    }
    fn atom(&mut self) -> Result<Val, String> {
        match self.next() {
            Some(Tok::Num(x)) => Ok(Val::S(x)),
            Some(Tok::Str(s)) => {
                // a double-quoted column name, unless it is the literal side of a text comparison
                let is_cmp = matches!(self.peek(), Some(Tok::Op("==")) | Some(Tok::Op("!=")));
                match self.ws.find(&s) { Some(c) if !is_cmp => Ok(self.col_value(c)), _ => Ok(Val::Str(s)) }
            }
            Some(Tok::LP) => { let v = self.expr()?; match self.next() { Some(Tok::RP) => Ok(v), _ => Err("Missing closing parenthesis".into()) } }
            Some(Tok::Id(name)) => {
                if let Some(Tok::LP) = self.peek() {
                    self.next();
                    let a = self.args()?;
                    return self.call(&name.to_lowercase(), a);
                }
                match name.to_lowercase().as_str() { "pi" => return Ok(Val::S(std::f64::consts::PI)), "e" if self.ws.find("e").is_none() => return Ok(Val::S(std::f64::consts::E)), _ => {} }
                let c = self.ws.find(&name).or_else(|| {
                    // allow C3 style references
                    let l = name.to_lowercase();
                    l.strip_prefix('c').and_then(|r| r.parse::<usize>().ok()).and_then(|k| if k >= 1 && k <= self.ws.cols.len() { Some(k - 1) } else { None })
                }).ok_or_else(|| format!("Unknown column or function “{name}”"))?;
                Ok(self.col_value(c))
            }
            Some(t) => Err(format!("Unexpected {}", tok_str(&t))),
            None => Err("Unexpected end of expression".into()),
        }
    }
    fn call(&mut self, f: &str, a: Vec<Val>) -> Result<Val, String> {
        let one = |a: &Vec<Val>| -> Result<Val, String> { if a.len() == 1 { num(a[0].clone()) } else { Err(format!("{f}() takes 1 argument")) } };
        let agg = |a: &Vec<Val>, g: fn(&[f64]) -> f64| -> Result<Val, String> { let c = clean(&one(a)?); Ok(Val::S(if c.is_empty() { f64::NAN } else { g(&c) })) };
        let arg_k = |a: &Vec<Val>| match a.get(1) { Some(Val::S(k)) if *k >= 0.0 => *k as usize, Some(Val::S(_)) => usize::MAX, _ => 1 };
        Ok(match f {
            "sqrt" => map(&one(&a)?, f64::sqrt), "abs" => map(&one(&a)?, f64::abs), "ln" => map(&one(&a)?, f64::ln), "log" | "log10" => map(&one(&a)?, f64::log10),
            "exp" => map(&one(&a)?, f64::exp), "sin" => map(&one(&a)?, f64::sin), "cos" => map(&one(&a)?, f64::cos), "tan" => map(&one(&a)?, f64::tan),
            "floor" => map(&one(&a)?, f64::floor), "ceil" => map(&one(&a)?, f64::ceil), "sign" => map(&one(&a)?, f64::signum), "square" | "sq" => map(&one(&a)?, |x| x * x),
            "round" => if a.len() == 2 { zip(&num(a[0].clone())?, &num(a[1].clone())?, |x, d| { let m = 10f64.powf(d); (x * m).round() / m }) } else { map(&one(&a)?, f64::round) },
            "sum" => agg(&a, basic::sum)?, "mean" | "avg" => agg(&a, basic::mean)?, "sd" | "stdev" => agg(&a, basic::sd)?, "var" => agg(&a, basic::var)?,
            "median" => agg(&a, basic::median)?, "iqr" => agg(&a, |v| basic::describe(v).iqr)?,
            "range" => agg(&a, |v| v.iter().cloned().fold(f64::NEG_INFINITY, f64::max) - v.iter().cloned().fold(f64::INFINITY, f64::min))?,
            "min" => if a.len() == 2 { zip(&num(a[0].clone())?, &num(a[1].clone())?, f64::min) } else { agg(&a, |v| v.iter().cloned().fold(f64::INFINITY, f64::min))? },
            "max" => if a.len() == 2 { zip(&num(a[0].clone())?, &num(a[1].clone())?, f64::max) } else { agg(&a, |v| v.iter().cloned().fold(f64::NEG_INFINITY, f64::max))? },
            "count" | "n" => { let c = clean(&one(&a)?); Val::S(c.len() as f64) }
            "if" | "ifelse" => {
                if a.len() != 3 { return Err("if(condition, then, else) takes 3 arguments".into()); }
                let (c, t, e) = (num(a[0].clone())?, num(a[1].clone())?, num(a[2].clone())?);
                let pick = |i: usize, v: &Val| match v { Val::S(x) => *x, Val::V(v) => v.get(i).copied().unwrap_or(f64::NAN), _ => f64::NAN };
                match (&c, &t, &e) {
                    (Val::S(c), Val::S(t), Val::S(e)) => Val::S(if truthy(*c) { *t } else { *e }),
                    _ => Val::V((0..self.n).map(|i| if truthy(pick(i, &c)) { pick(i, &t) } else { pick(i, &e) }).collect()),
                }
            }
            "row" | "index" => Val::V((1..=self.n).map(|i| i as f64).collect()),
            "cum" | "cumsum" => match one(&a)? {
                Val::V(v) => { let mut s = 0.0; Val::V(v.iter().map(|x| if x.is_nan() { f64::NAN } else { s += x; s }).collect()) }
                x => x,
            },
            "lag" | "lead" | "diff" => {
                let v = match a.first() { Some(v) => num(v.clone())?, None => return Err(format!("{f}(column) needs a column")) };
                let k = arg_k(&a);
                match v {
                    Val::V(v) => {
                        let n = v.len();
                        Val::V((0..n).map(|i| match f {
                            "lag" => if k <= i { v[i - k] } else { f64::NAN },
                            "lead" => if k < n && i + k < n { v[i + k] } else { f64::NAN },
                            _ => if k > 0 && k <= i { v[i] - v[i - k] } else { f64::NAN },
                        }).collect())
                    }
                    x => if f == "diff" { Val::S(f64::NAN) } else { x },
                }
            }
            "rank" => match one(&a)? {
                Val::V(v) => {
                    let idx: Vec<usize> = (0..v.len()).filter(|&i| v[i].is_finite()).collect();
                    let r = basic::ranks(&idx.iter().map(|&i| v[i]).collect::<Vec<_>>()).0;
                    let mut out = vec![f64::NAN; v.len()];
                    for (i, rk) in idx.into_iter().zip(r) { out[i] = rk; }
                    Val::V(out)
                }
                Val::S(x) => Val::S(if x.is_finite() { 1.0 } else { f64::NAN }),
                x => x,
            },
            "zscore" | "standardize" => match one(&a)? {
                Val::V(v) => {
                    let c = clean(&Val::V(v.clone()));
                    let (m, s) = (basic::mean(&c), basic::sd(&c));
                    Val::V(v.iter().map(|x| if s > 0.0 { (x - m) / s } else { f64::NAN }).collect())
                }
                x => x,
            },
            "pnorm" => map_nan(&one(&a)?, crate::stats::dist::norm_cdf),
            "qnorm" => map_nan(&one(&a)?, |p| if p > 0.0 && p < 1.0 { crate::stats::dist::norm_ppf(p) } else if p == 0.0 { f64::NEG_INFINITY } else if p == 1.0 { f64::INFINITY } else { f64::NAN }),
            _ => return Err(format!("Unknown function “{f}”")),
        })
    }
}

pub fn eval(expr: &str, ws: &Worksheet) -> Result<Val, String> {
    let t = lex(expr)?;
    if t.is_empty() { return Err("Enter an expression.".into()); }
    let n = ws.used_rows().max(1);
    let mut p = Parser { t, i: 0, ws, n };
    let v = p.expr()?;
    if p.i < p.t.len() { return Err(format!("Unexpected {} after expression", tok_str(&p.t[p.i]))); }
    if matches!(v, Val::Str(_) | Val::T(_)) { return Err("Expression evaluated to text; use '=' or 'if(...)' to produce numbers".into()); }
    Ok(v)
}

/// Evaluate and return a column vector (scalars are broadcast).
pub fn eval_column(expr: &str, ws: &Worksheet) -> Result<Vec<Option<f64>>, String> {
    let n = ws.used_rows().max(1);
    Ok(match eval(expr, ws)? {
        Val::S(x) => vec![if x.is_finite() { Some(x) } else { None }; n],
        Val::V(v) => v.into_iter().map(|x| if x.is_finite() { Some(x) } else { None }).collect(),
        _ => vec![None; n],
    })
}

/// Evaluate a condition row by row (Subset Worksheet): true where the result is non-zero.
pub fn eval_mask(expr: &str, ws: &Worksheet) -> Result<Vec<bool>, String> {
    let n = ws.used_rows();
    if n == 0 { return Ok(vec![]); }
    Ok(eval_column(expr, ws)?.into_iter().take(n).map(|v| v.map_or(false, |x| x != 0.0)).collect())
}
