"""Searchable, sortable source tables shared by evidence and results viewers."""
from PySide6.QtCore import Qt, QSortFilterProxyModel
from PySide6.QtGui import QStandardItemModel, QStandardItem
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLineEdit, QTableView, QHeaderView, QAbstractItemView


class RecordTable(QWidget):
    def __init__(self, records, columns=None, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search all columns…")
        self.search.setAccessibleName("Filter records")
        layout.addWidget(self.search)
        columns = columns or (list(records[0]) if records else [])
        self.model = QStandardItemModel(0, len(columns), self)
        self.model.setHorizontalHeaderLabels([c.replace("_", " ").title() for c in columns])
        for row in records:
            items = []
            for key in columns:
                value = row.get(key, "")
                value = ", ".join(map(str, value)) if isinstance(value, (tuple, list)) else str(value if value is not None else "Unknown")
                item = QStandardItem(value)
                item.setEditable(False)
                item.setToolTip(value)
                items.append(item)
            self.model.appendRow(items)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(180)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        layout.addWidget(self.table)
