from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

class ProjectNavigator(QTreeWidget):
    """Left-hand side explorer for project contents."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderLabel("Project Explorer")
        self.init_tree()

    def init_tree(self):
        root = QTreeWidgetItem(self, ["OpenTab Project"])
        QTreeWidgetItem(root, ["Worksheet 1"])
        QTreeWidgetItem(root, ["Worksheet 2"])
        QTreeWidgetItem(root, ["Output Log / Session"])
        QTreeWidgetItem(root, ["Stored Models"])
        self.expandAll()