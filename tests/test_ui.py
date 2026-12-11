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
        assert cid.startswith(("tool:", "act:", "assistant:")) or Kind(cid)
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



def test_graph_style_editor_and_minitab_tools(win, tmp_path):
    from opentab.analysis import run
    from opentab.output import PlotSpec
    from opentab.ui.graph_editor import GraphStyleDialog

    p = Params.new(Kind.CapabilitySixpack)
    p.a = [2]; p.lsl = "9.6"; p.usl = "10.4"; p.subgroup = 5
    win.add_output(Kind.CapabilitySixpack.title, run(Kind.CapabilitySixpack, win.ws(), p))
    card = win.session.cards[-1]
    assert len(card.plot_canvases) >= 4
    cv0 = card.plot_canvases[0]

    dlg = GraphStyleDialog(win, cv0.spec, win.pal, sibling_count=len(card.plot_canvases))
    dlg.preset_cb.setCurrentIndex(1)  # Minitab Classic
    dlg.ed_title.setText("Custom Capability Title")
    dlg.ed_sub.setText("Line 1 Qualification")
    dlg.font_cb.setCurrentText("DejaVu Serif")
    dlg.sp_tsize.setValue(14.0)
    dlg._set_series_color(0, "#e11d48")
    dlg.apply_all_cb.setChecked(True)
    dlg.apply_to(cv0.spec, style_only=False)
    for other in card.plot_canvases[1:]:
        dlg.apply_to(other.spec, style_only=True)
        other.refresh_plot()
    cv0.refresh_plot()
    assert cv0.spec.title == "Custom Capability Title"
    assert cv0.spec.style.palette_name == "minitab"
    assert card.plot_canvases[1].spec.style.font_family == "DejaVu Serif"

    # Quick color scheme & reset on PlotCanvas
    cv0._quick_scheme("vibrant")
    assert cv0.spec.style.palette_name == "vibrant"
    cv0.reset_style()
    assert cv0.spec.style.palette_name == "theme"

    # New Minitab Data & DOE tools
    t = ToolDialog(win, "Unstack")
    t.u_val.setCurrentIndex(2); t.u_sub.setCurrentIndex(0)
    t._run_unstack()
    assert any(c.name.startswith("Diameter_") for c in win.ws().cols)

    t = ToolDialog(win, "Subset")
    t.sub_expr.setText("Diameter > 10.0")
    t._run_subset()
    assert win.ws().name.endswith("(Subset)")

    t = ToolDialog(win, "CreateDOE")
    t._run_create_doe()
    assert "StdOrder" in [c.name for c in win.ws().cols]



def test_split_one_click_switching_and_nav_columns(win):
    # Starts unsplit; columns list in navigator hidden by default
    assert not win.split
    assert not win.show_nav_columns

    # 1. Click Left/Right split -> immediately splits Horizontally
    win.tb_split_h.trigger()
    assert win.split and not win.split_vertical
    assert win.splitter.orientation() == Qt.Orientation.Horizontal
    assert win.tb_split_h.isChecked() and not win.tb_split_v.isChecked()

    # 2. Click Top/Bottom split -> switches directly in ONE click to Vertical (no double-click needed)
    win.tb_split_v.trigger()
    assert win.split and win.split_vertical
    assert win.splitter.orientation() == Qt.Orientation.Vertical
    assert win.tb_split_v.isChecked() and not win.tb_split_h.isChecked()

    # 3. Click Left/Right split again -> switches directly back in ONE click to Horizontal
    win.tb_split_h.trigger()
    assert win.split and not win.split_vertical
    assert win.splitter.orientation() == Qt.Orientation.Horizontal

    # 4. Click active Left/Right split -> exits split view
    win.tb_split_h.trigger()
    assert not win.split
    assert not win.tb_split_h.isChecked() and not win.tb_split_v.isChecked()

    # 5. Hide / Show navigator and hide/unhide grid column
    win.toggle_nav()
    assert not win.nav.isVisible() and not win.tb_nav.isChecked()
    win.toggle_nav()
    assert win.nav.isVisible() and win.tb_nav.isChecked()

    win.grid.hide_column(0)
    assert win.grid.isColumnHidden(0) and win.grid.hidden_column_count() == 1
    win.grid.show_all_columns()
    assert win.grid.hidden_column_count() == 0


def test_minitab_two_band_header_and_assistant_menu(win):
    from PyQt6.QtCore import Qt
    from opentab.ui.grid import MinitabHeaderView

    win.new_sheet()
    assert isinstance(win.grid.horizontalHeader(), MinitabHeaderView)
    # Blank default columns do not duplicate C1/C2 in custom_col_name or formula address bar
    win.grid.setCurrentIndex(win.grid.model_.index(0, 1))
    win.grid.model_.setData(win.grid.model_.index(0, 1), "M")
    addr, val = win.grid.address()
    assert addr == "C2-T · Row 1" and val == "M"
    assert win.grid.model_.headerData(1, Qt.Orientation.Horizontal) == "C2-T"

    # Inline column naming updates custom_col_name and address bar cleanly
    win.grid.apply_column_name(1, "Machine")
    addr2, _ = win.grid.address()
    assert addr2 == "C2-T (Machine) · Row 1"
    assert win.grid.model_.headerData(1, Qt.Orientation.Horizontal) == "C2-T\nMachine"

    # Clearing column name resets back to unnamed C2-T
    win.grid.apply_column_name(1, "")
    assert win.ws().custom_col_name(1) == ""
    assert win.grid.address()[0] == "C2-T · Row 1"

    # Top-level Assistant menu exists with all expected Minitab entries
    menu_titles = [a.text().replace("&", "") for a in win.menuBar().actions()]
    assert "Assistant" in menu_titles


def test_pasted_headings_reach_analysis_picker_and_recorder(win):
    win.new_sheet()
    ext = win.extensions
    ext.steps, ext.source = [], win.ws()
    QGuiApplication.clipboard().setText('Machine\tTorque\nPress A\t12.5')
    win.grid.paste(True, 0)
    assert win.grid.model_.headerData(1, Qt.Orientation.Horizontal) == 'C2\nTorque'
    dlg = AnalysisDialog(win, Kind.OneSampleT, Params.new(Kind.OneSampleT), win.ws(), win.pal)
    click_col(dlg,'Torque')
    assert dlg.p.a == [1]
    assert ext.steps[0][0] == 'paste'
    win.grid.model_.setData(win.grid.model_.index(0,1),'14.2')
    assert ext.steps[-1] == ('set_cell',(1,'Torque','14.2'))
    ext.discard()


def test_header_name_cell_selects_on_click_and_edits_like_a_cell(win, app):
    """The column-name band behaves like a data cell: click selects, typing / double-click / F2 edits."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtTest import QTest

    win.new_sheet()
    hdr = win.grid.horizontalHeader()
    vp = hdr.viewport()

    def name_point(sec):
        return QPoint(hdr.sectionViewportPosition(sec) + hdr.sectionSize(sec) // 2, hdr.height() * 3 // 4)

    # Single click only selects: no editor opens.
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=name_point(0))
    app.processEvents()
    assert hdr._name_sel == 0 and hdr._edit_sec is None and not hdr._editor.isVisible()

    # Typing replaces the name, Enter commits and moves into row 1.
    QTest.keyClick(hdr, "D")  # first key opens the editor (focus moves there), the rest go to the editor
    QTest.keyClicks(hdr._editor, "efect")
    assert hdr._edit_sec == 0 and hdr._editor.text() == "Defect"
    QTest.keyClick(hdr._editor, Qt.Key.Key_Return)
    assert win.ws().custom_col_name(0) == "Defect"
    assert win.grid.currentIndex().row() == 0 and win.grid.currentIndex().column() == 0

    # Arrow keys move the selected name cell; Delete clears that name.
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=name_point(0))
    QTest.keyClick(hdr, Qt.Key.Key_Right)
    assert hdr._name_sel == 1 and hdr._edit_sec is None
    QTest.keyClick(hdr, Qt.Key.Key_Tab)
    assert hdr._name_sel == 2
    QTest.keyClick(hdr, Qt.Key.Key_Backtab)
    QTest.keyClick(hdr, Qt.Key.Key_Left)
    assert hdr._name_sel == 0
    QTest.keyClick(hdr, Qt.Key.Key_Delete)
    assert win.ws().custom_col_name(0) == ""

    # Double-click edits the existing name (kept, selected); F2 does the same.
    win.grid.apply_column_name(1, "Count")
    QTest.mouseDClick(vp, Qt.MouseButton.LeftButton, pos=name_point(1))
    app.processEvents()
    assert hdr._edit_sec == 1 and hdr._editor.text() == "Count"
    QTest.keyClick(hdr._editor, Qt.Key.Key_Escape)
    assert hdr._edit_sec is None and win.ws().custom_col_name(1) == "Count"
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, pos=name_point(1))
    QTest.keyClick(hdr, Qt.Key.Key_F2)
    assert hdr._edit_sec == 1
    QTest.keyClick(hdr._editor, Qt.Key.Key_Escape)


def test_theme_colours_hold_whatever_the_os_theme(app, win):
    """First launch dark on a light OS (and the reverse): OpenTab's colours must win."""
    from PyQt6.QtGui import QPalette
    hints = app.styleHints()
    for os_scheme, dark in ((Qt.ColorScheme.Light, True), (Qt.ColorScheme.Dark, False)):
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(os_scheme)
        if win.dark != dark:
            win.toggle_theme()
        app.processEvents()
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(os_scheme)  # the OS flips while OpenTab runs
            app.processEvents()
        assert app.palette().color(QPalette.ColorRole.Text).name() == win.pal.text.lower()
        assert app.palette().color(QPalette.ColorRole.WindowText).name() == win.pal.text.lower()
    if not win.dark:
        win.toggle_theme()


def test_splash_draws_and_closes_with_the_main_window(app, win):
    from opentab.ui.splash import show_splash
    s = show_splash()
    s.set_status("Preparing your workspace…")
    img = s.grab().toImage()
    assert img.width() > 0 and s.isVisible()
    # Background is the dark theme colour, with the accent bar at the top.
    assert img.pixelColor(img.width() // 2, img.height() - 3).name() == "#0f111a"
    s.finish(win)
    app.processEvents()
    assert not s.isVisible()
