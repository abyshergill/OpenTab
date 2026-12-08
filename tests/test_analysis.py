"""Correctness tests: textbook values, every analysis on the sample data, the calculator, and SciPy cross-checks."""
import math

import numpy as np
try:
    import pytest
except ImportError:
    pytest = None
try:
    from scipy import stats as st
except ImportError:
    st = None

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


# --------------------------------------------------------------------------------------------- Minitab extensions & GraphStyle
def test_minitab_extra_analyses_and_spc_rules():
    from opentab.data import make_factorial_2level, parse_excel, to_excel
    from opentab.output import COLOR_PRESETS, FONT_FAMILIES, GraphStyle, PlotSpec
    from opentab import plotting
    from opentab.theme import DARK, LIGHT
    from matplotlib.figure import Figure
    import tempfile

    sheets = sample_data()
    manuf, defects, bp, gage = sheets

    # 1-Sample Z & Grubbs Outlier Test
    p = Params.new(K.OneSampleZ); p.a = [2]; p.mu0 = 10.0; p.sigma = 0.15
    assert "Z-Value" in show(K.OneSampleZ, manuf, p)

    p = Params.new(K.OutlierTest); p.a = [2]; p.alpha = 0.05
    assert "Grubbs" in show(K.OutlierTest, manuf, p)

    # PCA & Weibull Reliability
    p = Params.new(K.PCA); p.a = [2, 3, 4]
    assert "Eigenvalue" in show(K.PCA, manuf, p)

    p = Params.new(K.WeibullAnalysis); p.a = [3]
    wt = show(K.WeibullAnalysis, manuf, p)
    assert "Shape" in wt and "Scale" in wt and "MTTF" in wt

    # NP Chart, U Chart, Capability Sixpack, Gage R&R (Crossed MSA)
    p = Params.new(K.NPChart); p.a = [1]; p.subgroup = 100
    assert run(K.NPChart, defects, p)
    p = Params.new(K.UChart); p.a = [1]; p.subgroup = 10
    assert run(K.UChart, defects, p)

    p = Params.new(K.CapabilitySixpack); p.a = [2]; p.lsl = "9.6"; p.usl = "10.4"; p.subgroup = 5
    six = run(K.CapabilitySixpack, manuf, p)
    assert sum(1 for b in six if isinstance(b, PlotSpec)) >= 4

    p = Params.new(K.GageRR); p.a = [2]; p.c = 0; p.d = 1; p.tolerance = "1.0"
    grr = show(K.GageRR, gage, p)
    assert "Total Gage R&R" in grr and "Repeatability" in grr and "Distinct Categories (ndc)" in grr

    # 2^k Factorial DOE creation & analysis
    doe = make_factorial_2level([("Temp", 100, 150), ("Press", 20, 40)], replicates=2, randomize=False)
    for r in range(doe.used_rows()):
        doe.cols[-1].values[r] = 10.0 + 0.3 * doe.cols[4].values[r] - 0.2 * doe.cols[5].values[r] + (r % 3) * 0.4
    p = Params.new(K.FactorialAnova); p.a = [6]; p.b = [4, 5]
    ft = show(K.FactorialAnova, doe, p)
    assert "Coded Coefficients" in ft or "Effect" in ft

    # Worksheet Minitab data transforms & '*' missing token + Excel roundtrip
    mcopy = manuf.clone()
    created = mcopy.unstack_by(2, 0, "Dia")
    assert len(created) == 3
    tr = manuf.transpose_sheet([2, 3])
    assert tr.used_rows() == 2
    sub = manuf.subset_sheet([r < 10 for r in range(manuf.used_rows())])
    assert sub.used_rows() == 10

    c = Column("NumCol", True, [1.0, 2.0])
    c.set_str(1, "*")
    assert c.numeric and c.values[1] is None

    with tempfile.TemporaryDirectory() as td:
        xp = f"{td}/test.xlsx"
        to_excel(manuf, xp)
        loaded = parse_excel(xp)
        assert len(loaded) == 1 and loaded[0].used_rows() == manuf.used_rows()

    # Post-creation GraphStyle customization (colors, presets, custom series colors, fonts, spines, HTML SVG export)
    spec = next(b for b in six if isinstance(b, PlotSpec))
    for preset_key in COLOR_PRESETS:
        spec.style = GraphStyle(
            palette_name=preset_key,
            custom_colors={0: "#e11d48"},
            bg_color="#ffffff" if preset_key == "mono" else "",
            font_family=FONT_FAMILIES[2],
            title_size=14.0,
            title_bold=True,
            title_italic=True,
            title_align="center",
            subtitle="Customized Subtitle",
            label_size=11.0,
            tick_size=9.5,
            line_scale=1.35,
            marker_scale=1.25,
            bar_alpha=0.75,
            grid_style="dotted",
            spine_style="clean",
            legend_pos="upper right",
        )
        d_rt = GraphStyle.from_dict(spec.style.to_dict())
        assert d_rt.palette_name == preset_key and d_rt.custom_colors[0] == "#e11d48"
        for pal in (DARK, LIGHT):
            fig = Figure(figsize=(6, 4))
            plotting.render(spec, fig, pal)
    html_out = plotting.entries_to_html([OutputEntry(1, "Sixpack", "Manufacturing", six)], LIGHT)
    assert "<svg" in html_out and "Customized Subtitle" in html_out



def test_mcp_server_bridge_and_cli():
    import json
    import subprocess
    import sys
    import tempfile
    import urllib.request
    from pathlib import Path
    from opentab.mcp_server import DesktopBridgeServer, OpenTabEngine, build_client_configs

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        env = dict(**__import__("os").environ, OPENTAB_HOME=str(tdir / "home"))

        # 1) Verify client config generation for Claude Code, Claude Desktop, and Codex
        cfgs = build_client_configs(8765)
        assert "claude mcp add opentab" in cfgs["claude_code"]
        assert '"mcpServers"' in cfgs["claude_desktop"]
        assert "[mcp_servers.opentab]" in cfgs["codex"]

        # 2) Test real stdio MCP server subprocess (newline JSON-RPC 2.0, like Claude Code / Claude Desktop / Codex)
        main_py = str(Path(__file__).resolve().parent.parent / "main.py")
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "opentab_load_data", "arguments": {"source": "sample"}}},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "opentab_run_analysis",
                    "arguments": {
                        "kind": "CapabilitySixpack",
                        "sheet": "Manufacturing",
                        "a": "Diameter",
                        "lsl": "9.6",
                        "usl": "10.4",
                        "color_scheme": "minitab",
                        "output_dir": str(tdir / "graphs"),
                        "return_base64_png": True,
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "opentab_style_or_export_graph",
                    "arguments": {
                        "color_scheme": "vibrant",
                        "font_family": "DejaVu Serif",
                        "graph_format": "svg",
                        "output_dir": str(tdir / "graphs_svg"),
                    },
                },
            },
        ]
        stdin_payload = "".join(json.dumps(r) + "\n" for r in reqs)
        proc = subprocess.run(
            [sys.executable, main_py, "--mcp", "--headless"],
            input=stdin_payload,
            text=True,
            capture_output=True,
            env=env,
            check=True,
        )
        lines = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
        assert len(lines) == 5  # notification produces no response
        assert lines[0]["result"]["serverInfo"]["name"] == "opentab"
        assert len(lines[1]["result"]["tools"]) == 7
        run_content = lines[3]["result"]["content"]
        run_json = json.loads(run_content[0]["text"])
        assert run_json["kind"] == "CapabilitySixpack"
        assert "Cpk" in run_json["stats"]
        assert len(run_json["graphs"]) >= 4
        assert any(c["type"] == "image" for c in run_content)  # Base64 PNG block returned!
        for g in run_json["graphs"]:
            assert Path(g["path"]).exists() and Path(g["path"]).stat().st_size > 1000

        styled_json = json.loads(lines[4]["result"]["content"][0]["text"])
        assert len(styled_json["updated_graphs"]) >= 4
        assert Path(styled_json["updated_graphs"][0]["path"]).suffix == ".svg"

        # 3) Test Live Bridge Server + automatic CLI/MCP proxy attachment
        import os
        old_home = os.environ.get("OPENTAB_HOME")
        os.environ["OPENTAB_HOME"] = str(tdir / "home")
        live_eng = OpenTabEngine(win=None)
        bridge = DesktopBridgeServer(lambda fn: fn())
        try:
            port = bridge.start(preferred_port=18865, engine=live_eng)
            # Direct Streamable HTTP MCP POST /mcp
            http_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps({"jsonrpc": "2.0", "id": 99, "method": "tools/list"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(http_req, timeout=5) as resp:
                http_res = json.loads(resp.read().decode("utf-8"))
                assert len(http_res["result"]["tools"]) == 7

            # CLI `run` auto-attaching to the live bridge!
            cli_out_dir = tdir / "cli_graphs"
            cproc = subprocess.run(
                [
                    sys.executable, main_py, "--cli", "run",
                    "--data", "sample", "--sheet", "Gage R&R (MSA)",
                    "--kind", "GageRR", "--a", "Measurement", "--c", "Part", "--d", "Operator",
                    "--scheme", "ocean", "--out", str(cli_out_dir),
                ],
                text=True,
                capture_output=True,
                env=env,
                check=True,
            )
            cli_json = json.loads(cproc.stdout)
            assert cli_json["kind"] == "GageRR"
            assert len(cli_json["graphs"]) == 4
            assert bridge.call_count >= 2  # Proves CLI attached to the Live Bridge!
            assert len(live_eng.entries) == 1
        finally:
            bridge.stop()
            if old_home is None:
                os.environ.pop("OPENTAB_HOME", None)
            else:
                os.environ["OPENTAB_HOME"] = old_home


# ===================================================================== Column Header Model & Minitab Assistant Suite
from opentab import analysis as AN, output as O
Kind = K
def test_column_tags_and_custom_names():
    from opentab.data import is_default_col_name

    assert is_default_col_name("")
    assert is_default_col_name("C1")
    assert is_default_col_name("c12-T")
    assert not is_default_col_name("Diameter")
    assert not is_default_col_name("Machine")

    ws = Worksheet.new("Worksheet 1", 4, 20)
    # Blank default worksheet: tags are C1..C4, custom names are all empty '' (never duplicate 'C1')
    assert [ws.col_tag(i) for i in range(4)] == ["C1", "C2", "C3", "C4"]
    assert [ws.custom_col_name(i) for i in range(4)] == ["", "", "", ""]

    # Entering text 'M' in C2 converts to C2-T while keeping custom_col_name '' (fixes C2-T / C2 duplication!)
    ws.cols[1].set_str(0, "M")
    assert ws.col_tag(1) == "C2-T"
    assert ws.custom_col_name(1) == ""
    assert ws.col_label(1) == "C2"  # Formulas & fallback labels still resolve C2

    # Naming C2 -> 'Machine'
    ws.cols[1].name = "Machine"
    assert ws.col_tag(1) == "C2-T"
    assert ws.custom_col_name(1) == "Machine"

    # Inserting a column at index 1 shifts Machine to C3-T and keeps unnamed columns aligned to C1, C2, C4, C5
    ws.insert_col(1)
    assert [ws.col_tag(i) for i in range(5)] == ["C1", "C2", "C3-T", "C4", "C5"]
    assert [ws.custom_col_name(i) for i in range(5)] == ["", "", "Machine", "", ""]
    assert [ws.col_label(i) for i in range(5)] == ["C1", "C2", "Machine", "C4", "C5"]

    # Deleting column 1 restores Machine to C2-T and keeps unnamed columns aligned
    ws.delete_col(1)
    assert [ws.col_tag(i) for i in range(4)] == ["C1", "C2-T", "C3", "C4"]
    assert [ws.custom_col_name(i) for i in range(4)] == ["", "Machine", "", ""]


def test_before_after_capability_and_spc_and_rendering():
    from opentab import plotting
    from opentab.theme import DARK, LIGHT

    rng = np.random.default_rng(123)
    before = list(10.18 + 0.16 * rng.standard_normal(40))
    after = list(10.01 + 0.07 * rng.standard_normal(40))
    ws = Worksheet.from_columns(
        "Improvement",
        [
            ("Baseline", True, before),
            ("Improved", True, after),
            ("StackedVal", True, before + after),
            ("Stage", False, ["Before"] * 40 + ["After"] * 40),
        ],
    )

    # 1. Unstacked BeforeAfterCapability
    p_cap = Params.new(Kind.BeforeAfterCapability)
    p_cap.a = [0]
    p_cap.b = [1]
    p_cap.lsl = "9.6"
    p_cap.target = "10.0"
    p_cap.usl = "10.4"
    blocks_cap = AN.run(Kind.BeforeAfterCapability, ws, p_cap)
    plots_cap = [b for b in blocks_cap if isinstance(b, O.PlotSpec)]
    assert len(plots_cap) == 2
    for pl in plots_cap:
        svg_dark = plotting.spec_to_svg(pl, DARK)
        assert "<svg" in svg_dark

    # 2. Stacked BeforeAfterCapability (Stage column 'Before' / 'After' — note 'After' < 'Before' alphabetically!)
    p_cap_s = p_cap.clone()
    p_cap_s.stacked = True
    p_cap_s.a = [2]
    p_cap_s.c = 3
    blocks_cap_s = AN.run(Kind.BeforeAfterCapability, ws, p_cap_s)
    assert "Before vs After" in blocks_cap_s[0].text

    # 3. BeforeAfterSPC (I-MR, subgroup = 1)
    p_spc = Params.new(Kind.BeforeAfterSPC)
    p_spc.a = [0]
    p_spc.b = [1]
    p_spc.subgroup = 1
    blocks_spc = AN.run(Kind.BeforeAfterSPC, ws, p_spc)
    plots_spc = [b for b in blocks_spc if isinstance(b, O.PlotSpec)]
    assert len(plots_spc) == 2
    svg = plotting.spec_to_svg(plots_spc[0], LIGHT)
    assert "<svg" in svg

    # 4. BeforeAfterSPC (Xbar-R, subgroup = 5, stacked)
    p_spc5 = Params.new(Kind.BeforeAfterSPC)
    p_spc5.stacked = True
    p_spc5.a = [2]
    p_spc5.c = 3
    p_spc5.subgroup = 5
    blocks_spc5 = AN.run(Kind.BeforeAfterSPC, ws, p_spc5)
    assert "Xbar-R (Subgroup 5)" in blocks_spc5[0].text


def test_all_assistant_menu_workflows():
    from opentab.assistant_workflows import ASSISTANT_MENU_STRUCTURE, ASSISTANT_TOPICS, run_assistant_branch

    # Verify exact Minitab Assistant menu structure (9 top-level items including DOE submenu + 2 separators)
    keys_seen = []
    for item in ASSISTANT_MENU_STRUCTURE:
        if item == "separator":
            continue
        if isinstance(item, tuple) and item[0].startswith("submenu:"):
            for sk, _ in item[1]:
                keys_seen.append(sk)
        else:
            keys_seen.append(item[0])
    assert keys_seen == [
        "msa", "capability", "graphical", "hypothesis", "regression",
        "doe_plan", "doe_analyze", "ba_capability", "ba_spc", "control_charts",
    ]
    assert set(keys_seen) == set(ASSISTANT_TOPICS.keys())

    sheets = sample_data()
    mfg = next(s for s in sheets if s.name == "Manufacturing")
    defects = next(s for s in sheets if s.name == "Defects")
    bp = next(s for s in sheets if s.name == "Blood Pressure")
    msa_ws = next(s for s in sheets if "Gage" in s.name)

    # 1. MSA: Gage R&R + Gage Bias
    p = Params.new(Kind.GageRR); p.a = [2]; p.c = 0; p.d = 1; p.tolerance = "2.0"
    t, b, nw = run_assistant_branch("gage_rr", msa_ws, p)
    assert nw is None and any(isinstance(x, O.PlotSpec) for x in b)

    p = Params.new(Kind.OneSampleT); p.a = [2]; p.mu0 = 10.0
    t, b, _ = run_assistant_branch("gage_bias", msa_ws, p)
    assert "Bias" in t

    # 2. Capability: Normal + Binomial + Poisson
    p = Params.new(Kind.CapabilitySixpack); p.a = [mfg.find("Diameter")]; p.lsl = "9.6"; p.usl = "10.4"
    _, b, _ = run_assistant_branch("cap_normal", mfg, p)
    assert any(isinstance(x, O.Heading) and "Report Card" in x.text for x in b)

    attr_ws = Worksheet.from_columns("Attr", [("Defectives", True, [2, 1, 3, 0, 2, 1, 4, 2, 1, 2]), ("LotSize", True, [100]*10)])
    p = Params.new(Kind.PChart); p.a = [0]; p.b = [1]
    _, b, _ = run_assistant_branch("cap_binomial", attr_ws, p, {"target_pct": 3.0})
    assert any(isinstance(x, O.Stats) for x in b)

    p = Params.new(Kind.UChart); p.a = [0]; p.b = [1]
    _, b, _ = run_assistant_branch("cap_poisson", attr_ws, p, {"target_dpu": 0.05})
    assert any(isinstance(x, O.Stats) for x in b)

    # 3. Graphical Analysis (all 5 branches)
    p = Params(); p.a = [mfg.find("Diameter")]
    run_assistant_branch("graph_dist", mfg, p)
    p = Params(); p.a = [mfg.find("Diameter")]; p.c = mfg.find("Machine")
    run_assistant_branch("graph_groups", mfg, p)
    p = Params(); p.a = [mfg.find("Diameter")]
    run_assistant_branch("graph_time", mfg, p)
    p = Params(); p.a = [mfg.find("Weight")]; p.b = [mfg.find("Hours")]
    run_assistant_branch("graph_xy", mfg, p)
    p = Params(); p.a = [0]; p.b = [1] if len(defects.cols) > 1 and defects.cols[1].numeric else []
    run_assistant_branch("graph_pareto", defects, p)

    # 4. Regression: Auto Quadratic selection when Y = X^2!
    xs = [float(i) for i in range(-6, 7)]
    ys = [2.0 + 0.5 * x + 1.4 * x * x + (0.05 if i % 2 else -0.05) for i, x in enumerate(xs)]
    qws = Worksheet.from_columns("Quad", [("X", True, xs), ("Y", True, ys)])
    p = Params.new(Kind.FittedLine); p.a = [1]; p.b = [0]
    t_reg, b_reg, _ = run_assistant_branch("reg_simple", qws, p)
    assert "Quadratic" in t_reg

    p_m = Params.new(Kind.Regression); p_m.a = [mfg.find("Weight")]; p_m.b = [mfg.find("Diameter"), mfg.find("Hours")]
    run_assistant_branch("reg_multiple", mfg, p_m)

    # 5. DOE Plan & Create -> DOE Analyze & Interpret (+ Response Optimizer!)
    _, b_plan, doe_ws = run_assistant_branch(
        "doe_create_2k",
        mfg,
        Params(),
        {"factors": [("Temp", 100.0, 200.0), ("Press", 20.0, 40.0)], "replicates": 2, "center_pts": 0, "randomize": False, "sheet_name": "DOE Test"},
    )
    assert doe_ws is not None and doe_ws.used_rows() == 8
    resp_idx = doe_ws.find("Response")
    t_idx, p_idx = doe_ws.find("Temp"), doe_ws.find("Press")
    for r in range(8):
        tv, pv = doe_ws.cols[t_idx].values[r], doe_ws.cols[p_idx].values[r]
        doe_ws.cols[resp_idx].set_str(r, str(50.0 + 0.2 * tv + 0.8 * pv + (0.1 if r < 4 else -0.1)))
    p_da = Params.new(Kind.FactorialAnova); p_da.a = [resp_idx]; p_da.b = [t_idx, p_idx]
    _, b_da, _ = run_assistant_branch("doe_interpret", doe_ws, p_da, {"doe_goal": "maximize"})
    assert any(isinstance(x, O.Heading) and "Response Optimizer" in x.text for x in b_da)

    # 6. Hypothesis Tests + Control Charts
    p_h = Params.new(Kind.PairedT); p_h.a = [0]; p_h.b = [1]
    run_assistant_branch("hyp_paired", bp, p_h)
    p_cc = Params.new(Kind.IMR); p_cc.a = [mfg.find("Diameter")]
    run_assistant_branch("cc_imr", mfg, p_cc)
