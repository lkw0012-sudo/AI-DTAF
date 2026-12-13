"""Presentation and navigation for the actual DTAFAI workflow."""
from dataclasses import dataclass
from .project import Status


@dataclass(frozen=True)
class Framework:
    id: str
    title: str
    stages: tuple
    position: tuple
    size: tuple
    color: str
    lines: tuple
    number: str = ""


FRAMEWORKS = {f.id: f for f in (
    Framework("inputs", "Define the use case", ("inputs",), (40,80), (260,165), "#6b9158",
              ("Enter your sector and problem.", "Describe the asset, decisions", "and intended outcomes."), "1"),
    Framework("dtc", "DTC capability analysis", ("suitability","requirements","capabilities","analysis","cpt"),
              (340,80), (620,250), "#4077b4", (), "2"),
    Framework("feasibility", "Capability feasibility", ("feasibility",), (340,380), (620,165), "#b66577",
              ("Select one evidence pathway.",), "3"),
    Framework("fourr", "4R", ("fourr",), (40,650), (285,165), "#b47a28",
              ("Recommend a DT build target.", "Define actions and readiness gaps."), "4"),
    Framework("simulation", "Simulation required?", ("fours",), (375,650), (250,165), "#5b728c",
              ("Assess the need with 4S.", "Decision: not assessed"), "5"),
    Framework("fours", "4S simulation plan", ("fours",), (675,650), (285,165), "#71778a",
              ("If Yes / Partial: define the scope.",)),
    Framework("dtv", "DTV verification & validation", ("dtv",), (375,910), (285,145), "#a48a24",
              ("Map build actions to V&V needs.", "Define evidence and trust checks."), "6"),
    Framework("guide", "Digital twin build guide", ("guide",), (710,910), (250,145), "#b47a28",
              ("Compile the reviewed outputs.", "Preview and export your guide."), "7"),
)}
# The decision and its simulation plan share the existing 4S assessment.
STAGE_FRAMEWORK = {s:f.id for f in FRAMEWORKS.values() if f.id != "simulation" for s in f.stages}
PATHWAY_ORDER = ("inputs","suitability","requirements","capabilities","analysis","cpt",
                 "feasibility","fourr","fours","dtv","guide")
DTC_LABELS = {
    "suitability": "2.1  Use case suitability",
    "requirements": "2.2  Business requirements",
    "capabilities": "2.3  Select capabilities",
    "analysis": "2.4  Capability deep dives",
    "cpt": "2.5  View capability table",
}


def framework_status(project, key):
    states = [project.status(s) for s in FRAMEWORKS[key].stages]
    for status in (Status.RUNNING,Status.ERROR,Status.STALE):
        if status in states:
            return status
    if all(s == Status.COMPLETE for s in states):
        return Status.COMPLETE
    if Status.NEEDS_REVIEW in states:
        return Status.NEEDS_REVIEW
    if Status.READY in states:
        return Status.READY
    return Status.NOT_READY


def simulation_decision(project):
    """Only a current, approved assessment activates a route."""
    if project.status("fours") != Status.COMPLETE:
        return None
    value = project.outputs["fours"].payload.get("result", {}).get("simulation_required")
    return value if value in {"Yes","No","Partial"} else None


def next_step(project):
    """Suggest navigation without running, editing or approving anything."""
    from .graph import STAGES
    for key in PATHWAY_ORDER:
        state = project.status(key)
        if state == Status.COMPLETE:
            continue
        title = STAGES[key].title
        if key == "inputs":
            return key, "Define your use case", "Choose Enter inputs to add the sector and problem statement."
        if state == Status.RUNNING:
            return key, title + " is running", "You can inspect previous outputs while the assessment runs."
        if state == Status.NEEDS_REVIEW:
            return key, "Review " + title, "Inspect the generated output, then choose Approve to continue."
        issues = project.prerequisites(key)
        if issues:
            first = issues[0]
            if first["stage"] == "feasibility":
                return "feasibility", "Provide feasibility evidence", "Choose Checklist or Import DEMA, then assess feasibility."
            return first["stage"], "Resolve a prerequisite", first["message"]
        return key, ("Retry " if state == Status.ERROR else "Run ") + title, "Select this step and use the highlighted action in the inspector."
    return "guide", "Your build guide is ready", "Choose Preview or Export to use the reviewed guide."
