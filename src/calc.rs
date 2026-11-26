//! Column calculator: a small vectorised expression language.
//!   examples:  Weight / Hours^2     ln('My Col') + 3     if(Diameter > 10, 1, 0)     (X - mean(X)) / sd(X)
use crate::data::Worksheet;
use crate::stats::basic;

#[derive(Clone, Debug)]
pub enum Val { S(f64), V(Vec<f64>) }

#[derive(Debug, Clone, PartialEq)]
enum Tok { Num(f64), Id(String), Op(&'static str), LP, RP, Comma }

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
            out.push(Tok::Id(cs[st..i].iter().collect()));
            continue;
        }
        if c == '\'' || c == '"' {
            let q = c; i += 1; let st = i;
            while i < cs.len() && cs[i] != q { i += 1; }
            if i >= cs.len() { return Err("Unterminated quoted column name".into()); }
            out.push(Tok::Id(cs[st..i].iter().collect()));
            i += 1;
            continue;
        }
        let two: String = cs[i..(i + 2).min(cs.len())].iter().collect();
        let op: Option<&'static str> = match two.as_str() { "<=" => Some("<="), ">=" => Some(">="), "==" => Some("=="), "!=" => Some("!="), "<>" => Some("!="), _ => None };
        if let Some(o) = op { out.push(Tok::Op(o)); i += 2; continue; }
        out.push(match c {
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

fn zip(a: &Val, b: &Val, f: impl Fn(f64, f64) -> f64) -> Val {
    match (a, b) {
        (Val::S(x), Val::S(y)) => Val::S(f(*x, *y)),
        (Val::S(x), Val::V(v)) => Val::V(v.iter().map(|y| f(*x, *y)).collect()),
        (Val::V(v), Val::S(y)) => Val::V(v.iter().map(|x| f(*x, *y)).collect()),
        (Val::V(u), Val::V(v)) => Val::V(u.iter().zip(v).map(|(x, y)| f(*x, *y)).collect()),
    }
}
fn map(a: &Val, f: impl Fn(f64) -> f64) -> Val {
    match a { Val::S(x) => Val::S(f(*x)), Val::V(v) => Val::V(v.iter().map(|x| f(*x)).collect()) }
}
fn clean(a: &Val) -> Vec<f64> {
    match a { Val::S(x) => vec![*x], Val::V(v) => v.iter().cloned().filter(|x| !x.is_nan()).collect() }
}

impl<'a> Parser<'a> {
    fn peek(&self) -> Option<&Tok> { self.t.get(self.i) }
    fn next(&mut self) -> Option<Tok> { let t = self.t.get(self.i).cloned(); self.i += 1; t }
    fn expr(&mut self) -> Result<Val, String> {
        let l = self.add()?;
        if let Some(Tok::Op(o)) = self.peek().cloned() {
            if ["<", ">", "<=", ">=", "==", "!="].contains(&o) {
                self.next();
                let r = self.add()?;
                return Ok(zip(&l, &r, |a, b| {
                    (match o { "<" => a < b, ">" => a > b, "<=" => a <= b, ">=" => a >= b, "==" => (a - b).abs() < 1e-12, _ => (a - b).abs() >= 1e-12 }) as i32 as f64
                }));
            }
        }
        Ok(l)
    }
    fn add(&mut self) -> Result<Val, String> {
        let mut l = self.mul()?;
        while let Some(Tok::Op(o)) = self.peek().cloned() {
            if o == "+" || o == "-" { self.next(); let r = self.mul()?; l = zip(&l, &r, if o == "+" { |a, b| a + b } else { |a, b| a - b }); } else { break; }
        }
        Ok(l)
    }
    fn mul(&mut self) -> Result<Val, String> {
        let mut l = self.unary()?;
        while let Some(Tok::Op(o)) = self.peek().cloned() {
            if o == "*" || o == "/" { self.next(); let r = self.unary()?; l = zip(&l, &r, if o == "*" { |a, b| a * b } else { |a, b| a / b }); } else { break; }
        }
        Ok(l)
    }
    fn unary(&mut self) -> Result<Val, String> {
        if let Some(Tok::Op("-")) = self.peek() { self.next(); let v = self.unary()?; return Ok(map(&v, |x| -x)); }
        if let Some(Tok::Op("+")) = self.peek() { self.next(); return self.unary(); }
        self.pow()
    }
    fn pow(&mut self) -> Result<Val, String> {
        let b = self.atom()?;
        if let Some(Tok::Op("^")) = self.peek() { self.next(); let e = self.unary()?; return Ok(zip(&b, &e, f64::powf)); }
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
    fn atom(&mut self) -> Result<Val, String> {
        match self.next() {
            Some(Tok::Num(x)) => Ok(Val::S(x)),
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
                let mut v = self.ws.num_opt(c).into_iter().map(|x| x.unwrap_or(f64::NAN)).collect::<Vec<_>>();
                v.resize(self.n, f64::NAN);
                if !self.ws.cols[c].is_numeric() && v.iter().all(|x| x.is_nan()) { return Err(format!("Column “{name}” is not numeric")); }
                Ok(Val::V(v))
            }
            t => Err(format!("Unexpected {}", t.map(|t| format!("{t:?}")).unwrap_or("end of expression".into()))),
        }
    }
    fn call(&mut self, f: &str, a: Vec<Val>) -> Result<Val, String> {
        let one = |a: &Vec<Val>| -> Result<Val, String> { if a.len() == 1 { Ok(a[0].clone()) } else { Err(format!("{f}() takes 1 argument")) } };
        let agg = |a: &Vec<Val>, g: fn(&[f64]) -> f64| -> Result<Val, String> { Ok(Val::S(g(&clean(&one(a)?)))) };
        Ok(match f {
            "sqrt" => map(&one(&a)?, f64::sqrt), "abs" => map(&one(&a)?, f64::abs), "ln" => map(&one(&a)?, f64::ln), "log" | "log10" => map(&one(&a)?, f64::log10),
            "exp" => map(&one(&a)?, f64::exp), "sin" => map(&one(&a)?, f64::sin), "cos" => map(&one(&a)?, f64::cos), "tan" => map(&one(&a)?, f64::tan),
            "floor" => map(&one(&a)?, f64::floor), "ceil" => map(&one(&a)?, f64::ceil), "sign" => map(&one(&a)?, f64::signum), "square" | "sq" => map(&one(&a)?, |x| x * x),
            "round" => if a.len() == 2 { zip(&a[0], &a[1], |x, d| { let m = 10f64.powf(d); (x * m).round() / m }) } else { map(&one(&a)?, f64::round) },
            "sum" => agg(&a, basic::sum)?, "mean" | "avg" => agg(&a, basic::mean)?, "sd" | "stdev" => agg(&a, basic::sd)?, "median" => agg(&a, basic::median)?,
            "min" => if a.len() == 2 { zip(&a[0], &a[1], f64::min) } else { agg(&a, |v| v.iter().cloned().fold(f64::INFINITY, f64::min))? },
            "max" => if a.len() == 2 { zip(&a[0], &a[1], f64::max) } else { agg(&a, |v| v.iter().cloned().fold(f64::NEG_INFINITY, f64::max))? },
            "count" | "n" => agg(&a, |v| v.len() as f64)?,
            "if" => {
                if a.len() != 3 { return Err("if(condition, then, else) takes 3 arguments".into()); }
                let t = zip(&a[0], &a[1], |c, x| if c != 0.0 { x } else { f64::NAN });
                // combine: where cond true take a[1], else a[2]
                let e = zip(&a[0], &a[2], |c, x| if c == 0.0 { x } else { f64::NAN });
                zip(&t, &e, |x, y| if x.is_nan() { y } else { x })
            }
            "row" | "index" => Val::V((1..=self.n).map(|i| i as f64).collect()),
            "cum" | "cumsum" => match one(&a)? { Val::V(v) => { let mut s = 0.0; Val::V(v.iter().map(|x| { s += x; s }).collect()) } x => x },
            "lag" => match (&a[0], a.get(1)) {
                (Val::V(v), k) => { let k = match k { Some(Val::S(k)) => *k as usize, _ => 1 }; Val::V((0..v.len()).map(|i| if i >= k { v[i - k] } else { f64::NAN }).collect()) }
                (x, _) => x.clone(),
            },
            "rank" => match one(&a)? { Val::V(v) => Val::V(basic::ranks(&v).0), x => x },
            "zscore" | "standardize" => match one(&a)? { Val::V(v) => { let c = clean(&Val::V(v.clone())); let (m, s) = (basic::mean(&c), basic::sd(&c)); Val::V(v.iter().map(|x| (x - m) / s).collect()) } x => x },
            "pnorm" => map(&one(&a)?, crate::stats::dist::norm_cdf), "qnorm" => map(&one(&a)?, crate::stats::dist::norm_ppf),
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
    if p.i < p.t.len() { return Err(format!("Unexpected {:?} after expression", p.t[p.i])); }
    Ok(v)
}

/// Evaluate and return a column vector (scalars are broadcast).
pub fn eval_column(expr: &str, ws: &Worksheet) -> Result<Vec<Option<f64>>, String> {
    let n = ws.used_rows().max(1);
    Ok(match eval(expr, ws)? {
        Val::S(x) => vec![Some(x); n],
        Val::V(v) => v.into_iter().map(|x| if x.is_nan() || x.is_infinite() { None } else { Some(x) }).collect(),
    })
}
