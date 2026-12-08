"""Command palette (Ctrl/⌘+K): fuzzy search over every analysis, Minitab tool, and action."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

KEYWORDS = {
    "Descriptive": "summary mean median stdev quartiles skewness statistics",
    "Tally": "counts frequencies percents categorical",
    "OneSampleZ": "one sample z test known sigma confidence interval mean",
    "OneSampleT": "one sample t test ttest mean confidence interval",
    "TwoSampleT": "two sample t test ttest welch compare means independent",
    "PairedT": "paired t test ttest before after difference",
    "OneProp": "one proportion binomial exact rate",
    "TwoProp": "two proportions compare rates",
    "Correlation": "pearson spearman relationship association matrix",
    "Covariance": "covariance matrix variance",
    "Normality": "anderson darling jarque bera normal distribution test",
    "OutlierTest": "grubbs outlier extreme anomaly test",
    "ChiSquare": "chi square chisq contingency crosstab categorical",
    "Variances": "levene bartlett f test homogeneity variance",
    "Regression": "linear model ols multiple predictors least squares vif",
    "FittedLine": "polynomial curve fit trend line prediction interval",
    "OneWayAnova": "anova f test one way tukey fisher bonferroni compare groups",
    "TwoWayAnova": "anova two way factorial interaction glm",
    "FactorialAnova": "doe factorial design effects pareto main interaction",
    "PCA": "principal components multivariate eigenvalues scree loadings",
    "WeibullAnalysis": "reliability survival weibull life b10 mttf failure",
    "MannWhitney": "nonparametric wilcoxon rank sum u test",
    "KruskalWallis": "nonparametric rank anova",
    "Wilcoxon": "nonparametric signed rank median",
    "RunChart": "runs test randomness time order quality",
    "IMR": "individuals moving range control chart spc shewhart nelson rules",
    "XbarR": "control chart spc subgroup shewhart range",
    "XbarS": "control chart spc subgroup shewhart stdev",
    "PChart": "control chart attribute proportion defectives spc",
    "NPChart": "control chart attribute count defectives spc",
    "CChart": "control chart attribute defects poisson spc",
    "UChart": "control chart attribute defects per unit spc",
    "Capability": "cpk ppk cp pp six sigma process capability specification",
    "CapabilitySixpack": "sixpack capability spc normality cpk ppk",
    "BeforeAfterCapability": "assistant before after capability improvement cpk ppk ppm stdev",
    "BeforeAfterSPC": "assistant before after control chart spc staged improvement imr xbarr",
    "GageRR": "msa gage r&r repeatability reproducibility operators parts anova",
    "Pareto": "defects 80 20 ranking quality cumulative",
    "TimeSeriesPlot": "time series trend sequence",
    "MovingAverage": "smoothing forecast moving average ma",
    "ExpSmooth": "exponential smoothing forecast alpha",
    "Acf": "autocorrelation lagsjung box time series",
    "Histogram": "distribution frequency bins normal fit",
    "Boxplot": "box whisker quartile outlier",
    "IndividualValue": "dotplot individual points group means",
    "IntervalPlot": "confidence interval error bars group means",
    "Scatter": "xy relationship plot regression groups",
    "LinePlot": "line chart trend xy",
    "ProbPlot": "qq normal lognormal exponential quantile probability",
    "BarChart": "bars counts categorical cluster stack",
    "PieChart": "donut pie share proportion",
    "MatrixPlot": "splom pairplot scatter matrix",
    "SampleSize": "power sample size effect",
    "ColumnStats": "single column mean sum median min max",
    "tool:Calculator": "formula expression compute column math",
    "tool:Random": "simulate generate normal uniform sample",
    "tool:Pattern": "sequence index levels generate",
    "tool:ProbDist": "pdf cdf quantile inverse normal t chi binomial poisson",
    "tool:Standardize": "zscore normalize scale",
    "tool:Sort": "order rows ascending descending",
    "tool:Stack": "reshape long melt",
    "tool:Unstack": "split group wide pivot unstack",
    "tool:Transpose": "flip rows columns transpose",
    "tool:Subset": "filter where condition subset rows",
    "tool:Recode": "code recode map replace categories",
    "tool:CreateDOE": "create factorial design doe 2k experiment",
    "assistant:msa": "assistant msa gage r&r measurement systems analysis bias",
    "assistant:capability": "assistant capability sixpack normal binomial poisson dpu ppm cpk",
    "assistant:graphical": "assistant graphical histogram boxplot pareto scatter run chart",
    "assistant:hypothesis": "assistant hypothesis 1 sample 2 sample anova t test variances",
    "assistant:regression": "assistant regression auto linear quadratic multiple vif",
    "assistant:doe_plan": "assistant doe plan create screening factorial experiment",
    "assistant:doe_analyze": "assistant doe analyze interpret optimize response factorial",
    "assistant:ba_capability": "assistant before after capability cpk ppk improvement",
    "assistant:ba_spc": "assistant before after control charts spc staged improvement",
    "assistant:control_charts": "assistant control charts decision tree imr xbarr xbars p u",
}


class CommandPalette(QDialog):
    def __init__(self, parent, commands, pal):
        """commands: list of (label, group, command_id)."""
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup)
        self.commands = commands
        self.chosen = None
        self.setObjectName("commandPalette")
        self.setFixedSize(620, 470)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        self.q = QLineEdit()
        self.q.setObjectName("paletteSearch")
        self.q.setPlaceholderText("Type a command, graph, or Minitab tool…  (e.g. “gage”, “sixpack”, “t test”, “doe”)")
        v.addWidget(self.q)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        self.empty = QLabel("No matching commands")
        self.empty.setObjectName("muted")
        v.addWidget(self.empty)
        self.q.textChanged.connect(self.filter)
        self.q.installEventFilter(self)
        self.list.itemActivated.connect(self._pick)
        self.list.itemClicked.connect(self._pick)
        self.filter("")
        if parent is not None:
            g = parent.geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 86)

    def filter(self, text):
        words = text.lower().split()
        self.list.clear()
        for label, group, cid in self.commands:
            hay = f"{label} {group} {KEYWORDS.get(cid, '')}".lower()
            if all(w in hay for w in words):
                it = QListWidgetItem(f"{label}    —    {group}")
                it.setData(Qt.ItemDataRole.UserRole, cid)
                it.setToolTip(group)
                self.list.addItem(it)
        self.empty.setVisible(self.list.count() == 0)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, ev):
        if obj is self.q and ev.type() == ev.Type.KeyPress:
            k = ev.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                r = self.list.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.list.currentItem():
                    self._pick(self.list.currentItem())
                return True
            if k == Qt.Key.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(obj, ev)

    def _pick(self, item):
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
