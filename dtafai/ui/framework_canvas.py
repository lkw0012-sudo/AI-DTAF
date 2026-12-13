"""Clickable pathway with explicit human inputs, dependencies and decision routes."""
from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont, QPainterPath, QPolygonF
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsObject, QGraphicsSimpleTextItem, QGraphicsRectItem
from dtafai.core.frameworks import FRAMEWORKS, STAGE_FRAMEWORK, DTC_LABELS, framework_status, next_step, simulation_decision
from dtafai.core.project import Status
from .theme import theme_manager


def font(size, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setBold(bold)
    return f


class FrameworkNode(QGraphicsObject):
    clicked = Signal(str)
    evidence_requested = Signal(str)

    def __init__(self, framework):
        super().__init__()
        self.stage = framework
        self.state = Status.NOT_READY
        self.selected = False
        self.is_next = False
        self.angle = 0
        self.lines = framework.lines
        self.project = None
        self.setPos(*framework.position)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlag(QGraphicsObject.GraphicsItemFlag.ItemIsFocusable)
        self.setToolTip(framework.title)

    def boundingRect(self):
        w,h = self.stage.size
        return QRectF(-5,-5,w+10,h+10)

    def dtc_rows(self):
        return [
            ("suitability",QRectF(16,57,588,30)),
            ("requirements",QRectF(16,93,588,30)),
            ("capabilities",QRectF(16,129,588,30)),
            ("analysis",QRectF(16,165,286,30)),
            ("cpt",QRectF(316,165,288,30)),
        ]

    def evidence_rows(self):
        return [("checklist",QRectF(16,55,286,40)),("dema",QRectF(316,55,288,40))]

    def text(self, p, rect, value, size=16, color=None, bold=False):
        p.setPen(QColor(color or theme_manager().canvas["text"]))
        p.setFont(font(size,bold))
        p.drawText(rect,Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,value)

    def paint(self, p, option, widget=None):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.stage.size
        colors = theme_manager().canvas
        color = QColor(self.stage.color)
        border = QColor(colors["selected"] if self.selected or self.is_next else colors["border"])
        p.setPen(QPen(border,3 if self.selected else 2 if self.is_next else 1))
        p.setBrush(QColor(colors["surface"]))
        p.drawRoundedRect(QRectF(0,0,w,h),12,12)
        tint = QColor(color); tint.setAlpha(28)
        p.setBrush(tint); p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(1,1,w-2,44),11,11)
        p.drawRect(QRectF(1,25,w-2,20))
        title_x = 16
        if self.stage.number:
            p.setBrush(color); p.drawEllipse(QRectF(12,8,28,28))
            p.setPen(QColor("white")); p.setFont(font(17,True))
            p.drawText(QRectF(12,8,28,28),Qt.AlignmentFlag.AlignCenter,self.stage.number)
            title_x = 49
        self.text(p,QRectF(title_x,3,w-title_x-8,39),self.stage.title,17,colors["title"],True)
        if self.stage.id == "dtc":
            for key,rect in self.dtc_rows():
                state = self.project.status(key) if self.project else Status.NOT_READY
                active = bool(self.project and next_step(self.project)[0] == key)
                p.setBrush(QColor(colors["active_row" if active else "row"])); p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(rect,5,5)
                self.text(p,rect.adjusted(9,0,-25,0),DTC_LABELS[key],15,colors["row_text"],active)
                p.setBrush(QColor(theme_manager().status_colors[state.value])); p.drawEllipse(QRectF(rect.right()-17,rect.y()+11,8,8))
        elif self.stage.id == "feasibility":
            for method,rect in self.evidence_rows():
                chosen = self.project and self.project.feasibility_method == method
                p.setBrush(QColor(colors["chosen" if chosen else "evidence"]))
                p.setPen(QPen(QColor(colors["chosen_border" if chosen else "evidence_border"]),2 if chosen else 1))
                p.drawRoundedRect(rect,6,6)
                label = "A  Answer checklist" if method == "checklist" else "B  Import DEMA"
                self.text(p,rect.adjusted(10,0,-10,0),label + ("  • selected" if chosen else ""),16,colors["evidence_text"],chosen)
        else:
            for i,line in enumerate(self.lines):
                self.text(p,QRectF(16,53+i*23,w-32,23),line,15)
        state_color = QColor(theme_manager().status_colors[self.state.value])
        p.setBrush(QColor(colors["badge"])); p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(12,h-31,w-24,23),5,5)
        badge = self.state.value.replace("_"," ").title()
        if self.stage.id == "inputs" and self.state == Status.NOT_READY:
            badge = "Start here · enter inputs"
        if self.stage.id == "fours" and self.project and simulation_decision(self.project) == "No":
            badge = "Not required for this build"
        if self.state == Status.RUNNING:
            p.setPen(QPen(state_color,2)); p.drawArc(QRectF(19,h-25,12,12),self.angle*16,250*16)
        else:
            p.setBrush(state_color); p.drawEllipse(QRectF(21,h-22,7,7))
        self.text(p,QRectF(38,h-29,w-49,20),badge,13,state_color.name(),True)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        if self.stage.id == "dtc":
            for key,rect in self.dtc_rows():
                if rect.contains(event.pos()):
                    self.clicked.emit(key); event.accept(); return
        if self.stage.id == "feasibility":
            for method,rect in self.evidence_rows():
                if rect.contains(event.pos()):
                    self.clicked.emit("feasibility")
                    self.evidence_requested.emit(method); event.accept(); return
        self.clicked.emit(self.stage.id)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space):
            self.clicked.emit(self.stage.id); event.accept()
        else:
            super().keyPressEvent(event)


class FrameworkCanvas(QGraphicsView):
    selected = Signal(str)
    evidence_requested = Signal(str)
    zoom_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor(theme_manager().canvas["background"]))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.nodes = {}; self.edges = []
        for key,framework in FRAMEWORKS.items():
            node = FrameworkNode(framework)
            node.clicked.connect(self.select)
            node.evidence_requested.connect(self.evidence_requested)
            self.scene().addItem(node); self.nodes[key] = node
        self.add_edge("inputs","dtc",[(300,162),(340,162)])
        self.add_edge("dtc","feasibility",[(650,330),(650,380)])
        self.add_edge("feasibility","fourr",[(340,463),(175,463),(175,650)])
        self.add_edge("fourr","simulation",[(325,730),(375,730)])
        self.add_edge("simulation","fours",[(625,730),(675,730)],"Yes /\nPartial",(629,687),"yes")
        self.add_edge("simulation","dtv",[(500,815),(500,910)],"No",(465,847),"no")
        self.add_edge("fours","dtv",[(817,815),(817,867),(590,867),(590,910)],"Simulation scope",(666,836),"yes")
        self.add_edge("dtv","guide",[(660,983),(710,983)])
        self.scene().setSceneRect(0,0,1000,1092)
        self.timer = QTimer(self); self.timer.timeout.connect(self.animate); self.timer.start(80)
        self.selected_key = "inputs"
        self.project = None
        theme_manager().changed.connect(self.appearance_changed)
        items = self.scene().items()
        self.pathway_root = QGraphicsRectItem(0, 0, 1000, 1092)
        self.pathway_root.setFlag(QGraphicsObject.GraphicsItemFlag.ItemHasNoContents)
        self.pathway_root.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.scene().addItem(self.pathway_root)
        for item in items:
            item.setParentItem(self.pathway_root)
        self.text_scale = 1.0
        theme_manager().text_scale_changed.connect(self.text_size_changed)
        self.text_size_changed()

    def text_size_changed(self, percent=None):
        # Scale cards, connectors and hit targets together, independently of view zoom.
        center = self.mapToScene(self.viewport().rect().center()) / self.text_scale
        self.text_scale = theme_manager().font_scale
        self.pathway_root.setScale(self.text_scale)
        self.scene().setSceneRect(0, 0, 1000 * self.text_scale, 1092 * self.text_scale)
        self.centerOn(center * self.text_scale)

    def appearance_changed(self, mode=None):
        self.setBackgroundBrush(QColor(theme_manager().canvas["background"]))
        if self.project is not None:
            self.render_project(self.project)
        else:
            for edge in self.edges:
                color = QColor(theme_manager().canvas["edge"])
                pen = edge["line"].pen(); pen.setColor(color)
                edge["line"].setPen(pen); edge["arrow"].setBrush(color)
                if edge["label"]: edge["label"].setBrush(color)
        self.scene().update()
        self.viewport().update()

    def note(self, position, text, size=15, bold=False):
        item = QGraphicsSimpleTextItem(text)
        item.setFont(font(size,bold)); item.setBrush(QColor(theme_manager().canvas["note"]))
        item.setPos(*position); self.scene().addItem(item)
        return item

    def add_edge(self, source, target, points, label="", label_pos=None, route=None):
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]: path.lineTo(QPointF(*point))
        color = QColor(theme_manager().canvas["edge"])
        line = self.scene().addPath(path,QPen(color,2)); line.setZValue(-1)
        end,prior = QPointF(*points[-1]),QPointF(*points[-2])
        direction = end-prior
        length = (direction.x()**2+direction.y()**2)**.5
        unit = direction/length; normal = QPointF(-unit.y(),unit.x())
        arrow = self.scene().addPolygon(QPolygonF([end,end-unit*10+normal*5,end-unit*10-normal*5]),
                                       QPen(Qt.PenStyle.NoPen),QBrush(color))
        arrow.setZValue(-1)
        text = self.note(label_pos,label,14,True) if label else None
        self.edges.append({"source":source,"target":target,"line":line,"arrow":arrow,"route":route,"label":text})

    def select(self, key):
        major = STAGE_FRAMEWORK.get(key,key)
        self.selected_key = major
        for k,node in self.nodes.items():
            node.selected = k == major or (k == "simulation" and major == "fours")
            node.update()
        self.selected.emit(key)

    def focus_step(self, key):
        self.select(key)
        self.ensureVisible(self.nodes[STAGE_FRAMEWORK.get(key,key)],24,24)

    def render_project(self, project):
        self.project = project
        decision = simulation_decision(project)
        next_key = STAGE_FRAMEWORK[next_step(project)[0]]
        for key,node in self.nodes.items():
            node.project = project
            node.state = framework_status(project,key)
            node.is_next = key == next_key or (key == "simulation" and next_key == "fours")
            node.lines = FRAMEWORKS[key].lines
            if key == "simulation":
                raw = project.outputs["fours"].payload.get("result",{}).get("simulation_required")
                label = decision or ("Review: " + raw if raw in {"Yes","No","Partial"} and node.state == Status.NEEDS_REVIEW else "not assessed")
                node.lines = ("Assess the need with 4S.", "Decision: " + label)
            if key == "fours" and decision == "No":
                node.lines = ("No simulation work is required.", "Continue with DTV.", "Decision retained in the 4S result.")
            elif key == "fours" and decision:
                level = project.outputs["fours"].payload.get("result",{}).get("recommended_4s_level","")
                node.lines = ("Simulation: " + decision + (" · " + level if level else ""), "Review the scope and actions.", "Then continue with DTV.")
            reasons = [r for s in node.stage.stages for r in project.outputs[s].stale_reasons]
            node.setToolTip(node.stage.title+"\n"+node.state.value+"\n"+"\n".join(reasons))
            node.update()
        for edge in self.edges:
            route = edge["route"]
            active = bool(route and decision and ((route == "no") == (decision == "No")))
            inactive = bool(route and decision and not active)
            color = QColor(theme_manager().status_colors["COMPLETE"] if active else theme_manager().canvas["inactive_edge" if inactive else "edge"])
            pen = QPen(color,3 if active else 2)
            if route and not active: pen.setStyle(Qt.PenStyle.DashLine)
            edge["line"].setPen(pen); edge["arrow"].setBrush(color)
            if edge["label"]: edge["label"].setBrush(color)

    def animate(self):
        for node in self.nodes.values():
            if node.state == Status.RUNNING:
                node.angle = (node.angle+25)%360; node.update()

    def zoom(self, factor):
        scale = self.transform().m11(); target = max(.35,min(2.5,scale*factor))
        self.scale(target/scale,target/scale); self.zoom_changed.emit(round(target*100))

    def actual_size(self):
        self.resetTransform(); self.zoom_changed.emit(100)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.12 if event.angleDelta().y()>0 else 1/1.12); event.accept()
        else:
            super().wheelEvent(event)

    def fit(self):
        self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
        self.zoom_changed.emit(round(self.transform().m11()*100))

    def readable_fit(self):
        self.resetTransform()
        scale = max(.8,min(1.0,(self.viewport().width()-24)/1000))
        self.scale(scale,scale)
        self.centerOn(500,0)
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().minimum())
        self.zoom_changed.emit(round(scale*100))
