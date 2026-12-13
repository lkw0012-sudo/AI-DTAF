"""Type-preserving desktop editors for engineering outputs."""
from copy import deepcopy
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QDialogButtonBox, QPlainTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton, QComboBox, QTreeWidget, QTreeWidgetItem, QMessageBox)
from dtafai.models.capabilities import CAP_NAME
from dtafai.core.services import edit_narrative, edit_structured, normalize_dtc
from dtafai.core.services import contract_payload


class OutputEditor(QDialog):
    def __init__(self, project, key, parent=None):
        super().__init__(parent)
        self.project, self.key = project, key
        self.payload = deepcopy(project.outputs[key].payload)
        self.setWindowTitle("Edit output · " + key.title())
        self.resize(850, 640)
        layout = QVBoxLayout(self)
        note = QLabel("Saving creates a new revision and marks dependent outputs stale. Previous revisions remain in the project.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.contract_field = "requirements" if key == "requirements" else "mappings" if key == "capabilities" else ""
        if self.contract_field and self.contract_field in self.payload:
            layout.addWidget(QLabel("Edit structured records. Keep stable IDs and explicit source links; Save validates the contract."))
            self.contract_editor = QPlainTextEdit(json.dumps({self.contract_field:self.payload[self.contract_field]},indent=2,ensure_ascii=False))
            layout.addWidget(self.contract_editor)
        elif key == "requirements":
            self.table = QTableWidget(0, 1)
            self.table.setHorizontalHeaderLabels(["Requirement / source block (double-click to edit)"])
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            for block in self.payload.get("blocks", self.payload["text"].split("\n\n")):
                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(block))
                self.table.setRowHeight(row, min(140, max(45, len(block) // 7)))
            layout.addWidget(self.table)
            buttons = QHBoxLayout()
            add = QPushButton("Add requirement")
            add.clicked.connect(self.add_requirement)
            remove = QPushButton("Remove selected")
            remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
            buttons.addWidget(add)
            buttons.addWidget(remove)
            buttons.addStretch()
            layout.addLayout(buttons)
        elif key == "capabilities":
            layout.addWidget(QLabel("E = Essential · H = High Value · F = Future enhancement · — = Not selected"))
            self.table = QTableWidget(len(CAP_NAME), 3)
            self.table.setHorizontalHeaderLabels(["ID", "Capability", "Priority"])
            self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            self.selections = {}
            for row, (cid, name) in enumerate(CAP_NAME.items()):
                for col, text in enumerate((cid, name)):
                    item = QTableWidgetItem(text)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(row, col, item)
                combo = QComboBox()
                combo.addItems(["—", "E", "H", "F"])
                combo.setCurrentText(self.payload.get("priorities", {}).get(cid, "—"))
                self.table.setCellWidget(row, 2, combo)
                self.selections[cid] = combo
            layout.addWidget(self.table)
            layout.addWidget(QLabel("Selection rationale (update explanations to match your changes)"))
            self.text = QPlainTextEdit(self.payload.get("selection_rationale", self.payload["text"]))
            self.text.setMaximumHeight(150)
            layout.addWidget(self.text)
        elif key in {"fourr", "fours", "dtv"}:
            layout.addWidget(QLabel("Double-click a value to edit. Field names, object structure and value types are preserved."))
            self.tree = QTreeWidget()
            self.tree.setHeaderLabels(["Assessment field", "Value", "Type"])
            self.tree.setColumnWidth(0, 310)
            self.tree.setColumnWidth(1, 390)
            self.leaves = []
            def fill(parent, value, path=()):
                pairs = value.items() if isinstance(value, dict) else enumerate(value)
                for k, v in pairs:
                    item = QTreeWidgetItem(parent, [str(k), "" if isinstance(v, (list, dict)) else str(v), type(v).__name__])
                    item.setToolTip(1, str(v))
                    if isinstance(v, (dict, list)):
                        fill(item, v, path + (k,))
                    elif v is not None:
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
                        self.leaves.append((item, path + (k,), v))
            fill(self.tree.invisibleRootItem(), self.payload["result"])
            # A delegate controls which column can enter edit mode.
            from PySide6.QtWidgets import QStyledItemDelegate
            class ValueDelegate(QStyledItemDelegate):
                def createEditor(self, parent, option, index):
                    return super().createEditor(parent, option, index) if index.column() == 1 else None
            self.tree.setItemDelegate(ValueDelegate(self.tree))
            self.tree.expandToDepth(0)
            layout.addWidget(self.tree)
        else:
            self.text = QPlainTextEdit(self.payload.get("text", ""))
            layout.addWidget(self.text)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.validate_and_accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def add_requirement(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem("- New business requirement"))
        self.table.editItem(self.table.item(row, 0))

    def validate_and_accept(self):
        try:
            if hasattr(self,"contract_editor"):
                self.payload = contract_payload(self.project,self.key,json.loads(self.contract_editor.toPlainText()))
            elif self.key == "requirements":
                text = "\n\n".join(self.table.item(r, 0).text() for r in range(self.table.rowCount()) if self.table.item(r, 0))
                if not text.strip():
                    raise ValueError("Keep at least one business requirement.")
                self.payload = edit_narrative(self.project, self.key, text)
            elif self.key == "capabilities":
                priorities = {cid: combo.currentText() for cid, combo in self.selections.items() if combo.currentText() != "—"}
                if "E" not in priorities.values():
                    raise ValueError("Select at least one Essential capability for the feasibility assessment.")
                self.payload = normalize_dtc(self.key, self.text.toPlainText(), self.project, priorities=priorities)
            elif self.key in {"fourr", "fours", "dtv"}:
                result = deepcopy(self.payload["result"])
                for item, path, original in self.leaves:
                    value = item.text(1)
                    if isinstance(original, bool):
                        if value.lower() not in {"true", "false"}:
                            raise ValueError(f"{path[-1]} must be True or False.")
                        value = value.lower() == "true"
                    elif isinstance(original, (int, float)):
                        value = type(original)(value)
                    target = result
                    for component in path[:-1]:
                        target = target[component]
                    target[path[-1]] = value
                self.payload = edit_structured(self.project, self.key, result)
            else:
                text = self.text.toPlainText()
                if not text.strip():
                    raise ValueError("The output cannot be empty.")
                self.payload = edit_narrative(self.project, self.key, text)
        except (ValueError, TypeError, KeyError) as exc:
            QMessageBox.warning(self, "Check edited output", str(exc))
            return
        self.accept()
