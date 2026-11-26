"""Statistical analyses. Each analysis takes a worksheet + parameters and yields output blocks."""
from __future__ import annotations

from . import graphs, misc, models, spc, tests
from .common import (ALTS, COL_STATS, AnalysisError, Kind, Params, Slot, has_groups, slots)

K = Kind

BASIC = [K.Descriptive, K.Tally, K.OneSampleT, K.TwoSampleT, K.PairedT, K.OneProp, K.TwoProp, K.Correlation, K.Covariance,
         K.Normality, K.ChiSquare, K.Variances]
REGR = [K.Regression, K.FittedLine]
ANOVA = [K.OneWayAnova, K.TwoWayAnova]
NONPAR = [K.MannWhitney, K.KruskalWallis, K.Wilcoxon]
TSERIES = [K.TimeSeriesPlot, K.MovingAverage, K.ExpSmooth, K.Acf]
GRAPHS = [K.Scatter, K.LinePlot, K.Histogram, K.Boxplot, K.IndividualValue, K.IntervalPlot, K.ProbPlot, K.BarChart, K.PieChart, K.MatrixPlot]
CONTROL = [K.IMR, K.XbarR, K.XbarS, K.PChart, K.CChart]
QUALITY = [K.RunChart, K.Capability, K.Pareto]

_TESTS = {K.Descriptive, K.Tally, K.OneSampleT, K.TwoSampleT, K.PairedT, K.OneProp, K.TwoProp, K.Correlation, K.Covariance,
          K.Normality, K.ChiSquare, K.Variances, K.MannWhitney, K.KruskalWallis, K.Wilcoxon}
_MODELS = {K.Regression, K.FittedLine, K.OneWayAnova, K.TwoWayAnova}
_SPC = {K.RunChart, K.IMR, K.XbarR, K.XbarS, K.PChart, K.CChart, K.Capability, K.Pareto}
_GRAPHS = set(GRAPHS) | {K.TimeSeriesPlot}


def run(kind: Kind, ws, p: Params) -> list:
    """Run an analysis. Raises AnalysisError for user-facing problems."""
    if kind in _TESTS:
        return tests.run(kind, ws, p)
    if kind in _MODELS:
        return models.run(kind, ws, p)
    if kind in _SPC:
        return spc.run(kind, ws, p)
    if kind in _GRAPHS:
        return graphs.run(kind, ws, p)
    return misc.run(kind, ws, p)


__all__ = ["Kind", "Params", "Slot", "AnalysisError", "run", "slots", "has_groups", "ALTS", "COL_STATS",
           "BASIC", "REGR", "ANOVA", "NONPAR", "TSERIES", "GRAPHS", "CONTROL", "QUALITY"]
