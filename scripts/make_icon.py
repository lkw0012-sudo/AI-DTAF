"""Generate the repository-owned application icon using Qt vector primitives."""
from pathlib import Path
from PySide6.QtGui import QImage,QPainter,QColor,QPen
from PySide6.QtCore import Qt,QPointF
root = Path(__file__).resolve().parents[1]
img = QImage(256,256,QImage.Format.Format_ARGB32); img.fill(Qt.GlobalColor.transparent)
p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setBrush(QColor('#182f49')); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(0,0,256,256,48,48)
p.setPen(QPen(QColor('#dbe8f7'),10))
for a,b in [((128,48),(62,115)),((128,48),(194,115)),((62,115),(128,200)),((194,115),(128,200))]:
    p.drawLine(QPointF(*a),QPointF(*b))
for x,y,color in [(128,48,'#91bb74'),(62,115,'#699fdf'),(194,115,'#d780b2'),(128,200,'#f5b257')]:
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(color)); p.drawEllipse(QPointF(x,y),25,25)
p.end()
if not img.save(str(root/'dtafai/data/DTAFAI.ico'),'ICO'): raise RuntimeError('ICO encoder unavailable')
