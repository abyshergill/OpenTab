<p align="center"><img src="assets/icon.svg" width="120" alt="OpenTab icon"></p>

# OpenTab

An open-source, Minitab-style statistical workbench written in **Rust** with a modern dark/light UI
(built on [egui](https://github.com/emilk/egui)). Native, fast, a single binary — no Python or Qt required.

![Regression output with residual plots](docs/screenshots/regression-residuals.png)

## Run it

```bash
cargo run --release              # start with an empty worksheet
cargo run --release -- --demo    # start with sample data + four example analyses
cargo test                       # 16 tests incl. cross-checks against SciPy / textbook values
./scripts/bundle_macos.sh        # build dist/OpenTab.app with an .icns made from assets/icon.svg
```

## What's inside

| Area | Features |
|---|---|
| **Worksheet** | Excel-like grid: type to edit, Enter/Tab/arrows, drag-select, copy / cut / paste (TSV, Excel-compatible), rename / sort / convert / insert / hide / delete columns & rows, insert 5 rows, fill down (⌘D), `*` for missing numeric values, quick column summary, editable formula bar (`=expression` computes a column), unlimited undo/redo, CSV / TSV / Excel (.xlsx) import & export, `.otp` project files, selection statistics in the status bar |
| **Basic statistics** | Descriptive statistics (by group), tally, 1-sample Z (known σ), 1-sample / 2-sample (Welch or pooled) / paired t, 1 & 2 proportions (exact + normal), Pearson / Spearman correlation, covariance, normality tests (Anderson-Darling, Jarque-Bera), Grubbs outlier test, chi-square test of association, equal-variance tests (Levene, Bartlett, F) |
| **Regression & ANOVA** | Multiple linear regression (coefficients, CI, VIF, ANOVA table, R² / adj / predicted, unusual observations, 4 residual plots), fitted line plot (linear → quintic, CI & PI bands), one-way ANOVA with Tukey / Fisher / Bonferroni comparisons, two-way ANOVA with interaction, main-effects & interaction plots |
| **DOE · Multivariate · Reliability** | Create 2-level factorial designs (2–6 factors, replicates, center points, randomized run order); analyze factorial designs (coded effects, ANOVA, Lenth's PSE for unreplicated designs, Pareto of standardized effects, main-effects plot); principal components (correlation or covariance, loadings, scree and score plots); 2-parameter Weibull distribution analysis (MLE β / η, MTTF, B10 / B50 / B90, probability and survival plots) |
| **Nonparametrics** | Mann-Whitney (+ Hodges-Lehmann), Kruskal-Wallis, 1-sample Wilcoxon |
| **Quality tools & MSA** | I-MR, Xbar-R, Xbar-S, P, NP, C and U control charts with all 8 Minitab / Nelson special-cause tests, run chart with runs tests, process capability (Cp, Cpk, Pp, Ppk, PPM), Capability Sixpack, crossed Gage R&R (ANOVA method: %Contribution, %StudyVar, %Tolerance, ndc, 4 MSA plots), Pareto with cumulative-% axis |
| **Time series** | Time-series plot, moving average, exponential smoothing, autocorrelation (ACF) with bounds |
| **Graphs** | Minitab-style graph gallery — choosing a graph first asks for its type: Scatterplot (Simple / With Groups / With Regression / With Regression and Groups / With Connect Line / With Connect and Groups, optional overlay of several Y's), Histogram (Simple / With Fit / With Outline and Groups / With Fit and Groups), Boxplot, Individual Value and Interval plots (One Y or Multiple Y's, Simple or With Groups, up to 4 grouping variables), Time Series (Simple / Multiple / With Groups, optional time-stamp column), Probability plot (Single / Multiple; normal, lognormal, exponential), Bar chart (Simple / Cluster / Stack; counts or a function of a variable), Pie, Matrix plot (Simple / With Groups). **Every graph is customizable after creation** (double-click: colour schemes, per-series colours, fonts, titles, axis labels, gridlines, frame, legend, size) and exports to **SVG** or **PNG**, or copies to the clipboard |
| **Calc & data** | Column calculator (`ln(Weight)/Hours^2`, `if(Machine = "Machine A", 1, 0)`, `and` / `or`, `mean()`, `zscore()`, `lag()`, `lead()`, `diff()`, …), random data (9 distributions incl. Weibull & lognormal), patterned data, probability distributions (10 distributions; PDF / CDF / inverse + plot), standardize, sort, stack, unstack, transpose, subset worksheet, code / recode, power & sample size |
| **UX** | Command palette (⌘K — search any analysis by name or keyword), repeat last dialog (⌘E), hideable project navigator (⌘B) with optional column inspector, split view top/bottom or left/right (⇧⌘L to switch), light/dark themes, collapsible result cards with copy-as-text, session export as an HTML report with SVG graphs |

![Command palette](docs/screenshots/command-palette.png)

## Accuracy

`cargo test` verifies results against independent references: textbook regression / ANOVA examples,
and SciPy for Mann-Whitney, Kruskal-Wallis, Levene, Bartlett, Welch t, chi-square, Wilcoxon,
Jarque-Bera, Anderson-Darling, the exact binomial test and Tukey HSD intervals. Studentized-range
probabilities (Tukey) are computed by numerical integration.

## Project layout

```
assets/icon.svg      app icon (SVG; rasterised at runtime with resvg for the window / Dock icon)
assets/icons/*.svg   toolbar icons
src/stats/           distributions, descriptive stats, OLS, eigen-decomposition, studentized range
src/analysis/        every analysis -> output blocks (tests, models, spc, graphs, misc, extra = DOE / PCA / MSA / Weibull)
src/calc.rs          column-calculator expression engine
src/grid.rs          spreadsheet widget          src/dialogs.rs / tools.rs   analysis & tool dialogs
src/app.rs           window, navigator, session view, command palette
src/graph_editor.rs  post-creation graph style editor
src/svgexport.rs     SVG / PNG graph export and HTML session report
```

A Python / PyQt6 implementation with the same features lives on the `python-implementation` branch.

## Roadmap ideas
General linear / mixed models · response-surface & fractional-factorial DOE · censored reliability data ·
ARIMA · more control-chart variants (EWMA, CUSUM) · Box-Cox · Windows/Linux packaging.
