"""One GUI-thread owner of project mutations, worker scheduling and events."""
from copy import deepcopy
import logging
from pathlib import Path
from PySide6.QtCore import QObject, QThreadPool, Signal, QTimer
from dtafai.core.graph import STAGES
from dtafai.core.project import Project, Status
from dtafai.core.services import StageService
from .workers import Task


class Controller(QObject):
    changed = Signal()
    busy_changed = Signal(bool)
    error = Signal(str, str)
    progress = Signal(str)

    def __init__(self, work_root, parent=None):
        super().__init__(parent)
        self.project = Project()
        self.service = StageService(work_root)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.busy = False
        self.dirty = False
        self.api_key = ""
        self.queue = []
        self.task = None
        self.stop_requested = False

    def touch(self):
        self.dirty = True
        self.changed.emit()

    def replace(self, project):
        if self.busy:
            raise ValueError("Wait for the running operation before replacing the assessment.")
        self.project = project
        self.dirty = False
        self.changed.emit()

    def submit(self, function, success, *, stage=None):
        if self.busy:
            raise ValueError("Another operation is running.")
        self.busy = True
        self.busy_changed.emit(True)
        task = self.task = Task(function)
        def accept(value):
            try:
                success(value)
            except Exception as exc:
                self._failure(stage,str(exc),"")
        task.signals.succeeded.connect(accept)
        task.signals.failed.connect(lambda message, detail: self._failure(stage, message, detail))
        task.signals.finished.connect(self._finished)
        self.pool.start(task)

    def _failure(self, stage, message, detail):
        if self.api_key:
            message = message.replace(self.api_key, "[REDACTED]")
            detail = detail.replace(self.api_key, "[REDACTED]")
        logging.getLogger("dtafai.desktop").error("%s\n%s", message, detail)
        if stage:
            self.project.fail(stage, message)
        self.queue.clear()
        self.touch()
        self.error.emit(message, detail)

    def _finished(self):
        self.busy = False
        self.task = None
        self.busy_changed.emit(False)
        self.changed.emit()
        if self.queue and not self.stop_requested:
            QTimer.singleShot(0, self._next)
        else:
            self.queue.clear()
            self.progress.emit("Ready. Select a framework to inspect or run it.")

    def run_stage(self, key):
        if self.busy:
            raise ValueError("Another operation is running.")
        self.project.begin(key)
        snapshot = deepcopy(self.project)
        snapshot.outputs[key].running = False
        credential = self.api_key
        self.progress.emit("Running " + STAGES[key].title + "…")
        self.touch()
        self.submit(lambda: self.service.execute(snapshot, key, credential), lambda payload: self._publish(key, payload), stage=key)

    def _publish(self, key, payload):
        ai = key in {"suitability", "requirements", "capabilities", "analysis", "fourr", "fours", "dtv"}
        config = payload.get("generation_config", {})
        method = (config.get("mode", "") + " / " + config.get("model", "")) if ai else "Deterministic / " + self.project.feasibility_method if key == "feasibility" else "Deterministic"
        self.project.publish(key, payload, method, ai=ai)
        self.touch()

    def run_plan(self, plan):
        if self.busy:
            raise ValueError("Another operation is running.")
        self.queue = list(plan)
        self.stop_requested = False
        self._next()

    def _next(self):
        if not self.queue:
            return
        key = self.queue.pop(0)
        issues = self.project.prerequisites(key)
        if issues or not self.project.can_run(key):
            self.queue.clear()
            self.progress.emit("Paused: " + (issues[0]["message"] if issues else STAGES[key].title + " requires evidence."))
            return
        self.run_stage(key)

    def stop_after_current(self):
        self.stop_requested = True
        self.queue.clear()
        self.progress.emit("Stopping after the current operation. Its successful result will be retained.")
