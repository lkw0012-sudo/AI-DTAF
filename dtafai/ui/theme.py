"""Application-wide light/dark appearance, independent of assessment data."""
from PySide6.QtCore import QObject, QSettings, Signal
import re
from PySide6.QtGui import QColor, QFont, QPalette, QTextCursor, QTextCharFormat
from PySide6.QtWidgets import QApplication, QTextBrowser

COLORS = {"NOT_READY":"#8995a7", "READY":"#347ad2", "RUNNING":"#7255cf", "NEEDS_REVIEW":"#b17a15",
          "COMPLETE":"#23836f", "STALE":"#bf7626", "ERROR":"#c54e5d", "DISABLED":"#a5acb6"}
STYLE = """
QMainWindow, QDialog { background: #f5f7fb; }
QWidget { color: #243449; font-family: 'Segoe UI'; font-size: 10pt; }
QLabel#title { font-size: 17pt; font-weight: 600; color: #152a43; }
QLabel#subtitle { color: #66778c; }
QLabel#brand { font-size: 18pt; font-weight: 700; color: #f3f7ff; padding: 12px 5px; }
QFrame#sidebar { background: #192c45; border: none; }
QFrame#sidebar QPushButton { text-align: left; color: #d5e0ef; border: none; background: transparent; padding: 10px 12px; }
QFrame#sidebar QPushButton:hover { background: #2b4260; }
QFrame#sidebar QLabel { color: #a9bed7; }
QPushButton { padding: 7px 11px; border: 1px solid #d6deea; border-radius: 5px; background: white; }
QPushButton:hover { background: #eaf1fb; border-color: #a3bddf; }
QPushButton:pressed { background: #d9e8f9; }
QPushButton:disabled { color: #9da8b7; background: #f2f4f7; }
QPushButton#primary { background: #2868a8; color: white; border-color: #2868a8; }
QPushButton#primary:disabled { background: #a5b7ca; border-color: #a5b7ca; }
QLineEdit, QPlainTextEdit, QTextBrowser, QTreeWidget, QTableWidget, QTableView, QListWidget, QComboBox, QSpinBox {
 background: white; border: 1px solid #d7dfeb; border-radius: 4px; padding: 5px; selection-background-color: #d6e7fb; selection-color: #183858;
}
QHeaderView::section { background: #edf2f8; border: none; padding: 7px; font-weight: 600; }
QTabWidget::pane { border: 1px solid #dde4ee; background: white; }
QTabBar::tab { padding: 9px 10px; background: #edf1f7; border: none; }
QTabBar::tab:selected { background: white; color: #2266a5; border-bottom: 2px solid #347ad2; }
QSplitter::handle { background: #e0e6ef; width: 3px; }
QProgressBar { border: none; background: #e8eef7; border-radius: 3px; min-height: 5px; max-height: 8px; }
QProgressBar::chunk { background: #7255cf; }
QToolTip { background: #1f3552; color: white; padding: 7px; border: none; }
QScrollBar:vertical { width: 11px; background: #f4f6fa; }
QScrollBar::handle:vertical { background: #c8d3e0; min-height: 28px; border-radius: 4px; }
"""

STYLE += """
QLabel#nextHint { background: #e8f0fa; color: #23466c; padding: 10px; border-radius: 6px; }
QLabel#warning { color: #a7651d; padding: 6px 0; }
QLabel#error { color: #b4424f; }
QMenuBar, QMenu { background: #f5f7fb; color: #243449; }
QMenu::item:selected, QMenuBar::item:selected { background: #d6e7fb; }
QComboBox QAbstractItemView { background: white; color: #243449; selection-background-color: #d6e7fb; }
QScrollBar:horizontal { height: 11px; background: #f4f6fa; }
QScrollBar::handle:horizontal { background: #c8d3e0; min-width: 28px; border-radius: 4px; }
"""

LIGHT_CANVAS = {
    "background": "#f8fafc", "surface": "#ffffff", "border": "#cbd6e2",
    "selected": "#2365a1", "text": "#35455a", "title": "#17324d",
    "row": "#f4f7fb", "active_row": "#e5effb", "row_text": "#193b60",
    "evidence": "#f7f9fc", "chosen": "#f6e8ec", "evidence_border": "#d8e0e9",
    "chosen_border": "#b66577", "evidence_text": "#613242", "badge": "#f2f5f8",
    "edge": "#8297ad", "inactive_edge": "#b8c3d0", "note": "#455b72",
}
DARK_CANVAS = {
    "background": "#141c28", "surface": "#202c3b", "border": "#43546b",
    "selected": "#80b9ff", "text": "#d6e0ee", "title": "#f0f5fc",
    "row": "#29384b", "active_row": "#304f73", "row_text": "#d9eaff",
    "evidence": "#29384b", "chosen": "#503747", "evidence_border": "#43546b",
    "chosen_border": "#eb9daf", "evidence_text": "#f7dbe4", "badge": "#172231",
    "edge": "#9aafc8", "inactive_edge": "#60748c", "note": "#bdcde0",
}
DARK_COLORS = {"NOT_READY": "#a9b8cc", "READY": "#80b9ff", "RUNNING": "#baa5ff",
               "NEEDS_REVIEW": "#efc56b", "COMPLETE": "#6fd3b6", "STALE": "#f1b578",
               "ERROR": "#ff9aa7", "DISABLED": "#91a0b5"}


def dark_stylesheet():
    # Replace color literals in one pass, preserving the existing light styling.
    import re
    replacements = {
        "#f5f7fb": "#182231", "#243449": "#dce6f3", "#152a43": "#f0f5fc",
        "#66778c": "#adbed4", "#192c45": "#101a28", "#d6deea": "#43546b",
        "#eaf1fb": "#30445f", "#a3bddf": "#80b9ff", "#d9e8f9": "#385579",
        "#9da8b7": "#91a0b5", "#f2f4f7": "#243041", "#a5b7ca": "#3c516a",
        "#d7dfeb": "#43546b", "#d6e7fb": "#375c85", "#183858": "#ffffff",
        "#edf2f8": "#29384b", "#dde4ee": "#43546b", "#edf1f7": "#243246",
        "#2266a5": "#9acaff", "#347ad2": "#80b9ff", "#e0e6ef": "#35465c",
        "#e8eef7": "#29384b", "#7255cf": "#baa5ff", "#f4f6fa": "#182231",
        "#c8d3e0": "#4b617c", "#e8f0fa": "#263e5b", "#23466c": "#d4e8ff",
        "#a7651d": "#efc56b", "#b4424f": "#ff9aa7",
    }
    result = re.sub(r"#[0-9a-fA-F]{6}", lambda m: replacements.get(m[0], m[0]), STYLE)
    return result.replace("background: white", "background: #202c3b")


TEXT_SIZES = (90, 100, 110, 125, 150)


class ThemeManager(QObject):
    changed = Signal(str)
    text_scale_changed = Signal(int)

    def __init__(self, app, settings=None):
        super().__init__(app)
        self.app = app
        self.settings = settings if settings is not None else QSettings("DTAFAI", "DTAFAI")
        self.light_palette = QPalette(app.palette())
        self.mode = "light"
        self.text_scale = 100
        self.set_text_scale(self.settings.value("appearance/text_scale", 100), persist=False)
        self.set_mode(self.settings.value("appearance/theme", "light"), persist=False)

    @property
    def font_scale(self):
        return self.text_scale / 100

    def apply_stylesheet(self):
        style = dark_stylesheet() if self.mode == "dark" else STYLE
        style = re.sub(r"font-size: (\d+)pt", lambda m: f"font-size: {int(m[1]) * self.font_scale:g}pt", style)
        font = QFont("Segoe UI")
        font.setPointSizeF(10 * self.font_scale)
        self.app.setFont(font)
        self.app.setStyleSheet(style)

    def set_text_scale(self, value, *, persist=True):
        try:
            value = int(value)
        except (TypeError, ValueError, OverflowError):
            value = 100
        self.text_scale = value if value in TEXT_SIZES else 100
        self.apply_stylesheet()
        if persist:
            self.settings.setValue("appearance/text_scale", self.text_scale)
            self.settings.sync()
        self.text_scale_changed.emit(self.text_scale)

    @property
    def canvas(self):
        return DARK_CANVAS if self.mode == "dark" else LIGHT_CANVAS

    @property
    def status_colors(self):
        return DARK_COLORS if self.mode == "dark" else COLORS

    def set_mode(self, mode, *, persist=True):
        self.mode = mode if mode in ("light", "dark") else "light"
        palette = QPalette(self.light_palette)
        if self.mode == "dark":
            roles = {
                "Window": "#182231", "WindowText": "#dce6f3", "Base": "#202c3b",
                "AlternateBase": "#29384b", "Text": "#dce6f3", "Button": "#202c3b",
                "ButtonText": "#dce6f3", "Highlight": "#375c85", "HighlightedText": "#ffffff",
                "ToolTipBase": "#1f3552", "ToolTipText": "#ffffff", "Link": "#9acaff",
                "LinkVisited": "#c2acff", "PlaceholderText": "#adbed4", "Light": "#43546b",
                "Midlight": "#35465c", "Mid": "#29384b", "Dark": "#101a28", "Shadow": "#101a28",
            }
            for role, value in roles.items():
                palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
            for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
                palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#91a0b5"))
        self.app.setPalette(palette)
        self.apply_stylesheet()
        if persist:
            self.settings.setValue("appearance/theme", self.mode)
            self.settings.sync()
        self.changed.emit(self.mode)


def theme_manager():
    app = QApplication.instance()
    manager = getattr(app, "_dtaf_theme_manager", None)
    if manager is None:
        manager = ThemeManager(app)
        app._dtaf_theme_manager = manager
    return manager


class ThemedTextBrowser(QTextBrowser):
    """Keep rich-text links legible, including already displayed Markdown."""
    def __init__(self, parent=None):
        super().__init__(parent)
        theme_manager().changed.connect(self.recolor_links)

    def setHtml(self, text):
        super().setHtml(text)
        self.recolor_links()

    def setMarkdown(self, text):
        super().setMarkdown(text)
        self.recolor_links()

    def recolor_links(self, mode=None):
        color = QColor("#9acaff" if theme_manager().mode == "dark" else "#2266a5")
        spans = []
        block = self.document().begin()
        while block.isValid():
            fragment = block.begin()
            while not fragment.atEnd():
                text = fragment.fragment()
                if text.isValid() and text.charFormat().isAnchor():
                    spans.append((text.position(), text.length()))
                fragment += 1
            block = block.next()
        cursor = QTextCursor(self.document())
        fmt = QTextCharFormat(); fmt.setForeground(color)
        for start, length in spans:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(fmt)
