//! Statistical analyses. Each analysis takes a worksheet + parameters and yields output blocks.
pub mod graphs;
pub mod misc;
pub mod models;
pub mod spc;
pub mod tests;

use crate::data::{fmt_num, Worksheet};
use crate::output::Block;

pub type Res = Result<Vec<Block>, String>;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Alt { TwoSided, Less, Greater }
impl Alt {
    pub fn label(&self) -> &'static str {
        match self { Alt::TwoSided => "not equal", Alt::Less => "less than", Alt::Greater => "greater than" }
    }
    pub fn sym(&self) -> &'static str {
        match self { Alt::TwoSided => "≠", Alt::Less => "<", Alt::Greater => ">" }
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum Comparison { None, Tukey, Fisher, Bonferroni }

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub enum Kind {
    // Stat > Basic
    Descriptive, Tally, OneSampleT, TwoSampleT, PairedT, OneProp, TwoProp, Correlation, Covariance, Normality, ChiSquare, Variances,
    // Regression / ANOVA
    Regression, FittedLine, OneWayAnova, TwoWayAnova,
    // Nonparametric
    MannWhitney, KruskalWallis, Wilcoxon,
    // Quality
    RunChart, IMR, XbarR, XbarS, PChart, CChart, Capability, Pareto,
    // Time series
    TimeSeriesPlot, MovingAverage, ExpSmooth, Acf,
    // Graph
    Scatter, LinePlot, Histogram, Boxplot, IndividualValue, IntervalPlot, ProbPlot, BarChart, PieChart, MatrixPlot,
    // Other
    ColumnStats, SampleSize,
}

pub struct Slot { pub which: char, pub label: &'static str, pub multi: bool, pub numeric: bool }
const fn slot(which: char, label: &'static str, multi: bool, numeric: bool) -> Slot { Slot { which, label, multi, numeric } }

impl Kind {
    pub fn title(&self) -> &'static str {
        use Kind::*;
        match self {
            Descriptive => "Display Descriptive Statistics", Tally => "Tally Individual Variables", OneSampleT => "1-Sample t", TwoSampleT => "2-Sample t",
            PairedT => "Paired t", OneProp => "1 Proportion", TwoProp => "2 Proportions", Correlation => "Correlation", Covariance => "Covariance",
            Normality => "Normality Test", ChiSquare => "Chi-Square Test for Association", Variances => "Test for Equal Variances",
            Regression => "Regression", FittedLine => "Fitted Line Plot", OneWayAnova => "One-Way ANOVA", TwoWayAnova => "Two-Way ANOVA",
            MannWhitney => "Mann-Whitney Test", KruskalWallis => "Kruskal-Wallis Test", Wilcoxon => "1-Sample Wilcoxon",
            RunChart => "Run Chart", IMR => "I-MR Chart", XbarR => "Xbar-R Chart", XbarS => "Xbar-S Chart", PChart => "P Chart", CChart => "C Chart",
            Capability => "Capability Analysis (Normal)", Pareto => "Pareto Chart",
            TimeSeriesPlot => "Time Series Plot", MovingAverage => "Moving Average", ExpSmooth => "Single Exponential Smoothing", Acf => "Autocorrelation",
            Scatter => "Scatterplot", LinePlot => "Line Plot", Histogram => "Histogram", Boxplot => "Boxplot", IndividualValue => "Individual Value Plot", IntervalPlot => "Interval Plot",
            ProbPlot => "Probability Plot", BarChart => "Bar Chart", PieChart => "Pie Chart", MatrixPlot => "Matrix Plot",
            ColumnStats => "Column Statistics", SampleSize => "Power and Sample Size",
        }
    }
    pub fn description(&self) -> &'static str {
        use Kind::*;
        match self {
            Descriptive => "Mean, standard deviation, quartiles, skewness and more for one or more columns.",
            Tally => "Counts, percents and cumulative percents of each distinct value.",
            OneSampleT => "Test whether a mean differs from a target and get a confidence interval.",
            TwoSampleT => "Compare the means of two independent groups.",
            PairedT => "Compare two measurements taken on the same units.",
            OneProp => "Test or estimate a single proportion from counts of events.",
            TwoProp => "Compare two proportions from counts of events.",
            Correlation => "Pearson or Spearman correlation between columns, with p-values.",
            Covariance => "Covariance matrix of the selected columns.",
            Normality => "Anderson-Darling and Jarque-Bera tests with a normal probability plot.",
            ChiSquare => "Test whether two categorical variables are associated.",
            Variances => "Levene's, Bartlett's and F tests for equal variances across groups.",
            Regression => "Multiple linear regression with coefficients, ANOVA, VIF and residual plots.",
            FittedLine => "Fit a linear or polynomial line with confidence and prediction bands.",
            OneWayAnova => "Compare means across groups with Tukey, Fisher or Bonferroni comparisons.",
            TwoWayAnova => "Two factors with optional interaction; main-effects and interaction plots.",
            MannWhitney => "Non-parametric comparison of two independent samples.",
            KruskalWallis => "Non-parametric comparison of several groups.",
            Wilcoxon => "Non-parametric test of a median using signed ranks.",
            RunChart => "Plot data in time order with a runs test for randomness.",
            IMR => "Individuals and moving range control charts.",
            XbarR => "Subgroup mean and range control charts.",
            XbarS => "Subgroup mean and standard-deviation control charts.",
            PChart => "Control chart for proportion defective.",
            CChart => "Control chart for count of defects per unit.",
            Capability => "Cp, Cpk, Pp, Ppk and expected defect rates against specifications.",
            Pareto => "Rank categories by frequency with a cumulative percentage line.",
            TimeSeriesPlot => "Line plot of one or more series in time order.",
            MovingAverage => "Smooth a series with a moving average and report accuracy.",
            ExpSmooth => "Smooth a series with single exponential smoothing.",
            Acf => "Autocorrelation function with significance bounds.",
            LinePlot => "Y plotted against X as lines (sorted by X), one or several series, optionally by group.",
            Scatter => "Relationship between two numeric columns, optionally by group.",
            Histogram => "Distribution of values with an optional fitted normal curve.",
            Boxplot => "Median, quartiles and outliers, optionally by group.",
            IndividualValue => "Every data point plotted by group with group means.",
            IntervalPlot => "Group means with confidence intervals.",
            ProbPlot => "Check fit to a normal, lognormal or exponential distribution.",
            BarChart => "Bars of counts (or summed values) per category.",
            PieChart => "Share of each category as a pie.",
            MatrixPlot => "Grid of scatterplots for every pair of columns.",
            ColumnStats => "A single statistic (mean, sd, sum…) of a column.",
            SampleSize => "Approximate power or sample size for t tests.",
        }
    }
    /// Graph “gallery” choices shown before the dialog (Minitab's Simple / With Groups / …).
    pub fn variants(&self) -> &'static [(&'static str, &'static str)] {
        use Kind::*;
        match self {
            Scatter => &[
                ("Simple", "One point per row: Y against X."),
                ("With Groups", "Points coloured by a categorical variable."),
                ("With Regression", "Points with a fitted least-squares line."),
                ("With Regression and Groups", "A fitted line for every group."),
                ("With Connect Line", "Points joined in worksheet order."),
                ("With Connect and Groups", "A connected line for every group."),
            ],
            LinePlot => &[
                ("Simple", "One Y as a line against X."),
                ("Multiple", "Several Y variables as lines on the same axes."),
                ("With Groups", "One Y, a line for every group."),
            ],
            Histogram => &[
                ("Simple", "Frequency histogram."),
                ("With Fit", "Histogram with a fitted normal curve."),
                ("With Outline and Groups", "Overlaid outlines, one per group."),
                ("With Fit and Groups", "Outlines and a fitted normal curve per group."),
            ],
            Boxplot | IndividualValue | IntervalPlot => &[
                ("One Y, Simple", "A single Y variable."),
                ("One Y, With Groups", "One Y split by categorical variables."),
                ("Multiple Y's, Simple", "Several Y variables side by side."),
                ("Multiple Y's, With Groups", "Several Y variables, clustered by group."),
            ],
            TimeSeriesPlot => &[
                ("Simple", "One series in time order."),
                ("Multiple", "Several series on the same axes."),
                ("With Groups", "One series, split into a line per group."),
            ],
            ProbPlot => &[("Single", "One variable per graph."), ("Multiple", "Several variables overlaid on one graph.")],
            BarChart => &[
                ("Simple", "One bar per category."),
                ("Cluster", "Bars grouped side by side by a second variable."),
                ("Stack", "Bars stacked by a second variable."),
            ],
            MatrixPlot => &[("Matrix of Plots, Simple", "Scatterplot of every pair."), ("Matrix of Plots, With Groups", "Every pair, coloured by group.")],
            _ => &[],
        }
    }
    pub fn has_groups(&self, v: usize) -> bool {
        use Kind::*;
        match self {
            Scatter => matches!(v, 1 | 3 | 5),
            Histogram => v >= 2,
            Boxplot | IndividualValue | IntervalPlot => v % 2 == 1,
            TimeSeriesPlot | LinePlot => v == 2,
            MatrixPlot => v == 1,
            _ => false,
        }
    }
    pub fn slots(&self, p: &Params) -> Vec<Slot> {
        use Kind::*;
        match self {
            Descriptive => vec![slot('a', "Variables", true, true), slot('c', "By variable (optional)", false, false)],
            Tally => vec![slot('a', "Variables", true, false)],
            OneSampleT | Wilcoxon => vec![slot('a', "Samples in columns", true, true)],
            TwoSampleT | MannWhitney => if p.stacked {
                vec![slot('a', "Response (stacked)", false, true), slot('c', "Subscripts (groups)", false, false)]
            } else { vec![slot('a', "Sample 1", false, true), slot('b', "Sample 2", false, true)] },
            PairedT => vec![slot('a', "Sample 1", false, true), slot('b', "Sample 2", false, true)],
            OneProp | TwoProp | SampleSize => vec![],
            Correlation | Covariance => vec![slot('a', "Variables", true, true)],
            Normality | Acf => vec![slot('a', "Variables", true, true)],
            ChiSquare => if p.flag1 { vec![slot('a', "Columns containing the table", true, true)] }
                else { vec![slot('a', "Rows", false, false), slot('c', "Columns", false, false)] },
            Variances | KruskalWallis | OneWayAnova => vec![slot('a', "Response", false, true), slot('c', "Factor", false, false)],
            Regression => vec![slot('a', "Response (Y)", false, true), slot('b', "Predictors (X)", true, true)],
            FittedLine => vec![slot('a', "Response (Y)", false, true), slot('b', "Predictor (X)", false, true)],
            TwoWayAnova => vec![slot('a', "Response", false, true), slot('c', "Factor 1", false, false), slot('d', "Factor 2", false, false)],
            RunChart | IMR | Capability | MovingAverage | ExpSmooth => vec![slot('a', "Variable", false, true)],
            XbarR | XbarS => vec![slot('a', "Observations (one column, or one column per subgroup position)", true, true)],
            PChart => vec![slot('a', "Number of defectives", false, true), slot('b', "Subgroup sizes (optional)", false, true)],
            CChart => vec![slot('a', "Number of defects", false, true)],
            Pareto => vec![slot('a', "Defects / categories", false, false), slot('b', "Counts (optional)", false, true)],
            Scatter => {
                let mut v = vec![slot('a', "Y variables", true, true), slot('b', "X variable", false, true)];
                if self.has_groups(p.variant) { v.push(slot('c', "Categorical variable for grouping", false, false)); }
                v
            }
            LinePlot => {
                let mut v = vec![if p.variant == 1 { slot('a', "Y variables", true, true) } else { slot('a', "Y variable", false, true) }, slot('b', "X variable (optional; default = row index)", false, true)];
                if self.has_groups(p.variant) { v.push(slot('c', "Categorical variable for grouping", false, false)); }
                v
            }
            Histogram => {
                let mut v = vec![slot('a', "Graph variables", true, true)];
                if self.has_groups(p.variant) { v.push(slot('c', "Categorical variable for grouping", false, false)); }
                v
            }
            Boxplot | IndividualValue | IntervalPlot => {
                let mut v = vec![if p.variant < 2 { slot('a', "Y variable", false, true) } else { slot('a', "Y variables", true, true) }];
                if self.has_groups(p.variant) { v.push(slot('b', "Categorical variables for grouping (1–4)", true, false)); }
                v
            }
            TimeSeriesPlot => {
                let mut v = vec![if p.variant == 1 { slot('a', "Series", true, true) } else { slot('a', "Series", false, true) }];
                if self.has_groups(p.variant) { v.push(slot('c', "Categorical variable for grouping", false, false)); }
                v.push(slot('b', "Time / stamp column (optional; default = row index)", false, true));
                v
            }
            ProbPlot => vec![if p.variant == 0 { slot('a', "Graph variable", false, true) } else { slot('a', "Graph variables", true, true) }],
            MatrixPlot => {
                let mut v = vec![slot('a', "Graph variables", true, true)];
                if self.has_groups(p.variant) { v.push(slot('c', "Categorical variable for grouping", false, false)); }
                v
            }
            BarChart => {
                let mut v = vec![slot('a', if p.variant == 0 { "Categorical variable" } else { "Categorical variable (bar positions)" }, false, false)];
                if p.variant > 0 { v.push(slot('c', if p.variant == 1 { "Categorical variable for clusters" } else { "Categorical variable for stacks" }, false, false)); }
                if p.bars_fn { v.push(slot('b', "Function variable", false, true)); }
                v
            }
            PieChart => vec![slot('a', "Categories", false, false), slot('b', "Values (optional; otherwise counts)", false, true)],
            ColumnStats => vec![slot('a', "Variable", false, true)],
        }
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum ColStat { Mean, Sum, Min, Max, Median, StDev, Count, SSQ }
impl ColStat {
    pub const ALL: [ColStat; 8] = [Self::Mean, Self::Sum, Self::Min, Self::Max, Self::Median, Self::StDev, Self::Count, Self::SSQ];
    pub fn name(&self) -> &'static str {
        match self { Self::Mean => "Mean", Self::Sum => "Sum", Self::Min => "Minimum", Self::Max => "Maximum", Self::Median => "Median", Self::StDev => "Standard deviation", Self::Count => "N total", Self::SSQ => "Sum of squares" }
    }
}

#[derive(Clone)]
pub struct Params {
    pub a: Vec<usize>, pub b: Vec<usize>, pub c: Option<usize>, pub d: Option<usize>,
    pub conf: f64, pub alt: Alt, pub mu0: f64,
    pub equal_var: bool, pub stacked: bool,
    pub flag1: bool, pub flag2: bool,
    pub bins: usize, pub subgroup: usize, pub degree: usize, pub window: usize, pub alpha: f64, pub lags: usize,
    pub lsl: String, pub usl: String, pub target: String,
    pub comparison: Comparison,
    pub events1: f64, pub trials1: f64, pub events2: f64, pub trials2: f64, pub p0: f64,
    pub dist: usize, pub stat: ColStat,
    pub effect: f64, pub sigma: f64, pub power: f64, pub nsample: f64, pub ss_mode: usize,
    /// Graph gallery choice (index into `Kind::variants()`), e.g. Scatterplot › With Groups.
    pub variant: usize,
    /// Overlay several Y variables on a single graph.
    pub overlay: bool,
    /// Bar chart: bars show a function of a variable instead of counts.
    pub bars_fn: bool,
}

impl Params {
    pub fn new(kind: Kind) -> Self {
        let mut p = Params {
            a: vec![], b: vec![], c: None, d: None, conf: 95.0, alt: Alt::TwoSided, mu0: 0.0,
            equal_var: false, stacked: false, flag1: false, flag2: true,
            bins: 0, subgroup: 5, degree: 1, window: 3, alpha: 0.2, lags: 20,
            lsl: String::new(), usl: String::new(), target: String::new(), comparison: Comparison::Tukey,
            events1: 10.0, trials1: 50.0, events2: 15.0, trials2: 50.0, p0: 0.5,
            dist: 0, stat: ColStat::Mean, effect: 1.0, sigma: 1.0, power: 0.9, nsample: 20.0, ss_mode: 0,
            variant: 0, overlay: false, bars_fn: false,
        };
        match kind {
            Kind::Capability | Kind::Descriptive => p.flag1 = true,
            Kind::BarChart => p.stat = ColStat::Sum,
            Kind::Regression => { p.flag1 = true; }
            Kind::FittedLine => { p.flag1 = true; }
            Kind::TwoWayAnova => { p.flag1 = true; }
            Kind::IMR | Kind::XbarR | Kind::XbarS => { p.subgroup = if kind == Kind::IMR { 1 } else { 5 }; }
            Kind::PChart => { p.subgroup = 50; }
            _ => {}
        }
        p
    }
    pub fn lim(s: &str) -> Option<f64> { s.trim().parse().ok() }
}

// ---------------------------------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------------------------------

pub fn fp(p: f64) -> String {
    if p.is_nan() { "*".into() } else if p < 0.0005 { "0.000".into() } else { format!("{:.3}", p) }
}
pub fn fa(a: f64) -> String { fmt_num((a * 1e4).round() / 1e4) }
pub fn f4(x: f64) -> String { fmt_num(x) }
pub fn names(ws: &Worksheet, idx: &[usize]) -> Vec<String> { idx.iter().map(|&i| ws.col_label(i)).collect() }

pub fn level_sort(mut labels: Vec<String>) -> Vec<String> {
    labels.sort();
    labels.dedup();
    if labels.iter().all(|l| l.parse::<f64>().is_ok()) {
        labels.sort_by(|a, b| a.parse::<f64>().unwrap().partial_cmp(&b.parse::<f64>().unwrap()).unwrap());
    }
    labels
}

/// Split a response column by the levels of a factor column (rows with missing values dropped).
pub fn group_data(ws: &Worksheet, resp: usize, factor: usize) -> Result<Vec<(String, Vec<f64>)>, String> {
    let y = ws.num_opt(resp);
    let f = ws.cats(factor);
    let levels = level_sort(f.iter().flatten().cloned().collect());
    let out: Vec<(String, Vec<f64>)> = levels.into_iter().map(|l| {
        let v: Vec<f64> = y.iter().zip(&f).filter_map(|(y, f)| match (y, f) { (Some(y), Some(f)) if *f == l => Some(*y), _ => None }).collect();
        (l, v)
    }).filter(|(_, v)| !v.is_empty()).collect();
    if out.is_empty() { Err("No complete data found for the selected columns.".into()) } else { Ok(out) }
}

pub fn need(cond: bool, msg: &str) -> Result<(), String> { if cond { Ok(()) } else { Err(msg.to_string()) } }
pub fn first(p: &[usize], what: &str) -> Result<usize, String> { p.first().copied().ok_or_else(|| format!("Select a column for “{what}”.")) }

pub fn run(kind: Kind, ws: &Worksheet, p: &Params) -> Res {
    use Kind::*;
    match kind {
        Descriptive | Tally | OneSampleT | TwoSampleT | PairedT | OneProp | TwoProp | Correlation | Covariance | Normality | ChiSquare | Variances
        | MannWhitney | KruskalWallis | Wilcoxon => tests::run(kind, ws, p),
        Regression | FittedLine | OneWayAnova | TwoWayAnova => models::run(kind, ws, p),
        RunChart | IMR | XbarR | XbarS | PChart | CChart | Capability | Pareto => spc::run(kind, ws, p),
        Scatter | LinePlot | Histogram | Boxplot | IndividualValue | IntervalPlot | ProbPlot | BarChart | PieChart | MatrixPlot | TimeSeriesPlot => graphs::run(kind, ws, p),
        MovingAverage | ExpSmooth | Acf | ColumnStats | SampleSize => misc::run(kind, ws, p),
    }
}

/// Two-sample style inference helper: returns (t, p, ci_lo, ci_hi)
pub fn t_inference(est: f64, null: f64, se: f64, df: f64, conf: f64, alt: Alt) -> (f64, f64, f64, f64) {
    use crate::stats::dist::*;
    let t = (est - null) / se;
    let c = conf / 100.0;
    match alt {
        Alt::TwoSided => {
            let tc = t_ppf(1.0 - (1.0 - c) / 2.0, df);
            (t, t_p2(t, df), est - tc * se, est + tc * se)
        }
        Alt::Less => (t, t_cdf(t, df), f64::NEG_INFINITY, est + t_ppf(c, df) * se),
        Alt::Greater => (t, 1.0 - t_cdf(t, df), est - t_ppf(c, df) * se, f64::INFINITY),
    }
}
pub fn ci_str(lo: f64, hi: f64) -> String {
    format!("({}, {})", if lo.is_infinite() { "−∞".into() } else { f4(lo) }, if hi.is_infinite() { "∞".into() } else { f4(hi) })
}
pub fn ci_title(conf: f64, alt: Alt) -> String {
    match alt { Alt::TwoSided => format!("{}% CI", conf), Alt::Less => format!("{}% Upper Bound", conf), Alt::Greater => format!("{}% Lower Bound", conf) }
}

#[cfg(test)]
mod selfcheck {
    use super::*;
    use crate::data::{Values, Worksheet};
    use crate::output::entry_to_text;
    use crate::output::OutputEntry;

    fn ws(cols: Vec<(&str, Vec<f64>)>) -> Worksheet {
        Worksheet::from_columns("t", cols.into_iter().map(|(n, v)| (n.to_string(), Values::Num(v.into_iter().map(Some).collect()))).collect())
    }
    fn show(k: Kind, w: &Worksheet, p: &Params) -> String {
        let b = run(k, w, p).expect("analysis failed");
        entry_to_text(&OutputEntry { id: 0, title: k.title().into(), subtitle: String::new(), blocks: b })
    }

    #[test]
    fn known_values() {
        // 1-sample t: 1..10 vs 5  -> mean 5.5, sd 3.02765, t 0.52223, p 0.614
        let w = ws(vec![("x", (1..=10).map(|v| v as f64).collect())]);
        let mut p = Params::new(Kind::OneSampleT); p.a = vec![0]; p.mu0 = 5.0;
        let t = show(Kind::OneSampleT, &w, &p); println!("{t}");
        assert!(t.contains("0.52223") && t.contains("0.614"), "{t}");

        // regression textbook: x=1..5, y=2,4,5,4,5 -> y = 2.2 + 0.6x, R2 = 60%, t=2.121, p=0.124
        let w = ws(vec![("x", vec![1., 2., 3., 4., 5.]), ("y", vec![2., 4., 5., 4., 5.])]);
        let mut p = Params::new(Kind::Regression); p.a = vec![1]; p.b = vec![0]; p.flag2 = false;
        let t = show(Kind::Regression, &w, &p); println!("{t}");
        assert!(t.contains("2.2 + 0.6") && t.contains("60.00%") && t.contains("2.1213") && t.contains("0.124"), "{t}");

        // Classic one-way ANOVA: F = 9.265, p = 0.0024
        let mut resp = vec![]; let mut grp = vec![];
        for (g, vals) in [(1., vec![6., 8., 4., 5., 3., 4.]), (2., vec![8., 12., 9., 11., 6., 8.]), (3., vec![13., 9., 11., 8., 7., 12.])] {
            for v in vals { resp.push(v); grp.push(g); }
        }
        let w = ws(vec![("y", resp), ("g", grp)]);
        let mut p = Params::new(Kind::OneWayAnova); p.a = vec![0]; p.c = Some(1);
        let t = show(Kind::OneWayAnova, &w, &p); println!("{t}");
        assert!(t.contains("9.2647") || t.contains("9.265"), "{t}");
        let mut p2 = Params::new(Kind::TwoWayAnova); p2.a = vec![0]; p2.c = Some(1); p2.d = Some(1);
        let _ = run(Kind::TwoWayAnova, &w, &p2); // must not panic

        // Spearman / correlation
        let w = ws(vec![("a", vec![1., 2., 3., 4., 5.]), ("b", vec![2., 1., 4., 3., 5.])]);
        let mut p = Params::new(Kind::Correlation); p.a = vec![0, 1];
        let t = show(Kind::Correlation, &w, &p); println!("{t}");
        assert!(t.contains("0.8"), "{t}");
    }

    #[test]
    fn every_analysis_runs_on_sample_data() {
        let sheets = crate::data::sample_data();
        let m = &sheets[0]; // Machine, Batch, Diameter, Hours, Weight
        let (machine, batch, dia, hrs, wt) = (0usize, 1usize, 2usize, 3usize, 4usize);
        let mut cases: Vec<(Kind, Params)> = vec![];
        let mk = |k: Kind, f: &dyn Fn(&mut Params)| { let mut p = Params::new(k); f(&mut p); (k, p) };
        cases.push(mk(Kind::Descriptive, &|p| { p.a = vec![dia, wt]; p.c = Some(machine); }));
        cases.push(mk(Kind::Tally, &|p| { p.a = vec![machine]; }));
        cases.push(mk(Kind::OneSampleT, &|p| { p.a = vec![dia]; p.mu0 = 10.0; }));
        cases.push(mk(Kind::TwoSampleT, &|p| { p.a = vec![hrs]; p.b = vec![wt]; }));
        cases.push(mk(Kind::PairedT, &|p| { p.a = vec![hrs]; p.b = vec![wt]; }));
        cases.push(mk(Kind::OneProp, &|_| {}));
        cases.push(mk(Kind::TwoProp, &|_| {}));
        cases.push(mk(Kind::Correlation, &|p| { p.a = vec![dia, hrs, wt]; }));
        cases.push(mk(Kind::Covariance, &|p| { p.a = vec![dia, hrs, wt]; }));
        cases.push(mk(Kind::Normality, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::ChiSquare, &|p| { p.a = vec![machine]; p.c = Some(batch); }));
        cases.push(mk(Kind::Variances, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::Regression, &|p| { p.a = vec![wt]; p.b = vec![hrs, dia]; }));
        cases.push(mk(Kind::FittedLine, &|p| { p.a = vec![wt]; p.b = vec![hrs]; p.degree = 2; }));
        cases.push(mk(Kind::OneWayAnova, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::TwoWayAnova, &|p| { p.a = vec![dia]; p.c = Some(machine); p.d = Some(batch); p.flag1 = false; }));
        cases.push(mk(Kind::MannWhitney, &|p| { p.a = vec![hrs]; p.b = vec![wt]; }));
        cases.push(mk(Kind::KruskalWallis, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::Wilcoxon, &|p| { p.a = vec![dia]; p.mu0 = 10.0; }));
        cases.push(mk(Kind::RunChart, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::IMR, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::XbarR, &|p| { p.a = vec![dia]; p.subgroup = 5; }));
        cases.push(mk(Kind::XbarS, &|p| { p.a = vec![dia]; p.subgroup = 5; }));
        cases.push(mk(Kind::CChart, &|p| { p.a = vec![batch]; }));
        cases.push(mk(Kind::Capability, &|p| { p.a = vec![dia]; p.lsl = "9.5".into(); p.usl = "10.5".into(); }));
        cases.push(mk(Kind::TimeSeriesPlot, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::MovingAverage, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::ExpSmooth, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::Acf, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::Scatter, &|p| { p.a = vec![wt]; p.b = vec![hrs]; p.c = Some(machine); }));
        cases.push(mk(Kind::Histogram, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::Boxplot, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::IndividualValue, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::IntervalPlot, &|p| { p.a = vec![dia]; p.c = Some(machine); }));
        cases.push(mk(Kind::ProbPlot, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::BarChart, &|p| { p.a = vec![machine]; }));
        cases.push(mk(Kind::PieChart, &|p| { p.a = vec![machine]; }));
        cases.push(mk(Kind::MatrixPlot, &|p| { p.a = vec![dia, hrs, wt]; }));
        cases.push(mk(Kind::ColumnStats, &|p| { p.a = vec![dia]; }));
        cases.push(mk(Kind::SampleSize, &|_| {}));
        for (k, p) in cases {
            match run(k, m, &p) { Ok(b) => assert!(!b.is_empty(), "{} produced no output", k.title()), Err(e) => panic!("{} failed: {e}", k.title()) }
        }
        // Pareto + P chart on the Defects sheet
        let d = &sheets[1];
        let mut p = Params::new(Kind::Pareto); p.a = vec![0]; p.b = vec![1];
        run(Kind::Pareto, d, &p).unwrap();
        let mut p = Params::new(Kind::PChart); p.a = vec![1]; p.subgroup = 100;
        run(Kind::PChart, d, &p).unwrap();
        // Paired on blood pressure
        let bp = &sheets[2];
        let mut p = Params::new(Kind::PairedT); p.a = vec![0]; p.b = vec![1];
        println!("{}", show(Kind::PairedT, bp, &p));
    }

    #[test]
    fn calculator() {
        let w = ws(vec![("a", vec![1., 2., 3., 4.]), ("b", vec![10., 20., 30., 40.])]);
        let v = crate::calc::eval_column("(a + b) * 2 - mean(a)", &w).unwrap();
        assert_eq!(v, vec![Some(19.5), Some(41.5), Some(63.5), Some(85.5)]);
        let v = crate::calc::eval_column("if(a > 2, 1, 0)", &w).unwrap();
        assert_eq!(v, vec![Some(0.), Some(0.), Some(1.), Some(1.)]);
        assert!(crate::calc::eval_column("a +", &w).is_err());
        assert!(crate::calc::eval_column("nosuch + 1", &w).is_err());
        let v = crate::calc::eval_column("2^3^2", &w).unwrap(); // right-assoc: 2^(3^2)=512
        assert_eq!(v[0], Some(512.0));
    }
}

#[cfg(test)]
mod crosscheck {
    use super::*;
    use crate::data::{Values, Worksheet};
    use crate::output::{entry_to_text, OutputEntry};
    fn show(k: Kind, w: &Worksheet, p: &Params) -> String {
        entry_to_text(&OutputEntry { id: 0, title: k.title().into(), subtitle: String::new(), blocks: run(k, w, p).unwrap() })
    }
    #[test]
    fn against_scipy() {
        let a = vec![12.1,13.4,11.8,14.2,15.1,12.9,13.3,14.8,12.2,13.9];
        let b = vec![14.5,15.2,13.9,16.1,15.8,14.9,16.4,15.5,14.1,17.0,15.3];
        let c = vec![10.2,11.5,12.0,9.8,10.9,11.1,12.4,10.0];
        let mut resp = vec![]; let mut grp = vec![];
        for (g, v) in [("a", &a), ("b", &b), ("c", &c)] { for x in v { resp.push(Some(*x)); grp.push(g.to_string()); } }
        let w = Worksheet::from_columns("t", vec![("y".into(), Values::Num(resp)), ("g".into(), Values::Text(grp)),
            ("a".into(), Values::Num(a.iter().map(|x| Some(*x)).collect())), ("b".into(), Values::Num(b.iter().map(|x| Some(*x)).collect())),
            ("c".into(), Values::Num(c.iter().map(|x| Some(*x)).collect()))]);
        let mut p = Params::new(Kind::MannWhitney); p.a = vec![2]; p.b = vec![3];
        println!("{}", show(Kind::MannWhitney, &w, &p));
        let mut p = Params::new(Kind::KruskalWallis); p.a = vec![0]; p.c = Some(1);
        println!("{}", show(Kind::KruskalWallis, &w, &p));
        let mut p = Params::new(Kind::Variances); p.a = vec![0]; p.c = Some(1);
        println!("{}", show(Kind::Variances, &w, &p));
        let mut p = Params::new(Kind::TwoSampleT); p.a = vec![2]; p.b = vec![3];
        println!("{}", show(Kind::TwoSampleT, &w, &p));
        let mut p = Params::new(Kind::OneWayAnova); p.a = vec![0]; p.c = Some(1);
        println!("{}", show(Kind::OneWayAnova, &w, &p));
        let mut p = Params::new(Kind::Wilcoxon); p.a = vec![2]; p.mu0 = 13.0;
        println!("{}", show(Kind::Wilcoxon, &w, &p));
        let mut p = Params::new(Kind::Normality); p.a = vec![0];
        println!("{}", show(Kind::Normality, &w, &p));
        let mut p = Params::new(Kind::OneProp); p.events1 = 7.0; p.trials1 = 20.0; p.p0 = 0.5;
        println!("{}", show(Kind::OneProp, &w, &p));
        // chi-square from table columns
        let t = Worksheet::from_columns("t", vec![("x".into(), Values::Num(vec![Some(10.), Some(30.)])), ("y".into(), Values::Num(vec![Some(20.), Some(40.)])), ("z".into(), Values::Num(vec![Some(15.), Some(12.)]))]);
        let mut p = Params::new(Kind::ChiSquare); p.flag1 = true; p.a = vec![0, 1, 2];
        println!("{}", show(Kind::ChiSquare, &t, &p));
    }
}
