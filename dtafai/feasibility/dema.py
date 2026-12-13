"""Explicit DTAFAI interpretation of DEMA evidence; no literature-derived score."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from dtafai.config import DATA_DIR
from dtafai.dema.analyzer import analyze, record_metrics
from dtafai.dema.capability_mapper import ActivityMapping
from dtafai.dema.schema import DEMADataset
from dtafai.models.capabilities import CAP_NAME
from .base import CapabilityFeasibilityResult, FeasibilityAssessment


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    rules = json.loads(Path(path or DATA_DIR / "dema_evidence_rules.json").read_text(encoding="utf-8-sig"))
    if not isinstance(rules, dict) or rules.get("version") != 1 or not isinstance(rules.get("minimum_records"), int) or isinstance(rules["minimum_records"], bool) or rules["minimum_records"] < 1:
        raise ValueError("Evidence rules need version 1 and a positive integer minimum_records")
    allowed = {"data_element", "data_vessel", "data_format", "storage_location", "actors", "functional_activity"}
    if not isinstance(rules.get("required_fields"), list) or any(not isinstance(field, str) or field not in allowed for field in rules["required_fields"]):
        raise ValueError(f"required_fields must be a list selected from {sorted(allowed)}")
    return rules


class DEMAFeasibilityAssessment:
    def __init__(self, dataset: DEMADataset, mappings: list[ActivityMapping], priorities: dict[str, str], rules: dict[str, Any] | None = None):
        self.dataset, self.mappings, self.priorities = dataset, mappings, priorities
        self.rules = rules if rules is not None else load_rules()

    def assess(self) -> FeasibilityAssessment:
        if not self.dataset.valid:
            raise ValueError("Cannot assess an invalid DEMA dataset")
        results = []
        for cid, priority in self.priorities.items():
            if priority != "E":
                continue
            if cid not in CAP_NAME:
                raise ValueError(f"Unknown essential capability {cid}")
            mappings = [m for m in self.mappings if m.accepted and cid in m.capability_ids]
            references = {ref for m in mappings for ref in m.source_references}
            records = [r for r in self.dataset.records if r.reference in references]
            issues = [i for i in self.dataset.issues if i.severity != "info" and (i.row is None or any(r.row == i.row and r.sheet == i.sheet for r in records))]
            complete = len(records) >= self.rules["minimum_records"] and all(all(getattr(r, f) for f in self.rules["required_fields"]) and r.manual_handling != "Unknown" for r in records) and not issues
            if not records:
                status, rule = "Insufficient Evidence", "no_accepted_activity_evidence"
                reason = "No accepted activity mapping with supporting DEMA records covers this essential capability. Feasibility is unknown."
            elif complete:
                status, rule = "Supported Evidence", "complete_mapped_flow_evidence"
                reason = "Mapped data-flow evidence is sufficiently documented under the configured DTAFAI evidence rules. Capability-specific performance, access, governance and implementation prerequisites remain unverified; feasibility is unknown."
            else:
                status, rule = "Partial Evidence", "partial_mapped_flow_evidence"
                reason = "Mapped records provide relevant data-flow evidence, with incomplete fields or data-quality warnings. They do not establish all capability prerequisites; feasibility is unknown."
            facts = [{"instance_id": r.instance_id, "functional_activity": r.functional_activity,
                      "fields": {f: getattr(r, f) for f in ("data_element", "data_element_id", "data_vessel", "data_format", "storage_location", "manual_handling", "raw_manual_handling", "actors", "raw_link_expression", "linked_instance_ids", "iterative_criteria", "new_data_element")},
                      "source_reference": r.reference} for r in records]
            results.append(CapabilityFeasibilityResult(cid, CAP_NAME[cid], "dema", status, priority,
                rationale=reason, warnings=tuple(str(i) for i in issues), source_references=tuple(r.reference for r in records),
                evidence={"source_facts": facts, "derived_metrics": record_metrics(records),
                          "dtafai_interpretation": {"rule_id": rule, "rules": self.rules, "explanation": reason},
                          "activity_mappings": [asdict(m) for m in mappings], "llm_interpretation": [asdict(m) for m in self.mappings if not m.accepted and cid in m.capability_ids]}))
        return FeasibilityAssessment("dema", results, {"source_file": self.dataset.source_file, "sha256": self.dataset.sha256,
            "validation_status": "valid_with_warnings" if any(i.severity == "warning" for i in self.dataset.issues) else "valid",
            "issues": [asdict(i) for i in self.dataset.issues], "metrics": analyze(self.dataset),
            "mappings": [asdict(m) for m in self.mappings], "rules": self.rules,
            "interpretation_limit": "DEMA evidence coverage does not certify capability feasibility. No DEMA readiness or maturity equation is used."})
