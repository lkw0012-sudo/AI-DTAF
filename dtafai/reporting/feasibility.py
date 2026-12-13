"""Concise method-specific summaries and a complete machine-readable audit trail."""
from __future__ import annotations

import json
from pathlib import Path
from dtafai.config import FEASIBILITY_RESULT, FEASIBILITY_SUMMARY
from dtafai.feasibility.base import FeasibilityAssessment
from dtafai.utils.files import write_text


def summary_markdown(assessment: FeasibilityAssessment) -> str:
    def safe(value) -> str:
        return str(value).replace("|", " / ").replace("\n", " ")
    label = "Data Element Mapping and Analysis (DEMA)" if assessment.method == "dema" else "Capability Feasibility Checklist"
    lines = ["# Capability Feasibility Assessment", "", f"Capability Feasibility Assessment Method: **{label}**", ""]
    metadata = assessment.metadata
    if assessment.method == "dema":
        metrics = metadata["metrics"]
        lines += [f"Imported file: {safe(metadata['source_file'])}", f"Source SHA-256: `{metadata['sha256']}`", f"Validation status: {metadata['validation_status']}", "",
                  f"{metrics['instance_count']} instances; {metrics['unique_data_elements']} distinct data-element identifiers/names; {len(metrics['functional_activity'])} activities; {len(metrics['data_vessel'])} vessels; {len(metrics['storage_location'])} storage locations; {metrics['transitions']} valid dependency edges.",
                  f"Handling distribution: {safe(metrics['handling_distribution'])}.", f"Functional areas: {safe(', '.join(metrics['functional_area']))}.",
                  "", "## DEMA activity mappings", "", "| Activity | Capabilities | Basis | Records |", "|---|---|---|---|"]
        for mapping in metadata["mappings"][:30]:
            lines.append(f"| {safe(mapping['functional_activity'])} | {', '.join(mapping['capability_ids']) or 'Unmapped'} | {mapping['origin']}; {'accepted' if mapping['accepted'] else 'not accepted'} | {len(mapping['record_ids'])} |")
        if len(metadata['mappings']) > 30:
            lines.append("Additional mappings are in the evidence JSON.")
        lines += ["", "## Interpretation limits", "", metadata['interpretation_limit'],
                  "Supported Evidence describes documented flows. Partial Evidence describes relevant but incomplete flows. Insufficient Evidence means no accepted mapping with source records can evaluate the capability. All three leave readiness unknown; none is treated as a passed checklist gate.",
                  "Source facts, derived metrics, DTAFAI rule IDs, mapping rationales, and local-model proposals are labelled separately in the evidence JSON."]
        lines += ["", "## Data quality and observations", ""]
        issues = [i for i in metadata['issues'] if i['severity'] != 'info']
        lines += [f"- {safe(i['sheet'])}!row {i['row']}: {safe(i['message'])}" for i in issues[:25]] or ["- No data-quality warnings."]
        if len(issues) > 25:
            lines.append(f"- {len(issues) - 25} additional warnings are in the evidence JSON.")
        lines += [f"- {observation}" for observation in metrics['observations']]
        lines += [f"- {len(metrics['dangling_flows'])} dangling references; {len(metrics['isolated_instances'])} isolated instances; {len(metrics['connected_components'])} undirected flow components.",
                  f"- {len(metrics['repeated_data_elements'])} repeated elements; {len(metrics['repeated_data_vessels'])} repeated vessels; {len(metrics['storage_locations_per_element'])} elements appear at multiple storage locations.",
                  "- Dependency edges count potential predecessors; AND/OR/LIST expressions are preserved in the source appendix. They are not executed-transfer counts."]
        for activity, counts in list(metrics['activity_metrics'].items())[:20]:
            lines.append(f"- {safe(activity)}: {counts['instance_count']} records; handling {safe(counts['handling_distribution'])}.")
    lines += ["", "## Capability conclusions", "", "| Capability | Status | Readiness | Source evidence |", "|---|---|---|---|"]
    for result in assessment.results:
        refs = "; ".join(result.source_references[:3])
        if len(result.source_references) > 3:
            refs += f"; +{len(result.source_references) - 3} references in JSON"
        lines.append(f"| {result.capability_id} — {safe(result.capability_name)} | {result.status} | {result.readiness_score if result.readiness_score is not None else 'Unknown'} | {safe(refs) or 'None'} |")
    lines += ["", f"Detailed evidence and reasoning: [{FEASIBILITY_RESULT}]({FEASIBILITY_RESULT})."]
    if assessment.method == "dema":
        lines += ["Raw normalized source records, link expressions, and validation diagnostics: [dema_source_records.json](dema_source_records.json)."]
    return "\n".join(lines) + "\n"


def write_assessment(outdir: Path, assessment: FeasibilityAssessment) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    write_text(outdir / FEASIBILITY_RESULT, json.dumps(assessment.to_dict(), indent=2, ensure_ascii=False, default=str))
    write_text(outdir / FEASIBILITY_SUMMARY, summary_markdown(assessment))
