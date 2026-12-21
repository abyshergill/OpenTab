"""Minitab-style Assistant workflows: guided decision trees, automated model selection, DOE optimizer, and Report Cards."""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

from . import analysis as A
from . import output as O
from . import stats as S
from .analysis import AnalysisError, Kind, Params
from .analysis.common import f4, fa, fp, level_sort
from .data import Worksheet, fmt_num, make_factorial_2level


@dataclass(frozen=True)
class AssistantBranch:
    key: str
    title: str
    subtitle: str
    when_to_use: str
    base_kind: Kind | None = None
    # Each slot tuple: (slot_id, label, multi, numeric_only)
    slots: tuple[tuple[str, str, bool, bool], ...] = ()
    options: tuple[str, ...] = ()  # e.g. ("specs", "subgroup", "mu0", "conf", "tolerance", "stacked", "doe_goal")


@dataclass(frozen=True)
class AssistantTopic:
    key: str
    menu_title: str
    heading: str
    prompt: str
    branches: tuple[AssistantBranch, ...]


ASSISTANT_TOPICS: dict[str, AssistantTopic] = {
    "msa": AssistantTopic(
        key="msa",
        menu_title="Measurement Systems Analysis (MSA)…",
        heading="Assistant · Measurement Systems Analysis (MSA)",
        prompt="Choose measurement or appraisal data, then set up a study or analyze an existing worksheet.",
        branches=(
            AssistantBranch(
                "gage_rr",
                "Gage R&R Study (Crossed)",
                "Continuous data · Multiple operators measure multiple parts",
                "Evaluates Repeatability (equipment) + Reproducibility (operators) against Total Study Variation and Tolerance using AIAG (<10% / 10–30% / >30%) criteria.",
                Kind.GageRR,
                (("a", "Measurement data", False, True), ("c", "Part numbers", False, False), ("d", "Operators", False, False)),
                ("tolerance",),
            ),
            AssistantBranch(
                "gage_bias",
                "Gage Bias & Linearity Check",
                "Continuous data · Compare repeated gage readings to a reference value",
                "Tests whether average gage readings differ from a known reference / master value (Bias = Mean − Reference) and plots measurement stability.",
                Kind.OneSampleT,
                (("a", "Repeated gage readings", False, True),),
                ("mu0", "conf"),
            ),
            AssistantBranch(
                "gage_plan", "Gage R&R Worksheet", "Set up study",
                "Create a crossed study. Each operator measures every part in each trial.",
                options=("msa_plan",)),
            AssistantBranch(
                "attribute_plan", "Attribute Agreement Worksheet", "Set up study",
                "Create a rating worksheet. Each appraiser assesses every test item in each trial.",
                options=("msa_plan",)),
            AssistantBranch(
                "attribute_analysis", "Attribute Agreement Analysis", "Analyze data",
                "Use one row per rating. Standards are optional. Ratings are treated as categories, not ordered scores.",
                slots=(("a", "Results / ratings", False, False), ("c", "Test items", False, False),
                       ("d", "Appraisers", False, False), ("b", "Standards (optional)", False, False)),
                options=("msa_trial", "conf")),
        ),
    ),
    "capability": AssistantTopic(
        key="capability",
        menu_title="Capability Analysis…",
        heading="Assistant · Capability Analysis",
        prompt="Select your data type to assess how well your process meets customer specifications.",
        branches=(
            AssistantBranch(
                "cap_normal",
                "Continuous Data (Normal Capability)",
                "Measurements on a continuous scale (length, voltage, weight…)",
                "Runs Capability Sixpack (SPC stability, Anderson-Darling normality, Cp/Cpk, Pp/Ppk, PPM) plus an Assistant Diagnostic Report Card.",
                Kind.CapabilitySixpack,
                (("a", "Measurement column", False, True),),
                ("specs", "subgroup"),
            ),
            AssistantBranch(
                "cap_binomial",
                "Attribute Data — Defectives (Binomial)",
                "Pass / Fail counts per lot or subgroup (% Defective & Process Z.bench)",
                "Evaluates % Defective, exact Binomial 95% CI, DPMO, Binomial Process Z.bench, and P Control Chart stability.",
                Kind.PChart,
                (("a", "Number of defectives", False, True), ("b", "Subgroup / sample sizes (optional)", False, True)),
                ("subgroup", "target_pct"),
            ),
            AssistantBranch(
                "cap_poisson",
                "Attribute Data — Defects per Unit (Poisson)",
                "Count of defects on inspected units (DPU & U Control Chart)",
                "Evaluates mean Defects Per Unit (DPU), exact Poisson 95% CI, yield = exp(−DPU), and U Control Chart stability.",
                Kind.UChart,
                (("a", "Number of defects", False, True), ("b", "Inspection units (optional)", False, True)),
                ("subgroup", "target_dpu"),
            ),
        ),
    ),
    "graphical": AssistantTopic(
        key="graphical",
        menu_title="Graphical Analysis…",
        heading="Assistant · Graphical Analysis",
        prompt="What is your objective in visualizing the data?",
        branches=(
            AssistantBranch(
                "graph_dist",
                "Graph Distribution of Data",
                "Histogram + Normal Curve + Anderson-Darling Normality Summary",
                "Inspects center, spread, skewness, outliers, and normality of one or more continuous variables.",
                Kind.Descriptive,
                (("a", "Continuous variable(s)", True, True),),
                (),
            ),
            AssistantBranch(
                "graph_groups",
                "Compare Distributions Across Groups",
                "Boxplot + Individual Value Plot by categorical factor",
                "Compares medians, spread, and individual observations side-by-side across machines, shifts, or suppliers.",
                Kind.Boxplot,
                (("a", "Response variable (Y)", False, True), ("c", "Grouping column (X)", False, False)),
                (),
            ),
            AssistantBranch(
                "graph_time",
                "Plot Data Over Time",
                "Run Chart (runs test for non-random patterns) + Time Series Plot",
                "Detects shifts, trends, mixtures, and oscillation in time-ordered manufacturing measurements.",
                Kind.RunChart,
                (("a", "Time-ordered variable", False, True),),
                (),
            ),
            AssistantBranch(
                "graph_xy",
                "Explore Relationships Between Variables",
                "Fitted Scatterplot (2 variables) or Matrix Plot + Correlation (3+ variables)",
                "Visualizes linear/nonlinear association and Pearson correlation p-values.",
                Kind.Scatter,
                (("a", "Y variable", False, True), ("b", "X variable(s)", True, True)),
                (),
            ),
            AssistantBranch(
                "graph_pareto",
                "Rank Defects / Categories (Pareto 80/20)",
                "Pareto Chart with cumulative percentage curve",
                "Identifies the vital few defect modes driving the majority of quality losses.",
                Kind.Pareto,
                (("a", "Defect / category column", False, False), ("b", "Counts column (optional)", False, True)),
                (),
            ),
        ),
    ),
    "hypothesis": AssistantTopic(
        key="hypothesis",
        menu_title="Hypothesis Tests…",
        heading="Assistant · Hypothesis Tests",
        prompt="How many samples are you comparing, and what parameter do you want to test?",
        branches=(
            AssistantBranch(
                "hyp_1t",
                "1-Sample t (Compare Mean to Target)",
                "1 continuous sample vs target value μ₀",
                "Tests whether the population mean differs from a target value, with outlier & normality diagnostics.",
                Kind.OneSampleT,
                (("a", "Sample column", False, True),),
                ("mu0", "conf"),
            ),
            AssistantBranch(
                "hyp_1prop",
                "1-Sample % Defective (1 Proportion)",
                "Event count out of N trials vs target proportion",
                "Exact binomial test and confidence interval for a defect rate or pass rate.",
                Kind.OneProp,
                (),
                ("prop1", "conf"),
            ),
            AssistantBranch(
                "hyp_2t",
                "2-Sample t (Compare Two Means)",
                "2 independent continuous samples (Welch t-test, no equal-variance assumption needed)",
                "Tests whether two group means differ and checks practical difference, normality, and equal variances.",
                Kind.TwoSampleT,
                (("a", "Sample 1 (or Stacked Response)", False, True), ("b", "Sample 2", False, True)),
                ("stacked", "conf"),
            ),
            AssistantBranch(
                "hyp_paired",
                "Paired t (Same Units Measured Twice)",
                "2 paired columns on identical parts / units",
                "Tests whether the mean paired difference differs from zero.",
                Kind.PairedT,
                (("a", "Measurement 1", False, True), ("b", "Measurement 2", False, True)),
                ("conf",),
            ),
            AssistantBranch(
                "hyp_2sd",
                "2-Sample / Multi-Sample Standard Deviations",
                "Compare process variation across 2 or more groups (Levene & Bartlett)",
                "Tests whether standard deviations differ across groups — robust to non-normality via Levene's test.",
                Kind.Variances,
                (("a", "Response column", False, True), ("c", "Group / Factor column", False, False)),
                ("conf",),
            ),
            AssistantBranch(
                "hyp_anova",
                "One-Way ANOVA (Compare >2 Means)",
                "3 or more groups · Continuous response + Tukey pairwise comparisons",
                "Tests whether any group mean differs and identifies which specific pairs differ.",
                Kind.OneWayAnova,
                (("a", "Response column", False, True), ("c", "Factor / Group column", False, False)),
                ("conf",),
            ),
            AssistantBranch(
                "hyp_chisq",
                "Chi-Square Association (Categorical Outcomes)",
                "Compare multinomial / categorical distributions across groups",
                "Tests independence / association between two categorical variables.",
                Kind.ChiSquare,
                (("a", "Row category column", False, False), ("c", "Column category column", False, False)),
                (),
            ),
        ),
    ),
    "regression": AssistantTopic(
        key="regression",
        menu_title="Regression…",
        heading="Assistant · Regression",
        prompt="Model the relationship between a continuous response (Y) and one or more continuous predictors (X).",
        branches=(
            AssistantBranch(
                "reg_simple",
                "Simple Regression (1 X Variable — Auto Linear vs Quadratic)",
                "Automatically compares Linear vs Quadratic fit using Adjusted R² and curvature p-value",
                "Selects the best-fitting model, plots confidence & prediction bands, flags unusual residuals, and builds an Assistant Report Card.",
                Kind.FittedLine,
                (("a", "Response (Y)", False, True), ("b", "Predictor (X)", False, True)),
                ("conf",),
            ),
            AssistantBranch(
                "reg_multiple",
                "Multiple Regression (2–5 X Variables)",
                "Fits full OLS model with VIF multicollinearity check, standardized effects & 4-in-1 residuals",
                "Identifies statistically significant predictors, R² / R²(adj), high-leverage points, and multicollinearity.",
                Kind.Regression,
                (("a", "Response (Y)", False, True), ("b", "Predictors (2 or more X columns)", True, True)),
                ("conf",),
            ),
        ),
    ),
    "doe_plan": AssistantTopic(
        key="doe_plan",
        menu_title="Plan and Create…",
        heading="Assistant · DOE — Plan and Create Screening / Characterization Design",
        prompt="Generate a randomized 2-level factorial design worksheet with replicates and center points.",
        branches=(
            AssistantBranch(
                "doe_create_2k",
                "Create 2-Level Full Factorial Design (2–7 Factors)",
                "Builds StdOrder, RunOrder, CenterPt, Blocks, Factor columns & blank Response column",
                "Ideal for screening and characterizing main effects + 2-way interactions with full orthogonality.",
                None,
                (),
                ("doe_builder",),
            ),
        ),
    ),
    "doe_analyze": AssistantTopic(
        key="doe_analyze",
        menu_title="Analyze and Interpret…",
        heading="Assistant · DOE — Analyze Factorial Design & Optimize Response",
        prompt="Fit main effects & 2-way interactions, view Pareto of Standardized Effects, and find optimal factor settings.",
        branches=(
            AssistantBranch(
                "doe_interpret",
                "Analyze Factorial Design + Response Optimizer",
                "Fits coded effects, Pareto chart, Main/Interaction plots & predicts best corner settings",
                "Automatically evaluates all factor combinations to Maximize, Minimize, or hit a Target response Y.",
                Kind.FactorialAnova,
                (("a", "Response column (Y)", False, True), ("b", "Factor columns (2 or more)", True, False)),
                ("doe_goal", "conf"),
            ),
        ),
    ),
    "ba_capability": AssistantTopic(
        key="ba_capability",
        menu_title="Before/After Capability Analysis…",
        heading="Assistant · Before/After Capability Analysis",
        prompt="Quantify whether a process improvement reduced variation, improved centering, and increased Cpk / Ppk.",
        branches=(
            AssistantBranch(
                "ba_cap_run",
                "Before vs After Continuous Capability",
                "Compares Before & After StDev (F-test), Mean (Welch t), Cpk, Ppk, and Out-of-Spec PPM",
                "Supports separate Before / After columns or a single stacked measurement column with a Stage column.",
                Kind.BeforeAfterCapability,
                (("a", "Baseline (Before) column", False, True), ("b", "Improved (After) column", False, True)),
                ("stacked", "specs", "subgroup", "conf"),
            ),
        ),
    ),
    "ba_spc": AssistantTopic(
        key="ba_spc",
        menu_title="Before/After Control Charts…",
        heading="Assistant · Before/After Control Charts",
        prompt="Compare staged control limits, special-cause stability, mean shift, and variation change across an intervention.",
        branches=(
            AssistantBranch(
                "ba_spc_imr",
                "Before/After I-MR Chart (Individual Observations)",
                "Subgroup size = 1 · Continuous measurements not collected in subgroups",
                "Plots stepped Before/After Individuals and Moving Range charts with mean-shift & σ-reduction tests.",
                Kind.BeforeAfterSPC,
                (("a", "Baseline (Before) column", False, True), ("b", "Improved (After) column", False, True)),
                ("stacked", "conf"),
            ),
            AssistantBranch(
                "ba_spc_xbarr",
                "Before/After Xbar-R Chart (Subgrouped Data)",
                "Subgroup size ≥ 2 · Rational subgroups collected under identical conditions",
                "Plots stepped Before/After Subgroup Mean and Subgroup Range control charts.",
                Kind.BeforeAfterSPC,
                (("a", "Baseline (Before) column", False, True), ("b", "Improved (After) column", False, True)),
                ("stacked", "subgroup_min2", "conf"),
            ),
        ),
    ),
    "control_charts": AssistantTopic(
        key="control_charts",
        menu_title="Control Charts…",
        heading="Assistant · Control Charts Decision Tree",
        prompt="Choose your data type and subgrouping structure — the Assistant selects the right Shewhart chart and checks stability.",
        branches=(
            AssistantBranch(
                "cc_imr",
                "I-MR Chart (Continuous · Subgroup Size = 1)",
                "Individual measurements over time",
                "Tracks process location (Individuals) and short-term variation (Moving Range) with all 8 Nelson rules.",
                Kind.IMR,
                (("a", "Measurement column", False, True),),
                (),
            ),
            AssistantBranch(
                "cc_xbarr",
                "Xbar-R Chart (Continuous · Subgroup Size 2 to 8)",
                "Subgrouped continuous data (small subgroups n ≤ 8)",
                "Tracks subgroup means and ranges with all 8 Nelson special-cause tests.",
                Kind.XbarR,
                (("a", "Observation column(s)", True, True),),
                ("subgroup_2_8",),
            ),
            AssistantBranch(
                "cc_xbars",
                "Xbar-S Chart (Continuous · Subgroup Size > 8)",
                "Subgrouped continuous data (larger subgroups n ≥ 9)",
                "Uses subgroup standard deviation S instead of range R for higher efficiency when n > 8.",
                Kind.XbarS,
                (("a", "Observation column(s)", True, True),),
                ("subgroup_9_25",),
            ),
            AssistantBranch(
                "cc_p",
                "P Chart (Attribute · Defectives / Pass-Fail)",
                "Proportion of defective items per subgroup (constant or variable sample size)",
                "Monitors fraction nonconforming across lots or inspection batches.",
                Kind.PChart,
                (("a", "Defectives count column", False, True), ("b", "Subgroup size column (optional)", False, True)),
                ("subgroup_attr",),
            ),
            AssistantBranch(
                "cc_u",
                "U Chart (Attribute · Defects per Unit)",
                "Count of defects across constant or variable inspection units",
                "Monitors Poisson defect rate per unit over time.",
                Kind.UChart,
                (("a", "Defects count column", False, True), ("b", "Inspection units column (optional)", False, True)),
                ("subgroup_unit",),
            ),
        ),
    ),
}


ASSISTANT_MENU_STRUCTURE = [
    ("msa", "Measurement Systems Analysis (MSA)…"),
    ("capability", "Capability Analysis…"),
    ("graphical", "Graphical Analysis…"),
    ("hypothesis", "Hypothesis Tests…"),
    ("regression", "Regression…"),
    ("submenu:DOE", [
        ("doe_plan", "Plan and Create…"),
        ("doe_analyze", "Analyze and Interpret…"),
    ]),
    "separator",
    ("ba_capability", "Before/After Capability Analysis…"),
    ("ba_spc", "Before/After Control Charts…"),
    "separator",
    ("control_charts", "Control Charts…"),
]


def effective_slots(branch: AssistantBranch, stacked: bool) -> list[tuple[str, str, bool, bool]]:
    """Return active (slot_id, label, multi, numeric_only) list accounting for stacked toggle."""
    if stacked and branch.key in ("hyp_2t", "ba_cap_run", "ba_spc_imr", "ba_spc_xbarr"):
        return [
            ("a", "Measurement / Response column (stacked)", False, True),
            ("c", "Stage / Group column", False, False),
        ]
    return list(branch.slots)


def run_assistant_branch(
    branch_key: str,
    ws: Worksheet,
    p: Params,
    extra: dict | None = None,
) -> tuple[str, list, Worksheet | None]:
    """Execute an Assistant workflow branch on `ws`.
    Returns `(output_title, output_blocks, created_worksheet_or_None)`.
    """
    extra = extra or {}

    if branch_key in ("gage_plan", "attribute_plan", "attribute_analysis"):
        from . import msa
        if branch_key == "attribute_analysis":
            return msa.analyze(ws, p, extra.get("trial_col"), extra.get("good_value"))
        return msa.plan(branch_key == "attribute_plan", extra)

    # 1. DOE -> Plan and Create
    if branch_key == "doe_create_2k":
        factors = extra.get("factors") or [("Temp", 150.0, 200.0), ("Pressure", 40.0, 80.0), ("Time", 10.0, 30.0)]
        replicates = int(extra.get("replicates", 1))
        center_pts = int(extra.get("center_pts", 0))
        randomize = bool(extra.get("randomize", True))
        seed = int(extra.get("seed", 42))
        sheet_name = str(extra.get("sheet_name") or f"DOE 2^{len(factors)}").strip()
        try:
            doe_ws = make_factorial_2level(
                factors,
                replicates=replicates,
                center_pts=center_pts,
                randomize=randomize,
                seed=seed,
                name=sheet_name,
            )
        except ValueError as e:
            raise AnalysisError(str(e))
        k = len(factors)
        total_runs = len(doe_ws.cols[0].values) if doe_ws.cols else (replicates * (1 << k) + center_pts)
        actual_runs = doe_ws.used_rows()
        f_rows = [[nm, fmt_num(lo), fmt_num(hi), fmt_num(0.5 * (lo + hi))] for nm, lo, hi in factors]
        blocks = [
            O.Heading(f"Assistant DOE Plan: 2^{k} Full Factorial Design"),
            O.Stats([
                ("Factors (k)", str(k)),
                ("Base Corners", str(1 << k)),
                ("Replicates", str(replicates)),
                ("Center Points", str(center_pts)),
                ("Total Runs", str(actual_runs)),
                ("Run Order", "Randomized" if randomize else "Standard"),
            ]),
            O.table(["Factor", "Low (−1)", "High (+1)", "Center (0)"], f_rows),
            O.Note(
                f"Created worksheet “{doe_ws.name}” with {actual_runs} runs. "
                "Enter your measured experimental outcomes in the “Response” column, then choose Assistant ▸ DOE ▸ Analyze and Interpret…."
            ),
        ]
        return f"Assistant DOE Plan ({doe_ws.name})", blocks, doe_ws

    # 2. Capability -> Binomial Defectives
    if branch_key == "cap_binomial":
        blocks = A.run(Kind.PChart, ws, p)
        c_def = p.a[0]
        defs = ws.nums(c_def)
        if p.b:
            ns = ws.nums(p.b[0])
            m_len = min(len(defs), len(ns))
            tot_d, tot_n = sum(defs[:m_len]), sum(ns[:m_len])
        else:
            tot_d = sum(defs)
            tot_n = len(defs) * max(1, int(p.subgroup))
        p_bar = tot_d / max(tot_n, 1.0)
        p_clamped = min(max(p_bar, 1e-9), 1.0 - 1e-9)
        z_bench = S.norm_ppf(1.0 - p_clamped)
        dpmo = 1e6 * p_bar
        # Clopper-Pearson style normal/Wilson 95% interval
        se = math.sqrt(p_bar * (1.0 - p_bar) / max(tot_n, 1.0))
        lo_pct = max(0.0, 100.0 * (p_bar - 1.96 * se))
        hi_pct = min(100.0, 100.0 * (p_bar + 1.96 * se))
        target_pct = float(extra.get("target_pct", 0.0) or 0.0)
        rc = [
            ["Subgroup Count", "OK" if len(defs) >= 20 else "LOW SAMPLE", f"{len(defs)} subgroups inspected (≥ 20 recommended for control limits)."],
            ["% Defective", "CAPABLE" if (target_pct <= 0 or 100.0 * p_bar <= target_pct) else "ABOVE TARGET", f"Mean = {100.0 * p_bar:.3f}% (95% CI: {lo_pct:.3f}% to {hi_pct:.3f}%), {dpmo:.0f} PPM."],
            ["Process Z.bench", "GOOD" if z_bench >= 3.0 else "IMPROVE", f"Binomial Z.bench = {f4(z_bench)} (equivalent short-term Z ≈ {f4(z_bench + 1.5)})."],
        ]
        blocks = [
            O.Heading(f"Assistant · Binomial Capability Analysis ({ws.col_label(c_def)})"),
            O.Stats([
                ("Total Defectives", fmt_num(tot_d)),
                ("Total Inspected", fmt_num(tot_n)),
                ("% Defective", f"{100.0 * p_bar:.3f}%"),
                ("PPM", f"{dpmo:.0f}"),
                ("Process Z.bench", f4(z_bench)),
            ]),
            *blocks,
            O.Heading("Assistant Report Card"),
            O.table(["Diagnostic Check", "Status", "Engineering Summary"], rc),
        ]
        return f"Assistant Capability (Binomial): {ws.col_label(c_def)}", blocks, None

    # 3. Capability -> Poisson Defects per Unit
    if branch_key == "cap_poisson":
        blocks = A.run(Kind.UChart, ws, p)
        c_def = p.a[0]
        defs = ws.nums(c_def)
        if p.b:
            us = ws.nums(p.b[0])
            m_len = min(len(defs), len(us))
            tot_d, tot_u = sum(defs[:m_len]), sum(us[:m_len])
        else:
            tot_d = sum(defs)
            tot_u = len(defs) * max(1, int(p.subgroup))
        dpu = tot_d / max(tot_u, 1e-9)
        se_dpu = math.sqrt(max(tot_d, 0.5)) / max(tot_u, 1e-9)
        yield_pct = 100.0 * math.exp(-dpu)
        target_dpu = float(extra.get("target_dpu", 0.0) or 0.0)
        rc = [
            ["Inspection Coverage", "OK" if len(defs) >= 20 else "LOW SAMPLE", f"{len(defs)} samples totaling {fmt_num(tot_u)} inspection units."],
            ["Mean DPU", "CAPABLE" if (target_dpu <= 0 or dpu <= target_dpu) else "ABOVE TARGET", f"DPU = {f4(dpu)} (95% CI: {f4(max(0.0, dpu - 1.96 * se_dpu))} to {f4(dpu + 1.96 * se_dpu)})."],
            ["First-Time Yield", "GOOD" if yield_pct >= 95.0 else "CHECK", f"Poisson Defect-Free Yield exp(−DPU) = {yield_pct:.2f}%."],
        ]
        blocks = [
            O.Heading(f"Assistant · Poisson Capability Analysis ({ws.col_label(c_def)})"),
            O.Stats([
                ("Total Defects", fmt_num(tot_d)),
                ("Total Units", fmt_num(tot_u)),
                ("Mean DPU", f4(dpu)),
                ("Defect-Free Yield", f"{yield_pct:.2f}%"),
            ]),
            *blocks,
            O.Heading("Assistant Report Card"),
            O.table(["Diagnostic Check", "Status", "Engineering Summary"], rc),
        ]
        return f"Assistant Capability (Poisson): {ws.col_label(c_def)}", blocks, None

    # 4. Capability -> Normal Sixpack + Assistant Report Card
    if branch_key == "cap_normal":
        p_run = p.clone()
        blocks = A.run(Kind.CapabilitySixpack, ws, p_run)
        x = ws.nums(p_run.a[0])
        ad_s, ad_p = S.anderson_darling(x)
        rc = [
            ["Sample Size", "OK" if len(x) >= 30 else "CHECK", f"N = {len(x)} observations (≥ 30 recommended; ≥ 100 ideal for tail PPM)."],
            ["Normality", "PASS" if ad_p >= 0.05 else "WARNING", f"Anderson-Darling p = {fp(ad_p)} ({'normal model adequate' if ad_p >= 0.05 else 'consider Box-Cox or Weibull fit'})."],
            ["Specification Target", "READY", f"Evaluated against LSL={p_run.lsl or '*'}, Target={p_run.target or '*'}, USL={p_run.usl or '*'} (standard benchmark Cpk ≥ 1.33)."],
        ]
        blocks.append(O.Heading("Assistant Report Card"))
        blocks.append(O.table(["Diagnostic Check", "Status", "Engineering Summary"], rc))
        return f"Assistant Capability (Normal): {ws.col_label(p_run.a[0])}", blocks, None

    # 5. MSA -> Gage R&R + AIAG Report Card
    if branch_key == "gage_rr":
        blocks = A.run(Kind.GageRR, ws, p.clone())
        blocks.append(O.Note("AIAG MSA Guideline: %StudyVar < 10% = Acceptable · 10%–30% = Marginal depending on application · > 30% = Unacceptable (improve gage/fixture/training); Distinct Categories ndc ≥ 5."))
        return f"Assistant MSA (Gage R&R): {ws.col_label(p.a[0])}", blocks, None

    if branch_key == "gage_bias":
        p_run = p.clone()
        blocks = A.run(Kind.OneSampleT, ws, p_run)
        x = ws.nums(p_run.a[0])
        bias = S.mean(x) - p_run.mu0 if x else 0.0
        p_rc = Params.new(Kind.RunChart)
        p_rc.a = list(p_run.a)
        blocks.extend(A.run(Kind.RunChart, ws, p_rc))
        blocks.insert(
            1,
            O.Stats([
                ("Reference Value", f4(p_run.mu0)),
                ("Observed Mean", f4(S.mean(x))),
                ("Estimated Bias", f"{bias:+.5g}"),
                ("Repeatability SD", f4(S.sd(x)) if len(x) > 1 else "*"),
            ]),
        )
        return f"Assistant Gage Bias Study: {ws.col_label(p_run.a[0])}", blocks, None

    # 6. Graphical Analysis branches
    if branch_key == "graph_dist":
        p_desc = p.clone()
        p_desc.flag1 = True
        blocks = A.run(Kind.Descriptive, ws, p_desc)
        p_norm = Params.new(Kind.Normality)
        p_norm.a = list(p.a)
        blocks.extend(A.run(Kind.Normality, ws, p_norm))
        return "Assistant Graphical Analysis · Distribution", blocks, None

    if branch_key == "graph_groups":
        if not p.a or p.c is None:
            raise AnalysisError("Select both a Response variable (Y) and a Grouping column (X).")
        p_box = Params.new(Kind.Boxplot)
        p_box.variant = 1  # One Y, With Groups
        p_box.a = list(p.a)
        p_box.b = [p.c]
        blocks = A.run(Kind.Boxplot, ws, p_box)
        p_iv = Params.new(Kind.IndividualValue)
        p_iv.variant = 1
        p_iv.a = list(p.a)
        p_iv.b = [p.c]
        blocks.extend(A.run(Kind.IndividualValue, ws, p_iv))
        return f"Assistant Graphical Analysis · {ws.col_label(p.a[0])} by {ws.col_label(p.c)}", blocks, None

    if branch_key == "graph_time":
        blocks = A.run(Kind.RunChart, ws, p.clone())
        return f"Assistant Graphical Analysis · Time Order ({ws.col_label(p.a[0])})", blocks, None

    if branch_key == "graph_xy":
        if not p.a or not p.b:
            raise AnalysisError("Select a Y variable and at least one X variable.")
        if len(p.b) == 1:
            p_sc = Params.new(Kind.Scatter)
            p_sc.variant = 2  # With Regression
            p_sc.a = list(p.a)
            p_sc.b = list(p.b)
            blocks = A.run(Kind.Scatter, ws, p_sc)
            p_cor = Params.new(Kind.Correlation)
            p_cor.a = [p.a[0], p.b[0]]
            blocks.extend(A.run(Kind.Correlation, ws, p_cor))
        else:
            cols = [p.a[0]] + [c for c in p.b if c != p.a[0]]
            p_mx = Params.new(Kind.MatrixPlot)
            p_mx.a = cols
            blocks = A.run(Kind.MatrixPlot, ws, p_mx)
            p_cor = Params.new(Kind.Correlation)
            p_cor.a = cols
            blocks.extend(A.run(Kind.Correlation, ws, p_cor))
        return "Assistant Graphical Analysis · Relationships", blocks, None

    if branch_key == "graph_pareto":
        blocks = A.run(Kind.Pareto, ws, p.clone())
        return "Assistant Graphical Analysis · Pareto", blocks, None

    # 7. Regression -> Auto Simple (Linear vs Quadratic) or Multiple
    if branch_key == "reg_simple":
        if not p.a or not p.b:
            raise AnalysisError("Select both Response (Y) and Predictor (X).")
        yc, xc = p.a[0], p.b[0]
        yv, xv = ws.num_opt(yc), ws.num_opt(xc)
        pairs = [(xv[i], yv[i]) for i in range(min(len(xv), len(yv))) if xv[i] is not None and yv[i] is not None]
        if len(pairs) < 4:
            raise AnalysisError("Simple Assistant Regression needs at least 4 complete (X, Y) rows.")
        xs = np.array([r[0] for r in pairs], dtype=float)
        ys = np.array([r[1] for r in pairs], dtype=float)
        ols1 = S.ols_fit(np.column_stack([np.ones_like(xs), xs]), ys, True)
        deg_best = 1
        quad_p = 1.0
        r2_adj_2 = float("nan")
        if len(pairs) >= 5 and len(set(xs.tolist())) >= 3:
            ols2 = S.ols_fit(np.column_stack([np.ones_like(xs), xs, xs * xs]), ys, True)
            if ols2 is not None:
                r2_adj_2 = ols2.r2_adj
                if len(ols2.se) >= 3 and ols2.se[2] > 0:
                    t_q = abs(ols2.beta[2] / ols2.se[2])
                    quad_p = S.t_p2(t_q, max(1.0, ols2.df_resid))
                if ols1 is not None and quad_p < (1.0 - p.conf / 100.0) and ols2.r2_adj > ols1.r2_adj + 0.01:
                    deg_best = 2

        p_fl = p.clone()
        p_fl.degree = deg_best
        p_fl.flag1 = True
        p_fl.flag2 = True
        blocks = A.run(Kind.FittedLine, ws, p_fl)
        model_lbl = "Quadratic (Order 2)" if deg_best == 2 else "Linear (Order 1)"
        rc = [
            ["Automatic Model Selection", model_lbl.upper(), f"Linear R²(adj) = {100.0 * max(0.0, ols1.r2_adj if ols1 else 0.0):.1f}% vs Quadratic R²(adj) = {100.0 * max(0.0, r2_adj_2):.1f}% (curvature p = {fp(quad_p)})."],
            ["Explained Variation", "STRONG" if ((ols1.r2 if ols1 else 0.0) if deg_best == 1 else r2_adj_2) >= 0.65 else "MODERATE / WEAK", f"Selected {model_lbl} model captures the primary trend between {ws.col_label(xc)} and {ws.col_label(yc)}."],
            ["Sample Size", "OK" if len(pairs) >= 15 else "SMALL N", f"N = {len(pairs)} observations (≥ 15 recommended for reliable prediction intervals)."],
        ]
        blocks.append(O.Heading("Assistant Regression Report Card"))
        blocks.append(O.table(["Diagnostic Check", "Selected / Status", "Engineering Summary"], rc))
        return f"Assistant Regression ({model_lbl}): {ws.col_label(yc)} vs {ws.col_label(xc)}", blocks, None

    if branch_key == "reg_multiple":
        p_reg = p.clone()
        p_reg.flag1 = True
        p_reg.flag2 = True
        blocks = A.run(Kind.Regression, ws, p_reg)
        blocks.append(O.Note("Assistant Check: Verify VIF < 5 (low multicollinearity) and inspect standardized residuals > |2| for unusual observations."))
        return f"Assistant Multiple Regression: {ws.col_label(p_reg.a[0])}", blocks, None

    # 8. DOE -> Analyze and Interpret (+ Response Optimizer!)
    if branch_key == "doe_interpret":
        p_doe = p.clone()
        p_doe.flag1 = True
        blocks = A.run(Kind.FactorialAnova, ws, p_doe)

        # Response Optimizer across all corner settings of the 2-level factors
        yc = p_doe.a[0]
        fcols = list(p_doe.b)
        goal = str(extra.get("doe_goal", "maximize")).lower()
        target_y = float(extra.get("doe_target", 0.0) or 0.0)

        yv = ws.num_opt(yc)
        f_levels = []
        valid_rows = []
        n_used = ws.used_rows()
        for r in range(n_used):
            if r >= len(yv) or yv[r] is None:
                continue
            vals = []
            ok = True
            for fc in fcols:
                cats = ws.cats(fc)
                if r >= len(cats) or cats[r] is None:
                    ok = False
                    break
                vals.append(cats[r])
            if ok:
                valid_rows.append((vals, float(yv[r])))

        if valid_rows:
            for j in range(len(fcols)):
                lvls = level_sort([row[0][j] for row in valid_rows])
                f_levels.append((lvls[0], lvls[-1]))
            # Cell means / regression prediction on corners
            k = len(fcols)
            X_rows, y_vec = [], []
            for vals, y_val in valid_rows:
                coded = []
                for j, v in enumerate(vals):
                    lo_s, hi_s = f_levels[j]
                    try:
                        lo_f, hi_f, vf = float(lo_s), float(hi_s), float(v)
                        mid = 0.5 * (lo_f + hi_f)
                        half = 0.5 * (hi_f - lo_f) or 1.0
                        coded.append((vf - mid) / half)
                    except ValueError:
                        coded.append(1.0 if v == hi_s else -1.0)
                row_x = [1.0, *coded]
                for i1, i2 in itertools.combinations(range(k), 2):
                    if 1 + k + (k * (k - 1)) // 2 < len(valid_rows):
                        row_x.append(coded[i1] * coded[i2])
                X_rows.append(row_x)
                y_vec.append(y_val)
            X_mat = np.array(X_rows, dtype=float)
            beta, *_ = np.linalg.lstsq(X_mat, np.array(y_vec, dtype=float), rcond=None)
            include_2fi = X_mat.shape[1] > (1 + k)

            candidates = []
            for signs in itertools.product([-1.0, 1.0], repeat=k):
                rx = [1.0, *signs]
                if include_2fi:
                    for i1, i2 in itertools.combinations(range(k), 2):
                        rx.append(signs[i1] * signs[i2])
                y_hat = float(np.dot(rx, beta))
                labels = [f_levels[j][1] if signs[j] > 0 else f_levels[j][0] for j in range(k)]
                if goal == "minimize":
                    score = y_hat
                elif goal == "target":
                    score = abs(y_hat - target_y)
                else:
                    score = -y_hat
                candidates.append((score, y_hat, labels))
            candidates.sort(key=lambda item: item[0])
            top_rows = []
            for rank_idx, (_, yh, lbls) in enumerate(candidates[: min(4, len(candidates))], start=1):
                top_rows.append([f"#{rank_idx}", *lbls, f4(yh)])
            goal_desc = {"maximize": "Maximize Y", "minimize": "Minimize Y", "target": f"Hit Target Y = {f4(target_y)}"}.get(goal, "Maximize Y")
            blocks.append(O.Heading(f"Assistant DOE Response Optimizer ({goal_desc})"))
            blocks.append(O.table(["Rank", *[ws.col_label(fc) for fc in fcols], f"Predicted {ws.col_label(yc)}"], top_rows))
        return f"Assistant DOE Analysis: {ws.col_label(yc)}", blocks, None

    # 9. Hypothesis Tests + Control Charts + Before/After
    branch_obj = None
    for t in ASSISTANT_TOPICS.values():
        for b in t.branches:
            if b.key == branch_key:
                branch_obj = b
                break
    if branch_obj is None or branch_obj.base_kind is None:
        raise AnalysisError(f"Unknown Assistant workflow: {branch_key}")

    p_exec = p.clone()
    if branch_key == "ba_spc_imr":
        p_exec.subgroup = 1
        p_exec.flag2 = True
    elif branch_key == "ba_spc_xbarr":
        p_exec.subgroup = max(2, int(p_exec.subgroup))
        p_exec.flag2 = True
    elif branch_key == "cc_imr":
        p_exec.flag2 = True
    elif branch_key == "cc_xbarr":
        p_exec.subgroup = max(2, min(8, int(p_exec.subgroup)))
        p_exec.flag2 = True
    elif branch_key == "cc_xbars":
        p_exec.subgroup = max(9, int(p_exec.subgroup))
        p_exec.flag2 = True

    blocks = A.run(branch_obj.base_kind, ws, p_exec)

    # Append Assistant diagnostic note for Hypothesis & Control Chart branches
    if branch_key.startswith("hyp_"):
        alpha = 1.0 - p_exec.conf / 100.0
        blocks.append(
            O.Note(
                f"Assistant Interpretation Guide (α = {fa(alpha)}): If p-value < {fa(alpha)}, conclude a statistically significant difference exists; "
                "inspect the confidence interval to verify engineering / practical significance."
            )
        )
    elif branch_key.startswith("cc_"):
        n_obs = len(ws.nums(p_exec.a[0])) if p_exec.a else 0
        blocks.append(
            O.Heading("Assistant Control Chart Report Card")
        )
        blocks.append(
            O.table(
                ["Diagnostic Check", "Status", "Engineering Summary"],
                [
                    ["Chart Selection", "MATCHED", f"{branch_obj.title} selected by Assistant data/subgroup rules."],
                    ["Baseline Data Volume", "OK" if n_obs >= 25 else "COLLECT MORE DATA", f"{n_obs} rows in primary column (≥ 25 subgroups/points recommended for stable control limits)."],
                ],
            )
        )
    return f"Assistant · {branch_obj.base_kind.title}", blocks, None
