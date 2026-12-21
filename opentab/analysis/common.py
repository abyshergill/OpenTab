"""Analysis kinds, parameters and shared helpers."""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from enum import Enum

from ..data import Worksheet, fmt_num
from .. import stats as S


class AnalysisError(Exception):
    """A user-facing problem with the selection / data (shown in the dialog)."""


class Kind(str, Enum):
    # Stat > Basic
    Descriptive = "Descriptive"
    Tally = "Tally"
    OneSampleZ = "OneSampleZ"
    OneSampleT = "OneSampleT"
    TwoSampleT = "TwoSampleT"
    PairedT = "PairedT"
    OneProp = "OneProp"
    TwoProp = "TwoProp"
    Correlation = "Correlation"
    Covariance = "Covariance"
    Normality = "Normality"
    OutlierTest = "OutlierTest"
    ChiSquare = "ChiSquare"
    Variances = "Variances"
    # Regression / ANOVA / DOE / Multivariate / Reliability
    Regression = "Regression"
    FittedLine = "FittedLine"
    OneWayAnova = "OneWayAnova"
    TwoWayAnova = "TwoWayAnova"
    FactorialAnova = "FactorialAnova"
    PCA = "PCA"
    WeibullAnalysis = "WeibullAnalysis"
    # Nonparametric
    MannWhitney = "MannWhitney"
    KruskalWallis = "KruskalWallis"
    Wilcoxon = "Wilcoxon"
    # Quality & MSA
    RunChart = "RunChart"
    IMR = "IMR"
    XbarR = "XbarR"
    XbarS = "XbarS"
    PChart = "PChart"
    NPChart = "NPChart"
    CChart = "CChart"
    UChart = "UChart"
    Capability = "Capability"
    CapabilitySixpack = "CapabilitySixpack"
    BeforeAfterCapability = "BeforeAfterCapability"
    BeforeAfterSPC = "BeforeAfterSPC"
    GageRR = "GageRR"
    Pareto = "Pareto"
    # Time series
    TimeSeriesPlot = "TimeSeriesPlot"
    MovingAverage = "MovingAverage"
    ExpSmooth = "ExpSmooth"
    Acf = "Acf"
    # Graph
    Scatter = "Scatter"
    LinePlot = "LinePlot"
    Histogram = "Histogram"
    Boxplot = "Boxplot"
    IndividualValue = "IndividualValue"
    IntervalPlot = "IntervalPlot"
    ProbPlot = "ProbPlot"
    BarChart = "BarChart"
    PieChart = "PieChart"
    MatrixPlot = "MatrixPlot"
    # Other
    ColumnStats = "ColumnStats"
    SampleSize = "SampleSize"

    @property
    def title(self) -> str:
        return TITLES[self]

    @property
    def description(self) -> str:
        return DESCRIPTIONS[self]

    @property
    def variants(self) -> list[tuple[str, str]]:
        return VARIANTS.get(self, [])

    @property
    def is_graph(self) -> bool:
        return bool(self.variants)


K = Kind

TITLES = {
    K.Descriptive: "Display Descriptive Statistics",
    K.Tally: "Tally Individual Variables",
    K.OneSampleZ: "1-Sample Z",
    K.OneSampleT: "1-Sample t",
    K.TwoSampleT: "2-Sample t",
    K.PairedT: "Paired t",
    K.OneProp: "1 Proportion",
    K.TwoProp: "2 Proportions",
    K.Correlation: "Correlation",
    K.Covariance: "Covariance",
    K.Normality: "Normality Test",
    K.OutlierTest: "Outlier Test (Grubbs)",
    K.ChiSquare: "Chi-Square Test for Association",
    K.Variances: "Test for Equal Variances",
    K.Regression: "Regression",
    K.FittedLine: "Fitted Line Plot",
    K.OneWayAnova: "One-Way ANOVA",
    K.TwoWayAnova: "Two-Way ANOVA",
    K.FactorialAnova: "Analyze Factorial Design (DOE)",
    K.PCA: "Principal Components Analysis",
    K.WeibullAnalysis: "Distribution Analysis (Weibull)",
    K.MannWhitney: "Mann-Whitney Test",
    K.KruskalWallis: "Kruskal-Wallis Test",
    K.Wilcoxon: "1-Sample Wilcoxon",
    K.RunChart: "Run Chart",
    K.IMR: "I-MR Chart",
    K.XbarR: "Xbar-R Chart",
    K.XbarS: "Xbar-S Chart",
    K.PChart: "P Chart",
    K.NPChart: "NP Chart",
    K.CChart: "C Chart",
    K.UChart: "U Chart",
    K.Capability: "Capability Analysis (Normal)",
    K.CapabilitySixpack: "Capability Sixpack (Normal)",
    K.BeforeAfterCapability: "Before/After Capability Analysis",
    K.BeforeAfterSPC: "Before/After Control Charts",
    K.GageRR: "Gage R&R Study (Crossed)",
    K.Pareto: "Pareto Chart",
    K.TimeSeriesPlot: "Time Series Plot",
    K.MovingAverage: "Moving Average",
    K.ExpSmooth: "Single Exponential Smoothing",
    K.Acf: "Autocorrelation",
    K.Scatter: "Scatterplot",
    K.LinePlot: "Line Plot",
    K.Histogram: "Histogram",
    K.Boxplot: "Boxplot",
    K.IndividualValue: "Individual Value Plot",
    K.IntervalPlot: "Interval Plot",
    K.ProbPlot: "Probability Plot",
    K.BarChart: "Bar Chart",
    K.PieChart: "Pie Chart",
    K.MatrixPlot: "Matrix Plot",
    K.ColumnStats: "Column Statistics",
    K.SampleSize: "Power and Sample Size",
}

DESCRIPTIONS = {
    K.Descriptive: "Mean, standard deviation, quartiles, skewness and more for one or more columns.",
    K.Tally: "Counts, percents and cumulative percents of each distinct value.",
    K.OneSampleZ: "Test a population mean and confidence interval using a known standard deviation σ.",
    K.OneSampleT: "Test whether a mean differs from a target and get a confidence interval.",
    K.TwoSampleT: "Compare the means of two independent groups.",
    K.PairedT: "Compare two measurements taken on the same units.",
    K.OneProp: "Test or estimate a single proportion from counts of events.",
    K.TwoProp: "Compare two proportions from counts of events.",
    K.Correlation: "Pearson or Spearman correlation between columns, with p-values.",
    K.Covariance: "Covariance matrix of the selected columns.",
    K.Normality: "Anderson-Darling and Jarque-Bera tests with a normal probability plot.",
    K.OutlierTest: "Grubbs' test to detect extreme outliers in normal samples with critical bounds plot.",
    K.ChiSquare: "Test whether two categorical variables are associated.",
    K.Variances: "Levene's, Bartlett's and F tests for equal variances across groups.",
    K.Regression: "Multiple linear regression with coefficients, ANOVA, VIF and residual plots.",
    K.FittedLine: "Fit a linear or polynomial line with confidence and prediction bands.",
    K.OneWayAnova: "Compare means across groups with Tukey, Fisher or Bonferroni comparisons.",
    K.TwoWayAnova: "Two factors with optional interaction; main-effects and interaction plots.",
    K.FactorialAnova: "Fit main effects and 2-way interactions with coded effects and Pareto of Standardized Effects.",
    K.PCA: "Eigenvalues, explained variance, loadings, scree plot and PC2 vs PC1 score plot.",
    K.WeibullAnalysis: "Fit 2-parameter Weibull lifetime distribution (β, η, MTTF, B10/B50/B90) and reliability curves.",
    K.MannWhitney: "Non-parametric comparison of two independent samples.",
    K.KruskalWallis: "Non-parametric comparison of several groups.",
    K.Wilcoxon: "Non-parametric test of a median using signed ranks.",
    K.RunChart: "Plot data in time order with a runs test for randomness.",
    K.IMR: "Individuals and moving range control charts with Minitab special-cause tests.",
    K.XbarR: "Subgroup mean and range control charts.",
    K.XbarS: "Subgroup mean and standard-deviation control charts.",
    K.PChart: "Control chart for proportion defective.",
    K.NPChart: "Control chart for number of defectives per subgroup.",
    K.CChart: "Control chart for count of defects per unit.",
    K.UChart: "Control chart for defects per inspection unit across variable sample sizes.",
    K.Capability: "Cp, Cpk, Pp, Ppk and expected defect rates against specifications.",
    K.CapabilitySixpack: "All-in-one SPC control charts, normality test, run chart and Cp/Cpk/Pp/Ppk capability summary.",
    K.BeforeAfterCapability: "Compare process capability (Cpk, Ppk, StDev, centering & PPM) before and after a process change.",
    K.BeforeAfterSPC: "Compare staged control charts, mean shift, and variation reduction before and after an improvement.",
    K.GageRR: "Crossed ANOVA Measurement Systems Analysis (%Contribution, %StudyVar, %Tolerance, ndc and 4 MSA plots).",
    K.Pareto: "Rank categories by frequency with a cumulative percentage curve and dual axis.",
    K.TimeSeriesPlot: "Line plot of one or more series in time order.",
    K.MovingAverage: "Smooth a series with a moving average and report accuracy.",
    K.ExpSmooth: "Smooth a series with single exponential smoothing.",
    K.Acf: "Autocorrelation function with significance bounds.",
    K.LinePlot: "Y plotted against X as lines (sorted by X), one or several series, optionally by group.",
    K.Scatter: "Relationship between two numeric columns, optionally by group.",
    K.Histogram: "Distribution of values with an optional fitted normal curve.",
    K.Boxplot: "Median, quartiles and outliers, optionally by group.",
    K.IndividualValue: "Every data point plotted by group with group means.",
    K.IntervalPlot: "Group means with confidence intervals.",
    K.ProbPlot: "Check fit to a normal, lognormal or exponential distribution.",
    K.BarChart: "Bars of counts (or summed values) per category.",
    K.PieChart: "Share of each category as a pie.",
    K.MatrixPlot: "Grid of scatterplots for every pair of columns.",
    K.ColumnStats: "A single statistic (mean, sd, sum…) of a column.",
    K.SampleSize: "Approximate power or sample size for t tests.",
}

_YVARIANTS = [
    ("One Y, Simple", "A single Y variable."),
    ("One Y, With Groups", "One Y split by categorical variables."),
    ("Multiple Y's, Simple", "Several Y variables side by side."),
    ("Multiple Y's, With Groups", "Several Y variables, clustered by group."),
]

VARIANTS = {
    K.Scatter: [
        ("Simple", "One point per row: Y against X."),
        ("With Groups", "Points coloured by a categorical variable."),
        ("With Regression", "Points with a fitted least-squares line."),
        ("With Regression and Groups", "A fitted line for every group."),
        ("With Connect Line", "Points joined in worksheet order."),
        ("With Connect and Groups", "A connected line for every group."),
    ],
    K.LinePlot: [
        ("Simple", "One Y as a line against X."),
        ("Multiple", "Several Y variables as lines on the same axes."),
        ("With Groups", "One Y, a line for every group."),
    ],
    K.Histogram: [
        ("Simple", "Frequency histogram."),
        ("With Fit", "Histogram with a fitted normal curve."),
        ("With Outline and Groups", "Overlaid outlines, one per group."),
        ("With Fit and Groups", "Outlines and a fitted normal curve per group."),
    ],
    K.Boxplot: _YVARIANTS, K.IndividualValue: _YVARIANTS, K.IntervalPlot: _YVARIANTS,
    K.TimeSeriesPlot: [
        ("Simple", "One series in time order."),
        ("Multiple", "Several series on the same axes."),
        ("With Groups", "One series, split into a line per group."),
    ],
    K.ProbPlot: [("Single", "One variable per graph."), ("Multiple", "Several variables overlaid on one graph.")],
    K.BarChart: [
        ("Simple", "One bar per category."),
        ("Cluster", "Bars grouped side by side by a second variable."),
        ("Stack", "Bars stacked by a second variable."),
    ],
    K.MatrixPlot: [
        ("Matrix of Plots, Simple", "Scatterplot of every pair."),
        ("Matrix of Plots, With Groups", "Every pair, coloured by group."),
    ],
}


def has_groups(kind: Kind, v: int) -> bool:
    if kind == K.Scatter:
        return v in (1, 3, 5)
    if kind == K.Histogram:
        return v >= 2
    if kind in (K.Boxplot, K.IndividualValue, K.IntervalPlot):
        return v % 2 == 1
    if kind in (K.TimeSeriesPlot, K.LinePlot):
        return v == 2
    if kind == K.MatrixPlot:
        return v == 1
    return False


# ------------------------------------------------------------------------------------------- params
ALTS = {"two": ("not equal", "≠"), "less": ("less than", "<"), "greater": ("greater than", ">")}
COL_STATS = ["Mean", "Sum", "Minimum", "Maximum", "Median", "Standard deviation", "N total", "Sum of squares"]


@dataclass
class Params:
    a: list = field(default_factory=list)
    b: list = field(default_factory=list)
    c: int | None = None
    d: int | None = None
    conf: float = 95.0
    alt: str = "two"
    mu0: float = 0.0
    equal_var: bool = False
    stacked: bool = False
    flag1: bool = False
    flag2: bool = True
    bins: int = 0
    subgroup: int = 5
    degree: int = 1
    window: int = 3
    alpha: float = 0.2
    lags: int = 20
    lsl: str = ""
    usl: str = ""
    target: str = ""
    comparison: str = "Tukey"  # Tukey | Fisher | Bonferroni | None
    events1: float = 10.0
    trials1: float = 50.0
    events2: float = 15.0
    trials2: float = 50.0
    p0: float = 0.5
    dist: int = 0
    stat: str = "Mean"
    effect: float = 1.0
    sigma: float = 1.0
    power: float = 0.9
    nsample: float = 20.0
    ss_mode: int = 0
    variant: int = 0      # graph gallery choice (index into Kind.variants)
    overlay: bool = False  # overlay several Y variables on a single graph
    bars_fn: bool = False  # bar chart: bars show a function of a variable instead of counts
    show_mean: bool = False
    lower_limit_col: int | None = None
    upper_limit_col: int | None = None
    lower_limit_ordered: bool = False
    upper_limit_ordered: bool = False
    lower_limit: str = ""
    upper_limit: str = ""
    ref_x: str = ""
    ref_y: str = ""
    tolerance: str = ""    # Gage R&R process tolerance (USL - LSL)

    @staticmethod
    def new(kind: Kind) -> "Params":
        p = Params()
        if kind in (
            K.Capability, K.CapabilitySixpack, K.Descriptive, K.Regression,
            K.FittedLine, K.TwoWayAnova, K.FactorialAnova, K.PCA,
        ):
            p.flag1 = True
        if kind == K.BarChart:
            p.stat = "Sum"
        if kind in (K.IMR, K.XbarR, K.XbarS, K.CapabilitySixpack, K.BeforeAfterCapability, K.BeforeAfterSPC):
            p.subgroup = 1 if kind in (K.IMR, K.CapabilitySixpack, K.BeforeAfterCapability, K.BeforeAfterSPC) else 5
        if kind in (K.PChart, K.NPChart, K.UChart):
            p.subgroup = 50 if kind in (K.PChart, K.NPChart) else 1
        if kind == K.OutlierTest:
            p.alpha = 0.05
        return p

    def clone(self) -> "Params":
        return copy.deepcopy(self)

    @staticmethod
    def lim(s: str) -> float | None:
        try:
            return float(s.strip())
        except (ValueError, AttributeError):
            return None


@dataclass
class Slot:
    which: str  # 'a' | 'b' | 'c' | 'd'
    label: str
    multi: bool
    numeric: bool


def slots(kind: Kind, p: Params) -> list[Slot]:
    s = Slot
    v = p.variant
    g = has_groups(kind, v)
    if kind == K.Descriptive:
        return [s("a", "Variables", True, True), s("c", "By variable (optional)", False, False)]
    if kind == K.Tally:
        return [s("a", "Variables", True, False)]
    if kind in (K.OneSampleZ, K.OneSampleT, K.Wilcoxon, K.OutlierTest, K.WeibullAnalysis):
        return [s("a", "Variables" if kind in (K.OutlierTest, K.WeibullAnalysis) else "Samples in columns", True, True)]
    if kind in (K.TwoSampleT, K.MannWhitney):
        if p.stacked:
            return [s("a", "Response (stacked)", False, True), s("c", "Subscripts (groups)", False, False)]
        return [s("a", "Sample 1", False, True), s("b", "Sample 2", False, True)]
    if kind == K.PairedT:
        return [s("a", "Sample 1", False, True), s("b", "Sample 2", False, True)]
    if kind in (K.OneProp, K.TwoProp, K.SampleSize):
        return []
    if kind in (K.Correlation, K.Covariance, K.Normality, K.Acf, K.PCA):
        return [s("a", "Variables", True, True)]
    if kind == K.ChiSquare:
        if p.flag1:
            return [s("a", "Columns containing the table", True, True)]
        return [s("a", "Rows", False, False), s("c", "Columns", False, False)]
    if kind in (K.Variances, K.KruskalWallis, K.OneWayAnova):
        return [s("a", "Response", False, True), s("c", "Factor", False, False)]
    if kind == K.Regression:
        return [s("a", "Response (Y)", False, True), s("b", "Predictors (X)", True, True)]
    if kind == K.FactorialAnova:
        return [s("a", "Response (Y)", False, True), s("b", "Factors (2 or more)", True, False)]
    if kind == K.FittedLine:
        return [s("a", "Response (Y)", False, True), s("b", "Predictor (X)", False, True)]
    if kind == K.TwoWayAnova:
        return [s("a", "Response", False, True), s("c", "Factor 1", False, False), s("d", "Factor 2", False, False)]
    if kind in (K.BeforeAfterCapability, K.BeforeAfterSPC):
        if p.stacked:
            return [s("a", "Measurement data (stacked)", False, True), s("c", "Stage / Condition (Before vs After)", False, False)]
        return [s("a", "Baseline (Before) column", False, True), s("b", "Improved (After) column", False, True)]
    if kind == K.GageRR:
        return [
            s("a", "Measurement data", False, True),
            s("c", "Part numbers", False, False),
            s("d", "Operators", False, False),
        ]
    if kind in (K.RunChart, K.IMR, K.Capability, K.CapabilitySixpack, K.MovingAverage, K.ExpSmooth, K.ColumnStats):
        return [s("a", "Variable", False, True)]
    if kind in (K.XbarR, K.XbarS):
        return [s("a", "Observations (one column, or one column per subgroup position)", True, True)]
    if kind in (K.PChart, K.NPChart):
        return [s("a", "Number of defectives", False, True), s("b", "Subgroup sizes (optional)", False, True)]
    if kind == K.CChart:
        return [s("a", "Number of defects", False, True)]
    if kind == K.UChart:
        return [s("a", "Number of defects", False, True), s("b", "Inspection units / subgroup sizes (optional)", False, True)]
    if kind == K.Pareto:
        return [s("a", "Defects / categories", False, False), s("b", "Counts (optional)", False, True)]
    grp = [s("c", "Categorical variable for grouping", False, False)] if g else []
    if kind == K.Scatter:
        return [s("a", "Y variables", True, True), s("b", "X variable", False, True)] + grp
    if kind == K.LinePlot:
        y = s("a", "Y variables", True, True) if v == 1 else s("a", "Y variable", False, True)
        return [y, s("b", "X variable (optional; default = row index)", False, True)] + grp
    if kind == K.Histogram:
        return [s("a", "Graph variables", True, True)] + grp
    if kind in (K.Boxplot, K.IndividualValue, K.IntervalPlot):
        y = s("a", "Y variable", False, True) if v < 2 else s("a", "Y variables", True, True)
        return [y] + ([s("b", "Categorical variables for grouping (1–4)", True, False)] if g else [])
    if kind == K.TimeSeriesPlot:
        y = s("a", "Series", v == 1, True)
        return [y] + grp + [s("b", "Time / stamp column (optional; default = row index)", False, True)]
    if kind == K.ProbPlot:
        return [s("a", "Graph variable", False, True) if v == 0 else s("a", "Graph variables", True, True)]
    if kind == K.MatrixPlot:
        return [s("a", "Graph variables", True, True)] + grp
    if kind == K.BarChart:
        out = [s("a", "Categorical variable" if v == 0 else "Categorical variable (bar positions)", False, False)]
        if v > 0:
            out.append(s("c", "Categorical variable for clusters" if v == 1 else "Categorical variable for stacks", False, False))
        if p.bars_fn:
            out.append(s("b", "Function variable", False, True))
        return out
    if kind == K.PieChart:
        return [s("a", "Categories", False, False), s("b", "Values (optional; otherwise counts)", False, True)]
    return []


# ------------------------------------------------------------------------------------------- helpers
def fp(p: float) -> str:
    if p is None or math.isnan(p):
        return "*"
    return "0.000" if p < 0.0005 else f"{p:.3f}"


def fa(a: float) -> str:
    return fmt_num(round(a * 1e4) / 1e4)


def f4(x: float) -> str:
    return fmt_num(x)


def names(ws: Worksheet, idx) -> list[str]:
    return [ws.col_label(i) for i in idx]


def level_sort(labels) -> list[str]:
    out = sorted(set(labels))
    try:
        nums = [float(l) for l in out]
        out = [l for _, l in sorted(zip(nums, out))]
    except ValueError:
        pass
    return out


def group_data(ws: Worksheet, resp: int, factor: int) -> list[tuple[str, list[float]]]:
    """Split a response column by the levels of a factor column (rows with missing values dropped)."""
    y = ws.num_opt(resp)
    f = ws.cats(factor)
    levels = level_sort([x for x in f if x is not None])
    out = []
    for l in levels:
        v = [yy for yy, ff in zip(y, f) if yy is not None and ff == l]
        if v:
            out.append((l, v))
    if not out:
        raise AnalysisError("No complete data found for the selected columns.")
    return out


def need(cond: bool, msg: str) -> None:
    if not cond:
        raise AnalysisError(msg)


def first(lst, what: str) -> int:
    if not lst:
        raise AnalysisError(f"Select a column for “{what}”.")
    return lst[0]


def opt(v, msg: str) -> int:
    if v is None:
        raise AnalysisError(msg)
    return v


def t_inference(est, null, se, df, conf, alt):
    """Returns (t, p, ci_lo, ci_hi)."""
    t = (est - null) / se
    c = conf / 100.0
    if alt == "two":
        tc = S.t_ppf(1.0 - (1.0 - c) / 2.0, df)
        return t, S.t_p2(t, df), est - tc * se, est + tc * se
    if alt == "less":
        return t, S.t_cdf(t, df), -math.inf, est + S.t_ppf(c, df) * se
    return t, 1.0 - S.t_cdf(t, df), est - S.t_ppf(c, df) * se, math.inf


def z_inference(est, null, se, conf, alt):
    """Returns (z, p, ci_lo, ci_hi)."""
    z = (est - null) / se
    c = conf / 100.0
    if alt == "two":
        zc = S.norm_ppf(1.0 - (1.0 - c) / 2.0)
        return z, 2.0 * (1.0 - S.norm_cdf(abs(z))), est - zc * se, est + zc * se
    if alt == "less":
        zc = S.norm_ppf(c)
        return z, S.norm_cdf(z), -math.inf, est + zc * se
    zc = S.norm_ppf(c)
    return z, 1.0 - S.norm_cdf(z), est - zc * se, math.inf


def ci_str(lo, hi) -> str:
    a = "−∞" if math.isinf(lo) else f4(lo)
    b = "∞" if math.isinf(hi) else f4(hi)
    return f"({a}, {b})"


def ci_title(conf, alt) -> str:
    c = fmt_num(conf)
    return {"two": f"{c}% CI", "less": f"{c}% Upper Bound"}.get(alt, f"{c}% Lower Bound")


def alt_sym(alt) -> str:
    return ALTS[alt][1]


def alt_label(alt) -> str:
    return ALTS[alt][0]
