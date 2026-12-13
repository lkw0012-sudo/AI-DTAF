"""Single branch point; both feasibility providers publish the same result."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from dtafai.config import CAPABILITY_FEASIBILITY_RESULT
from dtafai.dema.capability_mapper import load_mapping, map_capabilities, local_proposer
from dtafai.dema.importer import import_dema
from dtafai.reporting.feasibility import write_assessment
from dtafai.utils.files import read_json, write_text, append_jsonl
from .checklist import ChecklistFeasibilityAssessment, run_capability_feasibility_checklist
from .dema import DEMAFeasibilityAssessment, load_rules


def run_feasibility(*, method: str, dema_file: str = "", dema_mapping: str = "", dema_sheet: str = "", dema_strict: bool = False,
                    dema_rules: str = "", dema_suggest_mappings: bool = False, **checklist_args) -> Path:
    if method == "checklist":
        outdir = run_capability_feasibility_checklist(**checklist_args)
        assessment = ChecklistFeasibilityAssessment(read_json(outdir / CAPABILITY_FEASIBILITY_RESULT)).assess()
    elif method == "dema":
        dataset = import_dema(dema_file, sheet=dema_sheet or None, strict=dema_strict)
        proposer = local_proposer(**{key: checklist_args[key] for key in ("base_url", "model", "timeout", "retries")}) if dema_suggest_mappings else None
        mappings = map_capabilities(dataset, load_mapping(dema_mapping or None), proposer=proposer)
        assessment = DEMAFeasibilityAssessment(dataset, mappings, checklist_args["priorities"], load_rules(dema_rules or None)).assess()
        outdir = checklist_args["dtc_outdir"] / f"dema_feasibility_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        outdir.mkdir(parents=True, exist_ok=True)
        write_text(outdir / "dema_source_records.json", json.dumps(dataset.to_dict(), indent=2, ensure_ascii=False, default=str))
    else:
        raise ValueError(f"Unknown feasibility method: {method}")
    write_assessment(outdir, assessment)
    append_jsonl(checklist_args["log_path"], {"step": "capability_feasibility", "assessment_method": method,
        "time_utc": datetime.now(timezone.utc).isoformat(), "output_path": str(outdir),
        "capability_count": len(assessment.results), "source_sha256": assessment.metadata.get("sha256")})
    return outdir
