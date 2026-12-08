<p align="center"><img src="assets/icon.svg" width="120" alt="OpenTab icon"></p>

# OpenTab — Python implementation

An open-source, Minitab-style statistical workbench written in **Python**: **PyQt6** for the interface,
**NumPy / SciPy** for the statistics and **Matplotlib** for graphs, with dark and light themes.

The native Rust (egui) implementation with the same features lives on the `rust-implementation` branch.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python main.py                   # start with an empty worksheet   (same as: python -m opentab)
python main.py --demo            # sample data + four example analyses   (also: --light, --split, --sheet)
QT_QPA_PLATFORM=offscreen python -m pytest tests   # analysis + UI tests
```

## What's inside

| Area | Features |
|---|---|
| **Worksheet** | Excel-like grid: type to edit, Enter/Tab/arrows, multi-cell selection, copy / cut / paste (TSV, Excel-compatible), rename / sort / convert / insert / clear / delete columns, insert / delete rows, unlimited undo/redo, CSV import & export, `.otp` project files, selection statistics in the status bar |
| **Basic statistics** | Descriptive statistics (by group), tally, 1-sample / 2-sample (Welch or pooled) / paired t, 1 & 2 proportions (exact + normal), Pearson / Spearman correlation, covariance, normality tests (Anderson-Darling, Jarque-Bera), chi-square test of association, equal-variance tests (Levene, Bartlett, F) |
| **Regression & ANOVA** | Multiple linear regression (coefficients, CI, VIF, ANOVA table, R² / adj / predicted, unusual observations, 4 residual plots), fitted line plot (linear → quintic, CI & PI bands), one-way ANOVA with Tukey / Fisher / Bonferroni comparisons, two-way ANOVA with interaction, main-effects & interaction plots |
| **Nonparametrics** | Mann-Whitney (+ Hodges-Lehmann), Kruskal-Wallis, 1-sample Wilcoxon |
| **Quality tools** | I-MR, Xbar-R, Xbar-S, P and C control charts with special-cause tests 1/2/3/5, run chart with runs tests, process capability (Cp, Cpk, Pp, Ppk, PPM), Pareto |
| **Time series** | Time-series plot, moving average, exponential smoothing, autocorrelation (ACF) with bounds |
| **Graphs** | Minitab-style graph gallery: Scatterplot (6 types, optional overlay), Line plot, Histogram (4 types), Boxplot / Individual Value / Interval plots (One or Multiple Y's, Simple or With Groups), Time Series, Probability plot (normal, lognormal, exponential), Bar chart (Simple / Cluster / Stack; counts or a function of a variable), Pie, Matrix plot. Right-click any graph to save it as **SVG, PNG or PDF** or copy it |
| **Calc & data** | Column calculator (`ln(Weight)/Hours^2`, `if()`, `mean()`, `zscore()`, `lag()`, …), random data (7 distributions), patterned data, probability distributions (PDF / CDF / inverse + plot), standardize, sort, stack, power & sample size |
| **UX** | Command palette (Ctrl/⌘+K), navigator with worksheets, column statistics and session history, split view (session + worksheet), light/dark themes, zoom, collapsible result cards with copy-as-text, session export |

## Accuracy

`pytest` checks results against textbook regression / ANOVA examples and against SciPy / NumPy for Welch t,
Mann-Whitney, Kruskal-Wallis, Levene, Bartlett, Tukey HSD, Wilcoxon, Anderson-Darling, Jarque-Bera, chi-square,
the exact binomial test and multiple regression. UI tests drive the real windows offscreen, including every graph type.

## Project layout

```
main.py                    launcher (python main.py)
opentab/data.py            worksheet model, CSV, .otp project files (same JSON layout as the Rust build)
opentab/stats.py           descriptive stats, ranks, OLS, distribution wrappers (SciPy)
opentab/analysis/          every analysis -> output blocks (tests, models, spc, graphs, misc)
opentab/calc.py            column-calculator expression engine
opentab/plotting.py        renders plot specs with Matplotlib; SVG / PNG / PDF export
opentab/ui/                main window, spreadsheet grid, analysis dialogs + graph gallery, tools, session, command palette
assets/                    app icon and toolbar icons
tests/                     analysis + UI tests
prototype/                 the original PyQt prototype, kept for reference (run from inside that folder)
```

### Named headings, macros and plugins

Click the small lower header cell to type a heading; Tab moves to the next name.
Paste an Excel range there to put its first line in the header and its remaining
rows in the sheet, starting at row 1. **Edit → Paste with column headings** does
this starting at the selected data cell. Normal Ctrl+V in the grid treats every
line as data. For an existing worksheet, **Data → Use first data row as column
headings** promotes row 1 (and removes it); plain numeric text is restored to numeric only when its displayed values would not change (so IDs such as `001` remain text).
CSV/TSV/XLSX imports use the first row as headings. Duplicate imported/pasted
headings are numbered. Column selectors use the names; unnamed columns use IDs.

**Macros → Start recording worksheet actions** records edits on the current
sheet, renames, heading promotion, rectangular paste, fill down, calculator
expressions and sort. Stop and save a `.py` file, then choose **Run Python macro**
on the destination sheet. Undo reverts the entire run. Named references match
case-insensitively; numeric references are 1-based positions. A rectangular
paste applies to adjacent columns starting at its anchor. Files are plain text:
recorded values may be confidential. Navigation, undo/redo, analyses, plugin
actions and other tools aren't recorded. This is a worksheet recorder, not a
keystroke recorder. An editable macro looks like:

```python
def run(sheet):
    sheet.sort('Station', False)
    sheet.calculate('Error', 'Measured - Target')
```

Replay parses literal calls to the worksheet API, not arbitrary Python. No
imports, loops, file/network calls, or project-open triggers. The active sheet
is replaced only after every step succeeds. Keep macros under 1 MB/2000 steps.

**Plugins → Load trusted Python plugin** adds a menu of the author's actions
for this session. A plugin is ordinary Python, **not sandboxed**: review its
source before loading it. Nothing is auto-loaded from a workbook or a folder.
Removing menus does not undo external effects or stop background plugin code;
restart OpenTab to end the session. For an example connector load
`examples/plugins/test_log_connector.py` and select a local TSV log. It writes
to the active sheet starting at row 1; worksheet changes can be undone.

Plugin API v1: define `register(add_action)` and call `add_action(label, callback)`
for each menu option. The callback receives a private copy of the active worksheet
(`sheet.ws`), the same worksheet commands as macros, and `sheet.choose_file()`.
Return `False` to cancel. A successful return commits the sheet as one undo step;
an exception discards staged worksheet changes, not external side effects. Keep
credentials outside plugin source and macro files. Plugins are desktop-only.
