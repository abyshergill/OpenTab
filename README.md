<p align="center"><img src="assets/icon.svg" width="120" alt="OpenTab icon"></p>

# OpenTab

An open-source, Minitab-style statistical workbench written in **Rust** with a modern dark/light UI
(built on [egui](https://github.com/emilk/egui)). Native, fast, a single binary — no Python or Qt required.

![Regression output with residual plots](docs/screenshots/regression-residuals.png)

## Run it

```bash
cargo run --release              # start with an empty worksheet
cargo run --release -- --demo    # start with sample data + four example analyses
cargo test                       # 10 tests incl. cross-checks against SciPy / textbook values
./scripts/bundle_macos.sh        # build dist/OpenTab.app with an .icns made from assets/icon.svg
```

## What's inside

| Area | Features |
|---|---|
| **Worksheet** | Excel-like grid: type to edit, Enter/Tab/arrows, drag-select, copy / cut / paste (TSV, Excel-compatible), rename / sort / convert / insert / delete columns & rows, unlimited undo/redo, CSV import & export, `.otp` project files, selection statistics in the status bar |
| **Basic statistics** | Descriptive statistics (by group), tally, 1-sample / 2-sample (Welch or pooled) / paired t, 1 & 2 proportions (exact + normal), Pearson / Spearman correlation, covariance, normality tests (Anderson-Darling, Jarque-Bera), chi-square test of association, equal-variance tests (Levene, Bartlett, F) |
| **Regression & ANOVA** | Multiple linear regression (coefficients, CI, VIF, ANOVA table, R² / adj / predicted, unusual observations, 4 residual plots), fitted line plot (linear → quintic, CI & PI bands), one-way ANOVA with Tukey / Fisher / Bonferroni comparisons, two-way ANOVA with interaction, main-effects & interaction plots |
| **Nonparametrics** | Mann-Whitney (+ Hodges-Lehmann), Kruskal-Wallis, 1-sample Wilcoxon |
| **Quality tools** | I-MR, Xbar-R, Xbar-S, P and C control charts with special-cause tests 1/2/3/5, run chart with runs tests, process capability (Cp, Cpk, Pp, Ppk, PPM), Pareto |
| **Time series** | Time-series plot, moving average, exponential smoothing, autocorrelation (ACF) with bounds |
| **Graphs** | Minitab-style graph gallery — choosing a graph first asks for its type: Scatterplot (Simple / With Groups / With Regression / With Regression and Groups / With Connect Line / With Connect and Groups, optional overlay of several Y's), Histogram (Simple / With Fit / With Outline and Groups / With Fit and Groups), Boxplot, Individual Value and Interval plots (One Y or Multiple Y's, Simple or With Groups, up to 4 grouping variables), Time Series (Simple / Multiple / With Groups, optional time-stamp column), Probability plot (Single / Multiple; normal, lognormal, exponential), Bar chart (Simple / Cluster / Stack; counts or a function of a variable), Pie, Matrix plot (Simple / With Groups). Every graph exports to **SVG** |
| **Calc & data** | Column calculator (`ln(Weight)/Hours^2`, `if()`, `mean()`, `zscore()`, `lag()`, …), random data (7 distributions), patterned data, probability distributions (PDF / CDF / inverse + plot), standardize, sort, stack, power & sample size |
| **UX** | Command palette (⌘K — search any analysis by name or keyword), project navigator with column inspector, split view (session + worksheet), light/dark themes, collapsible result cards with copy-as-text |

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
src/stats/           distributions, descriptive stats, OLS, studentized range
src/analysis/        every analysis -> output blocks (tests, models, spc, graphs, misc)
src/calc.rs          column-calculator expression engine
src/grid.rs          spreadsheet widget          src/dialogs.rs / tools.rs   analysis & tool dialogs
src/app.rs           window, navigator, session view, command palette
src/svgexport.rs     SVG graph export
```

A Python / PyQt6 implementation with the same features lives on the `python-implementation` branch.

## Roadmap ideas
General linear / mixed models · Gage R&R · DOE · reliability (Weibull) · PCA / multivariate ·
ARIMA · more control-chart variants (U, NP, EWMA, CUSUM) · Box-Cox · `.xlsx` import · Windows/Linux packaging.
