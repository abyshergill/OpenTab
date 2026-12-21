"""Run with python -m unittest discover -s tests -p test_reference_lines.py"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from opentab import analysis as A, output as O, plotting, theme
from opentab.data import Worksheet

K = A.Kind


def draw(spec, pal=theme.LIGHT):
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    plotting.render(spec, fig, pal)
    canvas.draw()
    return fig.axes


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.ws = Worksheet.new('Measurements')
        add = self.ws.add_named
        self.x = add('Index', True, list(range(1, 13)))
        self.y = add('Length', True, [7, 6, 9, 5, 8, 9, 9, 8, 7, 5, 4, 9])
        self.g = add('Shift', False, ['A', 'B'] * 6)
        self.h = add('Line', False, ['L', 'L', 'R', 'R'] * 3)

    def test_column_limits(self):
        for k in [K.Boxplot, K.IndividualValue, K.IntervalPlot, K.BarChart]:
            p = A.Params.new(k)
            group = self.ws.add_named('Reversed', False, ['B','A'] * 6)
            p.a, p.b, p.variant = ([group], [], 0) if k == K.BarChart else ([self.y], [group], 1)
            p.lower_limit_col = self.ws.add_named('LSL', True, [2, 1] * 6)
            p.upper_limit_col = self.ws.add_named('USL', True, [12] * 12)
            spec = A.run(k, self.ws, p)[0]
            self.assertEqual([r[2:] for r in spec.limit_segments()], [(1,12),(2,12)])
            lines = [l for l in draw(spec)[0].lines if l.get_zorder() == 3.6]
            self.assertEqual(len(lines), 3)
            self.assertEqual(list(lines[0].get_xdata()), [0, 1])
            p.upper_limit_col, p.upper_limit = None, '15'
            self.assertEqual(A.run(k, self.ws, p)[0].limit_segments()[0][3], 15)
            self.ws.cols[p.lower_limit_col].values[0] = 8
            with self.assertRaisesRegex(A.AnalysisError, 'conflicting'):
                A.run(k, self.ws, p)
            self.assertEqual(spec.clone().limit_segments()[1][2], 2)
            p.lower_limit_col = self.ws.add_named('List', True, [3, 4])
            p.lower_limit_ordered = True
            self.assertEqual([r[2] for r in A.run(k, self.ws, p)[0].limit_segments()], [3,4])

    def test_equal_bounds(self):
        p = A.Params.new(K.Boxplot)
        p.a, p.b, p.variant = [self.y], [self.g], 1
        for lower, upper, count in [('5','5',1), ('5,6','5,6',2), ('2,2','7,7',2), ('2,3','2,7',3), ('2','2,7',2), ('','7',1)]:
            p.lower_limit, p.upper_limit = lower, upper
            spec = A.run(K.Boxplot, self.ws, p)[0]
            self.assertEqual(len([l for l in draw(spec)[0].lines if l.get_zorder() == 3.6]), count)
        p.lower_limit, p.upper_limit = '8', '7'
        with self.assertRaises(A.AnalysisError):
            A.run(K.Boxplot, self.ws, p)

    def test_reject_bad_columns(self):
        p = A.Params.new(K.Boxplot)
        p.a, p.b, p.variant = [self.y], [self.g], 1
        for col in [self.g, -1, 999, self.ws.add_named('Blank', True, []),
                    self.ws.add_named('Missing B', True, [3, None, 3])]:
            p.lower_limit_col = col
            with self.assertRaises(A.AnalysisError):
                A.run(K.Boxplot, self.ws, p)

    def test_optional_box_mean(self):
        for variant in range(len(K.Boxplot.variants)):
            p = A.Params.new(K.Boxplot)
            p.a, p.b, p.variant = [self.y, self.x], [self.g], variant
            p.lower_limit, p.upper_limit = '0', '15'
            spec = A.run(K.Boxplot, self.ws, p)[0]
            self.assertFalse(spec.show_mean)
            hidden = draw(spec)[0]
            self.assertNotIn('Mean', hidden.get_legend_handles_labels()[1])
            p.show_mean = True
            shown = A.run(K.Boxplot, self.ws, p)[0]
            ax = draw(shown)[0]
            self.assertIn('Mean', ax.get_legend_handles_labels()[1])
            self.assertEqual(len(ax.collections), len(hidden.collections) + 1)
            self.assertEqual([l.get_xydata().tolist() for l in ax.lines],
                             [l.get_xydata().tolist() for l in hidden.lines])
            shown.show_mean = False
            self.assertNotIn('Mean', draw(shown)[0].get_legend_handles_labels()[1])

    def test_box_outlier_and_svg(self):
        p = A.Params.new(K.Boxplot)
        p.a = [self.ws.add_named('Skew', True, [1,2,2,3,4,4,100])]
        spec = A.run(K.Boxplot, self.ws, p)[0]
        self.assertIn('Outliers', draw(spec)[0].get_legend_handles_labels()[1])
        self.assertNotIn('Mean', plotting.spec_to_svg(spec, theme.LIGHT))
        spec.show_mean = True
        self.assertIn('Mean', plotting.spec_to_svg(spec, theme.LIGHT))
        self.assertIn('Mean', draw(A.run(K.IntervalPlot, self.ws, p)[0])[0].get_legend_handles_labels()[1])

    def test_four_groups(self):
        p = A.Params.new(K.Boxplot)
        p.a, p.b, p.variant = [self.y], [self.ws.add_named('Group', False, list('ABCD') * 3)], 1
        p.lower_limit, p.upper_limit = '30,35,32,38', '75,85,68,92'
        spec = A.run(K.Boxplot, self.ws, p)[0]
        ax = draw(spec)[0]
        lines = [line for line in ax.lines if line.get_zorder() == 3.6]
        self.assertEqual(len(lines), 8)
        for i, (line, height) in enumerate(zip(lines, [75,30,85,35,68,32,92,38])):
            self.assertEqual(list(line.get_ydata()), [height, height])
            left, right = line.get_xdata()
            self.assertAlmostEqual((left + right) / 2, 1 + i // 2)
            self.assertAlmostEqual(right - left, .55)
            self.assertEqual(line.get_linestyle(), '--')
        self.assertEqual([t.get_text() for t in ax.legend_.texts].count('Upper Limit'), 1)
        p.lower_limit = '30,*,30,30'
        self.assertIsNone(A.run(K.Boxplot, self.ws, p)[0].limit_segments()[1][2])
        for invalid in ['1 2', '1 2 3 100', 'nan']:
            p.lower_limit = invalid
            with self.assertRaises(A.AnalysisError):
                A.run(K.Boxplot, self.ws, p)

    def test_multiple_y(self):
        p = A.Params.new(K.Boxplot)
        p.a, p.b, p.variant = [self.y, self.x], [self.g], 3
        p.lower_limit, p.upper_limit = '1,2', '10 11 12 13'
        spec = A.run(K.Boxplot, self.ws, p)[0]
        self.assertEqual([(lo, hi) for _, _, lo, hi in spec.limit_segments()], [(1,10),(1,11),(2,12),(2,13)])

    def test_parser(self):
        self.assertEqual(O.reference_values(' -2, 0; 1e-3 0 ', 'X'), (-2, 0, .001))
        self.assertEqual(O.reference_values('', 'X'), ())
        for text in ['abc', '1, nan', 'inf', '1e999', '---']:
            with self.assertRaises(ValueError):
                O.reference_values(text, 'Y')

    def test_gallery(self):
        categorical = (K.Boxplot, K.IntervalPlot, K.IndividualValue, K.BarChart)
        for k in A.GRAPHS + [K.TimeSeriesPlot]:
            for v in range(max(1, len(k.variants))):
                with self.subTest(kind=k, variant=v):
                    p = A.Params.new(k)
                    p.variant = v
                    p.a, p.b, p.c = [self.y, self.x], [self.x], self.g
                    if k in categorical:
                        p.b = [self.g]
                    if k in (K.BarChart, K.PieChart):
                        p.a, p.b, p.c = [self.g], [], self.h
                    if k == K.MatrixPlot:
                        p.a.append(self.ws.add_named('Third', True, list(range(12))))
                    p.ref_x, p.ref_y = '-4, 14', '0 19'
                    p.lower_limit, p.upper_limit = '1', '10'
                    plots = A.run(k, self.ws, p.clone())
                    self.assertTrue(plots)
                    for spec in plots:
                        ax = draw(spec)[0]
                        if k == K.PieChart:
                            self.assertFalse(spec.ref_x or spec.ref_y)
                            continue
                        self.assertEqual(spec.limit_axis, 'X' if k == K.Histogram else 'Y')
                        self.assertTrue(any(line.get_label() == 'Upper Limit' for line in ax.lines))
                        self.assertEqual(spec.ref_x, () if k in categorical else (-4, 14))
                        self.assertEqual(spec.ref_y, (0, 19))
                        refs = [line for line in ax.lines if line.get_zorder() == 3.5]
                        self.assertEqual(len(refs), len(spec.ref_x) + 2)
                        self.assertGreaterEqual(ax.get_ylim()[1], 19)
                        self.assertEqual(list(refs[-1].get_ydata()), [19, 19])
                        if spec.ref_x:
                            self.assertEqual(list(refs[0].get_xdata()), [-4, -4])
                            self.assertLessEqual(ax.get_xlim()[0], -4)

    def test_pareto_scales(self):
        spec = O.PlotSpec('Pareto', pareto_total=50, ref_y=(70,))
        left, right = draw(spec)
        self.assertGreater(left.get_ylim()[1], 70)
        self.assertAlmostEqual(left.transData.transform((0, 50))[1], right.transData.transform((0, 100))[1])

    def test_exports_and_limits(self):
        spec = O.PlotSpec('Limits', items=[O.HLine('UCL', 5, O.DANGER)], ref_y=(7.25,))
        self.assertIn('7.25', plotting.spec_to_svg(spec, theme.DARK))
        with tempfile.TemporaryDirectory() as d:
            for ext in ['png', 'pdf', 'svg']:
                path = Path(d) / ('plot.' + ext)
                plotting.export(spec, str(path), theme.LIGHT)
                self.assertGreater(path.stat().st_size, 1000)
        spec.ref_y = ()
        self.assertEqual([l.get_label() for l in draw(spec)[0].lines], ['UCL'])

    def test_probability(self):
        p = A.Params.new(K.ProbPlot)
        p.a = [self.ws.add_named('Flat', True, [3] * 8)]
        for p.dist in [0, 1]:
            with self.assertRaisesRegex(A.AnalysisError, 'variation'):
                A.run(K.ProbPlot, self.ws, p)
        p.a, p.variant = [self.y, self.x], 1
        self.assertEqual(A.run(K.ProbPlot, self.ws, p)[0].x_label, 'ln(Data)')
        p.ref_y = 'bad'
        with self.assertRaisesRegex(A.AnalysisError, 'Y reference'):
            A.run(K.ProbPlot, self.ws, p)

    @unittest.skipUnless(importlib.util.find_spec('PyQt6'), 'Requires PyQt6')
    def test_editor(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication
        from opentab.ui.graph_editor import GraphStyleDialog
        app = QApplication.instance() or QApplication([])
        params = A.Params.new(K.Boxplot)
        params.a, params.b, params.variant = [self.y], [self.g], 1
        col = self.ws.add_named('USL', True, [10, 11] * 6)
        plotted = A.run(K.Boxplot, self.ws, params)[0]
        editor = GraphStyleDialog(None, plotted, theme.LIGHT)
        self.assertFalse(editor.cb_mean.isChecked())
        editor.cb_mean.setChecked(True)
        self.assertFalse(plotted.show_mean)
        editor.apply_to(plotted, style_only=True)
        self.assertFalse(plotted.show_mean)
        editor.apply_to(plotted)
        self.assertTrue(plotted.show_mean)
        picker = editor.limit_sources['upper_limit']
        picker.setCurrentIndex(next(i for i in range(picker.count()) if picker.itemData(i) == (col, False)))
        editor.apply_to(plotted)
        self.assertEqual([r[3] for r in plotted.limit_segments()], [10, 11])
        spec = O.PlotSpec('Original', ref_y=(3,))
        dlg = GraphStyleDialog(None, spec, theme.DARK)
        dlg.ref_fields['ref_y'].setText('bad')
        dlg.accept()
        self.assertFalse(dlg.result())
        dlg.ref_fields['ref_y'].clear()
        dlg.limit_fields['lower_limit'].setText('30')
        dlg.limit_fields['upper_limit'].setText('75')
        dlg.ref_fields['ref_x'].setText('2, 4')
        self.assertEqual(spec.ref_y, (3,))
        dlg.apply_to(spec, style_only=True)
        self.assertEqual(spec.ref_y, (3,))
        dlg.accept()
        dlg.apply_to(spec)
        self.assertEqual((spec.lower_limit, spec.upper_limit), ('30', '75'))
        self.assertEqual((spec.ref_x, spec.ref_y), ((2, 4), ()))
        self.assertIsNone(GraphStyleDialog(None, O.PlotSpec('Pie', pie=[('A', 1)]), theme.LIGHT).ref_tab)
