"""Graphical checklist and DEMA source evidence workspaces."""
from copy import deepcopy
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QListWidget,
    QComboBox, QCheckBox, QScrollArea, QSplitter, QTabWidget, QDialogButtonBox, QMessageBox)
from .theme import ThemedTextBrowser as QTextBrowser
from dtafai.core.services import prepare_checklist
from dtafai.models.capabilities import CAP_NAME
from .tables import RecordTable


class ChecklistDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Capability feasibility · Checklist")
        self.resize(960, 680)
        self.gates = prepare_checklist(controller.project.outputs["capabilities"].payload.get("priorities", {}))
        self.ids = list(self.gates)
        self.current = None
        self.loading = False
        layout = QVBoxLayout(self)
        title = QLabel("Assess the capabilities you need")
        title.setObjectName("title")
        layout.addWidget(title)
        note = QLabel("Uses DTAFAI's existing deterministic readiness gates and scoring. Answers are retained when this window closes. A skipped capability has unknown readiness.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.progress = QLabel()
        layout.addWidget(self.progress)
        split = QSplitter()
        self.list = QListWidget()
        self.list.setMinimumWidth(240)
        split.addWidget(self.list)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        split.addWidget(self.area)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)
        bar = QHBoxLayout()
        self.back = QPushButton("Back")
        self.next = QPushButton("Next")
        self.back.clicked.connect(lambda: self.list.setCurrentRow(max(0, self.list.currentRow() - 1)))
        self.next.clicked.connect(lambda: self.list.setCurrentRow(min(len(self.ids) - 1, self.list.currentRow() + 1)))
        bar.addWidget(self.back)
        bar.addWidget(self.next)
        bar.addStretch()
        close = QPushButton("Close · keep answers")
        close.clicked.connect(self.reject)
        self.finish = QPushButton("Complete & assess")
        self.finish.setObjectName("primary")
        self.finish.clicked.connect(self.accept)
        bar.addWidget(close)
        bar.addWidget(self.finish)
        layout.addLayout(bar)
        for cid in self.ids:
            self.list.addItem(cid + " · " + CAP_NAME[cid])
        self.list.currentRowChanged.connect(self.show_capability)
        self.update_progress()
        if self.ids:
            self.list.setCurrentRow(0)

    def show_capability(self, row):
        if row < 0:
            return
        self.loading = True
        self.current = cid = self.ids[row]
        gate = self.gates[cid]
        answer = self.controller.project.checklist.get(cid, {})
        if answer.get("questions") != gate["prerequisites"]:
            answer = {}
        page = QWidget()
        layout = QVBoxLayout(page)
        title = QLabel(cid + " · " + CAP_NAME[cid])
        title.setWordWrap(True)
        title.setObjectName("title")
        layout.addWidget(title)
        self.skip = QCheckBox("Skip this capability · readiness remains unknown")
        self.skip.setChecked(bool(answer.get("skipped")))
        self.skip.toggled.connect(self.record)
        layout.addWidget(self.skip)
        self.combos = []
        for index, question in enumerate(gate["prerequisites"]):
            label = QLabel(f"{index + 1}. {question}" + ("  [Hard gate]" if index in gate["hard_gates"] else ""))
            label.setWordWrap(True)
            layout.addWidget(label)
            combo = QComboBox()
            combo.addItems(["Choose an answer…", "Yes · available", "No · missing"])
            combo.setCurrentIndex(answer.get("responses", [0] * len(gate["prerequisites"]))[index])
            combo.currentIndexChanged.connect(self.record)
            layout.addWidget(combo)
            self.combos.append(combo)
            combo.setEnabled(not self.skip.isChecked())
        layout.addStretch()
        self.area.setWidget(page)
        self.loading = False
        self.back.setEnabled(row > 0)
        self.next.setEnabled(row < len(self.ids) - 1)

    def record(self, *args):
        if self.loading or self.current is None:
            return
        answers = [c.currentIndex() for c in self.combos]
        skipped = self.skip.isChecked()
        value = {"questions": self.gates[self.current]["prerequisites"], "responses": answers,
                 "have_indices": [i for i, v in enumerate(answers) if v == 1], "skipped": skipped,
                 "complete": skipped or all(answers)}
        project = self.controller.project
        if value != project.checklist.get(self.current):
            project.checklist[self.current] = value
            project.invalidate("feasibility", "Checklist answers changed for " + self.current + ".", include_self=True)
            self.controller.touch()
        for combo in self.combos:
            combo.setEnabled(not skipped)
        self.update_progress()

    def update_progress(self):
        completed = 0
        for i, cid in enumerate(self.ids):
            done = bool(self.controller.project.checklist.get(cid, {}).get("complete"))
            completed += done
            self.list.item(i).setText(("✓ " if done else "○ ") + cid + " · " + CAP_NAME[cid])
        self.progress.setText(f"{completed} of {len(self.ids)} capabilities answered")
        self.finish.setEnabled(bool(self.ids) and completed == len(self.ids))


class DEMAViewer(QDialog):
    def __init__(self, snapshot, parent=None):
        super().__init__(parent)
        self.setWindowTitle("DEMA · Source records and capability traceability")
        self.resize(1120, 730)
        if self.screen():
            available = self.screen().availableGeometry()
            self.resize(min(1120, int(available.width() * .94)), min(730, int(available.height() * .94)))
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        dataset = snapshot.get("dataset", {})
        records, mappings = dataset.get("records", []), snapshot.get("mappings", [])
        summary = QTextBrowser()
        summary.setOpenExternalLinks(False)
        areas = sorted({r["functional_area"] for r in records})
        activities = sorted({r["functional_activity"] for r in records})
        summary.setMarkdown(f"# DEMA import\n\n**File:** {dataset.get('source_file', '')}\n\n**Validation:** {'Valid with warnings' if dataset.get('issues') else 'Valid'}" if snapshot.get("valid") else "# DEMA import\n\nValidation errors must be resolved before assessment.")
        summary.append(f"<p>{len(records)} records · {len(areas)} functional areas · {len(activities)} activities · {len({r['data_element'] for r in records})} unique data elements</p>")
        # Plain text append avoids interpreting source names as HTML.
        summary.moveCursor(summary.textCursor().MoveOperation.End)
        metrics = snapshot.get("metrics", {})
        summary.insertPlainText("\nFunctional areas: " + ", ".join(areas) + "\n\nActivities:\n" + "\n".join("• " + a for a in activities) +
            "\n\nHandling distribution: " + str(metrics.get("handling_distribution", {})) +
            "\n\n" + "\n".join(metrics.get("observations", [])) +
            "\n\nDEMA records are evidence of documented data flows. They do not establish a checklist readiness score." +
            "\n\nSource fingerprint (SHA-256):\n" + dataset.get("sha256", ""))
        summary.moveCursor(summary.textCursor().MoveOperation.Start)
        tabs.addTab(summary, "Summary")
        tabs.addTab(RecordTable(mappings, ["functional_area", "subfunctional_area", "functional_activity", "record_ids"]), "Activities")
        tabs.addTab(RecordTable(records, ["instance_id", "data_element", "functional_activity", "data_vessel", "data_format", "storage_location", "manual_handling", "linked_instance_ids", "sheet", "row"]), "Data elements")
        tabs.addTab(RecordTable(mappings, ["functional_activity", "capability_ids", "rationale", "origin", "accepted", "source_references"]), "Capability mapping")
        tabs.addTab(RecordTable(dataset.get("issues", []), ["severity", "code", "message", "sheet", "row"]), "Issues")
        evidence = QWidget()
        evidence_layout = QVBoxLayout(evidence)
        combo = QComboBox()
        combo.addItem("All mapped capabilities", "")
        for cid in sorted({c for m in mappings if m["accepted"] for c in m["capability_ids"]}):
            combo.addItem(cid + " · " + CAP_NAME.get(cid, cid), cid)
        evidence_layout.addWidget(combo)
        self.evidence_table = None
        def filter_capability():
            cid = combo.currentData()
            refs = {ref for m in mappings if m["accepted"] and (not cid or cid in m["capability_ids"]) for ref in m["source_references"]}
            subset = [r for r in records if f"{r['sheet']}!row {r['row']} (Instance {r['instance_id'] or 'missing'})" in refs]
            if self.evidence_table:
                evidence_layout.removeWidget(self.evidence_table)
                self.evidence_table.deleteLater()
            self.evidence_table = RecordTable(subset, ["instance_id", "data_element", "functional_activity", "manual_handling", "sheet", "row"])
            evidence_layout.addWidget(self.evidence_table)
        combo.currentIndexChanged.connect(filter_capability)
        filter_capability()
        tabs.addTab(evidence, "Capability evidence")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
