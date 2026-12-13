"""pipeline / fours responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import re
from dtafai.config import FOURS_DIR_PREFIX
from dtafai.feasibility.inputs import load_dtaf_4r_inputs
from dtafai.llm.client import repair_json_response_with_ollama, structured_json_chat
from dtafai.models.frameworks import get_4s_levels_in_order
from dtafai.models.llm_schemas import FOURS_CLASSIFICATION_SCHEMA
from dtafai.pipeline.dtv import get_current_4r_target_level_for_dtv
from dtafai.pipeline.fourr_planning import extract_fourr_action_titles, infer_related_4s_level
from dtafai.pipeline.stage_inputs import compact_priorities_for_4s, load_4r_inputs_for_4s
from dtafai.reporting.stage_summaries import fours_result_to_markdown
from dtafai.utils.evidence import build_use_case_example, coerce_preferred_text, sanitize_domain_text
from dtafai.utils.files import append_jsonl, compact_dtc_outputs_for_prompt, ensure_dir, read_json, write_text

def fours_postprocess_result(result: Dict[str, Any], fourr_result: Dict[str, Any], sector: str, problem_statement: str) -> Dict[str, Any]:
    result = dict(result or {})
    current_4r_target = get_current_4r_target_level_for_dtv(fourr_result)
    level_name_map = {"S1": "Modeling", "S2": "Analyzing", "S3": "Predicting", "S4": "Prescribing"}

    # Force 4S to stay aligned with the recommended 4R target.
    if current_4r_target == "R1":
        result["recommended_4s_level"] = "S1"
        result["recommended_4s_name"] = level_name_map["S1"]
        result["why_s2_is_the_current_target"] = result.get("why_s2_is_the_current_target", "") or "S2 is near-term next work once the use case has an initial model structure, explicit comparison cases, and enough recorded behavior to support analysis."
        result["why_s3_is_future_work"] = result.get("why_s3_is_future_work", "") or "Predictive simulation is future work until the build moves beyond representation into a validated replication boundary."
        result["why_s4_is_future_work"] = result.get("why_s4_is_future_work", "") or "Prescriptive simulation is future work until prediction targets, decision rules, and objective functions are explicitly defined."
        result["current_feasible_simulation_target_vs_future_simulation_vision"] = (
            "The recommended 4R target is R1, so the current feasible simulation target is S1 Modeling. "
            "Near-term work can prepare for S2 Analyzing by defining a model structure, inputs, outputs, and comparison cases, but the current boundary should not be presented as analysis unless R2 replication evidence is in place."
        )
    elif current_4r_target == "R2":
        # Keep the classification at or below S2.
        if str(result.get("recommended_4s_level", "")).strip().upper() not in {"S1", "S2"}:
            result["recommended_4s_level"] = "S2"
            result["recommended_4s_name"] = level_name_map["S2"]
        result["current_feasible_simulation_target_vs_future_simulation_vision"] = (
            "The recommended 4R target is R2, so the current feasible simulation target should focus on S1 Modeling and S2 Analyzing. "
            "The model can represent the system structure and compare recorded or live behavior against virtual behavior, but predictive or prescriptive simulation should remain future work unless higher-level evidence is explicitly defined."
        )
    elif current_4r_target == "R3":
        if str(result.get("recommended_4s_level", "")).strip().upper() not in {"S1", "S2", "S3"}:
            result["recommended_4s_level"] = "S3"
            result["recommended_4s_name"] = level_name_map["S3"]
    elif current_4r_target == "R4":
        if str(result.get("recommended_4s_level", "")).strip().upper() not in {"S1", "S2", "S3", "S4"}:
            result["recommended_4s_level"] = "S4"
            result["recommended_4s_name"] = level_name_map["S4"]

    for key in [
        'section1_4r_context_summary','reason','why_s1_is_included','why_s2_is_the_current_target',
        'why_s3_is_future_work','why_s4_is_future_work','current_feasible_simulation_target_vs_future_simulation_vision'
    ]:
        result[key] = sanitize_domain_text(result.get(key, ''), sector, problem_statement)
    rows = []
    for row in result.get('interpretation_table', []):
        if not isinstance(row, dict):
            continue
        row = dict(row)
        row['use_case_specific_interpretation'] = sanitize_domain_text(row.get('use_case_specific_interpretation', ''), sector, problem_statement, row.get('level_id',''))
        row['required_data_or_model_evidence'] = sanitize_domain_text(row.get('required_data_or_model_evidence', ''), sector, problem_statement)
        row['notes_or_gaps'] = sanitize_domain_text(row.get('notes_or_gaps', ''), sector, problem_statement)
        if not row['use_case_specific_interpretation']:
            row['use_case_specific_interpretation'] = build_use_case_example(sector, problem_statement, row.get('level_name', row.get('level_id','')))
        # Enforce row needed labels to stay aligned with current 4R target.
        lid = str(row.get('level_id', '')).strip().upper()
        if current_4r_target == "R1":
            row['needed'] = 'Yes' if lid == 'S1' else 'Future'
        elif current_4r_target == "R2":
            row['needed'] = 'Yes' if lid in {'S1','S2'} else 'Future'
        rows.append(row)
    result['interpretation_table'] = rows
    links = []
    seen = set()
    for row in result.get('connection_to_4r_action_items', []):
        if not isinstance(row, dict):
            continue
        row = dict(row)
        row['existing_4r_action_item'] = sanitize_domain_text(row.get('existing_4r_action_item', ''), sector, problem_statement)
        row['how_4s_modifies_or_clarifies_the_action_item'] = sanitize_domain_text(row.get('how_4s_modifies_or_clarifies_the_action_item', ''), sector, problem_statement)
        row['use_case_specific_example'] = sanitize_domain_text(row.get('use_case_specific_example', ''), sector, problem_statement, row.get('existing_4r_action_item',''))
        if current_4r_target == "R1":
            row['related_4s_level'] = 'S1'
            if 'near-term next' not in row['how_4s_modifies_or_clarifies_the_action_item'].lower():
                row['how_4s_modifies_or_clarifies_the_action_item'] = 'Keep this action item at S1 modeling for the current boundary. Use it to define the system representation, inputs, outputs, and comparison cases that would later support S2 analysis.'
        key = row['existing_4r_action_item']
        if key and key not in seen:
            seen.add(key)
            links.append(row)
    action_titles = extract_fourr_action_titles(fourr_result)
    target_min = min(5, max(4, len(action_titles))) if action_titles else 0
    for title in action_titles:
        if len(links) >= target_min:
            break
        if title in seen:
            continue
        lvl = infer_related_4s_level(title)
        if current_4r_target == "R1" and lvl not in {"S1"}:
            lvl = "S1"
        elif current_4r_target == "R2" and lvl not in {"S1","S2"}:
            lvl = "S2"
        clarify = 'Use simulation to structure the system representation needed by this action item. At the current boundary this is S1 work, with S2 analysis prepared as near-term next work once comparison cases are defined.' if current_4r_target == "R1" else 'Use simulation to represent and analyze the current system behavior needed by this action item, without expanding into future predictive or prescriptive logic unless that higher level is explicitly supported.'
        links.append({
            'existing_4r_action_item': title,
            'related_4s_level': lvl,
            'how_4s_modifies_or_clarifies_the_action_item': clarify,
            'use_case_specific_example': build_use_case_example(sector, problem_statement, title),
        })
        seen.add(title)
    result['connection_to_4r_action_items'] = links
    result['implementation_guidance'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('implementation_guidance', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['gaps_before_advancing_to_higher_4s_levels'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('gaps_before_advancing_to_higher_4s_levels', []) if sanitize_domain_text(x, sector, problem_statement)]
    return result


def load_4s_kb(path: Path) -> Dict[str, Any]:
    obj = read_json(path)
    if not isinstance(obj, dict):
        raise ValueError("4S knowledge base JSON must be an object at the top level")
    if "levels" not in obj or not isinstance(obj["levels"], list) or not obj["levels"]:
        raise ValueError("4S knowledge base JSON must contain a non-empty 'levels' list")
    return obj


def compact_4s_kb_for_prompt(kb: Dict[str, Any]) -> Dict[str, Any]:
    levels_out = []
    for lvl in get_4s_levels_in_order(kb):
        steps_out = []
        for step in lvl.get("how_to_achieve_level", []):
            if not isinstance(step, dict):
                continue
            substeps = []
            for sub in step.get("sub_steps", []):
                if not isinstance(sub, dict):
                    continue
                substeps.append({
                    "sub_step_number": str(sub.get("sub_step_number", "")).strip(),
                    "sub_step_text": str(sub.get("sub_step_text", "")).strip(),
                    "example": str(sub.get("example", "")).strip(),
                })
            steps_out.append({
                "step_number": str(step.get("step_number", "")).strip(),
                "step_title": str(step.get("step_title", "")).strip(),
                "sub_steps": substeps,
            })
        levels_out.append({
            "level_id": str(lvl.get("level_id", "")).strip(),
            "level_name": str(lvl.get("level_name", "")).strip(),
            "level_summary": str(lvl.get("level_summary", "")).strip(),
            "key_check": str(lvl.get("key_check", "")).strip(),
            "how_to_achieve_level": steps_out,
        })
    return {
        "framework_name": kb.get("framework_name", "4S Framework"),
        "framework_description": kb.get("framework_description", ""),
        "distinction_from_digital_twin": kb.get("distinction_from_digital_twin", ""),
        "levels": levels_out,
    }


def build_4s_evidence_bundle(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_inputs: Dict[str, Any],
    fourr_inputs: Dict[str, Any],
    extra_evidence: str,
) -> str:
    fourr_result = fourr_inputs.get("result", {}) if isinstance(fourr_inputs, dict) else {}
    selected_caps = compact_priorities_for_4s(priorities)
    feasible_caps = dtaf_inputs.get("feasible_capabilities", []) if isinstance(dtaf_inputs, dict) else []

    parts = []
    parts.append("You are improving a generated 4S Simulation Classification output for a digital twin use case inside a larger Digital Twin Analytical Framework workflow.")
    parts.append("Treat 4S as a simulation classification and interpretation layer after 4R. Do not redo 4R and do not restart the digital twin workflow.")
    parts.append("")
    parts.append("Original use case description:")
    parts.append(f"Sector: {sector}")
    parts.append(problem_statement.strip())
    parts.append("")

    parts.append("Existing 4R classification:")
    if fourr_result:
        parts.append(json.dumps({
            "current_supported_target_level": fourr_result.get("current_supported_target_level"),
            "current_supported_target_name": fourr_result.get("current_supported_target_name"),
            "near_term_next_target_level": fourr_result.get("near_term_next_target_level"),
            "near_term_next_target_name": fourr_result.get("near_term_next_target_name"),
            "recommended_target_level": fourr_result.get("recommended_target_level"),
            "recommended_target_name": fourr_result.get("recommended_target_name"),
            "highest_supported_target_level": fourr_result.get("highest_supported_target_level"),
            "target_support_status": fourr_result.get("target_support_status"),
            "target_confidence": fourr_result.get("target_confidence"),
            "planning_summary": fourr_result.get("planning_summary", ""),
            "desired_future_vision_vs_current_feasible_target": fourr_result.get("desired_future_vision_vs_current_feasible_target", ""),
            "criteria_supported_for_target": fourr_result.get("criteria_supported_for_target", []),
            "gaps_to_reach_target": fourr_result.get("gaps_to_reach_target", []),
            "action_items_to_reach_target": fourr_result.get("action_items_to_reach_target", []),
            "tailored_action_items": fourr_result.get("tailored_action_items", []),
        }, indent=2))
    else:
        parts.append("No 4R result JSON was found. If no 4R result is available, do not redo 4R. Instead note that 4S depends on an existing 4R result.")
    parts.append("")

    parts.append("Selected digital twin capabilities:")
    parts.append(json.dumps({
        "selected_capabilities_from_step2": selected_caps,
        "feasible_capabilities_from_dtaf": feasible_caps,
    }, indent=2))
    parts.append("")

    parts.append("Current 4R action items:")
    if fourr_result.get("tailored_action_items"):
        parts.append(json.dumps(fourr_result.get("tailored_action_items", []), indent=2))
    elif fourr_result.get("action_items_to_reach_target"):
        parts.append(json.dumps(fourr_result.get("action_items_to_reach_target", []), indent=2))
    else:
        parts.append("[]")
    parts.append("")

    parts.append("Available data and system context:")
    parts.append("Compact DTC output summaries:")
    parts.append(json.dumps(compact_dtc_outputs_for_prompt(outputs), indent=2))
    if dtaf_inputs.get("summary_text"):
        parts.append("")
        parts.append("Capability feasibility assessment summary:\n" + str(dtaf_inputs.get("summary_text", ""))[:4000])
    if fourr_inputs.get("summary_text"):
        parts.append("")
        parts.append("4R summary:\n" + str(fourr_inputs.get("summary_text", ""))[:5000])
    if extra_evidence:
        parts.append("")
        parts.append("Additional user-provided 4S evidence:\n" + extra_evidence[:8000])

    parts.append("")
    parts.append("Important revision rules:")
    parts.append("- Do not redo the 4R classification.")
    parts.append("- Do not create a full simulation build plan.")
    parts.append("- Treat 4S as a classification and interpretation layer.")
    parts.append("- Use the recommended 4R target from the 4R result as the current simulation boundary. If the recommended 4R target is R1, keep 4S at S1. If it is R2, keep the current 4S target at S1 or S2 unless the evidence clearly supports more.")
    parts.append("- Do not describe S2 using prediction or prescription language.")
    parts.append("- If the use case mentions prediction, optimization, automation, or decision-making, explain that these are future S3 or S4 goals unless the current evidence supports them.")
    parts.append("- Complete the interpretation for S1, S2, S3, and S4. Do not leave S3 or S4 blank.")
    parts.append("- Mark S3 and S4 as Future or Not currently supported when evidence is insufficient.")
    parts.append("- Use domain-specific simulation examples drawn directly from the provided use case, system description, data sources, states, constraints, and decisions. Do not import examples from unrelated sectors.")
    parts.append("- Keep the output aligned with the existing 4R classification and action items.")
    return "\n".join(parts).strip()


def fours_safe_json_extract(s: str) -> Dict[str, Any]:
    s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, flags=re.S)
    if not m:
        raise ValueError("Model did not return JSON for the 4S assessment")
    return json.loads(m.group(0))


def fours_generate_classification_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    kb: Dict[str, Any],
    evidence_bundle: str,
    raw_outdir: Optional[Path] = None,
    stage_name: str = "4s_classification",
) -> Dict[str, Any]:
    kb_compact = compact_4s_kb_for_prompt(kb)
    messages = [
        {
            "role": "system",
            "content": (
                "Return ONLY JSON. You are improving a generated 4S Simulation Classification output after an existing 4R assessment in a larger Digital Twin Analytical Framework workflow. "
                "Do not redo 4R. Treat 4S as a simulation classification and interpretation layer that explains what simulation capability is needed to support the existing 4R target. "
                "Do not create a full simulation build plan. Do not automatically assign the highest 4S level. Keep the answer tightly aligned to the use case, the 4R result, and the selected capabilities."
            ),
        },
        {
            "role": "user",
            "content": (
                "Revise the 4S output so it is clearer, more internally consistent, and better aligned with the existing 4R classification. Keep the recommendation grounded in the evidence.\n\n"
                "Return JSON with EXACTLY these top-level keys:\n"
                "{\n"
                '  "section1_4r_context_summary": "...",\n'
                '  "recommended_4s_level": "S1|S2|S3|S4",\n'
                '  "recommended_4s_name": "...",\n'
                '  "simulation_required": "Yes|No|Partial",\n'
                '  "reason": "...",\n'
                '  "why_s1_is_included": "...",\n'
                '  "why_s2_is_the_current_target": "...",\n'
                '  "why_s3_is_future_work": "...",\n'
                '  "why_s4_is_future_work": "...",\n'
                '  "current_feasible_simulation_target_vs_future_simulation_vision": "...",\n'
                '  "interpretation_table": [\n'
                '    {\n'
                '      "level_id": "S1",\n'
                '      "level_name": "Modeling",\n'
                '      "needed": "Yes|No|Partial|Future|Not currently supported",\n'
                '      "use_case_specific_interpretation": "...",\n'
                '      "required_data_or_model_evidence": "...",\n'
                '      "notes_or_gaps": "..."\n'
                '    }\n'
                '  ],\n'
                '  "connection_to_4r_action_items": [\n'
                '    {\n'
                '      "existing_4r_action_item": "...",\n'
                '      "related_4s_level": "S1|S2|S3|S4",\n'
                '      "how_4s_modifies_or_clarifies_the_action_item": "...",\n'
                '      "use_case_specific_example": "..."\n'
                '    }\n'
                '  ],\n'
                '  "implementation_guidance": ["..."],\n'
                '  "gaps_before_advancing_to_higher_4s_levels": ["..."]\n'
                "}\n\n"
                "Requirements:\n"
                "- Keep Section 1 as a short 4R context summary.\n"
                "- In Section 2, explain why the recommended 4S level is the current feasible level.\n"
                "- Explain that S1 is included because the system must first be modeled before it can be analyzed.\n"
                "- Do not describe S2 using prediction or prescription language. S2 is for comparison, diagnostics, performance evaluation, sensitivity analysis, or validation against current or recorded system behavior.\n"
                "- If the use case mentions prediction, optimization, automation, or decision-making, explain that these are future S3 or S4 goals unless the current evidence supports them.\n"
                "- Complete the interpretation table for S1, S2, S3, and S4. Do not leave S3 or S4 blank.\n"
                "- Mark S3 and S4 as Future or Not currently supported when evidence is insufficient.\n"
                "- Connect 4S to the existing 4R action items without turning it into a full build plan.\n"
                "- Use domain-specific examples drawn from the provided use case. For S2, use analysis examples that compare simulated or virtual behavior to actual or recorded system behavior under known operating conditions, and avoid examples from unrelated sectors.\n"
                "- Do not use S2 examples that drift into future prediction or prescriptive action selection.\n"
                "- Clearly distinguish the current feasible simulation target from the future simulation vision.\n\n"
                f"4S knowledge base:\n{json.dumps(kb_compact, indent=2)}\n\n"
                f"Workflow evidence bundle:\n{evidence_bundle}\n"
            ),
        },
    ]

    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=FOURS_CLASSIFICATION_SCHEMA,
        max_tokens=3600,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        return fours_safe_json_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=FOURS_CLASSIFICATION_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=3600,
        )
        try:
            return fours_safe_json_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"4S JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error


def fours_validate_result(kb: Dict[str, Any], obj: Dict[str, Any]) -> Dict[str, Any]:
    from dtafai.llm.providers import STRICT_ARTIFACT_SCHEMAS
    if STRICT_ARTIFACT_SCHEMAS.get():
        if obj.get('recommended_4s_level') not in {'S1','S2','S3','S4'}:
            raise ValueError('4S returned an unknown simulation level ID.')
        ids = [r.get('level_id') for r in obj.get('interpretation_table',[])]
        if set(ids) != {'S1','S2','S3','S4'} or len(ids) != 4:
            raise ValueError('4S must describe all four simulation levels exactly once.')
    level_defs = {str(lvl.get("level_id")): lvl for lvl in get_4s_levels_in_order(kb)}
    ordered_ids = [str(lvl.get("level_id")) for lvl in get_4s_levels_in_order(kb) if lvl.get("level_id")]
    valid_ids = set(ordered_ids)
    level_rank = {lid: i for i, lid in enumerate(ordered_ids)}

    result = {
        "section1_4r_context_summary": str(obj.get("section1_4r_context_summary", "")).strip(),
        "recommended_4s_level": str(obj.get("recommended_4s_level", "")).strip(),
        "recommended_4s_name": str(obj.get("recommended_4s_name", "")).strip(),
        "simulation_required": str(obj.get("simulation_required", "Partial")).strip().title(),
        "reason": str(obj.get("reason", "")).strip(),
        "why_s1_is_included": str(obj.get("why_s1_is_included", "")).strip(),
        "why_s2_is_the_current_target": str(obj.get("why_s2_is_the_current_target", "")).strip(),
        "why_s3_is_future_work": str(obj.get("why_s3_is_future_work", "")).strip(),
        "why_s4_is_future_work": str(obj.get("why_s4_is_future_work", "")).strip(),
        "current_feasible_simulation_target_vs_future_simulation_vision": str(obj.get("current_feasible_simulation_target_vs_future_simulation_vision", "")).strip(),
        "interpretation_table": [],
        "connection_to_4r_action_items": [],
        "implementation_guidance": [str(x).strip() for x in obj.get("implementation_guidance", []) if str(x).strip()],
        "gaps_before_advancing_to_higher_4s_levels": [str(x).strip() for x in obj.get("gaps_before_advancing_to_higher_4s_levels", []) if str(x).strip()],
    }

    if result["recommended_4s_level"] not in valid_ids:
        result["recommended_4s_level"] = ordered_ids[0] if ordered_ids else "S1"
    if not result["recommended_4s_name"]:
        result["recommended_4s_name"] = str(level_defs.get(result["recommended_4s_level"], {}).get("level_name", result["recommended_4s_level"]))
    if result["simulation_required"] not in {"Yes", "No", "Partial"}:
        result["simulation_required"] = "Partial"

    allowed_needed = {"Yes", "No", "Partial", "Future", "Not currently supported"}

    def normalize_needed(val: str, lid: str) -> str:
        v = (val or "").strip()
        mapping = {
            "yes": "Yes",
            "no": "No",
            "partial": "Partial",
            "future": "Future",
            "not currently supported": "Not currently supported",
            "unsupported": "Not currently supported",
            "not supported": "Not currently supported",
        }
        norm = mapping.get(v.lower(), v)
        if norm in allowed_needed:
            return norm

        rec_rank = level_rank.get(result["recommended_4s_level"], 0)
        lid_rank = level_rank.get(lid, 0)
        if lid == "S1":
            return "Yes"
        if lid_rank <= rec_rank:
            return "Yes"
        return "Future"

    raw_rows = obj.get("interpretation_table", [])
    row_map: Dict[str, Dict[str, str]] = {}
    if isinstance(raw_rows, list):
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            lid = str(row.get("level_id", "")).strip()
            if lid not in valid_ids:
                continue
            row_map[lid] = {
                "level_id": lid,
                "level_name": str(row.get("level_name", "")).strip() or str(level_defs[lid].get("level_name", lid)),
                "needed": normalize_needed(str(row.get("needed", "")).strip(), lid),
                "use_case_specific_interpretation": str(row.get("use_case_specific_interpretation", "")).strip(),
                "required_data_or_model_evidence": str(row.get("required_data_or_model_evidence", "")).strip(),
                "notes_or_gaps": str(row.get("notes_or_gaps", "")).strip(),
            }

    for lvl in get_4s_levels_in_order(kb):
        lid = str(lvl.get("level_id"))
        default_needed = normalize_needed("", lid)
        row = row_map.get(lid, {
            "level_id": lid,
            "level_name": str(lvl.get("level_name", lid)),
            "needed": default_needed,
            "use_case_specific_interpretation": "",
            "required_data_or_model_evidence": "",
            "notes_or_gaps": "",
        })
        row["needed"] = normalize_needed(row.get("needed", ""), lid)
        result["interpretation_table"].append(row)

    raw_links = obj.get("connection_to_4r_action_items", [])
    if isinstance(raw_links, list):
        for row in raw_links:
            if not isinstance(row, dict):
                continue
            lid = str(row.get("related_4s_level", "")).strip()
            if lid not in valid_ids:
                lid = result["recommended_4s_level"]
            result["connection_to_4r_action_items"].append({
                "existing_4r_action_item": str(row.get("existing_4r_action_item", "")).strip(),
                "related_4s_level": lid,
                "how_4s_modifies_or_clarifies_the_action_item": str(row.get("how_4s_modifies_or_clarifies_the_action_item", "")).strip(),
                "use_case_specific_example": str(row.get("use_case_specific_example", "")).strip(),
            })

    return result


def build_heuristic_4s_raw_obj(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    fourr_result: Dict[str, Any],
) -> Dict[str, Any]:
    target = get_current_4r_target_level_for_dtv(fourr_result) or "R1"
    level_map = {"R1": "S1", "R2": "S2", "R3": "S3", "R4": "S4"}
    level_name_map = {"S1": "Modeling", "S2": "Analyzing", "S3": "Predicting", "S4": "Prescribing"}
    rec = level_map.get(target, "S1")
    planning = coerce_preferred_text(fourr_result.get("planning_summary", ""), preferred_keys=["planning_summary"])
    context = f"The existing 4R assessment recommends {target} as the current pre-build target for this use case. {planning}".strip()
    reason_map = {
        "S1": "The current build target mainly requires a structured model of the system, its boundaries, variables, and relationships.",
        "S2": "The current R2 replication target requires the system to be modeled first and then analyzed against recorded or live behavior, so S2 is the appropriate current 4S level.",
        "S3": "The current R3 target requires predictive or scenario-exploration capability beyond basic analysis, so S3 is the appropriate current 4S level.",
        "S4": "The current R4 target requires prescriptive or decision-selecting simulation support, so S4 is the appropriate current 4S level.",
    }
    table = []
    for lid, lname in [("S1","Modeling"),("S2","Analyzing"),("S3","Predicting"),("S4","Prescribing")]:
        needed = "Future"
        if lid == "S1":
            needed = "Yes"
        elif rec == "S2" and lid == "S2":
            needed = "Yes"
        elif rec == "S3" and lid in {"S2","S3"}:
            needed = "Yes"
        elif rec == "S4" and lid in {"S2","S3","S4"}:
            needed = "Yes"
        interp = ""
        evidence = ""
        notes = ""
        if lid == "S1":
            interp = "Represent the system structure, key variables, states, flows, and logic needed for the current use case."
            evidence = "System boundaries, variables, inputs, outputs, and a model structure that matches the intended use."
        elif lid == "S2":
            interp = "Use the model to compare, diagnose, and evaluate how the current system behaves under known or recorded conditions."
            evidence = "Recorded or live data, comparison cases, performance measures, and model-to-system checks."
            notes = "S2 is the current target for an R2 replication-focused twin." if rec == "S2" else "Move to S2 once the model structure and comparison cases are ready."
        elif lid == "S3":
            interp = "Use the model to estimate future outcomes or unobserved scenarios."
            evidence = "Prediction targets, historical outcome data, and validation metrics for predictive performance."
            notes = "Future work until predictive targets and validation metrics are explicitly defined."
        elif lid == "S4":
            interp = "Use the model to recommend settings, actions, or decisions based on objectives and constraints."
            evidence = "Objective functions, decision rules, constraints, and validation criteria for recommended actions."
            notes = "Future work until decision rules, optimization constraints, and trust controls are defined."
        table.append({
            "level_id": lid,
            "level_name": lname,
            "needed": needed,
            "use_case_specific_interpretation": interp,
            "required_data_or_model_evidence": evidence,
            "notes_or_gaps": notes,
        })
    return {
        "section1_4r_context_summary": context,
        "recommended_4s_level": rec,
        "recommended_4s_name": level_name_map[rec],
        "simulation_required": "Yes",
        "reason": reason_map[rec],
        "why_s1_is_included": "S1 is always included because the system must be modeled before it can be analyzed, predicted, or prescribed.",
        "why_s2_is_the_current_target": ("S2 is the current target because the recommended 4R target is R2 and the main simulation need is to analyze and compare modeled behavior to recorded or live system behavior." if rec == "S2" else "S2 is the near-term next target once an initial model structure, inputs, outputs, and comparison cases are defined for the use case."),
        "why_s3_is_future_work": "S3 is future work until explicit prediction targets, historical outcome data, and predictive validation metrics are defined." if rec in {"S1","S2"} else "",
        "why_s4_is_future_work": "S4 is future work until objective functions, decision rules, optimization constraints, and trust controls are defined." if rec in {"S1","S2","S3"} else "",
        "current_feasible_simulation_target_vs_future_simulation_vision": f"The recommended 4R target is {target}, so the current feasible simulation boundary is {rec}. Higher 4S levels should be treated as future work until the required targets, data, rules, and validation evidence are explicitly defined.",
        "interpretation_table": table,
        "connection_to_4r_action_items": [],
        "implementation_guidance": [
            "Use the simulation to support the current 4R target rather than expanding it into a separate build plan.",
            "Keep the simulation examples tied to the actual variables, states, records, and decisions in the use case.",
            "Document the comparison cases, outputs, and acceptance checks that show why the selected 4S level is sufficient for the current 4R target.",
        ],
        "gaps_before_advancing_to_higher_4s_levels": [
            "Prediction targets and labeled outcome history for predictive simulation.",
            "Objective functions, decision rules, and constraints for prescriptive simulation.",
            "Validation metrics showing that higher-level simulation outputs are trustworthy for the intended decisions.",
        ],
    }


def run_4s_assessment_addon(
    *,
    dtc_outdir: Path,
    log_path: Path,
    fours_kb_path: Path,
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_outdir: Optional[Path],
    fourr_outdir: Optional[Path],
    extra_evidence: str,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    strict_generation: bool = False,
) -> Path:
    if fourr_outdir is None or not fourr_outdir.exists():
        raise RuntimeError("4S assessment requires an existing 4R result directory. Do not skip 4R if you want to run 4S.")

    kb = load_4s_kb(fours_kb_path)
    outdir = dtc_outdir / f"{FOURS_DIR_PREFIX}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    ensure_dir(outdir)
    dtaf_inputs = load_dtaf_4r_inputs(dtaf_outdir)
    fourr_inputs = load_4r_inputs_for_4s(fourr_outdir)
    evidence_bundle = build_4s_evidence_bundle(
        kb=kb,
        sector=sector,
        problem_statement=problem_statement,
        outputs=outputs,
        priorities=priorities,
        dtaf_inputs=dtaf_inputs,
        fourr_inputs=fourr_inputs,
        extra_evidence=extra_evidence,
    )
    try:
        raw_obj = fours_generate_classification_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            kb=kb,
            evidence_bundle=evidence_bundle,
            raw_outdir=outdir,
            stage_name="4s_classification",
        )
    except Exception:
        if strict_generation:
            raise
        raw_obj = build_heuristic_4s_raw_obj(
            kb=kb,
            sector=sector,
            problem_statement=problem_statement,
            fourr_result=fourr_inputs.get("result", {}),
        )
    result = fours_validate_result(kb, raw_obj)
    result = fours_postprocess_result(result, fourr_inputs.get("result", {}), sector, problem_statement)

    write_text(outdir / "4s_kb_compact.json", json.dumps(compact_4s_kb_for_prompt(kb), indent=2))
    write_text(outdir / "4s_inputs.json", json.dumps({
        "dtaf_inputs": dtaf_inputs,
        "fourr_inputs": fourr_inputs,
        "selected_capabilities": compact_priorities_for_4s(priorities),
    }, indent=2))
    write_text(outdir / "4s_evidence_bundle.txt", evidence_bundle)
    write_text(outdir / "4s_assessment_raw.json", json.dumps(raw_obj, indent=2))
    write_text(outdir / "4s_assessment_result.json", json.dumps(result, indent=2))
    current_target_level = get_current_4r_target_level_for_dtv(fourr_inputs.get("result", {}))
    write_text(outdir / "4s_assessment_summary.md", fours_result_to_markdown(result, kb, current_target_level=current_target_level))

    append_jsonl(
        log_path,
        {
            "step": "4S_assessment_addon",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "output_path": str((outdir / "4s_assessment_summary.md").name),
        },
    )

    print("\n4S assessment complete.")
    print(f"Saved: {outdir.resolve()}")
    print(f" - {outdir / '4s_assessment_summary.md'}")
    print(f" - {outdir / '4s_assessment_result.json'}\n")
    return outdir
