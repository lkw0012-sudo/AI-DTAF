"""Render actual Qt widgets with fictional data for visual review, without AI calls."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor, QFontDatabase
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest
from dtafai.ui.main_window import MainWindow
from dtafai.ui.theme import STYLE
from dtafai.core.project import Project
from dtafai.core.demo import synthetic_project
from dtafai.core.frameworks import PATHWAY_ORDER


def main():
    app = QApplication.instance() or QApplication([])
    # The offscreen plugin does not discover Windows system fonts automatically.
    for name in ("segoeui.ttf", "segoeuib.ttf"):
        path = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / name
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))
    app.setStyleSheet(STYLE)
    out = ROOT / "build/pathway-preview"
    out.mkdir(parents=True, exist_ok=True)
    window = MainWindow(out / "work")
    window.show()
    QTest.qWait(70)
    window.canvas.readable_fit()
    window.grab().save(str(out / "start-window.png"))
    window.canvas.fit()
    window.grab().save(str(out / "overview-window.png"))
    image = QImage(1500,1638,QImage.Format.Format_ARGB32)
    image.fill(QColor("#f8fafc"))
    painter = QPainter(image)
    window.canvas.scene().render(painter,QRectF(0,0,1500,1638),window.canvas.sceneRect())
    painter.end()
    image.save(str(out / "pathway.png"))
    for decision in ("Yes","No","Partial"):
        project = synthetic_project()
        for key in PATHWAY_ORDER:
            if key not in {"inputs","suitability","requirements","capabilities"}:
                payload = {"text":"Fictional preview only","result":{}}
                if key == "fours":
                    payload["result"] = {"simulation_required":decision,"recommended_4s_level":"S2"}
                project.publish(key,payload,"Synthetic preview")
            project.approve(key)
        window.controller.replace(project)
        window.canvas.select("simulation")
        window.canvas.fit()
        QTest.qWait(30)
        window.grab().save(str(out / ("simulation-" + decision.lower() + ".png")))
    window.controller.replace(Project())
    window.canvas.select("inputs")
    window.resize(1060,700)
    window.canvas.readable_fit()
    QTest.qWait(50)
    window.grab().save(str(out / "compact-window.png"))
    window.controller.dirty = False
    window.close()
    print(out)


if __name__ == "__main__":
    main()
