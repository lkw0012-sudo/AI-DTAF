"""Reusable thread-pool tasks: no widgets or project mutation in workers."""
import traceback
from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class Signals(QObject):
    succeeded = Signal(object)
    failed = Signal(str, str)
    finished = Signal()


class Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = Signals()

    @Slot()
    def run(self):
        try:
            result = self.function()
        except Exception as exc:
            message = str(exc).splitlines()[0][:400] or "The operation could not be completed."
            self.signals.failed.emit(message, traceback.format_exc())
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()
