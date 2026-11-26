import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")

import matplotlib
matplotlib.use('QtAgg')
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QToolBar, QMessageBox, QTextEdit, QSplitter
)
from PyQt6.QtGui import QAction, QFont
from PyQt6.QtCore import Qt

from ui.graph.scatterplot.simple.simplescatterplotdialog import SimpleScatterplotDialog
from ui.graph.scatterplot.withgroups.scatterplotwithgroupsdialog import ScatterPlotWithGroupsDialog

class InteractivePlotOutput(QWidget):
    """Output panel rendering plots and providing live customization controls."""
    def __init__(self, parent=None):
        super().__init__(parent)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)

        # Plot State Tracking
        self.active_df = None
        self.active_config = None
        self.is_dark_theme = True  # Tracks the graph canvas theme

        # Matplotlib Setup
        self.figure = Figure(figsize=(9, 6), dpi=100, layout="constrained")
        self.canvas = FigureCanvas(self.figure)
        self.mpl_toolbar = NavigationToolbar(self.canvas, self)
        
        # Build Toolbar
        self.toolbar = QToolBar("Plot Actions")
        
        self.btn_edit = QAction("✏️ Edit Plot Settings", self)
        self.btn_edit.triggered.connect(self.open_edit_dialog)
        self.toolbar.addAction(self.btn_edit)
        
        self.toolbar.addSeparator()

        self.btn_theme = QAction("🌓 Toggle Graph Theme", self)
        self.btn_theme.triggered.connect(self.toggle_theme)
        self.toolbar.addAction(self.btn_theme)

        self.btn_log = QAction("📋 Toggle Log", self)
        self.btn_log.triggered.connect(self.toggle_log)
        self.toolbar.addAction(self.btn_log)

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        
        # Plot Wrapper
        plot_wrapper = QWidget()
        plot_layout = QVBoxLayout(plot_wrapper)
        plot_layout.setContentsMargins(0, 0, 0, 0)
        plot_layout.addWidget(self.toolbar)
        plot_layout.addWidget(self.mpl_toolbar)
        plot_layout.addWidget(self.canvas)
        
        # Text Log Console
        self.text_log = QTextEdit()
        self.text_log.setFont(QFont("Consolas", 10))
        self.text_log.setPlaceholderText("Statistical Output Console...")
        
        self.splitter.addWidget(plot_wrapper)
        self.splitter.addWidget(self.text_log)
        self.splitter.setSizes([600, 150])

        main_layout.addWidget(self.splitter)

    # --- Live Toolbar Actions ---
    def toggle_theme(self):
        """Flips the graph theme between dark and light and redraws."""
        self.is_dark_theme = not self.is_dark_theme
        self.rebuild_chart()

    def toggle_log(self):
        """Hides or shows the statistical text log."""
        self.text_log.setVisible(not self.text_log.isVisible())

    # --- Plot Rendering Logic ---
    def render_scatterplot(self, df: pd.DataFrame, config: dict):
        self.active_df = df
        self.active_config = config
        self.text_log.append(f"> Rendering {config['type']} Scatterplot...")
        self.rebuild_chart()

    def open_edit_dialog(self):
        if self.active_df is None or self.active_config is None:
            QMessageBox.warning(self, "Edit Error", "No active plot to edit.")
            return

        if self.active_config["type"] == "Simple":
            columns = list(self.active_df.columns)
            dialog = SimpleScatterplotDialog(
                available_columns=columns, 
                current_config=self.active_config, 
                parent=self
            )
            
            if dialog.exec():
                self.active_config = dialog.get_selections()
                self.text_log.append(f"> Updated settings applied.")
                self.rebuild_chart()
        
        elif self.active_config["type"] == "With Groups":
            columns = list(self.active_df.columns)
            dialog = ScatterPlotWithGroupsDialog(
                available_columns=columns, 
                current_config=self.active_config, 
                parent=self
            )
            if dialog.exec():
                self.active_config = dialog.get_selections()
                self.text_log.append("> Updated group settings applied.")
                self.rebuild_chart()

    def rebuild_chart(self):
        if self.active_df is None or self.active_config is None:
            return

        self.figure.clear()
        
        if self.is_dark_theme:
            bg_outer, bg_inner, text_color, grid_color = "#1e293b", "#0f172a", "#f8fafc", "#334155"
        else:
            bg_outer, bg_inner, text_color, grid_color = "#f8fafc", "#ffffff", "#0f172a", "#cbd5e1"
        
        self.figure.patch.set_facecolor(bg_outer)
        
        p_type = self.active_config["type"]
        x_col = self.active_config["x"]
        shape = self.active_config["dot_shape"]
        show_grid = self.active_config.get("show_grid", True) # Read user preference

        if p_type == "Simple":
            y_cols = [self.active_config["y"]]
            overlay_y, vary_shape = False, False
        else:
            y_cols = self.active_config["y"]
            overlay_y = self.active_config.get("overlay", False)
            vary_shape = self.active_config.get("vary_shape", False)

        num_plots = 1 if overlay_y else len(y_cols)
        axes = [self.figure.add_subplot(1, num_plots, i + 1) for i in range(num_plots)] if num_plots > 1 else [self.figure.add_subplot(1, 1, 1)]

        for idx, y_col in enumerate(y_cols):
            ax = axes[0] if overlay_y else axes[idx]
            ax.set_facecolor(bg_inner)

            if p_type == "With Groups":
                group_col = self.active_config.get("group", "")
                
                if group_col:
                    palette = self.active_config["palette"]
                    plot_df = self.active_df.dropna(subset=[x_col, y_col, group_col])
                    sns.scatterplot(
                        data=plot_df, x=x_col, y=y_col, 
                        hue=group_col, style=group_col if vary_shape else None,
                        palette=palette, marker=shape if not vary_shape else None,
                        s=80, ax=ax, label=y_col if overlay_y and not group_col else None
                    )
                else:
                    plot_df = self.active_df.dropna(subset=[x_col, y_col])
                    assigned_color = sns.color_palette(self.active_config.get("palette", "tab10"))[idx] if overlay_y else "#3b82f6"
                    sns.scatterplot(
                        data=plot_df, x=x_col, y=y_col, 
                        marker=shape, s=80, ax=ax, 
                        label=y_col, # Ensure legend works on separate graphs!
                        color=assigned_color
                    )

            if overlay_y and len(y_cols) > 1:
                ax.set_title(f"Multiple Variables vs {x_col}", color=text_color, fontsize=10)
                ax.set_ylabel("Values", color=text_color)
            else:
                ax.set_title(f"{y_col} vs {x_col}", color=text_color, fontsize=10)
                ax.set_ylabel(y_col, color=text_color)
                
            ax.set_xlabel(x_col, color=text_color)
            ax.tick_params(colors=text_color)
            
            for spine in ax.spines.values():
                spine.set_color(grid_color)
                
            # Toggle grid based on checkbox
            if show_grid:
                ax.grid(True, linestyle="--", alpha=0.5, color=grid_color)
            else:
                ax.grid(False)

        # Draw Legends on EVERY Graph
        for ax in axes:
            handles, labels = ax.get_legend_handles_labels()
            if handles:
                legend = ax.legend(handles, labels, loc='center left', bbox_to_anchor=(1.02, 0.5), frameon=True)
                for text in legend.get_texts(): text.set_color(text_color)
                if legend.get_title(): legend.get_title().set_color(text_color)
                legend.get_frame().set_facecolor(bg_outer)
                legend.get_frame().set_edgecolor(grid_color)

        self.canvas.draw()