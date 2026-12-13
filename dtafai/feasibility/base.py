"""The common feasibility contract consumed by every downstream DTAF stage."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class CapabilityFeasibilityResult:
    capability_id: str
    capability_name: str
    assessment_method: str
    status: str
    priority: str = "E"
    feasible_now: bool | None = None
    readiness_score: float | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    confidence: float | None = None
    warnings: tuple[str, ...] = ()
    source_references: tuple[str, ...] = ()

    def downstream_row(self) -> dict[str, Any]:
        """Keep existing stage field names, preserving unknown rather than scoring it."""
        return {**asdict(self), "cap_id": self.capability_id, "cap_name": self.capability_name}


@dataclass
class FeasibilityAssessment:
    method: str
    results: list[CapabilityFeasibilityResult]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, **asdict(self)}


class FeasibilityProvider(Protocol):
    def assess(self) -> FeasibilityAssessment: ...
