"""Deterministic real-Qt rendering smoke check; no model calls."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from dtafai.ui.main_window import MainWindow
from dtafai.ui.theme import STYLE
from dtafai.ui.evidence import DEMAViewer, ChecklistDialog
from dtafai.ui.settings import SettingsDialog
from dtafai.core.services import inspect_dema

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(STYLE)
window = MainWindow(ROOT / "tmp/gui/smoke-work")
window.show()
window.demo()
QTest.qWait(150)
out = ROOT / "tmp/gui"
window.canvas.fit()
app.processEvents()
window.grab().save(str(out / "desktop-1600.png"))
window.resize(1366, 768)
window.canvas.fit()
QTest.qWait(150)
window.grab().save(str(out / "desktop-laptop.png"))
settings = SettingsDialog(window.controller, window)
settings.show()
QTest.qWait(80)
settings.grab().save(str(out / "settings.png"))
settings.close()
snapshot = inspect_dema(ROOT / "tests/fixtures/operate_cnc.xlsx", str(ROOT / "examples/dema/operate_cnc_mapping.json"))
viewer = DEMAViewer(snapshot, window)
viewer.show()
QTest.qWait(80)
viewer.grab().save(str(out / "dema.png"))
viewer.close()
check = ChecklistDialog(window.controller, window)
check.show()
QTest.qWait(80)
check.grab().save(str(out / "checklist.png"))
check.close()
window.controller.dirty = False
window.close()
print("Desktop, settings, DEMA and checklist rendered successfully")
