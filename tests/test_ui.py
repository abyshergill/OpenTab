"""Drive the real PyQt6 widgets offscreen: dialogs, tools, grid editing, undo / redo, themes, project files."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import matplotlib  # noqa: E402

matplotlib.use("QtAgg")

import pytest  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from opentab.analysis import GRAPHS, Kind, Params  # noqa: E402
from opentab.ui.dialogs import AnalysisDialog  # noqa: E402
from opentab.ui.main_window import MainWindow  # noqa: E402
from opentab.ui.tools import ToolDialog  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.load_sample()
    w.show()
    yield w
    w.close()


def run_dialog(win, kind, setup):
    p = Params.new(kind)
    dlg = AnalysisDialog(win, kind, p, win.ws(), win.pal)
    setup(dlg)
    result = {}
    dlg.run_requested.connect(lambda k, pp: win._run_analysis(dlg, k, pp))
    before = len(win.session.entries)
    dlg._run()
    result["error"] = dlg.err_label.text() if not dlg.err.isHidden() else None
    result["added"] = len(win.session.entries) - before
    return dlg, result


def click_col(dlg, name):
    for i in range(dlg.collist.count()):
        it = dlg.collist.item(i)
        if it.text().split("   ")[1].rstrip(" ✓") == name:
            dlg._col_clicked(it)
            return
    raise AssertionError(f"column {name} not listed")


def test_dialog_slot_picking_runs_analysis(win):
    def setup(dlg):
        click_col(dlg, "Diameter")          # Response (single) -> auto-advances to Factor
        click_col(dlg, "Machine")
    dlg, r = run_dialog(win, Kind.OneWayAnova, setup)
    assert r["error"] is None and r["added"] == 1
    assert win.session.entries[-1].title == "One-Way ANOVA"
    assert len(win.session.cards) == 1


def test_numeric_slot_disables_text_columns(win):
    dlg = AnalysisDialog(win, Kind.OneSampleT, Params.new(Kind.OneSampleT), win.ws(), win.pal)
    machine = next(dlg.collist.item(i) for i in range(dlg.collist.count()) if "Machine" in dlg.collist.item(i).text())
    assert not (machine.flags() & Qt.ItemFlag.ItemIsEnabled)


def test_dialog_shows_errors_instead_of_crashing(win):
    dlg, r = run_dialog(win, Kind.Regression, lambda d: None)
    assert r["error"] and r["added"] == 0


def test_every_graph_variant_through_the_gallery(win):
    for kind in GRAPHS + [Kind.TimeSeriesPlot]:
        for v in range(len(kind.variants)):
            def setup(dlg, v=v, kind=kind):
                dlg._pick_variant(v)
                names = {s.which: s for s in dlg.slots}
                for si, s in enumerate(dlg.slots):
                    dlg._activate(si)
                    if s.which == "a":
                        click_col(dlg, "Machine" if kind in (Kind.BarChart, Kind.PieChart) else "Diameter")
                        if s.multi and kind not in (Kind.BarChart,):
                            click_col(dlg, "Weight")
                    elif s.which == "b":
                        click_col(dlg, "Machine" if not s.numeric else "Hours")
                    elif s.which == "c":
                        click_col(dlg, "Batch" if kind == Kind.BarChart else "Machine")
            if kind == Kind.PieChart:
                setup = lambda dlg: click_col(dlg, "Machine")
            dlg, r = run_dialog(win, kind, setup)
            assert r["error"] is None, (kind, v, r["error"])
            assert r["added"] == 1


def test_reslot_options_rebuild_the_form(win):
    dlg = AnalysisDialog(win, Kind.TwoSampleT, Params.new(Kind.TwoSampleT), win.ws(), win.pal)
    assert [s.label for s in dlg.slots] == ["Sample 1", "Sample 2"]
    dlg.p.stacked = True
    dlg._reslot()
    assert [s.label for s in dlg.slots] == ["Response (stacked)", "Subscripts (groups)"]
    click_col(dlg, "Diameter")
    click_col(dlg, "Machine")  # 3 levels -> friendly error
    dlg.run_requested.connect(lambda k, p: win._run_analysis(dlg, k, p))
    dlg._run()
    assert "exactly 2 levels" in dlg.err_label.text()


def test_tools(win):
    t = ToolDialog(win, "Calculator")
    t.target.setText("Ratio")
    t.expr.setPlainText("Weight / Hours")
    t._run_calc()
    ws = win.ws()
    i = ws.find("Ratio")
    assert i is not None and abs(ws.cols[i].values[0] - ws.cols[4].values[0] / ws.cols[3].values[0]) < 1e-9
    t.expr.setPlainText("nosuch + 1")
    t._run_calc()
    assert "Unknown column" in t.err_label.text()

    t = ToolDialog(win, "Random")
    t.seed.setText("7"); t.nrows.setValue(50); t.target.setText("R")
    t._run_random()
    assert len(win.ws().nums(win.ws().find("R"))) == 50

    t = ToolDialog(win, "Pattern")
    t.pstart.setValue(1); t.pend.setValue(3); t.each.setValue(2); t.target.setText("P")
    t._run_pattern()
    assert win.ws().nums(win.ws().find("P")) == [1, 1, 2, 2, 3, 3]

    t = ToolDialog(win, "Standardize")
    t.std_cols.item(1).setCheckState(Qt.CheckState.Checked)
    t._run_std()
    assert win.ws().find("Z_Diameter") is not None

    t = ToolDialog(win, "Stack")
    for k in range(t.stack_cols.count()):
        if t.stack_cols.item(k).text() in ("Hours", "Weight"):
            t.stack_cols.item(k).setCheckState(Qt.CheckState.Checked)
    t._run_stack()
    assert len(win.ws().nums(win.ws().find("Stacked"))) == 120

    t = ToolDialog(win, "Sort")
    t.key.setCurrentText("Diameter")
    t._run_sort()
    d = win.ws().nums(win.ws().find("Diameter"))
    assert d == sorted(d)

    before = len(win.session.entries)
    t = ToolDialog(win, "ProbDist")
    for dist in range(t.pd.count()):
        t.pd.setCurrentIndex(dist)
        t.xs.setText("0.5 1 2")
        t._run_prob()
    assert len(win.session.entries) == before + t.pd.count()


def test_grid_edit_paste_undo_redo(win):
    win.set_view("sheet", 0)
    g = win.grid
    m = g.model_
    m.setData(m.index(0, 2), "12.5")
    assert win.ws().cols[2].values[0] == 12.5
    win.undo()
    assert win.ws().cols[2].values[0] != 12.5
    win.redo()
    assert win.ws().cols[2].values[0] == 12.5
    g.setCurrentIndex(m.index(0, 0))
    QGuiApplication.clipboard().setText("a\t1\nb\t2")
    g.paste()
    assert win.ws().cols[0].values[:2] == ["a", "b"] and win.ws().cols[1].values[:2] == [1.0, 2.0]
    g.selectAll()
    g.clear_selection()
    assert win.ws().used_rows() == 0
    win.undo()
    assert win.ws().used_rows() > 0
    # typing text into a numeric column converts it to text
    m.setData(m.index(3, 2), "hello")
    assert not win.ws().cols[2].numeric


def test_theme_split_palette_and_project_roundtrip(win, tmp_path):
    win.run_demo()
    win.toggle_theme()
    assert not win.dark and len(win.session.cards) == len(win.session.entries)
    win.toggle_split()
    assert win.session.isVisibleTo(win) and win.sheet_panel.isVisibleTo(win)
    cmds = win.all_commands()
    assert len(cmds) > 50
    for _, _, cid in cmds:
        assert cid.startswith(("tool:", "act:")) or Kind(cid)
    win.file = tmp_path / "p.otp"
    win.save_project(False)
    names = [s.name for s in win.project.sheets]
    from opentab.data import Project
    back = Project.from_json(win.file.read_text())
    assert [s.name for s in back.sheets] == names
    win.new_sheet()
    assert len(win.project.sheets) == len(names) + 1
    win.duplicate_sheet(0)
    assert win.project.sheets[1].name.endswith(" copy")
    win.set_zoom(1.3)
    win.clear_session()
    assert not win.session.entries and win.session.welcome is not None


def test_graph_export_and_palette(win, tmp_path):
    from opentab import plotting
    from opentab.analysis import run
    from opentab.output import PlotSpec
    from opentab.ui.palette import CommandPalette
    p = Params.new(Kind.Capability); p.a = [2]; p.lsl = "9.6"; p.usl = "10.4"
    spec = [b for b in run(Kind.Capability, win.ws(), p) if isinstance(b, PlotSpec)][0]
    for ext in ("svg", "png", "pdf"):
        out = tmp_path / f"cap.{ext}"
        plotting.export(spec, str(out), win.pal)
        assert out.stat().st_size > 1000
    assert (tmp_path / "cap.svg").read_text().lstrip().startswith(("<?xml", "<svg"))
    pal = CommandPalette(win, win.all_commands(), win.pal)
    pal.q.setText("control chart")
    labels = [pal.list.item(i).text() for i in range(pal.list.count())]
    assert any("I-MR" in l for l in labels) and any("Xbar-R" in l for l in labels)
    pal.q.setText("zzzz nothing")
    assert pal.list.count() == 0 and not pal.empty.isHidden()
