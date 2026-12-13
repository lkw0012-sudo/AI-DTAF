"""Opt-in live Ollama smoke run of the desktop controller through the full DAG."""
import argparse
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from dtafai.ui.main_window import MainWindow
from dtafai.ui.theme import STYLE
from dtafai.core.services import inspect_dema
from dtafai.core.project import save_project
from dtafai.llm.providers import ProviderConfig

parser = argparse.ArgumentParser()
parser.add_argument("--model", default="qwen2.5:7b")
args = parser.parse_args()
app = QApplication([])
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window = MainWindow(ROOT / "tmp/gui/live-work")
c = window.controller
c.project.set_inputs("Manufacturing", (ROOT / "examples/dema/problem.txt").read_text())
c.project.name = "CNC · Live desktop verification"
c.project.provider = ProviderConfig(model=args.model)
c.project.set_feasibility_method("dema")
c.project.dema = inspect_dema(ROOT / "tests/fixtures/operate_cnc.xlsx", str(ROOT / "examples/dema/operate_cnc_mapping.json"))
window.show()
window.canvas.fit()
c.error.disconnect(window.show_error)
failed = []
c.error.connect(lambda message, detail: (failed.append(message), print("FAILED:", message, flush=True)))
c.progress.connect(lambda message: print(message, flush=True))
def check_finished(busy):
    if not busy and (failed or not c.queue):
        QTimer.singleShot(50, finish)
def finish():
    path = ROOT / "tmp/gui/live-desktop.dtaf.json"
    save_project(c.project, path)
    window.canvas.select("guide")
    window.grab().save(str(ROOT / "tmp/gui/live-desktop.png"))
    c.dirty = False
    print("Saved", path, flush=True)
    app.quit()
c.busy_changed.connect(check_finished)
QTimer.singleShot(0, lambda: c.run_plan(c.project.refresh_plan()))
app.exec()
window.controller.pool.waitForDone()
raise SystemExit(1 if failed or not c.project.outputs["guide"].revision else 0)
