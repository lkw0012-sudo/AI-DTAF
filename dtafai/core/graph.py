"""Single dependency definition for execution, invalidation and canvas arrows.

Edges are the transitive reduction of actual input dependencies. A stage can
consume any ancestor (for example 4S also reads requirements and feasibility).
"""
from dataclasses import dataclass
from graphlib import TopologicalSorter


@dataclass(frozen=True)
class Stage:
    id: str
    title: str
    group: str
    purpose: str
    dependencies: tuple[str, ...]
    position: tuple[int, int]


STAGES = {s.id: s for s in [
    Stage("inputs", "Starting input", "ASSESSMENT", "Define the sector and the digital twin problem to solve.", (), (20, 40)),
    Stage("suitability", "Use case suitability", "DTC · 01", "Digital Twin Consortium capability analysis: identify the use case context.", ("inputs",), (20, 210)),
    Stage("requirements", "Business requirements", "DTC · 02", "Define the business needs and measurable outcomes for the twin.", ("suitability",), (310, 210)),
    Stage("capabilities", "Capability selection", "DTC · 03", "Map requirements to the shared DTC capability catalog: Essential, High Value and Future.", ("requirements",), (600, 210)),
    Stage("analysis", "Capability deep dives", "DTC · 04", "Analyze implementation requirements for the selected capabilities.", ("capabilities",), (600, 390)),
    Stage("cpt", "Capability periodic table", "DTC · 05", "Render the existing capability periodic table from reviewed selections.", ("capabilities",), (890, 210)),
    Stage("feasibility", "Capability feasibility", "EVIDENCE", "Use a readiness checklist or Data Element Mapping and Analysis (DEMA) as alternative evidence methods.", ("capabilities",), (310, 390)),
    Stage("fourr", "4R · What we build", "TWIN DEFINITION", "Representation, Replication, Reality and Relational: define the build target and implementation actions.", ("analysis", "feasibility"), (310, 580)),
    Stage("fours", "4S · Simulation", "SIMULATION", "Classify simulation needs and map them to the selected 4R build target.", ("fourr",), (600, 580)),
    Stage("dtv", "DTV · Verification & trust", "ASSURANCE", "Digital Twin V: derive requirements, verification, validation and trust guidance.", ("fours",), (890, 580)),
    Stage("guide", "Digital twin build guide", "DELIVERABLE", "Compile the existing DTAFAI engineering report and all supporting artifacts.", ("dtv", "cpt"), (890, 780)),
]}
ORDER = tuple(TopologicalSorter({k: s.dependencies for k, s in STAGES.items()}).static_order())


def ancestors(key: str) -> set[str]:
    result = set(STAGES[key].dependencies)
    for dependency in STAGES[key].dependencies:
        result.update(ancestors(dependency))
    return result


def descendants(key: str) -> set[str]:
    return {candidate for candidate in STAGES if key in ancestors(candidate)}
