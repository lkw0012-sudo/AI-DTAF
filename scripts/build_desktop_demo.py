"""Rebuild the labelled desktop demo from the repository's published example."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dtafai.core.project import Project, save_project
from dtafai.core.services import normalize_dtc, collect_files, RESULT_FILES, SUMMARY_FILES, StageService, prepare_checklist
from dtafai.feasibility.checklist import ChecklistFeasibilityAssessment
from dtafai.reporting.feasibility import summary_markdown
from dtafai.config import FEASIBILITY_RESULT, FEASIBILITY_SUMMARY


def build():
    source = ROOT / "EXAMPLE" / "EXAMPLE OUTPUTS"
    project = Project(name="CNC manufacturing · Example assessment", demo=True)
    project.set_inputs("Manufacturing", "Develop a digital twin of a CNC manufacturing process to improve scheduling, machine performance and maintenance decisions using production, machine and quality data. This is a demonstration using archived example outputs.")
    for key, name in [("suitability", "step0_use_case_suitability.md"), ("requirements", "step1_business_requirements.md"), ("capabilities", "step2_capability_selector.md")]:
        payload = normalize_dtc(key, (source / name).read_text(encoding="utf-8"), project)
        project.publish(key, payload, "DEMO · archived sample", ai=True)
    parts = {sid: (source / ("step" + sid + ".md")).read_text(encoding="utf-8") for sid in ("3_part1", "3_part2")}
    project.publish("analysis", normalize_dtc("analysis", "\n\n---\n\n".join(parts.values()), project, parts=parts), "DEMO · archived sample", ai=True)
    gates = prepare_checklist(project.outputs["capabilities"].payload["priorities"])
    for cid, gate in gates.items():
        project.checklist[cid] = {"complete": True, "skipped": True, "responses": [0] * len(gate["prerequisites"]), "questions": gate["prerequisites"], "have_indices": []}
    checklist = next(source.glob("dtaf_addon_*"))
    payload = {key: json.loads((checklist / filename).read_text(encoding="utf-8")) for key, filename in
               [("recommended", "recommended.json"), ("screen_results", "screen_results.json"), ("gates", "gating_questions.json"), ("answers", "user_answers.json")]}
    result = ChecklistFeasibilityAssessment(payload).assess()
    md = summary_markdown(result)
    project.publish("feasibility", {"result": result.to_dict(), "text": md, "files": {"feasibility/" + FEASIBILITY_RESULT: json.dumps(result.to_dict(), indent=2), "feasibility/" + FEASIBILITY_SUMMARY: md}}, "DEMO · archived checklist")
    for key, pattern in [("fourr", "fourr_assessment_*"), ("fours", "fours_assessment_*"), ("dtv", "dtv_assessment_*")]:
        directory = next(source.glob(pattern))
        files = collect_files(directory, key + "/")
        project.publish(key, {"text": files[key + "/" + SUMMARY_FILES[key]], "result": json.loads(files[key + "/" + RESULT_FILES[key]]), "files": files}, "DEMO · archived sample", ai=True)
    service = StageService(ROOT / "tmp" / "gui" / "demo-build")
    project.publish("cpt", service.execute(project, "cpt"), "DEMO · rendered shared catalog")
    project.publish("guide", service.execute(project, "guide"), "DEMO · compiled archived outputs")
    save_project(project, ROOT / "dtafai" / "data" / "desktop_demo.json")
    print("Wrote labelled desktop demo")


if __name__ == "__main__":
    build()
