"""Command palette (Ctrl/⌘+K): fuzzy search over every analysis, tool and action."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

KEYWORDS = {
    "Descriptive": "summary mean median stdev quartiles skewness statistics",
    "OneSampleT": "one sample t test ttest mean confidence interval",
    "TwoSampleT": "two sample t test ttest welch compare means independent",
    "PairedT": "paired t test ttest before after difference",
    "OneProp": "one proportion binomial exact rate",
    "TwoProp": "two proportions compare rates",
    "Correlation": "pearson spearman relationship association",
    "Normality": "anderson darling jarque bera normal distribution test",
    "ChiSquare": "chi square chisq contingency crosstab categorical",
    "Variances": "levene bartlett f test homogeneity variance",
    "Regression": "linear model ols multiple predictors least squares",
    "FittedLine": "polynomial curve fit trend line prediction interval",
    "OneWayAnova": "anova f test one way tukey fisher bonferroni compare groups",
    "TwoWayAnova": "anova two way factorial interaction glm",
    "MannWhitney": "nonparametric wilcoxon rank sum u test",
    "KruskalWallis": "nonparametric rank anova",
    "Wilcoxon": "nonparametric signed rank median",
    "IMR": "individuals moving range control chart spc shewhart",
    "XbarR": "control chart spc subgroup shewhart", "XbarS": "control chart spc subgroup shewhart",
    "PChart": "control chart attribute defects defectives spc", "CChart": "control chart attribute defects defectives spc",
    "Capability": "cpk ppk cp pp six sigma process capability specification",
    "Pareto": "defects 80 20 ranking quality",
    "Histogram": "distribution frequency bins",
    "Boxplot": "box whisker quartile outlier",
    "Scatter": "xy relationship plot",
    "LinePlot": "line chart trend xy",
    "ProbPlot": "qq normal quantile",
    "SampleSize": "power sample size effect",
    "tool:Calculator": "formula expression compute column math",
    "tool:Random": "simulate generate normal uniform sample",
    "tool:Pattern": "sequence index levels generate",
    "tool:ProbDist": "pdf cdf quantile inverse normal t chi binomial poisson",
    "tool:Standardize": "zscore normalize scale",
    "tool:Sort": "order rows",
    "tool:Stack": "reshape long unpivot",
}


class CommandPalette(QDialog):
    def __init__(self, parent, commands, pal):
        """commands: list of (label, group, command_id)."""
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Popup)
        self.commands = commands
        self.chosen = None
        self.setFixedSize(600, 460)
        self.setStyleSheet(f"QDialog {{ background: {pal.card}; border: 1px solid {pal.border}; border-radius: 12px; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Type a command or analysis…  (e.g. “t test”, “control”, “histogram”)")
        self.q.setStyleSheet("font-size: 16px; padding: 8px;")
        v.addWidget(self.q)
        self.list = QListWidget()
        v.addWidget(self.list)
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
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 90)

    def filter(self, text):
        words = text.lower().split()
        self.list.clear()
        for label, group, cid in self.commands:
            hay = f"{label} {group} {KEYWORDS.get(cid, '')}".lower()
            if all(w in hay for w in words):
                it = QListWidgetItem(f"{label}")
                it.setData(Qt.ItemDataRole.UserRole, cid)
                it.setToolTip(group)
                it.setText(f"{label}    —    {group}")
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
