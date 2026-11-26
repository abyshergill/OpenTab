import os
import pandas as pd
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QCloseEvent
from PyQt6.QtWidgets import (
    QMainWindow, QSplitter, QToolBar, QApplication, 
    QFileDialog, QMessageBox, QTableWidget, QTableWidgetItem
)

from ui.navigator import ProjectNavigator
from ui.worksheet_manager import MultiWorksheetManager
from ui.ai_sidebar import AIAssistantPanel
from ui.themes import LIGHT_THEME, DARK_THEME
from core.stats_plugins import SummaryStatsPlugin, NormalityTestPlugin

# New Output and Scatterplot Dialogs
from ui.output_window import InteractivePlotOutput
from ui.graph.scatterplot.scatterplot_dialog import ScatterplotTypeDialog
from ui.graph.scatterplot.simple.simplescatterplotdialog import SimpleScatterplotDialog
from ui.graph.scatterplot.withgroups.scatterplotwithgroupsdialog import ScatterPlotWithGroupsDialog


class OpenTabMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenTab - AI Native Statistical Package")
        self.resize(1280, 720)

        # State tracking
        self.is_dark_mode = True
        self.current_file_path = None
        self.is_dirty = False

        # Plugin Registry
        self.plugins = {}
        self.register_plugin(SummaryStatsPlugin())
        self.register_plugin(NormalityTestPlugin())

        # Floating AI Panel Instance
        self.ai_panel = AIAssistantPanel(self)

        # Construct Layouts
        self.init_menus_and_toolbars()
        self.init_central_workspace()

        # Apply Default Theme
        self.apply_theme()
        
        self.statusBar().showMessage("OpenTab Engine Active | System Normal")

    def register_plugin(self, plugin):
        self.plugins[plugin.name] = plugin

    # --------------------------------------------------------------------------
    # Menus and Toolbars
    # --------------------------------------------------------------------------
    def init_menus_and_toolbars(self):
        menu_bar = self.menuBar()
        menu_bar.setNativeMenuBar(False)
        
        # --- FILE MENU ---
        file_menu = menu_bar.addMenu("File")
        
        new_sheet_act = QAction("New Worksheet", self)
        new_sheet_act.setShortcut("Ctrl+N")
        new_sheet_act.triggered.connect(self.handle_new_worksheet)
        file_menu.addAction(new_sheet_act)

        open_act = QAction("Open Project...", self)
        open_act.setShortcut("Ctrl+O")
        open_act.triggered.connect(self.open_project)
        file_menu.addAction(open_act)
        
        file_menu.addSeparator()

        save_act = QAction("Save Project", self)
        save_act.setShortcut("Ctrl+S")
        save_act.triggered.connect(self.save_project)
        file_menu.addAction(save_act)

        save_as_act = QAction("Save Project As...", self)
        save_as_act.setShortcut("Ctrl+Shift+S")
        save_as_act.triggered.connect(self.save_project_as)
        file_menu.addAction(save_as_act)

        file_menu.addSeparator()

        exit_act = QAction("Exit OpenTab", self)
        exit_act.setShortcut("Alt+F4")
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        # --- GRAPH MENU ---
        graph_menu = menu_bar.addMenu("Graph")
        scatter_act = QAction("Scatterplots...", self)
        scatter_act.triggered.connect(self.open_scatterplot_workflow)
        graph_menu.addAction(scatter_act)

        # --- STAT MENU ---
        stat_menu = menu_bar.addMenu("Stat")
        for name in self.plugins.keys():
            action = QAction(name, self)
            action.triggered.connect(lambda _, n=name: self.run_plugin(n))
            stat_menu.addAction(action)

        # --- TOOLBAR ---
        toolbar = QToolBar("Main Toolbar")
        self.addToolBar(toolbar)
        toolbar.addAction(new_sheet_act)
        toolbar.addAction(save_act)
        toolbar.addSeparator()

        toggle_ai_act = QAction("🤖 Toggle AI Panel", self)
        toggle_ai_act.triggered.connect(self.toggle_ai_panel)
        toolbar.addAction(toggle_ai_act)

        toggle_theme_act = QAction("🌓 Toggle Theme", self)
        toggle_theme_act.triggered.connect(self.toggle_theme)
        toolbar.addAction(toggle_theme_act)

    # --------------------------------------------------------------------------
    # Central Workspace (Restored perfectly to your design)
    # --------------------------------------------------------------------------
    def init_central_workspace(self):
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Navigator
        self.navigator = ProjectNavigator()
        self.main_splitter.addWidget(self.navigator)

        # Vertical Splitter (Top Output | Bottom Worksheets)
        self.center_splitter = QSplitter(Qt.Orientation.Vertical)
        
        # New Interactive Output Window (replaces old text console)
        self.output_window = InteractivePlotOutput()
        
        # Worksheet Manager
        self.worksheet_manager = MultiWorksheetManager()
        self.worksheet_manager.add_worksheet("Sheet1")
        self.worksheet_manager.add_worksheet("Sheet2")

        self.center_splitter.addWidget(self.output_window)
        self.center_splitter.addWidget(self.worksheet_manager)
        self.center_splitter.setSizes([350, 350])

        self.main_splitter.addWidget(self.center_splitter)
        self.main_splitter.setSizes([200, 1000])

        self.setCentralWidget(self.main_splitter)

    # --------------------------------------------------------------------------
    # Active Data Engine & Plotting Workflow
    # --------------------------------------------------------------------------
    def get_active_worksheet_dataframe(self) -> pd.DataFrame:
        active_table = self.worksheet_manager.currentWidget()
        if not active_table or not isinstance(active_table, QTableWidget):
            return pd.DataFrame()

        rows = active_table.rowCount()
        cols = active_table.columnCount()

        headers = []
        for c in range(cols):
            header_item = active_table.horizontalHeaderItem(c)
            headers.append(header_item.text() if header_item else f"C{c+1}")

        data = []
        for r in range(rows):
            row_data = []
            has_content = False
            for c in range(cols):
                item = active_table.item(r, c)
                val = item.text().strip() if item else ""
                if val != "":
                    has_content = True
                row_data.append(val)
            if has_content:
                data.append(row_data)

        if not data:
            return pd.DataFrame()

        df = pd.DataFrame(data, columns=headers)

        for col in df.columns:
            try:
                df[col] = pd.to_numeric(df[col])
            except (ValueError, TypeError):
                pass 

        return df

    def open_scatterplot_workflow(self):
        """The New Integrated Scatterplot Workflow"""
        # Step 1: Map out all available sheets and their columns for the dropdown
        sheets_data = {}
        
        # Loop through all tabs to get their names and column headers
        for i in range(self.worksheet_manager.count()):
            tab_name = self.worksheet_manager.tabText(i)
            table = self.worksheet_manager.widget(i)
            
            # Check if it's a valid table and extract columns
            if hasattr(table, 'columnCount'): 
                cols = []
                for c in range(table.columnCount()):
                    header_item = table.horizontalHeaderItem(c)
                    cols.append(header_item.text() if header_item else f"C{c+1}")
                sheets_data[tab_name] = cols

        # Get the currently active tab name
        current_sheet_name = self.worksheet_manager.tabText(self.worksheet_manager.currentIndex())

        if not sheets_data:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "No Data", "Please open or create a worksheet first.")
            return

        # Step 2: Open Minitab-style Type Selection Dialog
        from ui.graph.scatterplot.scatterplot_dialog import ScatterplotTypeDialog
        type_dialog = ScatterplotTypeDialog(self)
        if not type_dialog.exec():
            return
        
        selected_type = type_dialog.get_selected_type()

        # Step 3: Route to specific setup dialog based on type
        if selected_type == "Simple":
            # Pass only the current sheet's columns to the simple dialog
            available_cols = sheets_data.get(current_sheet_name, [])
            from ui.graph.scatterplot.simple.simplescatterplotdialog import SimpleScatterplotDialog
            simple_dialog = SimpleScatterplotDialog(available_columns=available_cols, parent=self)
            
            if simple_dialog.exec():
                config = simple_dialog.get_selections()
                df = self.get_worksheet_dataframe(current_sheet_name)
                self.output_window.render_scatterplot(df, config)
                
        elif selected_type == "With Groups":
            # Pass ALL sheets data and the current sheet name to the new dialog
            from ui.graph.scatterplot.withgroups.scatterplotwithgroupsdialog import ScatterPlotWithGroupsDialog
            groups_dialog = ScatterPlotWithGroupsDialog(
                sheets_columns=sheets_data, 
                current_sheet=current_sheet_name, 
                parent=self
            )
            
            if groups_dialog.exec():
                config = groups_dialog.get_selections()
                
                # Fetch the dataframe from whichever sheet the user selected in the dropdown
                target_sheet = config.get("worksheet", current_sheet_name)
                df = self.get_active_worksheet_dataframe(target_sheet)
                
                self.output_window.render_scatterplot(df, config)
                
        else:
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.information(self, "Work in Progress", f"You selected '{selected_type}'.\n\nComing next!")

    def get_worksheet_dataframe(self, sheet_name: str = None) -> pd.DataFrame:
        """Fetches the dataframe for a specific sheet name, or the active one if None is provided."""
        import pandas as pd
        from PyQt6.QtWidgets import QTableWidget

        active_table = None
        
        # If a specific sheet name is requested, search for its tab
        if sheet_name:
            for i in range(self.worksheet_manager.count()):
                if self.worksheet_manager.tabText(i) == sheet_name:
                    active_table = self.worksheet_manager.widget(i)
                    break
        else:
            active_table = self.worksheet_manager.currentWidget()

        if not active_table or not isinstance(active_table, QTableWidget):
            return pd.DataFrame()

        rows = active_table.rowCount()
        cols = active_table.columnCount()

        headers = []
        for c in range(cols):
            header_item = active_table.horizontalHeaderItem(c)
            headers.append(header_item.text() if header_item else f"C{c+1}")

        data = []
        for r in range(rows):
            row_data = []
            has_content = False
            for c in range(cols):
                item = active_table.item(r, c)
                val = item.text().strip() if item else ""
                if val != "":
                    has_content = True
                row_data.append(val)
            if has_content:
                data.append(row_data)

        if not data:
            return pd.DataFrame()

        df = pd.DataFrame(data, columns=headers)

        # Convert numerical string columns to numbers automatically
        for col in df.columns:
            try:
                df[col] = pd.to_numeric(df[col])
            except (ValueError, TypeError):
                pass 

        return df

    # --------------------------------------------------------------------------
    # File Operations, Saving, Loading, and Themes
    # --------------------------------------------------------------------------
    def handle_new_worksheet(self):
        self.worksheet_manager.add_worksheet()
        self.mark_as_modified()

    def mark_as_modified(self):
        self.is_dirty = True
        title = "OpenTab - AI Native Statistical Package *" if self.is_dirty else "OpenTab - AI Native Statistical Package"
        self.setWindowTitle(title)

    def save_project(self) -> bool:
        if not self.current_file_path:
            return self.save_project_as()
        
        self.is_dirty = False
        self.setWindowTitle("OpenTab - AI Native Statistical Package")
        self.statusBar().showMessage(f"Project saved to {self.current_file_path}", 3000)
        return True

    def save_project_as(self) -> bool:
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save OpenTab Project", "", "OpenTab Project (*.otab);;All Files (*)"
        )
        if file_path:
            self.current_file_path = file_path
            return self.save_project()
        return False

    def open_project(self):
        if self.is_dirty:
            reply = QMessageBox.question(
                self, "Save Current Project?",
                "You have unsaved changes. Do you want to save before opening a new file?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            if reply == QMessageBox.StandardButton.Yes:
                if not self.save_project():
                    return
            elif reply == QMessageBox.StandardButton.Cancel:
                return

        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open Data or Project", "", 
            "Spreadsheet Data (*.csv *.xlsx);;OpenTab Project (*.otab);;All Files (*)"
        )
        
        if file_path:
            try:
                if file_path.endswith('.csv'):
                    df = pd.read_csv(file_path)
                    self.load_dataframe_to_worksheet(df, file_path)
                elif file_path.endswith('.xlsx'):
                    df = pd.read_excel(file_path)
                    self.load_dataframe_to_worksheet(df, file_path)
                else:
                    self.current_file_path = file_path
                    self.is_dirty = False
                    self.setWindowTitle("OpenTab - AI Native Statistical Package")
                    
                self.statusBar().showMessage(f"Loaded: {os.path.basename(file_path)}", 4000)
                
            except Exception as e:
                QMessageBox.critical(self, "Import Error", f"Failed to load file:\n{str(e)}")

    def load_dataframe_to_worksheet(self, df: pd.DataFrame, file_path: str):
        filename = os.path.basename(file_path)
        self.worksheet_manager.add_worksheet(title=filename)
        table = self.worksheet_manager.currentWidget()
        
        rows, cols = df.shape
        table.setRowCount(max(50, rows))
        table.setColumnCount(max(12, cols))
        
        headers = list(df.columns)
        for i in range(len(headers), table.columnCount()):
            headers.append(f"C{i+1}")
        table.setHorizontalHeaderLabels(headers)
        
        for row in range(rows):
            for col in range(cols):
                val = str(df.iloc[row, col])
                if val == 'nan': 
                    val = ""
                table.setItem(row, col, QTableWidgetItem(val))
                
        self.mark_as_modified()

    def closeEvent(self, event: QCloseEvent):
        if self.is_dirty:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Save Unsaved Changes?")
            msg_box.setText("You have unsaved changes in your project.\nDo you want to save them before exiting?")
            msg_box.setStandardButtons(
                QMessageBox.StandardButton.Save | 
                QMessageBox.StandardButton.Discard | 
                QMessageBox.StandardButton.Cancel
            )
            msg_box.setDefaultButton(QMessageBox.StandardButton.Save)
            
            choice = msg_box.exec()
            
            if choice == QMessageBox.StandardButton.Save:
                if self.save_project():
                    event.accept()
                else:
                    event.ignore()
            elif choice == QMessageBox.StandardButton.Discard:
                event.accept()
            else:
                event.ignore()
        else:
            reply = QMessageBox.question(
                self, "Confirm Exit", "Are you sure you want to exit OpenTab?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                event.accept()
            else:
                event.ignore()

    def toggle_ai_panel(self):
        if self.ai_panel.isVisible():
            self.ai_panel.hide()
        else:
            self.ai_panel.show()
            self.ai_panel.raise_()
            self.ai_panel.activateWindow()

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.apply_theme()

    def apply_theme(self):
        style = DARK_THEME if self.is_dark_mode else LIGHT_THEME
        QApplication.instance().setStyleSheet(style)

    def run_plugin(self, name: str):
        plugin = self.plugins.get(name)
        if plugin:
            res = plugin.execute({})
            # Pass summary to the log window underneath the plot
            if hasattr(self, 'output_window'):
                self.output_window.text_log.append(f"\n> Running: {plugin.name}")
                self.output_window.text_log.append(res)
            self.mark_as_modified()