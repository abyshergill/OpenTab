"""Correctness tests: textbook values, every analysis on the sample data, the calculator, and SciPy cross-checks."""
import math

import numpy as np
import pytest
from scipy import stats as st

from opentab import calc
from opentab.analysis import AnalysisError, Kind as K, Params, run
from opentab.analysis.common import has_groups
from opentab.data import Column, Project, Worksheet, fmt_num, parse_delimited, sample_data, to_csv
from opentab.output import OutputEntry, Table, entry_to_text


def ws(cols):
    return Worksheet.from_columns("t", [(n, isinstance(v[0], (int, float)), list(v)) for n, v in cols])


def show(k, w, p):
    return entry_to_text(OutputEntry(0, k.title, "", run(k, w, p)))


def tables(k, w, p):
    return [b for b in run(k, w, p) if isinstance(b, Table)]


def cell(tbl, row_label, header):
    j = tbl.headers.index(header)
    for r in tbl.rows:
        if r[0] == row_label:
            return r[j]
    raise KeyError(row_label)


# --------------------------------------------------------------------------------------------- known values
def test_known_values():
    w = ws([("x", [float(v) for v in range(1, 11)])])
    p = Params.new(K.OneSampleT); p.a = [0]; p.mu0 = 5.0
    t = show(K.OneSampleT, w, p)
    assert "0.52223" in t and "0.614" in t, t

    w = ws([("x", [1., 2., 3., 4., 5.]), ("y", [2., 4., 5., 4., 5.])])
    p = Params.new(K.Regression); p.a = [1]; p.b = [0]; p.flag2 = False
    t = show(K.Regression, w, p)
    assert "2.2 + 0.6" in t and "60.00%" in t and "2.1213" in t and "0.124" in t, t

    resp, grp = [], []
    for g, vals in [(1., [6., 8., 4., 5., 3., 4.]), (2., [8., 12., 9., 11., 6., 8.]), (3., [13., 9., 11., 8., 7., 12.])]:
        resp += vals; grp += [g] * len(vals)
    w = ws([("y", resp), ("g", grp)])
    p = Params.new(K.OneWayAnova); p.a = [0]; p.c = 1
    t = show(K.OneWayAnova, w, p)
    assert "9.2647" in t or "9.265" in t, t
    p2 = Params.new(K.TwoWayAnova); p2.a = [0]; p2.c = 1; p2.d = 1
    with pytest.raises(AnalysisError):
        run(K.TwoWayAnova, w, p2)  # same factor twice -> clean error, not a crash

    w = ws([("a", [1., 2., 3., 4., 5.]), ("b", [2., 1., 4., 3., 5.])])
    p = Params.new(K.Correlation); p.a = [0, 1]
    assert "0.8" in show(K.Correlation, w, p)


def test_fmt_num():
    assert fmt_num(2.2) == "2.2"
    assert fmt_num(0.52223) == "0.52223"
    assert fmt_num(123456.789) == "123457"
    assert fmt_num(0.0) == "0"
    assert fmt_num(1e-6) == "1.00000e-06"
    assert fmt_num(float("nan")) == "*"


# --------------------------------------------------------------------------------------------- every analysis runs
def test_every_analysis_runs_on_sample_data():
    sheets = sample_data()
    m = sheets[0]
    machine, batch, dia, hrs, wt = 0, 1, 2, 3, 4

    def mk(k, **kw):
        p = Params.new(k)
        for a, v in kw.items():
            setattr(p, a, v)
        return k, p

    cases = [
        mk(K.Descriptive, a=[dia, wt], c=machine), mk(K.Tally, a=[machine]), mk(K.OneSampleT, a=[dia], mu0=10.0),
        mk(K.TwoSampleT, a=[hrs], b=[wt]), mk(K.PairedT, a=[hrs], b=[wt]), mk(K.OneProp), mk(K.TwoProp),
        mk(K.Correlation, a=[dia, hrs, wt]), mk(K.Covariance, a=[dia, hrs, wt]), mk(K.Normality, a=[dia]),
        mk(K.ChiSquare, a=[machine], c=batch), mk(K.Variances, a=[dia], c=machine), mk(K.Regression, a=[wt], b=[hrs, dia]),
        mk(K.FittedLine, a=[wt], b=[hrs], degree=2), mk(K.OneWayAnova, a=[dia], c=machine),
        mk(K.TwoWayAnova, a=[dia], c=machine, d=batch, flag1=False), mk(K.MannWhitney, a=[hrs], b=[wt]),
        mk(K.KruskalWallis, a=[dia], c=machine), mk(K.Wilcoxon, a=[dia], mu0=10.0), mk(K.RunChart, a=[dia]),
        mk(K.IMR, a=[dia]), mk(K.XbarR, a=[dia], subgroup=5), mk(K.XbarS, a=[dia], subgroup=5), mk(K.CChart, a=[batch]),
        mk(K.Capability, a=[dia], lsl="9.5", usl="10.5"), mk(K.TimeSeriesPlot, a=[dia]), mk(K.MovingAverage, a=[dia]),
        mk(K.MovingAverage, a=[dia], flag1=True), mk(K.ExpSmooth, a=[dia]), mk(K.Acf, a=[dia]),
        mk(K.Scatter, a=[wt], b=[hrs], c=machine), mk(K.Histogram, a=[dia]), mk(K.Boxplot, a=[dia], c=machine),
        mk(K.IndividualValue, a=[dia], c=machine), mk(K.IntervalPlot, a=[dia], c=machine), mk(K.ProbPlot, a=[dia]),
        mk(K.BarChart, a=[machine]), mk(K.PieChart, a=[machine]), mk(K.MatrixPlot, a=[dia, hrs, wt]),
        mk(K.ColumnStats, a=[dia]), mk(K.SampleSize), mk(K.SampleSize, ss_mode=1, flag1=True),
    ]
    for k, p in cases:
        b = run(k, m, p)
        assert b, f"{k.title} produced no output"

    d = sheets[1]
    p = Params.new(K.Pareto); p.a = [0]; p.b = [1]
    run(K.Pareto, d, p)
    p = Params.new(K.PChart); p.a = [1]; p.subgroup = 100
    run(K.PChart, d, p)
    bp = sheets[2]
    p = Params.new(K.PairedT); p.a = [0]; p.b = [1]
    run(K.PairedT, bp, p)


def test_every_graph_variant_runs():
    m = sample_data()[0]
    machine, batch, dia, hrs, wt = 0, 1, 2, 3, 4
    for k in [K.Scatter, K.LinePlot, K.Histogram, K.Boxplot, K.IndividualValue, K.IntervalPlot, K.TimeSeriesPlot,
              K.ProbPlot, K.BarChart, K.MatrixPlot]:
        for v in range(len(k.variants)):
            p = Params.new(k)
            p.variant = v
            p.a = [dia, wt]
            p.b = [machine, batch] if k in (K.Boxplot, K.IndividualValue, K.IntervalPlot) else [hrs]
            p.c = machine
            if k == K.BarChart:
                p.a = [machine]; p.c = batch
                for fn in (False, True):
                    p.bars_fn = fn; p.b = [wt]
                    assert run(k, m, p)
                continue
            if k == K.ProbPlot:
                for dist in range(3):
                    p.dist = dist
                    assert run(k, m, p)
                continue
            if k == K.Scatter:
                p.overlay = True
            assert run(k, m, p), (k, v)


def test_errors_are_friendly():
    m = sample_data()[0]
    with pytest.raises(AnalysisError):
        run(K.Regression, m, Params.new(K.Regression))
    p = Params.new(K.Capability); p.a = [2]
    with pytest.raises(AnalysisError):
        run(K.Capability, m, p)
    p.lsl, p.usl = "11", "9"
    with pytest.raises(AnalysisError):
        run(K.Capability, m, p)


# --------------------------------------------------------------------------------------------- calculator
def test_calculator():
    w = ws([("a", [1., 2., 3., 4.]), ("b", [10., 20., 30., 40.])])
    assert calc.eval_column("(a + b) * 2 - mean(a)", w) == [19.5, 41.5, 63.5, 85.5]
    assert calc.eval_column("if(a > 2, 1, 0)", w) == [0., 0., 1., 1.]
    with pytest.raises(calc.CalcError):
        calc.eval_column("a +", w)
    with pytest.raises(calc.CalcError):
        calc.eval_column("nosuch + 1", w)
    assert calc.eval_column("2^3^2", w)[0] == 512.0
    assert calc.eval_column("lag(a)", w) == [None, 1., 2., 3.]
    assert calc.eval_column("cumsum(a)", w) == [1., 3., 6., 10.]
    assert calc.eval_column("C2 / 10", w) == [1., 2., 3., 4.]
    assert calc.eval_column("row()", w) == [1., 2., 3., 4.]
    assert calc.eval_column("ln(a - 1)", w)[0] is None  # -inf -> missing


# --------------------------------------------------------------------------------------------- data layer
def test_csv_roundtrip_and_project_json():
    w = parse_delimited("x,name\n1,a\n2.5,b\n,c\n", "t")
    assert w.cols[0].numeric and not w.cols[1].numeric
    assert w.cols[0].values[:3] == [1.0, 2.5, None]
    assert to_csv(w).splitlines()[:3] == ["x,name", "1,a", "2.5,b"]
    proj = Project(sample_data())
    back = Project.from_json(proj.to_json())
    assert back.sheets[0].cols[2].values == proj.sheets[0].cols[2].values
    assert back.sheets[0].cols[0].values == proj.sheets[0].cols[0].values
    # The Rust build's serde layout loads too.
    rust = '{"sheets":[{"name":"S","cols":[{"name":"A","values":{"Num":[1.0,null]}},{"name":"B","values":{"Text":["x",""]}}],"rows":2}]}'
    r = Project.from_json(rust)
    assert r.sheets[0].cols[0].values == [1.0, None] and r.sheets[0].cols[1].values == ["x", ""]


def test_column_editing():
    c = Column("C1", True, [None] * 5)
    c.set_str(0, "3.5")
    assert c.numeric and c.values[0] == 3.5
    c.set_str(1, "abc")
    assert not c.numeric and c.values[0] == "3.5" and c.values[1] == "abc"
    assert c.to_numeric() == 1 and c.values[0] == 3.5 and c.values[1] is None


# --------------------------------------------------------------------------------------------- SciPy cross-checks
A = [12.1, 13.4, 11.8, 14.2, 15.1, 12.9, 13.3, 14.8, 12.2, 13.9]
B = [14.5, 15.2, 13.9, 16.1, 15.8, 14.9, 16.4, 15.5, 14.1, 17.0, 15.3]
C = [10.2, 11.5, 12.0, 9.8, 10.9, 11.1, 12.4, 10.0]


def _xws():
    y, g = [], []
    for name, v in (("a", A), ("b", B), ("c", C)):
        y += v; g += [name] * len(v)
    return Worksheet.from_columns("t", [("y", True, y), ("g", False, g), ("a", True, A), ("b", True, B), ("c", True, C)])


def _num(s):
    return float(s)


def test_against_scipy_welch_and_mannwhitney():
    w = _xws()
    p = Params.new(K.TwoSampleT); p.a = [2]; p.b = [3]
    t = tables(K.TwoSampleT, w, p)[-1]
    ref = st.ttest_ind(A, B, equal_var=False)
    assert abs(_num(t.rows[0][2]) - ref.statistic) < 1e-3
    assert abs(_num(t.rows[0][4]) - ref.pvalue) < 1e-3
    p = Params.new(K.MannWhitney); p.a = [2]; p.b = [3]
    out = run(K.MannWhitney, w, p)
    stats = dict(next(b for b in out if hasattr(b, "items") and isinstance(b.items, list) and b.items and isinstance(b.items[0], tuple)).items)
    ref = st.mannwhitneyu(A, B, alternative="two-sided", method="asymptotic", use_continuity=True)
    assert abs(_num(stats["P-Value"]) - ref.pvalue) < 1e-3


def test_against_scipy_kruskal_levene_bartlett_anova():
    w = _xws()
    p = Params.new(K.KruskalWallis); p.a = [0]; p.c = 1
    t = tables(K.KruskalWallis, w, p)[-1]
    ref = st.kruskal(A, B, C)
    assert abs(_num(cell(t, "Adjusted for ties", "H")) - ref.statistic) < 1e-3
    p = Params.new(K.Variances); p.a = [0]; p.c = 1
    t = tables(K.Variances, w, p)[-1]
    lev = st.levene(A, B, C, center="median")
    bart = st.bartlett(A, B, C)
    assert abs(_num(cell(t, "Levene (any continuous)", "Test Statistic")) - lev.statistic) < 1e-3
    assert abs(_num(cell(t, "Bartlett (normal data)", "Test Statistic")) - bart.statistic) < 1e-3
    p = Params.new(K.OneWayAnova); p.a = [0]; p.c = 1
    t = tables(K.OneWayAnova, w, p)[0]
    assert abs(_num(t.rows[0][4]) - st.f_oneway(A, B, C).statistic) < 1e-3


def test_against_scipy_tukey():
    w = _xws()
    p = Params.new(K.OneWayAnova); p.a = [0]; p.c = 1
    t = [x for x in tables(K.OneWayAnova, w, p) if "Difference of Levels" in x.headers][0]
    ref = st.tukey_hsd(A, B, C)
    lo, hi = ref.confidence_interval(0.95)
    # row "b − a" == mean(B) - mean(A) == -(A - B)
    ci = t.rows[0][3].strip("()").split(", ")
    assert abs(_num(ci[0]) - (-hi[0][1])) < 1e-3 and abs(_num(ci[1]) - (-lo[0][1])) < 1e-3
    assert abs(_num(t.rows[0][5]) - ref.pvalue[0][1]) < 2e-3 or ref.pvalue[0][1] < 0.0005


def test_against_scipy_wilcoxon_normality_chisq_binom():
    w = _xws()
    p = Params.new(K.Wilcoxon); p.a = [2]; p.mu0 = 13.0
    t = tables(K.Wilcoxon, w, p)[-1]
    ref = st.wilcoxon(np.array(A) - 13.0, method="approx", correction=True)
    n = len(A)
    wplus = n * (n + 1) / 2 - ref.statistic if ref.statistic < n * (n + 1) / 4 else ref.statistic
    assert abs(_num(t.rows[0][3]) - max(wplus, n * (n + 1) / 2 - wplus)) < 1e-9 or abs(_num(t.rows[0][3]) - wplus) < 1e-9
    assert abs(_num(t.rows[0][4]) - ref.pvalue) < 2e-3

    p = Params.new(K.Normality); p.a = [0]
    t = tables(K.Normality, w, p)[0]
    y = A + B + C
    jb = st.jarque_bera(y)
    assert abs(_num(cell(t, "Jarque-Bera", "Statistic")) - jb.statistic) < 1e-3
    ad = st.anderson(y, dist="norm", method="interpolate")
    assert abs(_num(cell(t, "Anderson-Darling", "Statistic")) - ad.statistic) < 1e-3

    tw = Worksheet.from_columns("t", [("x", True, [10., 30.]), ("y", True, [20., 40.]), ("z", True, [15., 12.])])
    p = Params.new(K.ChiSquare); p.flag1 = True; p.a = [0, 1, 2]
    t = tables(K.ChiSquare, tw, p)[-1]
    chi, pv, _, _ = st.chi2_contingency([[10, 20, 15], [30, 40, 12]], correction=False)
    assert abs(_num(cell(t, "Pearson", "Chi-Square")) - chi) < 1e-3

    p = Params.new(K.OneProp); p.events1 = 7; p.trials1 = 20; p.p0 = 0.5
    t = tables(K.OneProp, w, p)[-1]
    assert abs(_num(cell(t, "Exact", "P-Value")) - st.binomtest(7, 20, 0.5).pvalue) < 1e-3


def test_regression_matches_numpy():
    m = sample_data()[0]
    p = Params.new(K.Regression); p.a = [4]; p.b = [3, 2]; p.flag2 = False
    t = [x for x in tables(K.Regression, m, p) if x.headers[0] == "Term"][0]
    y = np.array(m.nums(4)); X = np.column_stack([np.ones(len(y)), m.nums(3), m.nums(2)])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    for i in range(3):
        assert abs(_num(t.rows[i][1]) - beta[i]) < 1e-3 * max(1, abs(beta[i]))
