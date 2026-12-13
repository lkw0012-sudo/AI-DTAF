"""Real Qt interactions and queued worker lifecycle (offscreen, no LLM)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

QT_AVAILABLE = importlib.util.find_spec("PySide6") is not None
if QT_AVAILABLE:
    from PySide6.QtCore import Qt, QPointF, QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QTabWidget
    from PySide6.QtTest import QTest, QSignalSpy
    from dtafai.ui.main_window import MainWindow
    from dtafai.ui.controller import Controller
    from dtafai.ui.evidence import ChecklistDialog, DEMAViewer
    from dtafai.ui.editors import OutputEditor
    from dtafai.ui.settings import SettingsDialog
    from dtafai.core.project import Project, Status, load_project
    from dtafai.core.services import inspect_dema

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(QT_AVAILABLE, "Install .[desktop] for Qt interaction tests")
class DesktopQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.window = MainWindow(Path(self.temp.name))
        self.window.show()
        QTest.qWait(30)

    def tearDown(self):
        self.window.controller.pool.waitForDone(3000)
        self.app.processEvents()
        self.window.controller.dirty = False
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def wait_idle(self, controller):
        for _ in range(150):
            QTest.qWait(20)
            if not controller.busy and not controller.queue:
                break
        self.assertFalse(controller.busy)

    def test_incomplete_fourr_error_does_not_blame_project_inputs(self):
        with patch('dtafai.ui.main_window.QMessageBox') as box:
            self.window.show_error('4R AI response could not be validated after two automatic repair attempts.', 'Details')
            message = box.return_value.setInformativeText.call_args.args[0]
            self.assertIn('Existing outputs are preserved', message)
            self.assertNotIn('Settings', message)
            self.assertIn('evidence does not need to change', message)

    def test_node_click_selects_inspector_and_zoom_changes_transform(self):
        canvas = self.window.canvas
        canvas.fit()
        point = canvas.mapFromScene(canvas.nodes["dtc"].mapToScene(QPointF(70, 72)))
        QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual("suitability", self.window.selected)
        self.assertEqual("DTC capability analysis", self.window.inspector.title.text())
        self.window.inspector.steps.setCurrentIndex(1)
        self.assertEqual("requirements",self.window.selected)
        self.assertEqual(8,len(canvas.nodes))
        before = canvas.transform().m11()
        canvas.zoom(1.15)
        self.assertGreater(canvas.transform().m11(), before)

    def test_checklist_back_next_and_close_preserve_partial_answers(self):
        c = self.window.controller
        c.project.outputs["capabilities"].payload = {"priorities": {"DS.AI": "E", "UX.BV": "E"}}
        dialog = ChecklistDialog(c, self.window)
        dialog.show()
        dialog.combos[0].setCurrentIndex(1)
        self.assertFalse(c.project.checklist["DS.AI"]["complete"])
        QTest.mouseClick(dialog.next, Qt.MouseButton.LeftButton)
        dialog.skip.setChecked(True)
        QTest.mouseClick(dialog.back, Qt.MouseButton.LeftButton)
        self.assertEqual(1, dialog.combos[0].currentIndex())
        dialog.reject()
        self.assertEqual([0], c.project.checklist["DS.AI"]["have_indices"])
        self.assertTrue(c.project.checklist["UX.BV"]["skipped"])
        self.assertFalse(dialog.finish.isEnabled())

    def test_dtc_rows_navigate_directly_to_the_corresponding_stage(self):
        canvas = self.window.canvas
        canvas.fit()
        for key, rect in canvas.nodes["dtc"].dtc_rows():
            point = canvas.mapFromScene(canvas.nodes["dtc"].mapToScene(rect.center()))
            QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
            self.assertEqual(key, self.window.selected)
            self.assertEqual(key, self.window.inspector.steps.currentData())

    def test_pathway_method_choices_open_the_selected_evidence_path(self):
        canvas = self.window.canvas
        canvas.fit()
        for method, rect in canvas.nodes["feasibility"].evidence_rows():
            with patch.object(self.window, "evidence") as evidence:
                point = canvas.mapFromScene(canvas.nodes["feasibility"].mapToScene(rect.center()))
                QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
                evidence.assert_called_once_with(initial_method=method)
                self.assertEqual("feasibility", self.window.selected)

    def test_next_step_navigates_without_running_or_approving(self):
        self.window.canvas.select("dtv")
        with patch.object(self.window.controller, "run_stage") as run:
            QTest.mouseClick(self.window.next_button, Qt.MouseButton.LeftButton)
            self.assertEqual("inputs", self.window.selected)
            run.assert_not_called()
            self.assertEqual(0, self.window.controller.project.outputs["inputs"].revision)

    def test_simulation_decision_and_routes_use_the_reviewed_result(self):
        from test_pathway import reviewed_project
        p = reviewed_project()
        p.outputs["fours"].payload["result"]["simulation_required"] = "No"
        self.window.controller.replace(p)
        self.window.canvas.select("simulation")
        self.assertEqual("fours", self.window.selected)
        self.assertIn("Simulation required", self.window.inspector.title.text())
        for edge in self.window.canvas.edges:
            if edge["route"] == "no":
                self.assertEqual("#23836f", edge["line"].pen().color().name())
            elif edge["route"] == "yes":
                self.assertNotEqual("#23836f", edge["line"].pen().color().name())
        self.assertIn("No simulation work", self.window.canvas.nodes["fours"].lines[0])
        p.outputs["fours"].stale_reasons = ["Evidence changed"]
        self.window.render()
        self.assertTrue(all(edge["line"].pen().color().name() != "#23836f" for edge in self.window.canvas.edges))

    def test_capability_editor_preserves_catalog_and_updates_priority(self):
        self.window.demo()
        p = self.window.controller.project
        dialog = OutputEditor(p, "capabilities", self.window)
        data = json.loads(dialog.contract_editor.toPlainText())
        data['mappings'][0]['justification'] = 'Engineer reviewed streaming requirement.'
        dialog.contract_editor.setPlainText(json.dumps(data))
        dialog.validate_and_accept()
        self.assertEqual(QDialog.DialogCode.Accepted, dialog.result())
        p.publish("capabilities", dialog.payload, "User edit", edited=True)
        self.assertEqual("E", p.outputs["capabilities"].payload["priorities"]["DS.ST"])
        self.assertEqual(Status.STALE, p.status("analysis"))

    def test_requirement_and_structured_editors_rebuild_outputs(self):
        self.window.demo()
        p = self.window.controller.project
        editor = OutputEditor(p, "requirements", self.window)
        data = json.loads(editor.contract_editor.toPlainText())
        data['requirements'][0]['text'] = 'User-reviewed requirements'
        editor.contract_editor.setPlainText(json.dumps(data))
        editor.validate_and_accept()
        self.assertIn("User-reviewed",editor.payload["files"]["step1_business_requirements.md"])
        p = load_project(ROOT / 'dtafai/data/desktop_demo.json')
        structured = OutputEditor(p, "fours", self.window)
        item, path, value = next(leaf for leaf in structured.leaves if leaf[1] == ("reason",))
        item.setText(1, "An engineer updated the simulation rationale.")
        structured.validate_and_accept()
        self.assertEqual("An engineer updated the simulation rationale.", structured.payload["result"]["reason"])
        self.assertIn("An engineer", structured.payload["files"]["fours/4s_assessment_summary.md"])

    def test_dema_tabs_filter_and_capability_traceability(self):
        snapshot = inspect_dema(ROOT / "tests/fixtures/operate_cnc.xlsx", str(ROOT / "examples/dema/operate_cnc_mapping.json"))
        viewer = DEMAViewer(snapshot, self.window)
        tabs = viewer.findChild(QTabWidget)
        self.assertEqual(6, tabs.count())
        records = tabs.widget(2)
        self.assertEqual(119, records.proxy.rowCount())
        records.search.setText("does-not-exist-xyz")
        self.assertEqual(0, records.proxy.rowCount())
        self.assertGreater(viewer.evidence_table.proxy.rowCount(), 0)
        viewer.close()

    def test_worker_success_keeps_event_loop_responsive(self):
        c = self.window.controller
        c.project.set_inputs("Manufacturing", "CNC twin")
        started, release = threading.Event(), threading.Event()
        def work(project, key, secret):
            started.set()
            release.wait(2)
            return {"text": "Completed in worker"}
        with patch.object(c.service, "execute", side_effect=work):
            c.run_stage("suitability")
            self.assertTrue(c.busy)
            self.assertEqual(Status.RUNNING, c.project.status("suitability"))
            tick = []
            QTimer.singleShot(0, lambda: tick.append("responsive"))
            QTest.qWait(50)
            self.assertTrue(started.is_set())
            self.assertEqual(["responsive"], tick)
            with self.assertRaises(ValueError):
                c.run_stage("suitability")
            release.set()
            self.wait_idle(c)
        self.assertEqual(Status.NEEDS_REVIEW, c.project.status("suitability"))
        self.assertEqual("Completed in worker", c.project.outputs["suitability"].payload["text"])

    def test_failure_stops_refresh_and_preserves_previous_output(self):
        c = self.window.controller
        c.error.disconnect(self.window.show_error)
        c.project.set_inputs("Manufacturing", "CNC twin")
        c.project.publish("suitability", {"text": "Previous valid"}, "User edit", edited=True)
        c.project.publish("requirements", {"text": "Previous requirements"}, "model")
        c.project.invalidate("suitability", "Changed inputs", include_self=True)
        errors = QSignalSpy(c.error)
        with patch.object(c.service, "execute", side_effect=ValueError("Malformed model JSON")) as run:
            c.run_plan(["suitability", "requirements"])
            self.wait_idle(c)
            self.assertEqual(1, run.call_count)
        self.assertEqual(1, errors.count())
        self.assertEqual(Status.ERROR, c.project.status("suitability"))
        self.assertEqual("Previous valid", c.project.outputs["suitability"].payload["text"])
        self.assertEqual(Status.STALE, c.project.status("requirements"))

    def test_settings_requires_cloud_selection_and_never_serializes_key(self):
        dialog = SettingsDialog(self.window.controller, self.window)
        dialog.mode.setCurrentIndex(1)
        dialog.model.setEditText("test-model")
        dialog.key.setText("session-only-secret")
        dialog.consent.setChecked(True)
        dialog.save()
        c = self.window.controller
        self.assertEqual("openai", c.project.provider.mode)
        self.assertEqual("session-only-secret", c.api_key)
        self.assertNotIn("session-only-secret", json.dumps(c.project.to_dict()))
        self.assertEqual("", dialog.key.text())

    def test_open_and_save_restore_assessment(self):
        self.window.demo()
        self.window.path = Path(self.temp.name) / "saved.dtaf.json"
        self.assertTrue(self.window.save())
        self.window.controller.project = Project()
        self.window.open_path(self.window.path)
        self.wait_idle(self.window.controller)
        self.assertTrue(self.window.controller.project.demo)
        self.assertTrue(self.window.controller.project.outputs["requirements"].revision)

    def test_cloud_connection_test_sends_no_assessment_and_keeps_key_private(self):
        dialog = SettingsDialog(self.window.controller,self.window)
        dialog.mode.setCurrentIndex(1); dialog.model.setEditText('test-model')
        dialog.key.setText('test-session-private'); dialog.consent.setChecked(True)
        with patch('dtafai.ui.settings.CloudProvider.complete',return_value='OK') as call:
            dialog.cloud_test(); self.wait_idle(self.window.controller)
            self.assertEqual([{'role':'user','content':'Connection test. Reply OK.'}],call.call_args.kwargs['messages'])
        self.assertIn('succeeded',dialog.info.toPlainText())
        self.assertNotIn('test-session-private',json.dumps(self.window.controller.project.to_dict()))
        dialog.close()

    def test_missing_ollama_is_recoverable_in_settings(self):
        dialog = SettingsDialog(self.window.controller,self.window)
        with patch('dtafai.ui.settings.get_installed_ollama_models',side_effect=OSError('offline')):
            dialog.discover(); self.wait_idle(self.window.controller)
        self.assertIn('unavailable',dialog.info.toPlainText())
        self.assertTrue(dialog.refresh.isEnabled())
        dialog.close()


if __name__ == "__main__":
    unittest.main()
