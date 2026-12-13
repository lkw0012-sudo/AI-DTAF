"""Domain, persistence, provider and real stage-adapter regression tests."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError

from dtafai.core.graph import STAGES, ORDER, ancestors, descendants
from dtafai.core.project import Project, Status, save_project, load_project
from dtafai.core.services import StageService, inspect_dema, prepare_checklist, normalize_dtc, materialize, edit_structured
from dtafai.llm.providers import ProviderConfig, CloudProvider, ACTIVE_PROVIDER, provider_session
from dtafai.llm.client import chat_completions, structured_json_chat

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "EXAMPLE/EXAMPLE OUTPUTS"


def populated():
    p = Project()
    p.set_inputs("Manufacturing", "Monitor a CNC process")
    for key in ORDER:
        if key != "inputs":
            p.publish(key, {"text": key, "priorities": {"DS.AI": "E"}} if key == "capabilities" else {"text": key}, "test", ai=True)
    return p


class ProjectTests(unittest.TestCase):
    def test_real_dependency_edges_and_order(self):
        self.assertIn("requirements", ancestors("fourr"))
        self.assertNotIn("analysis", ancestors("cpt"))
        self.assertNotIn("analysis", ancestors("feasibility"))
        for key, stage in STAGES.items():
            self.assertTrue(all(ORDER.index(d) < ORDER.index(key) for d in stage.dependencies))

    def test_readiness_and_input_validation(self):
        p = Project()
        self.assertEqual(Status.NOT_READY, p.status("suitability"))
        with self.assertRaises(ValueError):
            p.set_inputs("", "x")
        p.set_inputs("Manufacturing", "CNC twin")
        self.assertEqual(Status.READY, p.status("suitability"))
        self.assertEqual(Status.NOT_READY, p.status("requirements"))
        p.publish("suitability", {"text": "draft"}, "model", ai=True)
        self.assertTrue(p.can_run("requirements"))
        self.assertEqual(Status.NEEDS_REVIEW, p.status("suitability"))
        p.approve("suitability")
        self.assertEqual(Status.COMPLETE, p.status("suitability"))

    def test_edit_invalidates_transitively_preserving_payloads(self):
        p = populated()
        before = deepcopy(p.outputs["guide"].payload)
        p.publish("requirements", {"text": "user revision"}, "User edit", edited=True)
        for key in descendants("requirements"):
            self.assertEqual(Status.STALE, p.status(key), key)
        self.assertEqual(Status.NEEDS_REVIEW, p.status("suitability"))
        self.assertEqual(before, p.outputs["guide"].payload)
        self.assertEqual(2, p.outputs["requirements"].revision)
        self.assertTrue(p.outputs["requirements"].user_edited)
        self.assertEqual("requirements", p.outputs["requirements"].history[0]["payload"]["text"])
        with self.assertRaises(ValueError):
            p.approve("guide")

    def test_partial_refresh_does_not_rerun_other_dtc_outputs(self):
        p = populated()
        p.publish("analysis", {"text": "new narrative"}, "User edit", edited=True)
        self.assertEqual(["fourr", "fours", "dtv", "guide"], p.refresh_plan("analysis"))
        self.assertNotEqual(Status.STALE, p.status("cpt"))
        self.assertNotEqual(Status.STALE, p.status("feasibility"))

    def test_revisions_record_actual_ancestors(self):
        p = populated()
        self.assertEqual({k: p.outputs[k].revision for k in ancestors("dtv")}, p.outputs["dtv"].upstream_revisions)
        p.publish("requirements", {"text": "changed"}, "User edit", edited=True)
        p.publish("capabilities", {"text": "new", "priorities": {"DS.AI": "E"}}, "model")
        self.assertEqual(2, p.outputs["capabilities"].upstream_revisions["requirements"])

    def test_failure_keeps_edits_and_retry_is_possible(self):
        p = populated()
        p.publish("analysis", {"text": "edited"}, "User edit", edited=True)
        p.begin("analysis")
        with self.assertRaises(ValueError):
            p.begin("cpt")
        p.fail("analysis", "Malformed model JSON")
        self.assertEqual("edited", p.outputs["analysis"].payload["text"])
        self.assertEqual(Status.ERROR, p.status("analysis"))
        self.assertTrue(p.can_run("analysis"))
        p.begin("analysis")
        p.publish("analysis", {"text": "successful retry"}, "model", ai=True)
        self.assertEqual(Status.NEEDS_REVIEW, p.status("analysis"))
        self.assertFalse(p.outputs["analysis"].running)

    def test_method_change_invalidates_only_feasibility_and_dependents(self):
        p = populated()
        p.set_feasibility_method("dema")
        self.assertFalse(p.can_run("feasibility"))
        self.assertEqual(Status.STALE, p.status("guide"))
        self.assertNotEqual(Status.STALE, p.status("analysis"))
        p.dema = {"dataset": {"records": []}, "valid": True}
        self.assertTrue(p.can_run("feasibility"))
        with self.assertRaises(ValueError):
            p.set_feasibility_method("bogus")

    def test_project_round_trip_preserves_dema_checklist_stale_and_approval(self):
        p = populated()
        p.checklist = {"DS.AI": {"complete": False, "responses": [1, 0, 2]}}
        p.dema = inspect_dema(ROOT / "tests/fixtures/operate_cnc.xlsx", str(ROOT / "examples/dema/operate_cnc_mapping.json"))
        p.approve("suitability")
        p.publish("analysis", {"text": "user edits"}, "User edit", edited=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "assessment.dtaf.json"
            save_project(p, path)
            restored = load_project(path)
            self.assertEqual(p.to_dict(), restored.to_dict())
            self.assertEqual(Status.STALE, restored.status("guide"))
            self.assertEqual(119, len(restored.dema["dataset"]["records"]))

    def test_unknown_version_and_secret_config_rejected(self):
        data = populated().to_dict()
        data["schema_version"] = 500
        with self.assertRaises(ValueError):
            Project.from_dict(data)
        data["schema_version"] = 1
        data["provider"]["api_key"] = "should-not-persist"
        with self.assertRaises(ValueError):
            Project.from_dict(data)

    def test_interrupted_run_recovers_to_error_and_keeps_output(self):
        p = populated()
        p.begin("analysis")
        restored = Project.from_dict(p.to_dict())
        self.assertEqual(Status.ERROR, restored.status("analysis"))
        self.assertEqual("analysis", restored.outputs["analysis"].payload["text"])

    def test_atomic_save_failure_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            p = populated()
            save_project(p, path)
            old = path.read_bytes()
            with patch("dtafai.core.project.os.replace", side_effect=OSError("disk unavailable")):
                with self.assertRaises(OSError):
                    save_project(p, path)
            self.assertEqual(old, path.read_bytes())
            self.assertEqual([path], list(Path(tmp).iterdir()))

    def test_artifact_paths_cannot_escape_export(self):
        p = Project()
        p.outputs["guide"].payload = {"files": {"../outside.txt": "oops"}}
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            materialize(p, tmp)

    def test_project_identifier_cannot_redirect_attempt_files(self):
        data = populated().to_dict()
        data["id"] = "../outside"
        with self.assertRaises(ValueError):
            Project.from_dict(data)

    def test_editing_stale_result_does_not_make_stale_ancestors_current(self):
        p = populated()
        p.publish("requirements", {"text": "Changed requirement"}, "User edit", edited=True)
        p.publish("fourr", {"text": "Edited old 4R"}, "User edit", edited=True)
        self.assertEqual(Status.STALE, p.status("fourr"))
        self.assertFalse(p.can_run("fours"))


class ProviderTests(unittest.TestCase):
    def test_local_cloud_configuration_and_session_scope(self):
        cloud = ProviderConfig("openai", "https://api.openai.com/v1", "test-model")
        self.assertEqual(cloud, ProviderConfig.from_dict(cloud.to_dict()))
        with provider_session(cloud, "session-secret"):
            self.assertIsInstance(ACTIVE_PROVIDER.get(), CloudProvider)
            self.assertNotIn("session-secret", repr(ACTIVE_PROVIDER.get()))
        self.assertIsNone(ACTIVE_PROVIDER.get())
        with provider_session(ProviderConfig()):
            self.assertIsNone(ACTIVE_PROVIDER.get())

    def test_provider_validates_endpoint_and_credentials(self):
        for config in [ProviderConfig("unknown"), ProviderConfig(endpoint="http://name:secret@host/v1"),
                       ProviderConfig("openai", "http://localhost/v1", "test"), ProviderConfig("openai", "https://api.openai.com/v1", "auto")]:
            with self.assertRaises(ValueError):
                config.validate()
        with self.assertRaises(ValueError):
            CloudProvider("")

    def test_cloud_dispatch_does_not_call_local_fallback(self):
        cloud = ProviderConfig("openai", "https://api.openai.com/v1", "model")
        with provider_session(cloud, "secret"), patch.object(CloudProvider, "complete", side_effect=RuntimeError("cloud failed")), patch("dtafai.llm.client._post_json") as local:
            with self.assertRaises(RuntimeError):
                structured_json_chat(base_url=cloud.endpoint, model=cloud.model, messages=[], schema={}, max_tokens=100, timeout=10, retries=1, raw_outdir=None, stage_name="test")
            local.assert_not_called()

    def test_transport_auth_payload_and_no_persistence(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}]}).encode()
        with patch("dtafai.llm.providers.build_opener") as factory:
            factory.return_value.open.return_value = response
            result = CloudProvider("session-secret").complete(model="test-model", messages=[], max_tokens=200, timeout=10, retries=1, schema={"type": "object"})
            request = factory.return_value.open.call_args.args[0]
            self.assertEqual("Bearer session-secret", request.get_header("Authorization"))
            payload = json.loads(request.data)
            self.assertFalse(payload["store"])
            self.assertEqual("json_object", payload["response_format"]["type"])
            self.assertNotIn("session-secret", json.dumps(payload))
            self.assertEqual('{"ok":true}', result)

    def test_auth_errors_never_reflect_response_body(self):
        error = HTTPError("https://api.openai.com/v1/chat/completions", 401, "bad", {}, io.BytesIO(b"session-secret"))
        with patch("dtafai.llm.providers.build_opener") as factory:
            factory.return_value.open.side_effect = error
            with self.assertRaises(RuntimeError) as caught:
                CloudProvider("session-secret").complete(model="test", messages=[], max_tokens=50, timeout=10, retries=1)
            self.assertNotIn("session-secret", str(caught.exception))
            self.assertIn("401", str(caught.exception))


class StageServiceTests(unittest.TestCase):
    def structured(self, **kwargs):
        props = kwargs["format_schema"]["properties"]
        name = "fourr_assessment_20260429_004422/4r_assessment_raw.json" if "levels" in props else "fourr_assessment_20260429_004422/4r_action_items_raw.json" if "section4_tailored_4r_action_items" in props else "fours_assessment_20260429_004441/4s_assessment_raw.json" if "recommended_4s_level" in props else "dtv_assessment_20260429_004451/dtv_domain_context.json" if "domain" in props else "dtv_assessment_20260429_004451/dtv_function_inventory.json"
        data = json.loads((EXAMPLES / name).read_text(encoding="utf-8"))
        if 'levels' in props:
            from dtafai.pipeline.fourr_assessment import get_4r_levels_in_order
            kb = json.loads((ROOT/'dtafai/data/4R_AI_Assessment_Knowledge_Base.json').read_text(encoding='utf8'))
            for level in get_4r_levels_in_order(kb):
                gates = data['levels'][level['id']]['gate_scores']
                # Old normalizer supplied zero for omitted gates. The modern fixture
                # must declare unknown evidence explicitly before validation.
                while len(gates) < len(level['minimum_gate_criteria']):
                    gates.append({'score':0,'evidence':'Not supplied in replay fixture','rationale':'Unknown evidence; no support asserted'})
                for i, gate in enumerate(gates, 1):
                    gate['criterion_id'] = f"{level['id']}-G{i:02}"
        # Archived model responses predate strict schema enforcement. Preserve their
        # meaning while representing the two object-valued narrative fields as text.
        if "section4_tailored_4r_action_items" in props:
            for field in ('section1_4r_target_summary','section3_desired_future_vision_vs_current_feasible_target'):
                if not isinstance(data[field],str): data[field] = json.dumps(data[field])
        return json.dumps(data)

    def run_replay(self, method):
        p = Project()
        p.set_inputs("Manufacturing", (ROOT / "examples/dema/problem.txt").read_text())
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(patch("builtins.input", side_effect=AssertionError("GUI must never ask terminal input")))
            stack.enter_context(patch("dtafai.core.services.resolve_model_for_hardware", return_value={"selected_model": "replay", "runtime_options": {}}))
            texts = [(EXAMPLES / f).read_text(encoding="utf-8") for f in ["step0_use_case_suitability.md", "step1_business_requirements.md", "step2_capability_selector.md", "step3_part1.md", "step3_part2.md"]]
            texts[1] = json.dumps({"requirements":[{"id":"BR-001","text":"Monitor the machining process.","rationale":"The supplied problem requests process monitoring.","source_ids":["PROBLEM-001"]}]})
            from dtafai.pipeline.dtc import parse_priorities_from_text
            texts[2] = json.dumps({"mappings":[{"capability_id":cid,"priority":priority,"requirement_ids":["BR-001"],"justification":"Replay mapping for regression testing.","confidence":"medium","evidence":["Regression fixture"]} for cid,priority in parse_priorities_from_text(texts[2]).items()]})
            stack.enter_context(patch("dtafai.core.services.chat_completions", side_effect=[texts[0],texts[3],texts[4]]))
            stack.enter_context(patch("dtafai.core.services.structured_json_chat", side_effect=[texts[1],texts[2]]))
            stack.enter_context(patch("dtafai.llm.client.ollama_native_chat", side_effect=self.structured))
            service = StageService(tmp)
            for key in ["suitability", "requirements", "capabilities", "analysis", "cpt"]:
                self.assertTrue(p.can_run(key), key)
                p.publish(key, service.execute(p, key), "replay", ai=True)
                p.approve(key)
            p.set_feasibility_method(method)
            if method == "dema":
                p.dema = inspect_dema(ROOT / "tests/fixtures/operate_cnc.xlsx", str(ROOT / "examples/dema/operate_cnc_mapping.json"))
            else:
                for cid, cap in prepare_checklist(p.outputs["capabilities"].payload["priorities"]).items():
                    p.checklist[cid] = {"complete": True, "questions": cap["prerequisites"], "have_indices": list(range(len(cap["prerequisites"])))}
            for key in ["feasibility", "fourr", "fours", "dtv", "guide"]:
                self.assertTrue(p.can_run(key), key)
                p.publish(key, service.execute(p, key), "replay", ai=True)
                p.approve(key)
            self.assertIn("Digital", p.outputs["guide"].payload["html"])
            self.assertEqual(method, p.outputs["feasibility"].payload["result"]["method"])
            if method == "dema":
                self.assertTrue(all(r["readiness_score"] is None for r in p.outputs["feasibility"].payload["result"]["results"]))
            target = materialize(p, Path(tmp) / "export")
            self.assertTrue((target / "fourr/4r_assessment_result.json").exists())
            self.assertTrue((target / "dtaf_digital_twin_build_guide.html").exists())
            # Retry of malformed output must raise; GUI may not publish heuristic fallback.
            with patch("dtafai.llm.client.ollama_native_chat", side_effect=ValueError("invalid JSON")):
                with patch("dtafai.llm.client.chat_completions", side_effect=ValueError("invalid JSON")), self.assertRaises(ValueError):
                    service.execute(p, "fours")

    def test_desktop_checklist_to_build_guide(self):
        self.run_replay("checklist")

    def test_desktop_dema_to_build_guide(self):
        self.run_replay("dema")

    def test_dema_invalid_snapshot_is_reviewable_and_not_runnable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            path.write_text("Wrong,Headers\na,b\n")
            snapshot = inspect_dema(path)
            self.assertFalse(snapshot["valid"])
            self.assertTrue(snapshot["dataset"]["issues"])

    def test_capability_edits_drive_files_and_downstream_prompts(self):
        p = populated()
        payload = normalize_dtc("capabilities", "User rationale", p, priorities={"DS.AI": "E", "UX.BV": "H"})
        self.assertIn("DS.AI [E]", payload["text"])
        self.assertEqual(payload["text"], payload["files"]["step2_capability_selector.md"])
        self.assertEqual(payload["priorities"], json.loads(payload["files"]["priorities.json"]))


if __name__ == "__main__":
    unittest.main()
