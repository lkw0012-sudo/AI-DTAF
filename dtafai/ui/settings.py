"""Explicit local/cloud configuration with session-only credentials."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QLabel, QComboBox, QLineEdit,
    QSpinBox, QCheckBox, QPushButton, QDialogButtonBox, QMessageBox, QTextBrowser)
from dtafai.llm.providers import ProviderConfig, CloudProvider
from dtafai.llm.client import get_installed_ollama_models, detect_hardware_profile, choose_auto_model
from dtafai.config import MODEL_SELECTION_TIERS
from .theme import theme_manager


class SettingsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Settings · Appearance & AI execution")
        self.resize(650, 660)
        layout = QVBoxLayout(self)
        title = QLabel("Choose where your assessment runs")
        title.setObjectName("title")
        layout.addWidget(title)
        appearance_form = QFormLayout()
        self.appearance = QComboBox()
        self.appearance.addItem("Light", "light")
        self.appearance.addItem("Dark", "dark")
        self.appearance.setCurrentIndex(self.appearance.findData(theme_manager().mode))
        appearance_form.addRow("Appearance", self.appearance)
        layout.addLayout(appearance_form)
        form = QFormLayout()
        config = controller.project.provider
        self.mode = QComboBox()
        self.mode.addItem("Local AI · Ollama", "local")
        self.mode.addItem("Cloud AI · OpenAI", "openai")
        self.mode.setCurrentIndex(0 if config.mode == "local" else 1)
        form.addRow("Execution mode", self.mode)
        self.endpoint = QLineEdit(config.endpoint if config.mode == "local" else "http://localhost:11434/v1")
        form.addRow("Ollama endpoint", self.endpoint)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItem(config.model)
        form.addRow("Selected model / custom ID", self.model)
        self.profile = QComboBox()
        self.profile.addItems(["safe", "balanced", "performance"])
        self.profile.setCurrentText(config.profile)
        form.addRow("Local recommendation profile", self.profile)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Session key available" if controller.api_key else "Session only · never saved to disk")
        form.addRow("OpenAI API key", self.key)
        self.timeout = QSpinBox()
        self.timeout.setRange(10, 3600)
        self.timeout.setSuffix(" seconds")
        self.timeout.setValue(config.timeout)
        form.addRow("Request timeout", self.timeout)
        layout.addLayout(form)
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        layout.addWidget(self.privacy)
        self.consent = QCheckBox("Enable cloud: send relevant assessment prompts/data to OpenAI")
        self.consent.setChecked(config.mode == "openai")
        layout.addWidget(self.consent)
        self.refresh = QPushButton("Refresh installed models & hardware recommendations")
        self.refresh.clicked.connect(self.discover)
        layout.addWidget(self.refresh)
        self.test_connection = QPushButton("Test cloud connection (sends only a fixed test prompt)")
        self.test_connection.clicked.connect(self.cloud_test)
        layout.addWidget(self.test_connection)
        self.info = QTextBrowser()
        self.info.setMaximumHeight(180)
        self.info.setPlainText("Recommended model tiers (from the existing DTAFAI configuration):\n" +
            "\n".join(f"{t['label']}: {', '.join(t['models'])}" for t in MODEL_SELECTION_TIERS) +
            "\n\nRefresh to discover installed models. Discovery does not load a model.")
        layout.addWidget(self.info)
        layout.addWidget(QLabel("API keys stay in memory for this app session. They are excluded from projects, reports and logs."))
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.controller.busy_changed.connect(self.discovery_busy)
        self.mode_changed(initial=True)

    def mode_changed(self, *args, initial=False):
        local = self.mode.currentData() == "local"
        for widget in (self.endpoint, self.profile, self.refresh):
            widget.setEnabled(local and not self.controller.busy)
        self.key.setEnabled(not local)
        self.consent.setVisible(not local)
        self.test_connection.setVisible(not local)
        self.test_connection.setEnabled(not self.controller.busy)
        self.privacy.setText("Local mode sends prompts to your configured Ollama environment. Use localhost to keep execution on this computer; remote Ollama endpoints send data to that host."
                             if local else "Cloud mode sends relevant prompts and assessment evidence to OpenAI. Cloud use is optional and never a fallback from local mode.")
        if not initial:
            self.model.clear()
            self.model.addItem("auto" if local else "")
            self.model.setEditText("auto" if local else "")

    def discover(self):
        endpoint, profile = self.endpoint.text().strip(), self.profile.currentText()
        try:
            ProviderConfig(endpoint=endpoint).validate()
        except ValueError as exc:
            QMessageBox.warning(self, "Endpoint", str(exc))
            return
        self.refresh.setEnabled(False)
        self.buttons.setEnabled(False)
        self.info.setPlainText("Discovering installed Ollama models…")
        def operation():
            try:
                installed = get_installed_ollama_models(endpoint, timeout=8)
                selection = choose_auto_model(hardware=detect_hardware_profile(), installed_models=installed, resource_profile=profile)
                return installed, selection
            except Exception:
                return None, None
        self.controller.submit(operation, self.discovery_done)

    def discovery_busy(self, busy):
        self.buttons.setEnabled(not busy)
        self.refresh.setEnabled(not busy and self.mode.currentData() == "local")
        self.test_connection.setEnabled(not busy)

    def discovery_done(self, result):
        installed, selection = result
        if installed is None:
            self.info.setPlainText("Ollama is unavailable at the configured endpoint.\n\nInstall/start Ollama, check the endpoint and firewall, then click Refresh to retry. Install a model in Ollama before running local AI.\n\nCloud mode can be used without Ollama; it requires explicit consent and a session API key.")
            return
        current = self.model.currentText()
        self.model.clear()
        self.model.addItems(["auto"] + installed)
        self.model.setCurrentText(current)
        self.info.setPlainText("Ollama connected\n\nInstalled: " + (", ".join(installed) or "No models found") +
            f"\n\nRecommended: {selection['recommended_model']} ({selection['recommended_tier']})" +
            f"\nAuto selection: {selection['selected_model']}\n\n" + selection["tier_reason"] +
            "\n\nHardware: " + str(selection["hardware"]))

    def cloud_test(self):
        if not self.consent.isChecked() or not self.model.currentText().strip():
            self.info.setPlainText("Select a cloud model and enable cloud consent before testing.")
            return
        key = self.key.text().strip() or self.controller.api_key
        if not key:
            self.info.setPlainText("Enter a session API key before testing."); return
        model = self.model.currentText().strip()
        def operation():
            try:
                CloudProvider(key).complete(model=model,messages=[{"role":"user","content":"Connection test. Reply OK."}],max_tokens=64,timeout=30,retries=1)
                return "Cloud connection succeeded. No assessment data was sent."
            except Exception as exc:
                return "Cloud connection failed. " + str(exc).replace(key,"[REDACTED]")
        self.controller.submit(operation,lambda message:self.info.setPlainText(message))

    def save(self):
        mode = self.mode.currentData()
        try:
            if mode == "openai" and not self.consent.isChecked():
                raise ValueError("Enable cloud data transfer explicitly before saving Cloud mode.")
            config = ProviderConfig(mode=mode, endpoint=self.endpoint.text().strip() if mode == "local" else "https://api.openai.com/v1",
                model=self.model.currentText().strip(), profile=self.profile.currentText(), timeout=self.timeout.value())
            config.validate()
            if mode == "openai" and not (self.key.text().strip() or self.controller.api_key):
                raise ValueError("Enter an API key for this session before enabling cloud execution.")
        except ValueError as exc:
            QMessageBox.warning(self, "Check settings", str(exc))
            return
        self.controller.project.provider = config
        if self.key.text().strip():
            self.controller.api_key = self.key.text().strip()
        self.key.clear()
        self.controller.touch()
        theme_manager().set_mode(self.appearance.currentData())
        self.accept()

    def reject(self):
        if not self.controller.busy:
            self.key.clear()
            super().reject()

    def closeEvent(self, event):
        if self.controller.busy:
            event.ignore()
        else:
            self.key.clear()
            super().closeEvent(event)
