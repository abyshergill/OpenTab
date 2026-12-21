//! Measurement-study planning (Gage R&R and attribute agreement worksheets) and nominal attribute agreement
//! analysis. Ratings are treated as categories, not ordered scores.
use super::*;
use crate::data::Values;
use crate::output::*;
use crate::rng::Rng;
use crate::stats::dist::beta_ppf;
use std::collections::{HashMap, HashSet};
use std::hash::Hash;

// ------------------------------------------------------------------------------------------------ planning

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum RunOrder { Within, All, Fixed }
impl RunOrder {
    pub const ALL: [RunOrder; 3] = [RunOrder::Within, RunOrder::All, RunOrder::Fixed];
    pub fn label(&self) -> &'static str {
        match self { RunOrder::Within => "Randomize within each person and trial", RunOrder::All => "Randomize all runs", RunOrder::Fixed => "Standard order (no randomization)" }
    }
}

/// Options of a study worksheet: every person measures (or rates) every item in each trial.
#[derive(Clone, Debug)]
pub struct PlanOpts {
    pub name: String,
    pub items: usize,
    pub people: usize,
    pub trials: usize,
    /// Optional comma-separated labels; blank = 1, 2, 3, …
    pub names: String,
    pub ids: String,
    /// Attribute studies only: one known standard per item, in item ID order.
    pub standards: String,
    pub order: RunOrder,
    /// None = a new random sequence each time.
    pub seed: Option<u64>,
    pub shuffle_people: bool,
    pub std_order: bool,
}

impl PlanOpts {
    pub fn new(attribute: bool) -> Self {
        PlanOpts { name: String::new(), items: if attribute { 50 } else { 10 }, people: 3, trials: 2, names: String::new(), ids: String::new(),
            standards: String::new(), order: RunOrder::Within, seed: None, shuffle_people: false, std_order: false }
    }
}

fn labels(raw: &str, n: usize, what: &str) -> Result<Vec<String>, String> {
    if raw.trim().is_empty() { return Ok((1..=n).map(|i| i.to_string()).collect()); }
    let l: Vec<String> = raw.split(',').map(|v| v.trim().to_string()).collect();
    need(l.len() == n && l.iter().all(|v| !v.is_empty()), &format!("Enter {n} nonempty {what}, separated by commas."))?;
    need(l.iter().collect::<HashSet<_>>().len() == n, &format!("Duplicate {what} are not allowed."))?;
    Ok(l)
}

fn shuffle<T>(rng: &mut Rng, v: &mut [T]) {
    for i in (1..v.len()).rev() { v.swap(i, (rng.next_u64() % (i as u64 + 1)) as usize); }
}

/// A new study worksheet: (output title, output blocks, worksheet).
pub fn plan(attribute: bool, o: &PlanOpts) -> Result<(String, Vec<Block>, Worksheet), String> {
    let (n, m, t) = (o.items, o.people, o.trials);
    let low = if attribute { 1 } else { 2 };
    need((2..=10000).contains(&n) && (low..=100).contains(&m) && (low..=100).contains(&t), "Invalid study dimensions.")?;
    need(n * m * t <= 100_000, "Reduce the design to at most 100,000 runs.")?;
    need(m * t > 1, "Use multiple appraisers or trials.")?;
    let people = labels(&o.names, m, "names")?;
    let items = labels(&o.ids, n, "item IDs")?;
    let refs = if attribute { o.standards.trim() } else { "" };
    let standards: Vec<String> = if refs.is_empty() { vec![String::new(); n] } else { refs.split(',').map(|v| v.trim().to_string()).collect() };
    need(refs.is_empty() || (standards.len() == n && standards.iter().all(|s| !s.is_empty())), "Supply one standard per item, in item ID order.")?;
    let mut rng = match o.seed { Some(s) => Rng::new(s), None => Rng::from_time() };
    let mut runs: Vec<(usize, usize, usize)> = vec![];
    for trial in 0..t {
        let mut ops: Vec<usize> = (0..m).collect();
        if o.order == RunOrder::Within && o.shuffle_people { shuffle(&mut rng, &mut ops); }
        for op in ops {
            let mut seq: Vec<usize> = (0..n).collect();
            if o.order == RunOrder::Within { shuffle(&mut rng, &mut seq); }
            runs.extend(seq.into_iter().map(|i| (trial, op, i)));
        }
    }
    if o.order == RunOrder::All { shuffle(&mut rng, &mut runs); }
    let title = if attribute { "Attribute Agreement" } else { "Gage R&R" };
    let num = |v: Vec<f64>| Values::Num(v.into_iter().map(Some).collect());
    let mut cols: Vec<(String, Values)> = vec![];
    if o.std_order { cols.push(("StdOrder".into(), num(runs.iter().map(|&(tr, op, i)| ((tr * m + op) * n + i + 1) as f64).collect()))); }
    cols.push(("RunOrder".into(), num((1..=runs.len()).map(|r| r as f64).collect())));
    cols.push((if attribute { "Appraisers" } else { "Operators" }.into(), Values::Text(runs.iter().map(|r| people[r.1].clone()).collect())));
    cols.push(("Trials".into(), num(runs.iter().map(|r| (r.0 + 1) as f64).collect())));
    cols.push((if attribute { "Test Items" } else { "Parts" }.into(), Values::Text(runs.iter().map(|r| items[r.2].clone()).collect())));
    let note = if attribute {
        cols.push(("Results".into(), Values::Text(vec![String::new(); runs.len()])));
        cols.push(("Standards".into(), Values::Text(runs.iter().map(|r| standards[r.2].clone()).collect())));
        "Enter one rating per run in Results. Keep Standards hidden from appraisers during data collection. Then run Attribute Agreement Analysis."
    } else {
        cols.push(("Measurements".into(), Values::Num(vec![None; runs.len()])));
        "Enter one numeric reading per run in Measurements. Then run Gage R&R Study (Crossed)."
    };
    let name = if o.name.trim().is_empty() { title } else { o.name.trim() };
    let ws = Worksheet::from_columns(name, cols);
    let stats = vec![("Items".into(), n.to_string()), ("People".into(), m.to_string()), ("Trials".into(), t.to_string()), ("Runs".into(), runs.len().to_string())];
    Ok((format!("{title} Worksheet"), vec![Block::Stats(stats), Block::Note(note.into())], ws))
}

// ------------------------------------------------------------------------------------------------ statistics

/// Exact binomial bounds in percent, one-sided at 0 and 100 percent agreement.
pub fn interval(k: usize, n: usize, confidence: f64) -> (f64, f64) {
    let tail = (1.0 - confidence / 100.0) / if k == 0 || k == n { 1.0 } else { 2.0 };
    let lo = if k == 0 { 0.0 } else { beta_ppf(tail, k as f64, (n - k + 1) as f64) };
    let hi = if k == n { 1.0 } else { beta_ppf(1.0 - tail, (k + 1) as f64, (n - k) as f64) };
    (100.0 * lo, 100.0 * hi)
}

/// Fleiss' kappa of a ratings matrix (one row per item). None when undefined.
pub fn fleiss(matrix: &[Vec<String>]) -> Option<f64> {
    let (n, m) = (matrix.len(), matrix.first().map_or(0, |r| r.len()));
    if n == 0 || m < 2 { return None; }
    let mut totals: HashMap<&str, usize> = HashMap::new();
    let mut pairs = 0usize;
    for row in matrix {
        let mut counts: HashMap<&str, usize> = HashMap::new();
        for v in row { *counts.entry(v).or_default() += 1; }
        for (k, v) in counts { *totals.entry(k).or_default() += v; pairs += v * (v - 1); }
    }
    let nm = (n * m) as f64;
    let observed = pairs as f64 / (nm * (m - 1) as f64);
    let expected: f64 = totals.values().map(|v| (*v as f64 / nm).powi(2)).sum();
    if expected < 1.0 { Some((observed - expected) / (1.0 - expected)) } else { None }
}

/// Average of the two-rater Fleiss coefficients of each trial against the reference.
fn vs_standard(matrix: &[Vec<String>], refs: &[String]) -> Option<f64> {
    let trials = matrix.first().map_or(0, |r| r.len());
    let mut ks = vec![];
    for j in 0..trials {
        let pairs: Vec<Vec<String>> = matrix.iter().zip(refs).map(|(row, r)| vec![row[j].clone(), r.clone()]).collect();
        ks.push(fleiss(&pairs)?);
    }
    if ks.is_empty() { None } else { Some(ks.iter().sum::<f64>() / ks.len() as f64) }
}

/// A column as category labels, identical for the good-value chooser and the analysis (numeric 0 and text IDs).
fn category_values(ws: &Worksheet, c: usize) -> Vec<String> {
    ws.cats(c).into_iter().map(|v| v.map(|s| s.trim().to_string()).unwrap_or_default()).collect()
}

/// Rating categories offered as the "good" value: known only once a standards column is selected.
pub fn good_choices(ws: &Worksheet, p: &Params) -> Vec<String> {
    let (Some(&a), Some(&b)) = (p.a.first(), p.b.first()) else { return vec![] };
    if a >= ws.cols.len() || b >= ws.cols.len() { return vec![]; }
    let mut all: Vec<String> = category_values(ws, b).into_iter().filter(|v| !v.is_empty()).collect();
    if all.is_empty() { return vec![]; }
    all.extend(category_values(ws, a).into_iter().filter(|v| !v.is_empty()));
    level_sort(all)
}

/// Round half up, including 1/16 = 6.25 % → 6.3 %.
fn rate(k: usize, n: usize) -> String {
    if n == 0 { "N/A".into() } else { format!("{:.1}%", ((2000 * k + n) / (2 * n)) as f64 / 10.0) }
}

/// A counter that remembers the order keys were first seen in.
struct Ordered<K, V> { keys: Vec<K>, vals: HashMap<K, V> }
impl<K: Eq + Hash + Clone, V: Default + Clone> Ordered<K, V> {
    fn new() -> Self { Ordered { keys: vec![], vals: HashMap::new() } }
    fn at(&mut self, k: K) -> &mut V {
        if !self.vals.contains_key(&k) { self.keys.push(k.clone()); }
        self.vals.entry(k).or_default()
    }
    fn get(&self, k: &K) -> V { self.vals.get(k).cloned().unwrap_or_default() }
    fn len(&self) -> usize { self.keys.len() }
    fn is_empty(&self) -> bool { self.keys.is_empty() }
    fn iter(&self) -> impl Iterator<Item = (&K, &V)> { self.keys.iter().map(|k| (k, &self.vals[k])) }
}

/// (appraiser, item, trial, result)
type Rec = (String, String, String, String);
type Key = (String, String);

fn key(g: &str, v: &str) -> Key { (g.to_string(), v.to_string()) }

fn classification_report(records: &[Rec], refs: &Ordered<String, String>, people: &[String], good: &str) -> Result<Vec<Block>, String> {
    let mut levels: Vec<String> = refs.iter().map(|(_, v)| v.clone()).chain(records.iter().map(|r| r.3.clone())).collect();
    levels.sort(); levels.dedup();
    need(levels.len() == 2 && levels.iter().any(|l| l == good), "Choose a valid good value from the two rating categories.")?;
    let bad = levels.iter().find(|l| *l != good).unwrap().clone();
    // rows count individual decisions, not unanimous item-level matches
    let mut counts: HashMap<Option<String>, HashMap<Key, usize>> = HashMap::new();
    for (person, item, _, result) in records {
        for k in [None, Some(person.clone())] { *counts.entry(k).or_default().entry((refs.get(item), result.clone())).or_default() += 1; }
    }
    let mut rows = vec![];
    let mut chart = PlotSpec::new(&format!("Misclassification rates · Good = {good}"), "Appraiser", "Error rate (%)");
    chart.legend = true;
    let mut series: [Vec<(f64, f64, f64)>; 2] = [vec![], vec![]];
    let empty = HashMap::new();
    for (x, k) in std::iter::once(None).chain(people.iter().cloned().map(Some)).enumerate() {
        let x = x as f64 + 1.0;
        let label = k.clone().unwrap_or_else(|| "Overall".into());
        chart.x_ticks.push((x, label.clone()));
        let c = counts.get(&k).unwrap_or(&empty);
        let n = |a: &str, d: &str| c.get(&key(a, d)).copied().unwrap_or(0);
        let mut row = vec![label];
        for (j, (actual, decision)) in [(bad.as_str(), good), (good, bad.as_str())].into_iter().enumerate() {
            let wrong = n(actual, decision);
            let total = wrong + n(actual, actual);
            let r = if total > 0 { Some(100.0 * wrong as f64 / total as f64) } else { None };
            row.push(format!("{wrong}/{total}"));
            row.push(r.map(|r| format!("{r:.2}%")).unwrap_or_else(|| "N/A".into()));
            if let Some(r) = r { series[j].push((x + if j == 0 { -0.19 } else { 0.19 }, r, 0.34)); }
        }
        rows.push(row);
    }
    for (j, name) in ["False accept", "False reject"].into_iter().enumerate() {
        if !series[j].is_empty() { chart.items.push(Item::Bars { name: name.into(), bars: series[j].clone(), tone: if j == 0 { Tone::Danger } else { Tone::Series(0) } }); }
    }
    Ok(vec![
        Block::Heading("Misclassification by appraiser".into()),
        table(&["Appraiser", "Accepted / bad", "False accept", "Rejected / good", "False reject"], rows),
        Block::Note(format!("Good: {good}. Not acceptable: {bad}. False accept = rated {good} among known {bad}. \
            False reject = rated {bad} among known {good}. N/A means no ratings with that standard.")),
        Block::Plot(chart),
    ])
}

/// Results counted rating by rating: used for unbalanced studies and whenever a good value is chosen.
fn observed_report(cells: &Ordered<Key, Vec<(String, String)>>, records: &[Rec], refs: &Ordered<String, String>, people: &[String],
                   good: Option<&str>, confidence: f64, irregular: bool) -> Vec<Block> {
    let (mut repeated, mut mixed): (HashMap<Option<String>, usize>, HashMap<Option<String>, usize>) = (HashMap::new(), HashMap::new());
    for ((_, person), ratings) in cells.iter() {
        if ratings.len() > 1 {
            let differ = ratings.iter().any(|r| r.1 != ratings[0].1);
            for k in [None, Some(person.clone())] { *repeated.entry(k.clone()).or_default() += 1; *mixed.entry(k).or_default() += differ as usize; }
        }
    }
    let get = |m: &HashMap<Option<String>, usize>, k: &Option<String>| m.get(k).copied().unwrap_or(0);
    let rows: Vec<Vec<String>> = std::iter::once(None).chain(people.iter().cloned().map(Some)).map(|k| {
        vec![k.clone().unwrap_or_else(|| "Overall".into()), get(&repeated, &k).to_string(), get(&mixed, &k).to_string(), rate(get(&mixed, &k), get(&repeated, &k))]
    }).collect();
    let mut out = vec![];
    if !refs.is_empty() {
        let (mut mistakes, mut totals): (HashMap<Key, usize>, HashMap<Key, usize>) = (HashMap::new(), HashMap::new());
        let (mut by_item, mut wrong_item): (Ordered<String, usize>, HashMap<String, usize>) = (Ordered::new(), HashMap::new());
        for (a, i, t, r) in records {
            let rf = refs.get(i);
            let wrong = (*r != rf) as usize;
            *by_item.at(i.clone()) += 1;
            *wrong_item.entry(i.clone()).or_default() += wrong;
            for k in [key("Overall", "All"), key("Appraiser", a), key("Trial", t), key("Standard", &rf), key("Appraiser / standard", &format!("{a} / {rf}"))] {
                *totals.entry(k.clone()).or_default() += 1;
                *mistakes.entry(k).or_default() += wrong;
            }
        }
        let g = |m: &HashMap<Key, usize>, k: &Key| m.get(k).copied().unwrap_or(0);
        let errors = g(&mistakes, &key("Overall", "All"));
        let n = records.len();
        let mut summary = vec![("Accuracy".to_string(), rate(n - errors, n)), ("Error rate".to_string(), rate(errors, n))];
        if let Some(good) = good {
            let other = refs.iter().map(|(_, v)| v.clone()).chain(records.iter().map(|r| r.3.clone())).find(|v| v != good).unwrap_or_default();
            for (actual, decision) in [(good, other.as_str()), (other.as_str(), good)] {
                let k = key("Standard", actual);
                summary.push((format!("{actual} rated {decision}"), rate(g(&mistakes, &k), g(&totals, &k))));
            }
        }
        summary.push(("Mixed ratings".into(), rate(get(&mixed, &None), get(&repeated, &None))));
        out.push(Block::Stats(summary));
        let mut chart = PlotSpec::new("Accuracy by appraiser", "Appraiser", "Accuracy (%)");
        let mut bars = vec![];
        for (x, a) in people.iter().enumerate() {
            let x = x as f64 + 1.0;
            let k = key("Appraiser", a);
            let (tot, mis) = (g(&totals, &k), g(&mistakes, &k));
            let pct = 100.0 * (1.0 - mis as f64 / tot as f64);
            chart.x_ticks.push((x, a.clone()));
            bars.push((x, pct, 0.55));
            chart.items.push(Item::Text { x, y: pct, text: rate(tot - mis, tot), tone: Tone::Muted });
        }
        chart.items.push(Item::Bars { name: String::new(), bars, tone: Tone::Series(0) });
        chart.items.push(Item::HLine { name: format!("Overall {}", rate(n - errors, n)), y: 100.0 * (n - errors) as f64 / n as f64, tone: Tone::Muted, dashed: true });
        chart.legend = true;
        out.push(Block::Plot(chart));
        for group in ["Appraiser", "Standard", "Trial", "Appraiser / standard"] {
            let mut levels: Vec<String> = totals.keys().filter(|k| k.0 == group).map(|k| k.1.clone()).collect();
            if group == "Trial" { levels = level_sort(levels); } else { levels.sort(); }
            if levels.len() > 50 {
                out.push(Block::Note(format!("{group}: see accuracy table for all {} levels.", levels.len())));
                continue;
            }
            let mut plot = PlotSpec::new(&format!("Accuracy by {} · {}% CI", group.to_lowercase(), fmt_num(confidence)), "Accuracy (%)", group);
            let mut pts = vec![];
            for (y, level) in levels.iter().rev().enumerate() {
                let y = y as f64 + 1.0;
                let k = key(group, level);
                let total = g(&totals, &k);
                let correct = total - g(&mistakes, &k);
                let (lo, hi) = interval(correct, total, confidence);
                plot.y_ticks.push((y, level.clone()));
                plot.items.push(Item::Line { name: String::new(), pts: vec![[lo, y], [hi, y]], tone: Tone::Series(0), dashed: false, width: 2.0 });
                pts.push([100.0 * correct as f64 / total as f64, y]);
            }
            plot.height = 280f32.max(100.0 + 30.0 * levels.len() as f32);
            plot.items.push(Item::Points { name: "Accuracy".into(), pts, tone: Tone::Series(0), radius: 5.0 });
            out.push(Block::Plot(plot));
        }
        out.push(Block::Note("Intervals describe individual ratings using exact binomial limits; repeated ratings may be correlated.".into()));
        let wi = |i: &String| wrong_item.get(i).copied().unwrap_or(0);
        let mut bad: Vec<(&String, usize)> = by_item.iter().filter(|(i, _)| wi(i) > 0).map(|(i, n)| (i, *n)).collect();
        bad.sort_by(|a, b| (wi(b.0) as f64 / b.1 as f64).partial_cmp(&(wi(a.0) as f64 / a.1 as f64)).unwrap());
        if !bad.is_empty() {
            out.push(Block::Heading("Misclassified items".into()));
            out.push(table(&["Test item", "Standard", "Errors", "Ratings", "Error rate"],
                bad.iter().map(|(i, n)| vec![i.to_string(), refs.get(i), wi(i).to_string(), n.to_string(), rate(wi(i), *n)]).collect()));
        }
        let mut mix: Ordered<String, usize> = Ordered::new();
        for (_, v) in refs.iter() { *mix.at(v.clone()) += 1; }
        let total = refs.len();
        out.push(Block::Note(format!("Mix of unique items: {}", mix.iter().map(|(v, k)| format!("{v}: {k}/{total} ({})", rate(*k, total))).collect::<Vec<_>>().join(", "))));
    }
    out.push(Block::Heading("Mixed ratings".into()));
    out.push(table(&["Appraiser", "Repeated items", "Rated both ways", "Mixed rate"], rows));
    out.push(Block::Note("Only appraiser–item pairs with multiple ratings count toward the mixed rate. N/A means no repeats.".into()));
    if irregular {
        out.push(Block::Note("Unequal trial coverage: every recorded rating is counted once. Balanced-study agreement tables and kappa are omitted.".into()));
    }
    out
}

/// Attribute Agreement Analysis: results `p.a`, standards `p.b` (optional), test items `p.c`, appraisers `p.d`.
/// `trial` is a column of trial IDs (None = order of occurrence within each item and appraiser);
/// `good` adds false accept / false reject rates for two-category ratings.
pub fn analyze(ws: &Worksheet, p: &Params, trial: Option<usize>, good: Option<&str>) -> Res {
    need(!p.a.is_empty() && p.c.is_some() && p.d.is_some(), "Select results, test items and appraisers.")?;
    let cols = [p.a[0], p.c.unwrap(), p.d.unwrap()];
    let standard = p.b.first().copied();
    let mut selected = cols.to_vec();
    selected.extend(trial);
    selected.extend(standard);
    need(selected.iter().all(|&c| c < ws.cols.len()) && selected.iter().collect::<HashSet<_>>().len() == selected.len(),
        "Select different valid columns for each role.")?;
    need(p.conf > 0.0 && p.conf < 100.0, "Confidence must be between 0 and 100%.")?;
    let data: HashMap<usize, Vec<String>> = selected.iter().map(|&c| (c, category_values(ws, c))).collect();
    let mut cells: Ordered<Key, Vec<(String, String)>> = Ordered::new();
    let mut refs: Ordered<String, String> = Ordered::new();
    let mut records: Vec<Rec> = vec![];
    for i in 0..ws.used_rows() {
        if selected.iter().all(|c| data[c][i].is_empty()) { continue; }
        let (result, item, person) = (data[&cols[0]][i].clone(), data[&cols[1]][i].clone(), data[&cols[2]][i].clone());
        need(!result.is_empty() && !item.is_empty() && !person.is_empty(), &format!("Row {}: missing result, test item or appraiser.", i + 1))?;
        let cell = cells.at((item.clone(), person.clone()));
        let tr = match trial { Some(t) => data[&t][i].clone(), None => (cell.len() + 1).to_string() };
        need(!tr.is_empty() && !cell.iter().any(|c| c.0 == tr), &format!("Row {}: blank or duplicate trial for {item} / {person}.", i + 1))?;
        cell.push((tr.clone(), result.clone()));
        if let Some(s) = standard {
            let rf = &data[&s][i];
            if !rf.is_empty() {
                let known = refs.at(item.clone());
                if known.is_empty() { *known = rf.clone(); }
                need(known == rf, &format!("Inconsistent standards for item {item}."))?;
            }
        }
        records.push((person, item, tr, result));
    }
    let items = level_sort(cells.keys.iter().map(|k| k.0.clone()).collect());
    let people = level_sort(cells.keys.iter().map(|k| k.1.clone()).collect());
    need(items.len() >= 2, "At least two rated test items are required.")?;
    let trials = level_sort(records.iter().map(|r| r.2.clone()).collect());
    let trial_set: HashSet<&String> = trials.iter().collect();
    let balanced = cells.len() == items.len() * people.len()
        && cells.iter().all(|(_, c)| c.len() == trial_set.len() && c.iter().all(|t| trial_set.contains(&t.0)));
    need(refs.is_empty() || refs.len() == items.len(), "Provide a standard for every item or clear the Standards selection.")?;
    need(records.len() > items.len() || !refs.is_empty(), "Select a standard or supply more than one rating per item.")?;
    let n = items.len();
    let mut blocks = vec![Block::Stats(vec![("Test items".into(), n.to_string()), ("Appraisers".into(), people.len().to_string()),
        ("Trials".into(), trials.len().to_string()), ("Ratings".into(), records.len().to_string())])];
    if trial.is_none() { blocks.push(Block::Note("Trial numbers inferred from row order within each item and appraiser.".into())); }
    let good = good.map(|g| g.trim().to_string());
    let mut classification = vec![];
    if let Some(g) = &good {
        need(!refs.is_empty(), "Known standards are required for false accept and false reject rates.")?;
        classification = classification_report(&records, &refs, &people, g)?;
    }
    if !balanced || good.is_some() { blocks.extend(observed_report(&cells, &records, &refs, &people, good.as_deref(), p.conf, !balanced)); }
    blocks.extend(classification);
    if refs.is_empty() {
        blocks.push(Block::Note("No standards supplied. Agreement measures consistency, not accuracy.".into()));
    } else {
        let mut counts: Ordered<Key, (usize, usize)> = Ordered::new();
        for (a, i, t, r) in &records {
            let rf = refs.get(i);
            for k in [key("Overall", "All"), key("Appraiser", a), key("Trial", t), key("Standard", &rf), key("Appraiser / standard", &format!("{a} / {rf}"))] {
                let e = counts.at(k);
                e.0 += 1;
                e.1 += (*r != rf) as usize;
            }
        }
        let rows = counts.iter().map(|((g, v), (total, err))| {
            let t = *total as f64;
            vec![g.clone(), v.clone(), total.to_string(), err.to_string(), format!("{:.2}%", 100.0 * (t - *err as f64) / t), format!("{:.2}%", 100.0 * *err as f64 / t)]
        }).collect();
        blocks.push(Block::Heading("Accuracy per rating".into()));
        blocks.push(table(&["Grouping", "Level", "Ratings", "Errors", "Accuracy", "Error rate"], rows));
    }
    if !balanced {
        // do not synthesize missing trials, truncate retests, or feed ragged rows to Fleiss
        return Ok(blocks);
    }
    let rating = |i: &String, a: &String, t: &String| -> String {
        cells.vals[&(i.clone(), a.clone())].iter().find(|c| &c.0 == t).map(|c| c.1.clone()).unwrap_or_default()
    };
    let matrices: Vec<(String, Vec<Vec<String>>)> = people.iter().map(|a| (a.clone(), items.iter().map(|i| trials.iter().map(|t| rating(i, a, t)).collect()).collect())).collect();
    let pooled: Vec<Vec<String>> = items.iter().map(|i| people.iter().flat_map(|a| trials.iter().map(move |t| (a, t))).map(|(a, t)| rating(i, a, t)).collect()).collect();
    let target: Vec<String> = items.iter().map(|i| refs.get(i)).collect();
    let conf = p.conf;
    let report = |blocks: &mut Vec<Block>, title: &str, groups: &[(String, Vec<Vec<String>>)], compare: bool, chart: bool| {
        let mut rows = vec![];
        let mut plot = PlotSpec::new(title, "Appraiser", "Agreement (%)");
        let mut points = vec![];
        for (x, (a, matrix)) in groups.iter().enumerate() {
            let x = x as f64 + 1.0;
            let (matched, kappa) = if compare {
                (matrix.iter().zip(&target).filter(|(row, rf)| row.iter().all(|r| r == *rf)).count(), vs_standard(matrix, &target))
            } else {
                (matrix.iter().filter(|row| row.iter().all(|r| *r == row[0])).count(), fleiss(matrix))
            };
            let pct = 100.0 * matched as f64 / n as f64;
            let (lo, hi) = interval(matched, n, conf);
            rows.push(vec![a.clone(), n.to_string(), matched.to_string(), format!("{pct:.2}%"), format!("{lo:.2}–{hi:.2}%"), kappa.map(|k| format!("{k:.4}")).unwrap_or_else(|| "N/A".into())]);
            plot.x_ticks.push((x, a.clone()));
            plot.items.push(Item::Line { name: String::new(), pts: vec![[x, lo], [x, hi]], tone: Tone::Danger, dashed: false, width: 2.0 });
            points.push([x, pct]);
        }
        blocks.push(Block::Heading(title.into()));
        blocks.push(table(&["Appraiser", "Items", "Matched", "Agreement", &format!("{}% CI", fmt_num(conf)), "Fleiss κ"], rows));
        if chart {
            plot.items.push(Item::Points { name: "Agreement".into(), pts: points, tone: Tone::Series(0), radius: 5.0 });
            blocks.push(Block::Plot(plot));
        }
    };
    blocks.push(Block::Note("Item agreement requires every included rating to match. Lines show exact confidence intervals. κ is undefined when expected agreement is 100%.".into()));
    let all = [("All".to_string(), pooled.clone())];
    if trials.len() > 1 { report(&mut blocks, "Within Appraisers", &matrices, false, true); }
    if people.len() > 1 { report(&mut blocks, "Between Appraisers", &all, false, false); }
    if !refs.is_empty() {
        report(&mut blocks, "Each Appraiser vs Standard", &matrices, true, true);
        if people.len() > 1 { report(&mut blocks, "All Appraisers vs Standard", &all, true, false); }
    }
    let mut issues = vec![];
    for (item, row) in items.iter().zip(&pooled) {
        let wrong = if refs.is_empty() { None } else { Some(row.iter().filter(|r| **r != refs.get(item)).count()) };
        if row.iter().any(|r| *r != row[0]) || wrong.unwrap_or(0) > 0 {
            let mut counts: Ordered<String, usize> = Ordered::new();
            for r in row { *counts.at(r.clone()) += 1; }
            let std = if refs.is_empty() { "—".to_string() } else { refs.get(item) };
            issues.push(vec![item.clone(), std, counts.iter().map(|(r, k)| format!("{r}: {k}")).collect::<Vec<_>>().join(", "), wrong.map(|w| w.to_string()).unwrap_or_else(|| "—".into())]);
        }
    }
    if !issues.is_empty() {
        blocks.push(Block::Heading("Items requiring review".into()));
        blocks.push(table(&["Item", "Standard", "Rating counts", "Errors"], issues));
    }
    Ok(blocks)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plan_ws(attribute: bool, f: impl Fn(&mut PlanOpts)) -> Worksheet {
        let mut o = PlanOpts::new(attribute);
        f(&mut o);
        plan(attribute, &o).unwrap().2
    }
    fn col(ws: &Worksheet, name: &str) -> Vec<String> { ws.cats(ws.find(name).unwrap()).into_iter().map(|v| v.unwrap_or_default()).collect() }
    fn table_after(blocks: &[Block], title: &str) -> Vec<Vec<String>> {
        for (j, b) in blocks.iter().enumerate() {
            if let Block::Heading(h) = b { if h == title { if let Some(Block::Table { rows, .. }) = blocks.get(j + 1) { return rows.clone(); } } }
        }
        panic!("no table {title}");
    }
    fn stats(blocks: &[Block], key: &str) -> Vec<(String, String)> {
        blocks.iter().find_map(|b| match b { Block::Stats(v) if v.iter().any(|x| x.0 == key) => Some(v.clone()), _ => None }).unwrap()
    }
    fn set_text(ws: &mut Worksheet, c: usize, vals: &[&str]) {
        for (r, v) in vals.iter().enumerate() { ws.cols[c].set_str(r, v); }
    }

    #[test]
    fn plans_have_every_run_once() {
        assert_eq!(plan_ws(true, |_| {}).used_rows(), 300);
        assert_eq!(plan_ws(false, |_| {}).used_rows(), 60);
        for order in RunOrder::ALL {
            let mk = |o: &mut PlanOpts| { o.order = order; o.seed = Some(123); o.shuffle_people = true; o.std_order = true; o.people = 2; o.names = "A,B".into(); o.items = 3; o.ids = "01,02,03".into(); o.standards = "P,F,P".into(); };
            let w = plan_ws(true, mk);
            assert!(w == plan_ws(true, mk), "seeded plans must repeat");
            let mut std: Vec<usize> = col(&w, "StdOrder").iter().map(|v| v.parse().unwrap()).collect();
            std.sort();
            assert_eq!(std, (1..=12).collect::<Vec<_>>());
            let (items, people, trials) = (col(&w, "Test Items"), col(&w, "Appraisers"), col(&w, "Trials"));
            assert_eq!((0..12).map(|i| (&items[i], &people[i], &trials[i])).collect::<HashSet<_>>().len(), 12);
            assert_eq!(col(&w, "Standards"), items.iter().map(|i| if i == "02" { "F" } else { "P" }).collect::<Vec<_>>());
            if order == RunOrder::Fixed { assert_eq!(col(&w, "RunOrder"), col(&w, "StdOrder")); }
            if order == RunOrder::Within { for i in (0..12).step_by(3) { assert!(people[i..i + 3].iter().all(|p| *p == people[i])); } }
        }
        let mut o = PlanOpts::new(true);
        o.names = "A,A,B".into();
        assert!(plan(true, &o).is_err());
        let mut o = PlanOpts::new(true);
        o.items = 10000; o.trials = 100;
        assert!(plan(true, &o).is_err());
    }

    #[test]
    fn gage_plan_feeds_gage_rr() {
        let mut w = plan_ws(false, |o| o.seed = Some(4));
        let mut p = Params::new(Kind::GageRR);
        p.a = vec![w.find("Measurements").unwrap()]; p.c = w.find("Parts"); p.d = w.find("Operators");
        let mut rng = Rng::new(99);
        for r in 0..w.used_rows() {
            let part: f64 = w.cols[p.c.unwrap()].display(r).parse().unwrap();
            w.cols[p.a[0]].set_str(r, &format!("{}", part + 0.1 * rng.normal()));
        }
        let blocks = run(Kind::GageRR, &w, &p).unwrap();
        assert!(blocks.iter().any(|b| matches!(b, Block::Heading(h) if h.contains("ANOVA"))));
    }

    #[test]
    fn exact_bounds_and_kappa() {
        for (k, lo, hi) in [(50, 94.18, 100.0), (46, 80.77, 97.78), (37, 59.66, 85.37), (0, 0.0, 5.82)] {
            let (a, b) = interval(k, 50, 95.0);
            assert_eq!(((a * 100.0).round() / 100.0, (b * 100.0).round() / 100.0), (lo, hi), "k = {k}");
        }
        let m = |rows: &[&str]| rows.iter().map(|r| r.chars().map(|c| c.to_string()).collect()).collect::<Vec<Vec<String>>>();
        assert!((fleiss(&m(&["AA", "AB", "BB"])).unwrap() - 1.0 / 3.0).abs() < 1e-12);
        assert!(fleiss(&m(&["AA", "AA"])).is_none());
    }

    /// 3 items × 2 appraisers × 2 trials in standard order; standards P, F, P.
    fn study() -> (Worksheet, Params) {
        let mut w = plan_ws(true, |o| { o.order = RunOrder::Fixed; o.items = 3; o.people = 2; o.standards = "P,F,P".into(); });
        let r = w.find("Results").unwrap();
        set_text(&mut w, r, &["P", "F", "P", "P", "F", "P", "P", "F", "P", "F", "F", "P"]);
        let p = Params { a: vec![r], c: w.find("Test Items"), d: w.find("Appraisers"), b: vec![w.find("Standards").unwrap()], trial_col: w.find("Trials"), ..Params::new(Kind::AttributeAgreement) };
        (w, p)
    }

    #[test]
    fn agreement_tables() {
        let (w, p) = study();
        let b = run(Kind::AttributeAgreement, &w, &p).unwrap();
        assert_eq!(table_after(&b, "Accuracy per rating")[0][4], "91.67%");
        assert_eq!(table_after(&b, "Within Appraisers")[0][3], "100.00%");
        for t in ["Between Appraisers", "All Appraisers vs Standard"] { assert_eq!(table_after(&b, t)[0][3], "66.67%"); }
        assert_eq!(table_after(&b, "Each Appraiser vs Standard")[1][3], "66.67%");
        let plots: Vec<&PlotSpec> = b.iter().filter_map(|x| if let Block::Plot(p) = x { Some(p) } else { None }).collect();
        assert_eq!(plots.len(), 2);
        for plot in plots { resvg::usvg::Tree::from_str(&crate::svgexport::to_svg(plot), &resvg::usvg::Options::default()).unwrap(); }
        let mut p = p;
        p.b.clear();
        let b = run(Kind::AttributeAgreement, &w, &p).unwrap();
        assert!(!b.iter().any(|x| matches!(x, Block::Heading(h) if h.contains("Standard"))));
        assert_eq!(table_after(&b, "Between Appraisers")[0][2], "2");
    }

    #[test]
    fn good_value_rates() {
        let (w, mut p) = study();
        assert_eq!(good_choices(&w, &p), vec!["F", "P"]);
        let mut report = |g: &str| {
            p.good_value = g.into();
            let b = run(Kind::AttributeAgreement, &w, &p)?;
            let chart = b.iter().find_map(|x| match x { Block::Plot(s) if s.title.starts_with("Misclassification") => Some(s), _ => None }).unwrap();
            let svg = crate::svgexport::to_svg(chart);
            assert!(svg.contains("False accept") && svg.contains("False reject"));
            assert_eq!(table_after(&b, "Accuracy per rating")[0][4], "91.67%");
            Ok::<_, String>(table_after(&b, "Misclassification by appraiser"))
        };
        assert_eq!(report("P").unwrap()[0], vec!["Overall", "0/4", "0.00%", "1/8", "12.50%"]);
        assert_eq!(report("P").unwrap()[2][4], "25.00%");
        assert_eq!(report("F").unwrap()[0], vec!["Overall", "1/8", "12.50%", "0/4", "0.00%"]);
        assert!(report("Unknown").is_err());
    }

    #[test]
    fn numeric_zero_and_absent_class() {
        let (mut w, mut p) = study();
        for c in [p.a[0], p.b[0]] {
            w.cols[c].values = Values::Num(vec![Some(0.0); 12]);
        }
        if let Values::Num(v) = &mut w.cols[p.a[0]].values { v[0] = Some(1.0); }
        assert_eq!(good_choices(&w, &p), vec!["0", "1"]);
        let b = analyze(&w, &p, p.trial_col, Some("0")).unwrap();
        assert_eq!(table_after(&b, "Misclassification by appraiser")[0], vec!["Overall", "0/0", "N/A", "1/12", "8.33%"]);
        p.b.clear();
        assert!(good_choices(&w, &p).is_empty());
        assert!(analyze(&w, &p, p.trial_col, Some("0")).is_err());
    }

    #[test]
    fn global_trial_ids_and_one_retest() {
        let mut rows: Vec<(String, f64, String, String, String)> = vec![];
        for (t, a) in ["A", "B", "C"].iter().enumerate() {
            for i in 0..6 {
                let rf = if i == 5 { "FAIL" } else { "PASS" };
                let result = if i == 4 && *a == "A" { "FAIL" } else { rf };
                rows.push((a.to_string(), t as f64 + 1.0, i.to_string(), result.into(), rf.into()));
            }
        }
        rows.push(("A".into(), 4.0, "4".into(), "PASS".into(), "PASS".into()));
        let text = |f: &dyn Fn(&(String, f64, String, String, String)) -> String| Values::Text(rows.iter().map(f).collect());
        let mut w = Worksheet::from_columns("Retest", vec![
            ("Appraisers".into(), text(&|r| r.0.clone())), ("Trials".into(), Values::Num(rows.iter().map(|r| Some(r.1)).collect())),
            ("Test Items".into(), text(&|r| r.2.clone())), ("Results".into(), text(&|r| r.3.clone())), ("Standards".into(), text(&|r| r.4.clone())),
        ]);
        let p = Params { a: vec![3], b: vec![4], c: Some(2), d: Some(0), ..Params::new(Kind::AttributeAgreement) };
        let eval = |w: &Worksheet, trial: Option<usize>| analyze(w, &p, trial, Some("PASS"));
        let b = eval(&w, Some(1)).unwrap();
        assert_eq!(stats(&b, "Trials").iter().find(|x| x.0 == "Trials").unwrap().1, "4");
        let summary = stats(&b, "Accuracy");
        let want: Vec<(String, String)> = [("Accuracy", "94.7%"), ("Error rate", "5.3%"), ("PASS rated FAIL", "6.3%"), ("FAIL rated PASS", "0.0%"), ("Mixed ratings", "100.0%")]
            .iter().map(|(k, v)| (k.to_string(), v.to_string())).collect();
        assert_eq!(summary, want);
        assert_eq!(table_after(&b, "Mixed ratings")[0], vec!["Overall", "1", "1", "100.0%"]);
        assert_eq!(table_after(&b, "Misclassified items")[0][4], "25.0%");
        assert_eq!(table_after(&b, "Accuracy per rating")[0][2..4], ["19".to_string(), "1".to_string()]);
        assert_eq!(stats(&eval(&w, None).unwrap(), "Accuracy"), summary);
        assert!(!b.iter().any(|x| matches!(x, Block::Heading(h) if h == "Between Appraisers")));
        w.cols[1].set_str(18, "1");
        assert!(eval(&w, Some(1)).err().unwrap_or_default().contains("duplicate trial"));
        w.cols[1].set_str(18, "4");
        w.cols[4].set_str(18, "FAIL");
        assert!(eval(&w, Some(1)).err().unwrap_or_default().contains("Inconsistent standards"));
    }

    #[test]
    fn invalid_inputs() {
        let (w, p) = study();
        for (c, v) in [(p.trial_col.unwrap(), "2"), (p.b[0], "Wrong"), (p.a[0], "")] {
            let mut w = w.clone();
            w.cols[c].set_str(0, v);
            assert!(run(Kind::AttributeAgreement, &w, &p).is_err(), "column {c} = {v:?} should fail");
        }
    }
}
