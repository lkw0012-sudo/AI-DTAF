"""Application shell and user intents; engineering state belongs to Controller."""
from copy import deepcopy
from pathlib import Path
import json
from PySide6.QtCore import Qt, QTimer, QStandardPaths, QUrl
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QSplitter, QProgressBar, QFileDialog, QMessageBox, QDialog, QFormLayout, QLineEdit, QPlainTextEdit,
    QDialogButtonBox, QComboBox, QCheckBox, QScrollArea)
from dtafai.core.project import Project, load_project, save_project, Status
from dtafai.core.graph import STAGES
from dtafai.core.frameworks import FRAMEWORKS, next_step
from dtafai.core.services import inspect_dema, materialize
from .controller import Controller
from .framework_canvas import FrameworkCanvas
from .inspector import Inspector
from .editors import OutputEditor
from .evidence import ChecklistDialog, DEMAViewer
from .settings import SettingsDialog
from .preview import ReportPreview
from .theme import theme_manager, TEXT_SIZES


class MainWindow(QMainWindow):
    def __init__(self, work_root=None):
        super().__init__()
        self.setWindowTitle("DTAFAI · Digital Twin Assessment")
        self.resize(1600, 960)
        self.setMinimumSize(1060, 660)
        self.work_root = Path(work_root or (Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)) / "work"))
        self.controller = Controller(self.work_root, self)
        self.path = None
        self.selected = "inputs"
        outer = QWidget()
        horizontal = QHBoxLayout(outer)
        horizontal.setContentsMargins(0, 0, 0, 0)
        horizontal.setSpacing(0)
        self.sidebar = sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(150)
        nav = QVBoxLayout(sidebar)
        brand = QLabel("DTAFAI")
        brand.setObjectName("brand")
        nav.addWidget(brand)
        subtitle = QLabel("Digital twin\nassessment workspace")
        subtitle.setWordWrap(True)
        nav.addWidget(subtitle)
        nav.addSpacing(24)
        self.nav_buttons = []
        for title, callback in [("＋  New", self.new), ("↗  Open", self.open), ("◇  Framework", self.framework),
                                 ("▤  Reports", self.reports), ("⚙  Settings", self.settings), ("ⓘ  About", self.about)]:
            button = QPushButton(title)
            button.clicked.connect(callback)
            nav.addWidget(button)
            self.nav_buttons.append(button)
        nav.addStretch()
        self.mode_label = QLabel("LOCAL AI\nOllama environment")
        self.mode_label.setWordWrap(True)
        nav.addWidget(self.mode_label)
        nav.addSpacing(12)
        horizontal.addWidget(sidebar)
        body = QWidget()
        vertical = QVBoxLayout(body)
        vertical.setContentsMargins(20, 16, 16, 10)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        self.assessment_title = QLabel("Untitled assessment")
        self.assessment_title.setObjectName("title")
        self.assessment_title.setWordWrap(True)
        titles.addWidget(self.assessment_title)
        self.save_label = QLabel("Unsaved project · Local / auto")
        self.save_label.setObjectName("subtitle")
        self.save_label.setWordWrap(True)
        titles.addWidget(self.save_label)
        header.addLayout(titles, 1)
        text_label = QLabel("Text size")
        header.addWidget(text_label)
        self.text_size = QComboBox()
        self.text_size.setAccessibleName("Text size")
        self.text_size.setToolTip("Resize text throughout the app. Saved automatically on this computer.")
        for percent in TEXT_SIZES:
            self.text_size.addItem(f"{percent}%", percent)
        self.text_size.setCurrentIndex(self.text_size.findData(theme_manager().text_scale))
        self.text_size.currentIndexChanged.connect(lambda _: theme_manager().set_text_scale(self.text_size.currentData()))
        text_label.setBuddy(self.text_size)
        header.addWidget(self.text_size)
        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.save)
        header.addWidget(self.save_button)
        self.refresh_button = QPushButton("Refresh affected")
        self.refresh_button.clicked.connect(lambda: self.refresh(None))
        header.addWidget(self.refresh_button)
        vertical.addLayout(header)
        next_row = QHBoxLayout()
        self.next_hint = QLabel()
        self.next_hint.setWordWrap(True)
        self.next_hint.setObjectName("nextHint")
        next_row.addWidget(self.next_hint, 1)
        self.next_button = QPushButton("Go to next step")
        self.next_button.setObjectName("primary")
        self.next_button.clicked.connect(self.go_to_next)
        next_row.addWidget(self.next_button)
        vertical.addLayout(next_row)
        vertical.addSpacing(12)
        self.split = QSplitter()
        workspace = QWidget()
        wl = QVBoxLayout(workspace)
        wl.setContentsMargins(0, 0, 12, 0)
        tools = QHBoxLayout()
        label = QLabel("YOUR ASSESSMENT PATHWAY")
        label.setObjectName("subtitle")
        label.setWordWrap(True)
        tools.addWidget(label)
        tools.addStretch()
        self.zoom_label = QLabel("100%")
        tools.addWidget(self.zoom_label)
        for text, callback in [("−", lambda: self.canvas.zoom(1 / 1.15)), ("+", lambda: self.canvas.zoom(1.15)), ("Fit", lambda: self.canvas.fit()), ("100%",lambda:self.canvas.actual_size())]:
            button = QPushButton(text)
            button.clicked.connect(callback)
            tools.addWidget(button)
        wl.addLayout(tools)
        self.canvas = FrameworkCanvas()
        self.canvas.selected.connect(self.select)
        self.canvas.evidence_requested.connect(self.choose_evidence_path)
        self.canvas.zoom_changed.connect(lambda value: self.zoom_label.setText(f"{value}%"))
        wl.addWidget(self.canvas, 1)
        self.legend = legend = QLabel('<span style="color:#347ad2">● Ready</span> &nbsp; <span style="color:#b17a15">● Needs review</span> &nbsp; <span style="color:#23836f">● Complete</span> &nbsp; <span style="color:#bf7626">● Stale</span> &nbsp; <span style="color:#c54e5d">● Error</span><br>Scroll to follow the path · Ctrl + wheel to zoom · Click any step to inspect')
        legend.setObjectName("subtitle")
        legend.setWordWrap(True)
        wl.addWidget(legend)
        self.split.addWidget(workspace)
        self.inspector = Inspector()
        self.inspector.action.connect(self.action)
        self.inspector.stage_selected.connect(self.canvas.select)
        self.inspector.evidence_selected.connect(self.open_evidence_reference)
        self.inspector.tabs.setMinimumHeight(180)
        self.inspector_scroll = QScrollArea()
        self.inspector_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.inspector_scroll.setWidgetResizable(True)
        self.inspector_scroll.setMinimumWidth(350)
        self.inspector_scroll.setWidget(self.inspector)
        self.inspector.setAutoFillBackground(False)
        self.inspector_scroll.viewport().setAutoFillBackground(False)
        self.split.addWidget(self.inspector_scroll)
        self.split.setSizes([960, 410])
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 0)
        vertical.addWidget(self.split, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        vertical.addWidget(self.progress)
        horizontal.addWidget(body, 1)
        self.setCentralWidget(outer)
        self.statusBar().showMessage("Start by entering your sector and problem statement.")
        self.stop = QPushButton("Stop after current")
        self.stop.clicked.connect(self.controller.stop_after_current)
        self.statusBar().addPermanentWidget(self.stop)
        self.stop.hide()
        self.controller.changed.connect(self.render)
        self.controller.busy_changed.connect(self.busy_changed)
        self.controller.error.connect(self.show_error)
        self.controller.progress.connect(self.statusBar().showMessage)
        self.make_menu()
        theme_manager().changed.connect(self.appearance_changed)
        theme_manager().text_scale_changed.connect(self.text_size_changed)
        self.text_size_changed()
        self.appearance_changed()
        self.render()
        self.canvas.select("inputs")
        QTimer.singleShot(0, self.canvas.readable_fit)

    def make_menu(self):
        file_menu = self.menuBar().addMenu("File")
        self.file_actions = []
        for name, shortcut, callback in [("New assessment", QKeySequence.StandardKey.New, self.new), ("Open assessment…", QKeySequence.StandardKey.Open, self.open),
            ("Save", QKeySequence.StandardKey.Save, self.save), ("Save as…", QKeySequence.StandardKey.SaveAs, lambda: self.save(True)),
            ("Load demonstration", None, self.demo), ("Export report bundle…", None, self.export_report)]:
            action = QAction(name, self)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(lambda checked=False, cb=callback: cb())
            file_menu.addAction(action)
            self.file_actions.append(action)
        view = self.menuBar().addMenu("View")
        fit = QAction("Fit framework", self)
        fit.triggered.connect(self.canvas.fit)
        view.addAction(fit)
        hide = QAction("Show inspector", self, checkable=True, checked=True)
        hide.triggered.connect(self.inspector_scroll.setVisible)
        view.addAction(hide)
        view.addSeparator()
        self.dark_mode_action = QAction("Dark mode", self, checkable=True)
        self.dark_mode_action.setChecked(theme_manager().mode == "dark")
        self.dark_mode_action.triggered.connect(
            lambda checked: theme_manager().set_mode("dark" if checked else "light"))
        view.addAction(self.dark_mode_action)
        sizes = view.addMenu("Text size")
        self.text_size_actions = QActionGroup(self)
        self.text_size_actions.setExclusive(True)
        for percent in TEXT_SIZES:
            action = sizes.addAction(f"{percent}%" + (" (default)" if percent == 100 else ""))
            action.setCheckable(True)
            action.setData(percent)
            self.text_size_actions.addAction(action)
            action.triggered.connect(lambda checked=False, value=percent: theme_manager().set_text_scale(value))

    def text_size_changed(self, percent=None):
        manager = theme_manager()
        self.text_size.blockSignals(True)
        self.text_size.setCurrentIndex(self.text_size.findData(manager.text_scale))
        self.text_size.blockSignals(False)
        for action in self.text_size_actions.actions():
            action.setChecked(action.data() == manager.text_scale)
        self.sidebar.setFixedWidth(round(150 * manager.font_scale))

    def appearance_changed(self, mode=None):
        manager = theme_manager()
        self.dark_mode_action.setChecked(manager.mode == "dark")
        colors = manager.status_colors
        self.legend.setText(" &nbsp; ".join(
            f'<span style="color:{colors[key]}">● {label}</span>'
            for key, label in [("READY", "Ready"), ("NEEDS_REVIEW", "Needs review"),
                               ("COMPLETE", "Complete"), ("STALE", "Stale"), ("ERROR", "Error")])
            + "<br>Scroll to follow the path · Ctrl + wheel to zoom · Click any step to inspect")

    def render(self):
        project = self.controller.project
        self.canvas.render_project(project)
        self.inspector.show_project(project, self.selected, self.controller.busy)
        _, title, detail = next_step(project)
        self.next_hint.setText(title + "\n" + detail)
        self.next_button.setEnabled(not self.controller.busy)
        self.assessment_title.setText(("DEMO · " if project.demo else "") + project.name)
        save = (self.path.name if self.path else "Unsaved project") + (" · Modified" if self.controller.dirty else " · Saved" if self.path else "")
        self.save_label.setText(save + f"  |  {project.provider.mode.title()} / {project.provider.model}")
        self.mode_label.setText("DEMO\nSample outputs · no AI calls" if project.demo else "LOCAL AI\nOllama environment" if project.provider.mode == "local" else "CLOUD AI\nOpenAI · session key")
        self.refresh_button.setEnabled(not self.controller.busy and not project.demo)

    def busy_changed(self, busy):
        self.progress.setVisible(busy)
        self.stop.setVisible(busy)
        for button in self.nav_buttons[:2] + self.nav_buttons[4:5] + [self.save_button]:
            button.setEnabled(not busy)
        for action in self.file_actions:
            action.setEnabled(not busy)
        self.render()

    def select(self, key):
        if key == "simulation":
            key = "fours"
        if key == "dtc":
            candidates = FRAMEWORKS['dtc'].stages
            key = next((s for s in candidates if self.controller.project.status(s) != Status.COMPLETE), candidates[-1])
        self.selected = key
        self.inspector.show_project(self.controller.project, key, self.controller.busy)

    def go_to_next(self):
        key, _, _ = next_step(self.controller.project)
        self.inspector_scroll.show()
        self.canvas.focus_step(key)

    def choose_evidence_path(self, method):
        if self.controller.busy:
            return
        self.canvas.select("feasibility")
        self.evidence(initial_method=method)

    def framework(self):
        self.inspector_scroll.show()
        self.canvas.fit()

    def action(self, action):
        try:
            if action == "run":
                self.run(self.selected)
            elif action == "edit":
                self.edit()
            elif action == "approve":
                warnings = self.controller.project.outputs[self.selected].metadata.get("review_warnings",[])
                if warnings and QMessageBox.question(self,"Review evidence limitations","These limitations remain in the artifact:\n\n"+'\n'.join(warnings)+"\n\nApprove this revision with those limitations explicitly acknowledged?") != QMessageBox.StandardButton.Yes:
                    return
                self.controller.project.approve(self.selected)
                self.controller.touch()
            elif action == "refresh":
                self.refresh(self.selected)
            elif action == "open":
                self.open_output(self.selected)
            elif action == "evidence":
                self.evidence()
            elif action == "constraints":
                self.edit_constraints()
            elif action == "export":
                self.export_report()
        except (ValueError, OSError) as exc:
            self.show_error(str(exc), "")

    def run(self, key):
        issues = self.controller.project.prerequisites(key)
        if issues:
            self.canvas.select(issues[0]["stage"])
            self.statusBar().showMessage(issues[0]["message"])
            return
        out = self.controller.project.outputs[key]
        if out.user_edited and QMessageBox.question(self, "Regenerate edited output?", "Regeneration replaces the current user edits. The previous revision will remain in history. Continue?") != QMessageBox.StandardButton.Yes:
            return
        self.controller.run_stage(key)

    def refresh(self, key):
        plan = self.controller.project.refresh_plan(key)
        if not plan:
            self.statusBar().showMessage("All affected outputs are current.")
            return
        names = "\n".join(f"{i + 1}. {STAGES[k].title}" for i, k in enumerate(plan))
        edited = [STAGES[k].title for k in plan if self.controller.project.outputs[k].user_edited]
        text = "Run these missing or outdated outputs in dependency order?\n\n" + names + "\n\nExecution pauses at human review checkpoints or when evidence is needed. Approve the current output, then Refresh affected to continue."
        if edited:
            text += "\n\nThis replaces user edits in: " + ", ".join(edited) + ". Previous revisions remain in history."
        if QMessageBox.question(self, "Review refresh plan", text) == QMessageBox.StandardButton.Yes:
            self.controller.run_plan(plan)

    def edit(self):
        if self.selected == "inputs":
            dialog = QDialog(self)
            dialog.setWindowTitle("Assessment starting input")
            dialog.resize(680, 500)
            layout = QVBoxLayout(dialog)
            form = QFormLayout()
            name = QLineEdit(self.controller.project.name)
            sector = QLineEdit(self.controller.project.sector)
            problem = QPlainTextEdit(self.controller.project.problem)
            problem.setPlaceholderText("I want a digital twin of…\nDescribe the process, decisions, expected outcomes and available data.")
            form.addRow("Assessment name", name)
            form.addRow("Sector", sector)
            layout.addLayout(form)
            layout.addWidget(QLabel("Problem statement"))
            layout.addWidget(problem)
            error = QLabel()
            error.setObjectName("error")
            layout.addWidget(error)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
            def accept():
                try:
                    self.controller.project.set_inputs(sector.text(), problem.toPlainText())
                    self.controller.project.name = name.text().strip() or "Untitled assessment"
                except ValueError as exc:
                    error.setText(str(exc))
                    return
                self.controller.touch()
                dialog.accept()
            buttons.accepted.connect(accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            dialog.exec()
        else:
            dialog = OutputEditor(self.controller.project, self.selected, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.controller.project.publish(self.selected, dialog.payload, "User edit", edited=True)
                self.controller.touch()

    def evidence(self, initial_method=None):
        project = self.controller.project
        dialog = QDialog(self)
        dialog.setWindowTitle("Capability feasibility · Evidence method")
        dialog.resize(710, 400)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Select the evidence method for capability feasibility"))
        method = QComboBox()
        method.addItem("Capability Feasibility Checklist", "checklist")
        method.addItem("DEMA · Data Element Mapping and Analysis", "dema")
        method.setCurrentIndex(0 if (initial_method or project.feasibility_method) == "checklist" else 1)
        layout.addWidget(method)
        explanation = QLabel("Checklist evaluates readiness gates. DEMA inspects documented data flows and their capability mappings; readiness remains unknown.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        source = QLineEdit(project.dema.get("path", ""))
        source.setPlaceholderText("DEMA workbook (.xlsx) or CSV")
        mapping = QLineEdit(project.dema.get("mapping_path", ""))
        mapping.setPlaceholderText("Optional activity-to-capability mapping JSON")
        for field, label, filters in [(source, "Browse DEMA…", "DEMA files (*.xlsx *.csv)"), (mapping, "Browse mapping…", "Mapping (*.json)")]:
            row = QHBoxLayout()
            row.addWidget(field)
            button = QPushButton(label)
            def browse(checked=False, f=field, flt=filters):
                path, _ = QFileDialog.getOpenFileName(dialog, "Select source", "", flt)
                if path:
                    f.setText(path)
            button.clicked.connect(browse)
            row.addWidget(button)
            layout.addLayout(row)
        info = QLabel("Imported source snapshot: " + str(len(project.dema.get("dataset", {}).get("records", []))) + " records")
        layout.addWidget(info)
        row = QHBoxLayout()
        checklist = QPushButton("Open checklist")
        import_button = QPushButton("Import & validate")
        view = QPushButton("Inspect DEMA")
        row.addWidget(checklist)
        row.addWidget(import_button)
        row.addWidget(view)
        layout.addLayout(row)
        def selection_changed():
            project.set_feasibility_method(method.currentData())
            self.controller.touch()
            local = method.currentData() == "checklist"
            checklist.setEnabled(local and bool(project.outputs["capabilities"].payload.get("priorities")))
            import_button.setEnabled(not local)
            source.setEnabled(not local)
            mapping.setEnabled(not local)
            view.setEnabled(bool(project.dema.get("dataset")))
        method.currentIndexChanged.connect(selection_changed)
        selection_changed()
        def show_checklist():
            dialog.accept()
            child = ChecklistDialog(self.controller, self)
            if child.exec() == QDialog.DialogCode.Accepted:
                self.run("feasibility")
        checklist.clicked.connect(show_checklist)
        def import_source():
            path, mapping_path = source.text().strip(), mapping.text().strip()
            if not path:
                QMessageBox.warning(dialog, "DEMA source", "Choose an XLSX workbook or CSV file.")
                return
            dialog.accept()
            self.controller.progress.emit("Importing and validating DEMA source…")
            def success(snapshot):
                project.dema = snapshot
                project.invalidate("feasibility", "DEMA evidence was imported or revalidated.", include_self=True)
                self.controller.touch()
                # Open after worker completion so controls reflect idle state.
                QTimer.singleShot(0, lambda: DEMAViewer(snapshot, self).exec())
            self.controller.submit(lambda: inspect_dema(path, mapping_path), success)
        import_button.clicked.connect(import_source)
        view.clicked.connect(lambda: DEMAViewer(project.dema, dialog).exec())
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject)
        layout.addWidget(close)
        dialog.exec()

    def open_evidence_reference(self, reference):
        project = self.controller.project
        if project.feasibility_method == 'dema' and project.dema.get('dataset'):
            import re
            viewer = DEMAViewer(project.dema,self)
            from PySide6.QtWidgets import QTabWidget
            tabs = viewer.findChild(QTabWidget)
            tabs.setCurrentIndex(2)
            match = re.search(r'\(Instance (.*?)\)',reference)
            tabs.widget(2).search.setText(match.group(1) if match else reference)
            viewer.exec()
        else:
            if not self.controller.busy:
                ChecklistDialog(self.controller,self).exec()

    def confirm_discard(self):
        if self.controller.busy:
            return False
        if not self.controller.dirty:
            return True
        choice = QMessageBox.question(self, "Unsaved assessment", "Save your changes before continuing?", QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        return self.save() if choice == QMessageBox.StandardButton.Save else choice == QMessageBox.StandardButton.Discard

    def new(self):
        if self.confirm_discard():
            self.path = None
            self.controller.replace(Project(provider=self.controller.project.provider))
            self.canvas.select("inputs")

    def open(self):
        if not self.confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open assessment", "", "DTAFAI project (*.dtaf.json *.json)")
        if path:
            self.open_path(Path(path))

    def open_path(self, path):
        def success(project):
            # replace is applied after the worker releases the busy guard.
            self.controller.project = project
            self.controller.dirty = False
            self.path = path
            self.controller.changed.emit()
            self.canvas.select("inputs")
        self.controller.submit(lambda: load_project(path), success)

    def save(self, save_as=False):
        if self.controller.busy:
            return False
        path = self.path
        if save_as or path is None:
            chosen, _ = QFileDialog.getSaveFileName(self, "Save assessment", str(path or "assessment.dtaf.json"), "DTAFAI project (*.dtaf.json)")
            if not chosen:
                return False
            path = Path(chosen)
        try:
            # Atomic serialization is bounded by the project; it performs no AI/network work.
            save_project(self.controller.project, path)
        except (OSError, ValueError) as exc:
            self.show_error("Could not save assessment: " + str(exc), "")
            return False
        self.path = path
        self.controller.dirty = False
        self.render()
        return True

    def demo(self):
        if not self.confirm_discard():
            return
        from dtafai.core.demo import synthetic_project
        self.path = None
        self.controller.replace(synthetic_project())
        self.controller.dirty = True
        self.render()
        self.canvas.select("requirements")

    def settings(self):
        if not self.controller.busy:
            SettingsDialog(self.controller, self).exec()

    def reports(self):
        self.canvas.select("guide")
        self.inspector_scroll.show()
        if self.controller.project.outputs["guide"].revision and not self.controller.busy:
            self.open_output("guide")

    def open_output(self, key):
        project = deepcopy(self.controller.project)
        def operation():
            root = materialize(project, self.work_root / project.id / ("preview_" + str(project.outputs[key].revision)))
            return root / ("step4_cpt_table.html" if key == "cpt" else "dtaf_digital_twin_build_guide.html")
        def success(path):
            QTimer.singleShot(0, lambda: ReportPreview(path, project.status(key).value, self.export_report, self).exec())
        self.controller.submit(operation, success)

    def export_report(self):
        project = self.controller.project
        if not project.outputs["guide"].revision:
            QMessageBox.information(self, "Build guide", "Generate the build guide before exporting it.")
            return
        if project.status("guide") in {Status.STALE, Status.ERROR}:
            QMessageBox.information(self, "Refresh the build guide", "The build guide is outdated. Refresh it before exporting; the previous version remains available in Preview.")
            return
        directory = QFileDialog.getExistingDirectory(self, "Choose a parent folder for the report bundle")
        if not directory:
            return
        from uuid import uuid4
        target = Path(directory) / ("DTAFAI-report-" + uuid4().hex[:8])
        snapshot = deepcopy(project)
        def operation():
            materialize(snapshot, target)
            (target / "review_status.json").write_text(json.dumps({k: {"status": snapshot.status(k).value, "revision": o.revision, "approved": o.approved} for k, o in snapshot.outputs.items()}, indent=2), encoding="utf-8")
            return target
        self.controller.submit(operation, lambda path: QMessageBox.information(self, "Export complete", "Report and supporting files saved to:\n" + str(path)))

    def show_error(self, message, detail):
        box = QMessageBox(QMessageBox.Icon.Warning, "DTAFAI · Operation needs attention", message, parent=self)
        if message.startswith("4R AI response could not be validated"):
            box.setInformativeText("Existing outputs are preserved. Your project evidence does not need to change to correct an incomplete AI response.")
        else:
            box.setInformativeText("Existing outputs are preserved. Check the inputs or Settings, then Retry the affected stage.")
        if detail:
            box.setDetailedText(detail)
        box.exec()

    def about(self):
        box = QMessageBox(QMessageBox.Icon.Information,"About DTAFAI","DTAFAI 2.1.1 · Digital Twin Analytical Framework\n\nReview evidence and approve AI drafts explicitly. Local mode is the default. Cloud credentials are session-only.",parent=self)
        logs = box.addButton("Open log directory",QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() == logs:
            QDesktopServices.openUrl(QUrl.fromLocalFile(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)))

    def edit_constraints(self):
        dialog = QDialog(self); dialog.setWindowTitle("Optional implementation constraints")
        layout = QVBoxLayout(dialog); form = QFormLayout(); fields = {}
        for key in ("technical_blockers","budget","licensing","availability","procurement"):
            field = QPlainTextEdit(self.controller.project.constraints.get(key,"")); field.setMaximumHeight(80)
            form.addRow(key.replace('_',' ').title(),field); fields[key] = field
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.controller.project.set_constraints({k:f.toPlainText().strip() for k,f in fields.items()})
            self.controller.touch()

    def closeEvent(self, event):
        if self.controller.busy:
            QMessageBox.information(self, "Operation in progress", "Use Stop after current to end a refresh chain. Wait for the current request to finish before closing.")
            event.ignore()
        elif self.confirm_discard():
            event.accept()
        else:
            event.ignore()
