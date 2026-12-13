"""Theme changes are immediate, persistent, and independent of assessment state."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util
import tempfile
from pathlib import Path
import unittest

QT_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if QT_AVAILABLE:
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication
    from dtafai.ui.theme import theme_manager, ThemeManager, DARK_CANVAS, LIGHT_CANVAS
    from dtafai.ui.main_window import MainWindow
    from dtafai.ui.settings import SettingsDialog


@unittest.skipUnless(QT_AVAILABLE, "Install .[desktop] for appearance tests")
class AppearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = theme_manager()
        self.previous_settings = self.manager.settings
        self.previous_mode = self.manager.mode
        self.previous_text_scale = self.manager.text_scale
        self.manager.settings = QSettings(str(Path(self.temp.name) / "appearance.ini"), QSettings.Format.IniFormat)
        self.manager.set_mode("light", persist=False)
        self.manager.set_text_scale(100, persist=False)
        self.window = MainWindow(Path(self.temp.name) / "work")

    def tearDown(self):
        self.window.controller.dirty = False
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.manager.settings = self.previous_settings
        self.manager.set_mode(self.previous_mode, persist=False)
        self.manager.set_text_scale(self.previous_text_scale, persist=False)
        self.temp.cleanup()

    def test_menu_updates_existing_canvas_and_saves_preference_without_editing_project(self):
        before = self.window.controller.project.to_dict()
        dirty = self.window.controller.dirty
        self.window.canvas.select("dtv")
        transform = self.window.canvas.transform()
        self.window.dark_mode_action.trigger()
        self.assertEqual("dark", self.manager.mode)
        self.assertEqual("dark", self.manager.settings.value("appearance/theme"))
        self.assertEqual(DARK_CANVAS["background"], self.window.canvas.backgroundBrush().color().name())
        self.assertEqual("#dce6f3", self.app.palette().color(QPalette.ColorRole.Text).name())
        self.assertEqual(before, self.window.controller.project.to_dict())
        self.assertEqual(dirty, self.window.controller.dirty)
        self.assertEqual("dtv", self.window.selected)
        self.assertEqual(transform, self.window.canvas.transform())
        self.window.dark_mode_action.trigger()
        self.assertEqual(LIGHT_CANVAS["background"], self.window.canvas.backgroundBrush().color().name())

    def test_saved_theme_is_loaded_by_a_new_manager_and_invalid_values_fall_back(self):
        settings_path = str(Path(self.temp.name) / "restart.ini")
        stored = QSettings(settings_path, QSettings.Format.IniFormat)
        stored.setValue("appearance/theme", "dark")
        stored.sync()
        fresh = ThemeManager(self.app, QSettings(settings_path, QSettings.Format.IniFormat))
        self.assertEqual("dark", fresh.mode)
        fresh.set_mode("invalid", persist=False)
        self.assertEqual("light", fresh.mode)
        fresh.deleteLater()

    def test_settings_save_and_cancel_and_menu_stay_consistent(self):
        dialog = SettingsDialog(self.window.controller, self.window)
        dialog.appearance.setCurrentIndex(dialog.appearance.findData("dark"))
        dialog.reject()
        self.assertEqual("light", self.manager.mode)
        dialog = SettingsDialog(self.window.controller, self.window)
        dialog.appearance.setCurrentIndex(dialog.appearance.findData("dark"))
        dialog.save()
        self.assertEqual("dark", self.manager.mode)
        self.assertTrue(self.window.dark_mode_action.isChecked())
        reopened = SettingsDialog(self.window.controller, self.window)
        self.assertEqual("dark", reopened.appearance.currentData())
        reopened.reject()

    def test_approved_simulation_route_remains_visible_in_both_themes(self):
        from test_pathway import reviewed_project
        project = reviewed_project()
        project.outputs["fours"].payload["result"]["simulation_required"] = "No"
        self.window.controller.replace(project)
        for mode in ("dark", "light"):
            self.manager.set_mode(mode, persist=False)
            edge = next(e for e in self.window.canvas.edges if e["route"] == "no")
            self.assertEqual(self.manager.status_colors["COMPLETE"], edge["line"].pen().color().name())
            self.assertEqual("No", project.outputs["fours"].payload["result"]["simulation_required"])

    def test_existing_rich_text_links_update_without_losing_targets(self):
        from dtafai.ui.theme import ThemedTextBrowser
        browser = ThemedTextBrowser(self.window)
        browser.setHtml('<a href="stage:inputs">Define the use case</a>')
        for mode, expected in (("dark", "#9acaff"), ("light", "#2266a5")):
            self.manager.set_mode(mode, persist=False)
            fragment = browser.document().begin().begin().fragment()
            self.assertEqual(expected, fragment.charFormat().foreground().color().name())
            self.assertEqual("stage:inputs", fragment.charFormat().anchorHref())
            self.assertEqual("Define the use case", browser.toPlainText())

    def test_text_size_updates_live_controls_content_and_pathway_without_editing_project(self):
        from PySide6.QtCore import Qt, QPointF
        from PySide6.QtTest import QTest
        from dtafai.ui.theme import ThemedTextBrowser
        self.window.show()
        self.app.processEvents()
        before = self.window.controller.project.to_dict()
        dirty = self.window.controller.dirty
        browser = self.window.findChild(ThemedTextBrowser)
        content = browser.toPlainText()
        old_font = browser.document().defaultFont().pointSizeF()
        canvas = self.window.canvas
        node = canvas.nodes["dtc"]
        old_rect = node.sceneBoundingRect()
        self.window.text_size.setCurrentIndex(self.window.text_size.findData(150))
        self.app.processEvents()
        self.assertAlmostEqual(old_font * 1.5, browser.document().defaultFont().pointSizeF(), delta=.1)
        self.assertEqual(content, browser.toPlainText())
        self.assertAlmostEqual(old_rect.width() * 1.5, node.sceneBoundingRect().width())
        self.assertTrue(next(a for a in self.window.text_size_actions.actions() if a.data() == 150).isChecked())
        self.assertEqual(150, int(self.manager.settings.value("appearance/text_scale")))
        # The scaled DTC row still selects its substep using real mouse coordinates.
        target = node.mapToScene(QPointF(60, 75))
        canvas.centerOn(target)
        self.app.processEvents()
        QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canvas.mapFromScene(target))
        self.assertEqual("suitability", self.window.selected)
        self.manager.set_mode("dark", persist=False)
        self.assertEqual(150, self.manager.text_scale)
        dialog = SettingsDialog(self.window.controller, self.window)
        dialog.ensurePolished()
        self.assertAlmostEqual(15, dialog.appearance.font().pointSizeF(), delta=.1)
        dialog.reject()
        self.assertEqual(before, self.window.controller.project.to_dict())
        self.assertEqual(dirty, self.window.controller.dirty)
        next(a for a in self.window.text_size_actions.actions() if a.data() == 100).trigger()
        self.app.processEvents()
        self.assertEqual(100, self.window.text_size.currentData())
        self.assertEqual(old_rect, node.sceneBoundingRect())

    def test_text_size_survives_restart_and_invalid_preference_uses_default(self):
        self.manager.set_text_scale(125)
        fresh = ThemeManager(self.app, QSettings(self.manager.settings.fileName(), QSettings.Format.IniFormat))
        self.assertEqual(125, fresh.text_scale)
        fresh.set_mode("dark", persist=False)
        self.assertEqual(125, fresh.text_scale)
        for value in ("broken", 0, -10, 9999, None):
            fresh.set_text_scale(value, persist=False)
            self.assertEqual(100, fresh.text_scale)
        fresh.deleteLater()

    def test_large_text_keeps_inspector_actions_reachable_in_a_small_window(self):
        self.window.resize(1060, 700)
        self.window.show()
        self.manager.set_text_scale(150, persist=False)
        self.app.processEvents()
        scroll = self.window.inspector_scroll
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
        scroll.ensureWidgetVisible(self.window.inspector.policy)
        self.app.processEvents()
        button = self.window.inspector.buttons["edit"]
        self.assertTrue(scroll.viewport().rect().contains(button.mapTo(scroll.viewport(), button.rect().center())))
        self.assertGreaterEqual(self.window.inspector.tabs.height(), 180)
