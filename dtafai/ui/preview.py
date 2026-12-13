"""Read-only report preview using an isolated, local-only Qt WebEngine profile."""
from pathlib import Path
from .theme import theme_manager
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel


class ReportPreview(QDialog):
    def __init__(self, path, status, export_callback, parent=None):
        super().__init__(parent)
        from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings, QWebEngineUrlRequestInterceptor
        from PySide6.QtWebEngineWidgets import QWebEngineView
        class LocalOnly(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info):
                if info.requestUrl().scheme() not in {"file", "data", "about", "qrc"}:
                    info.block(True)
        self.setWindowTitle("DTAFAI · " + Path(path).name)
        self.resize(1160, 820)
        if self.screen():
            available = self.screen().availableGeometry()
            self.resize(min(1160, int(available.width() * .94)), min(820, int(available.height() * .94)))
        layout = QVBoxLayout(self)
        self.notice = QLabel("Report state: " + status.replace("_", " ") + " · Local preview")
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.view = QWebEngineView()
        self.profile = QWebEngineProfile(self.view)
        self.interceptor = LocalOnly(self.profile)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.page = QWebEnginePage(self.profile, self.view)
        self.view.setPage(self.page)
        for attr in (QWebEngineSettings.WebAttribute.JavascriptEnabled, QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
                     QWebEngineSettings.WebAttribute.PluginsEnabled, QWebEngineSettings.WebAttribute.HyperlinkAuditingEnabled):
            self.view.settings().setAttribute(attr, False)
        theme_manager().changed.connect(self.appearance_changed)
        self.text_scale = 1.0
        theme_manager().text_scale_changed.connect(self.text_size_changed)
        self.text_size_changed()
        self.appearance_changed()
        self.view.load(QUrl.fromLocalFile(str(Path(path).resolve())))
        self.view.loadFinished.connect(self.loaded)
        layout.addWidget(self.view, 1)
        row = QHBoxLayout()
        for title, factor in [("−", 1 / 1.15), ("+", 1.15)]:
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, f=factor: self.view.setZoomFactor(max(.3, min(3, self.view.zoomFactor() * f))))
            row.addWidget(button)
        row.addStretch()
        export = QPushButton("Export guide & supporting files")
        export.clicked.connect(export_callback)
        row.addWidget(export)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

    def text_size_changed(self, percent=None):
        scale = theme_manager().font_scale
        self.view.setZoomFactor(max(.3, min(3, self.view.zoomFactor() * scale / self.text_scale)))
        self.text_scale = scale

    def appearance_changed(self, mode=None):
        from PySide6.QtGui import QColor
        from PySide6.QtWebEngineCore import QWebEngineSettings
        self.page.setBackgroundColor(QColor(theme_manager().canvas["background"]))
        # Preview only: exported HTML remains unchanged and suitable for printing.
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode,
                                          theme_manager().mode == "dark")

    def done(self, result):
        # Destroy pages before their off-the-record profile.
        self.view.stop()
        super().done(result)

    def loaded(self, ok):
        if not ok:
            self.notice.setText("The local HTML renderer could not load this report. Export the bundle and open its HTML file in your browser. If the app is sandboxed, allow the Qt WebEngine renderer subprocess.")
