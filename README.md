<p align="center"><img src="assets/icon.svg" width="120" alt="OpenTab icon"></p>

# OpenTab

An open-source, Minitab-style statistical workbench written in **Rust** with a modern dark/light UI
(built on [egui](https://github.com/emilk/egui)). Native, fast, a single binary — no Python or Qt required.

![Regression output with residual plots](docs/screenshots/regression-residuals.png)

## Run it

```bash
cargo run --release              # start with an empty worksheet
cargo run --release -- --demo    # start with sample data + four example analyses
cargo test                       # tests incl. cross-checks against SciPy / textbook values
```

## Build the binaries

Ready-to-use binaries with the OpenTab icon are built by the scripts in
[`Create_Binaries/`](Create_Binaries/README.md). Run the one for the system you are on:

| System  | Command | You get |
|---------|---------|---------|
| macOS   | `./Create_Binaries/build_macos.sh` (add `--universal` for Intel + Apple Silicon) | `OpenTab.app` and a `.dmg` |
| Windows | double-click `Create_Binaries\build_windows.bat` | `OpenTab.exe` (icon built in) and a `.zip` |
| Linux   | `./Create_Binaries/build_linux.sh` | a `.tar.gz` with an installer and menu entry (and an AppImage if `appimagetool` is installed) |

Everything lands in `Create_Binaries/output/`. Need a binary but can't build one?
Contact [@abyshergill on GitHub](https://github.com/abyshergill) or
[open an issue](https://github.com/abyshergill/OpenTab/issues).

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
| **Local AI (Ollama)** | Built-in chat with a model running on your own machine. Tool-calling models load data, run analyses, draw and restyle graphs in the open window; other models answer from a worksheet summary |
| **UX** | Command palette (⌘K — search any analysis by name or keyword), repeat last dialog (⌘E), hideable project navigator (⌘B) with optional column inspector, split view top/bottom or left/right (⇧⌘L to switch), light/dark themes, collapsible result cards with copy-as-text, session export as an HTML report with SVG graphs |

![Command palette](docs/screenshots/command-palette.png)

## Local AI with Ollama

OpenTab can use a local model through [Ollama](https://ollama.com). Nothing leaves your computer.

```bash
ollama serve                 # if the Ollama app is not already running
ollama pull qwen3            # or llama3.1, qwen2.5, mistral-nemo: any model with tool calling
```

Open **AI → Local AI Chat (Ollama)…** (⇧⌘J, or search "Ollama" in the command palette), pick a model and ask,
for example: *"Draw the pareto chart of Defect"* or *"Run a capability analysis on Diameter with LSL 9.6 and
USL 10.4. Is the process capable?"* The model uses these tools; results and graphs appear in the Session, and
worksheet changes can be undone:

| Tool | What it does |
|---|---|
| `opentab_status` | Worksheets, columns, session results |
| `opentab_list_analyses` | Analyses and graphs with the columns each needs |
| `opentab_get_worksheet` | Column summaries and a slice of rows |
| `opentab_load_data` | Sample data, a CSV / TSV / Excel file, inline columns or CSV text |
| `opentab_edit_worksheet` | Calculator formula, sort, subset, rename column |
| `opentab_run_analysis` | Any analysis or graph, with optional colour scheme, font, title and axis labels |
| `opentab_style_graph` | Restyle graphs already in the Session |

- Keep **Let the model use OpenTab tools** ticked: without it the model can only talk, and the chat tells you
  when it tried to act.
- Small models sometimes write a tool call as JSON text instead of calling it; OpenTab runs those too.
- Models without tool calling are detected automatically and answer from a worksheet summary instead.
- The server defaults to `http://127.0.0.1:11434`, or `OLLAMA_HOST`. Server, model and the tools checkbox are
  saved in `~/.opentab/settings.json`, shared with the Python build.

## Accuracy

`cargo test` verifies results against independent references: textbook regression / ANOVA examples,
and SciPy for Mann-Whitney, Kruskal-Wallis, Levene, Bartlett, Welch t, chi-square, Wilcoxon,
Jarque-Bera, Anderson-Darling, the exact binomial test and Tukey HSD intervals. Studentized-range
probabilities (Tukey) are computed by numerical integration.

## Project layout

```
assets/icon.svg      app icon (SVG; rasterised at runtime with resvg for the window / Dock icon)
assets/icon.ico      Windows icon, embedded into OpenTab.exe by build.rs
Create_Binaries/     build scripts for macOS, Windows and Linux binaries
assets/icons/*.svg   toolbar icons
src/stats/           distributions, descriptive stats, OLS, eigen-decomposition, studentized range
src/analysis/        every analysis -> output blocks (tests, models, spc, graphs, misc, extra = DOE / PCA / MSA / Weibull)
src/calc.rs          column-calculator expression engine
src/grid.rs          spreadsheet widget          src/dialogs.rs / tools.rs   analysis & tool dialogs
src/app.rs           window, navigator, session view, command palette
src/ollama.rs        Ollama client and agent loop      src/ollama_ui.rs  chat window
src/ai_tools.rs      tools the local model can call
src/graph_editor.rs  post-creation graph style editor
src/svgexport.rs     SVG / PNG graph export and HTML session report
```

A Python / PyQt6 implementation with the same features lives on the `python-implementation` branch.

## Roadmap ideas
General linear / mixed models · response-surface & fractional-factorial DOE · censored reliability data ·
ARIMA · more control-chart variants (EWMA, CUSUM) · Box-Cox · Windows/Linux packaging.
