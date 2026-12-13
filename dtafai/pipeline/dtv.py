"""pipeline / dtv responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import re
from dtafai.config import DTV_DIR_PREFIX
from dtafai.feasibility.inputs import load_dtaf_4r_inputs
from dtafai.llm.client import repair_json_response_with_ollama, structured_json_chat
from dtafai.models.llm_schemas import DTV_DOMAIN_CONTEXT_SCHEMA, DTV_FUNCTION_INVENTORY_SCHEMA, DTV_GUIDANCE_SCHEMA
from dtafai.pipeline.fourr_planning import extract_fourr_action_rows, extract_fourr_action_titles
from dtafai.pipeline.stage_inputs import compact_priorities_for_4s, load_4r_inputs_for_4s
from dtafai.reporting.stage_summaries import dtv_result_to_markdown
from dtafai.utils.evidence import GENERIC_ACTION_RE, build_use_case_example, coerce_preferred_text, contains_unrelated_example_text, default_expected_evidence, extract_use_case_focus_terms, normalize_ws, sanitize_domain_text
from dtafai.utils.files import append_jsonl, compact_dtc_outputs_for_prompt, ensure_dir, read_json, read_text, write_text

def default_acceptance_for_dtv(text: str, current_target_level: str) -> str:
    txt = text.lower()
    lvl = str(current_target_level).strip().upper()
    if lvl == 'R1':
        if 'state' in txt or 'status' in txt:
            return 'State or status labels match the authoritative source for >=95% of sampled records.'
        if 'data' in txt or 'stream' in txt or 'mapping' in txt or 'schema' in txt or 'timestamp' in txt:
            return 'Missing data rate is <=5% for required streams during pilot collection, and >=95% of sampled records are traceable by timestamp or entity ID.'
        return 'Required variables, schemas, and boundaries are documented and approved, and >=95% of sampled records can be interpreted without manual relabeling.'
    if 'timestamp' in txt or 'latency' in txt or 'sync' in txt or 'alignment' in txt:
        return 'Data latency remains below the agreed update limit and >=95% of sampled records align by timestamp or entity ID.'
    if 'state' in txt or 'transition' in txt:
        return 'State or event transitions match the authoritative source with >=95% accuracy across sampled test cases.'
    if 'cycle' in txt or 'output' in txt or 'model' in txt or 'replic' in txt or 'deviation' in txt:
        return 'Key replicated outputs remain within the agreed deviation threshold, for example <=10% for >=90% of sampled test cases unless the use case requires stricter bounds.'
    if 'data' in txt or 'stream' in txt or 'mapping' in txt:
        return 'Missing data rate is <=5% for required streams and every required field is traceable to a source record, state, or decision.'
    return 'Acceptance criteria are documented with measurable thresholds for correctness, traceability, and representational accuracy.'


def enforce_r1_dtv_boundary(text: Any) -> str:
    s = normalize_ws(text)
    if not s:
        return ""
    low = s.lower()
    if any(k in low for k in ['predictive analytics', 'predict tool', 'remaining useful life', 'virtual model outputs', 'real system outputs', 'predict machine', 'optimization']):
        return 'At the current R1 boundary, focus on whether the selected variables, data sources, schemas, and system boundaries accurately reflect the real system and are useful for the intended decisions.'
    return s


def dtv_postprocess_result(result: Dict[str, Any], fourr_result: Dict[str, Any], sector: str, problem_statement: str, current_target_level: str) -> Dict[str, Any]:
    result = dict(result or {})
    for key in ['section1_4r_context_summary','section2_dtv_role_for_this_use_case','section3_current_target_trust_boundary']:
        result[key] = sanitize_domain_text(result.get(key, ''), sector, problem_statement)
        if str(current_target_level).strip().upper() == 'R1':
            result[key] = enforce_r1_dtv_boundary(result[key]) if key == 'section3_current_target_trust_boundary' else result[key]
    rows = []
    for row in result.get('dtv_development_and_vv_table', []):
        if not isinstance(row, dict):
            continue
        row = dict(row)
        for key in ['existing_4r_action_item','dtv_stage_or_focus_area','what_should_be_verified','what_should_be_validated','evidence_to_collect','suggested_acceptance_criteria','use_case_specific_example']:
            row[key] = sanitize_domain_text(row.get(key, ''), sector, problem_statement, row.get('existing_4r_action_item',''))
            if str(current_target_level).strip().upper() == 'R1' and key in {'what_should_be_validated','use_case_specific_example'}:
                row[key] = enforce_r1_dtv_boundary(row[key])
        if not row['use_case_specific_example']:
            row['use_case_specific_example'] = build_use_case_example(sector, problem_statement, row.get('existing_4r_action_item',''))
        if not row['suggested_acceptance_criteria'] or GENERIC_ACTION_RE.search(row['suggested_acceptance_criteria']):
            row['suggested_acceptance_criteria'] = default_acceptance_for_dtv(' '.join([row['existing_4r_action_item'], row['what_should_be_verified'], row['what_should_be_validated']]), current_target_level)
        if not row['evidence_to_collect']:
            row['evidence_to_collect'] = default_expected_evidence(row.get('existing_4r_action_item',''), sector, problem_statement)
        rows.append(row)
    result['dtv_development_and_vv_table'] = rows
    result['verification_guidance'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('verification_guidance', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['validation_guidance'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('validation_guidance', []) if sanitize_domain_text(x, sector, problem_statement)]
    if str(current_target_level).strip().upper() == 'R1':
        result['validation_guidance'] = [enforce_r1_dtv_boundary(x) for x in result.get('validation_guidance', [])]
    result['gaps_and_risks'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('gaps_and_risks', []) if sanitize_domain_text(x, sector, problem_statement)]
    if not result.get('dtv_aligned_action_items') or any(contains_unrelated_example_text(x, sector, problem_statement) for x in result.get('dtv_aligned_action_items', [])):
        regenerated = []
        for row in rows[:6]:
            regenerated.append(f"{row.get('existing_4r_action_item', 'Check the digital twin step')}: Verify {row.get('what_should_be_verified', '').lower() or 'the component was built correctly'}. Validate {row.get('what_should_be_validated', '').lower() or 'it represents the real system for the intended use'}. Evidence: {row.get('evidence_to_collect', '')}")
        result['dtv_aligned_action_items'] = regenerated
    else:
        result['dtv_aligned_action_items'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('dtv_aligned_action_items', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['section9_future_dtv_work_beyond_current_target'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('section9_future_dtv_work_beyond_current_target', []) if sanitize_domain_text(x, sector, problem_statement)]
    return result


def load_dtv_kb(path: Path) -> Dict[str, Any]:
    obj = read_json(path)
    if not isinstance(obj, dict):
        raise ValueError("DTV knowledge base JSON must be an object at the top level")
    if "stages" not in obj or not isinstance(obj["stages"], list) or not obj["stages"]:
        raise ValueError("DTV knowledge base JSON must contain a non-empty 'stages' list")
    return obj


def compact_dtv_kb_for_prompt(kb: Dict[str, Any]) -> Dict[str, Any]:
    stages_out = []
    for stage in kb.get("stages", []):
        if not isinstance(stage, dict):
            continue
        steps_out = []
        for step in stage.get("steps", []):
            if not isinstance(step, dict):
                continue
            subs_out = []
            for sub in step.get("substeps", []):
                if not isinstance(sub, dict):
                    continue
                subs_out.append({
                    "substep_id": str(sub.get("substep_id", "")).strip(),
                    "title": str(sub.get("title", "")).strip(),
                    "description": str(sub.get("description", "")).strip(),
                    "how_to_achieve": str(sub.get("how_to_achieve", "")).strip(),
                    "example": str(sub.get("example", "")).strip(),
                })
            steps_out.append({
                "step_id": str(step.get("step_id", "")).strip(),
                "step_name": str(step.get("step_name", "")).strip(),
                "description": str(step.get("description", "")).strip(),
                "substeps": subs_out,
            })
        stages_out.append({
            "stage_name": str(stage.get("stage_name", "")).strip(),
            "stage_description": str(stage.get("stage_description", "")).strip(),
            "steps": steps_out,
        })
    return {
        "framework_name": kb.get("framework_name", "Digital Twin V"),
        "version": kb.get("version", ""),
        "description": kb.get("description", ""),
        "purpose": kb.get("purpose", ""),
        "stages": stages_out,
        "overall_database_check": kb.get("overall_database_check", {}),
    }


def load_4s_inputs_for_dtv(fours_outdir: Optional[Path]) -> Dict[str, Any]:
    out = {
        "summary_text": "",
        "result": {},
    }
    if fours_outdir is None or not fours_outdir.exists():
        return out

    summary_path = fours_outdir / "4s_assessment_summary.md"
    result_path = fours_outdir / "4s_assessment_result.json"

    if summary_path.exists():
        out["summary_text"] = read_text(summary_path)
    if result_path.exists():
        try:
            data = read_json(result_path)
            if isinstance(data, dict):
                out["result"] = data
        except Exception:
            pass
    return out


def compact_4r_result_for_dtv(fourr_result: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(fourr_result, dict):
        return {}
    return {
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
        "criteria_supported_for_target": fourr_result.get("criteria_supported_for_target", []),
        "gaps_to_reach_target": fourr_result.get("gaps_to_reach_target", []),
        "action_items_to_reach_target": fourr_result.get("action_items_to_reach_target", []),
        "tailored_action_items": fourr_result.get("tailored_action_items", {}),
    }


def compact_4s_result_for_dtv(fours_result: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(fours_result, dict):
        return {}
    return {
        "recommended_4s_level": fours_result.get("recommended_4s_level"),
        "recommended_4s_name": fours_result.get("recommended_4s_name"),
        "simulation_required": fours_result.get("simulation_required"),
        "reason": fours_result.get("reason", ""),
        "why_s1_is_included": fours_result.get("why_s1_is_included", ""),
        "why_s2_is_the_current_target": fours_result.get("why_s2_is_the_current_target", ""),
        "why_s3_is_future_work": fours_result.get("why_s3_is_future_work", ""),
        "why_s4_is_future_work": fours_result.get("why_s4_is_future_work", ""),
        "current_feasible_simulation_target_vs_future_simulation_vision": fours_result.get("current_feasible_simulation_target_vs_future_simulation_vision", ""),
        "gaps_before_advancing_to_higher_4s_levels": fours_result.get("gaps_before_advancing_to_higher_4s_levels", []),
    }


def get_current_4r_target_level_for_dtv(fourr_result: Dict[str, Any]) -> str:
    if not isinstance(fourr_result, dict):
        return ""
    for key in ("recommended_target_level", "current_supported_target_level", "highest_supported_target_level", "recommended_target_name"):
        val = str(fourr_result.get(key, "")).strip()
        if val:
            return val
    return ""


def build_fallback_4r_context_summary_for_dtv(fourr_result: Dict[str, Any]) -> str:
    if not isinstance(fourr_result, dict) or not fourr_result:
        return ""
    recommended_level = str(fourr_result.get("recommended_target_level", "")).strip()
    recommended_name = str(fourr_result.get("recommended_target_name", "")).strip()
    baseline_level = str(fourr_result.get("current_supported_target_level", "")).strip()
    baseline_name = str(fourr_result.get("current_supported_target_name", "")).strip()
    next_level = str(fourr_result.get("near_term_next_target_level", "")).strip()
    next_name = str(fourr_result.get("near_term_next_target_name", "")).strip()
    planning = coerce_preferred_text(fourr_result.get("planning_summary", ""), preferred_keys=["planning_summary"])
    pieces = []
    if recommended_level or recommended_name:
        target_txt = recommended_level if not recommended_name or recommended_name == recommended_level else f"{recommended_level} ({recommended_name})"
        pieces.append(f"The recommended pre-build 4R target is {target_txt}.")
    if baseline_level or baseline_name:
        baseline_txt = baseline_level if not baseline_name or baseline_name == baseline_level else f"{baseline_level} ({baseline_name})"
        pieces.append(f"The current evidence baseline is {baseline_txt}.")
    if recommended_level and baseline_level and recommended_level != baseline_level:
        pieces.append(f"DTV should support the {recommended_level} build target while first closing the lower-level trust-evidence gaps needed to reach it reliably.")
    if next_level and next_level != recommended_level:
        next_txt = next_level if not next_name or next_name == next_level else f"{next_level} ({next_name})"
        pieces.append(f"The near-term next target beyond the current recommendation is {next_txt}.")
    if planning:
        pieces.append(planning)
    return " ".join(pieces).strip()


def build_fallback_target_boundary_for_dtv(target_level: str) -> str:
    target_level = str(target_level).strip().upper()
    if target_level == "R1":
        return (
            "The current DTV focus is limited to representation trust evidence: whether the selected variables, data sources, schemas, metadata, and initial representations are implemented correctly and are trustworthy enough for the intended use. "
            "It should not yet claim replication, prediction, or autonomy evidence."
        )
    if target_level == "R2":
        return (
            "The current DTV focus is on R1 and R2 trust evidence: data correctness, data pipeline reliability, physical-to-digital mapping, synchronization, latency, state-transition checks, model calibration, and reproduction of observed system behavior within defined deviation thresholds. "
            "Future predictive, optimization, or autonomous behavior should be treated as future work rather than current trust evidence."
        )
    if target_level == "R3":
        return (
            "The current DTV focus is on R1, R2, and R3 trust evidence: representation correctness, replication accuracy, independent scenario execution, what-if behavior, predictive or decision-support model performance, and documented acceptance criteria for model usefulness in the intended decision context. "
            "Adaptive autonomy or closed-loop relational behavior should still be treated as future work unless explicitly supported by the 4R result."
        )
    if target_level == "R4":
        return (
            "The current DTV focus covers the full R1 to R4 trust boundary, including representation, replication, predictive or decision-support performance, and the additional trust controls needed for adaptive or semi-autonomous relational behavior. "
            "This includes override conditions, human-in-the-loop boundaries, safety constraints, and evidence that the DT can act or recommend actions acceptably in context."
        )
    return "The current DTV focus should align with the active 4R build target and only cover the trust evidence needed for that target and the lower levels it depends on."


def build_dtv_evidence_bundle(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_inputs: Dict[str, Any],
    fourr_inputs: Dict[str, Any],
    fours_inputs: Dict[str, Any],
    extra_evidence: str,
) -> str:
    fourr_result = fourr_inputs.get("result", {}) if isinstance(fourr_inputs, dict) else {}
    fours_result = fours_inputs.get("result", {}) if isinstance(fours_inputs, dict) else {}
    current_target_level = get_current_4r_target_level_for_dtv(fourr_result)
    selected_caps = compact_priorities_for_4s(priorities)
    feasible_caps = dtaf_inputs.get("feasible_capabilities", []) if isinstance(dtaf_inputs, dict) else []

    parts: List[str] = []
    parts.append("You are helping implement the Digital Twin V (DTV) framework inside a larger Digital Twin Analytical Framework workflow.")
    parts.append("")
    parts.append("Use case description:")
    parts.append(f"Sector: {sector}")
    parts.append(problem_statement.strip())
    parts.append("")

    parts.append("Existing 4R classification:")
    if fourr_result:
        parts.append(json.dumps(compact_4r_result_for_dtv(fourr_result), indent=2))
        if current_target_level:
            parts.append(f"Current 4R target level to use for DTV guidance: {current_target_level}")
    else:
        parts.append("No 4R result JSON was found. If no 4R result is available, do not redo 4R. Instead note that DTV depends on an existing 4R result.")
    parts.append("")

    parts.append("Selected digital twin capabilities:")
    parts.append(json.dumps({
        "selected_capabilities_from_step2": selected_caps,
        "feasible_capabilities_from_dtaf": feasible_caps,
    }, indent=2))
    parts.append("")

    parts.append("Existing 4R action items:")
    if fourr_result.get("tailored_action_items"):
        parts.append(json.dumps(fourr_result.get("tailored_action_items", {}), indent=2))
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

    parts.append("")
    parts.append("Optional 4S simulation classification, if available:")
    if fours_result:
        parts.append(json.dumps(compact_4s_result_for_dtv(fours_result), indent=2))
    else:
        parts.append("No 4S result was available for this run.")
    if fours_inputs.get("summary_text"):
        parts.append("")
        parts.append("4S summary:\n" + str(fours_inputs.get("summary_text", ""))[:4000])

    if extra_evidence:
        parts.append("")
        parts.append("Additional user-provided DTV evidence:\n" + extra_evidence[:8000])

    parts.append("")
    parts.append("Definitions:")
    parts.append("- Verification asks whether the digital twin component was built correctly according to the intended design, requirements, data structure, model logic, or interface specification.")
    parts.append("- Validation asks whether the digital twin is useful, accurate, and trustworthy for representing or supporting decisions about the real physical system.")
    parts.append("- Evidence refers to the records, tests, comparisons, metrics, screenshots, logs, model outputs, sensor checks, user feedback, or performance results used to support verification and validation claims.")
    parts.append("")
    parts.append("Important behavior rules:")
    parts.append("- Do not redo the 4R classification.")
    parts.append("- Do not restart the digital twin development process.")
    parts.append("- Treat DTV as a verification, validation, and trust-evidence layer after 4R has already classified the digital twin maturity level.")
    parts.append("- Tie every DTV recommendation directly to the existing 4R action items.")
    parts.append("- Keep the guidance aligned with the current feasible 4R target from the supplied 4R result. Do not fall back to R2 unless the supplied 4R result actually recommends R2.")
    parts.append("- Keep verification and validation clearly separate.")
    parts.append("- Use measurable acceptance criteria wherever possible.")
    parts.append("- For R2 replication-focused cases, emphasize data correctness, physical-to-digital mapping, synchronization, latency, model-output comparison, calibration, and replication accuracy.")
    parts.append("- Do not use prediction, optimization, autonomous decision-making, or prescriptive control language unless it is clearly labeled as future work beyond the current R2 boundary.")
    parts.append("- For each relevant 4R action item, explain what should be verified, what should be validated, what evidence should be collected, and what measurable pass/fail or acceptance criteria could be used.")
    parts.append("- If a step does not require formal validation yet, state that clearly.")
    parts.append("- If the current data or system context is not sufficient for validation, identify the gap.")
    parts.append("- Use sector-specific examples that come directly from the provided use case. Do not borrow examples from other domains unless the user explicitly asks for cross-domain comparison.")
    return "\n".join(parts).strip()


def dtv_safe_json_extract(s: str) -> Dict[str, Any]:
    s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, flags=re.S)
    if not m:
        raise ValueError("Model did not return JSON for the DTV assessment")
    return json.loads(m.group(0))


def dtv_generate_guidance_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    kb: Dict[str, Any],
    evidence_bundle: str,
    current_target_level: str = "",
    raw_outdir: Optional[Path] = None,
    stage_name: str = "dtv_guidance",
) -> Dict[str, Any]:
    kb_compact = compact_dtv_kb_for_prompt(kb)
    current_target_level = str(current_target_level).strip().upper()
    target_specific = ""
    if current_target_level == "R2":
        target_specific = (
            "- The current 4R target is R2. Focus DTV on representation and replication trust evidence.\n"
            "- Emphasize data correctness, physical-to-digital mapping, synchronization, latency, state-transition checks, model-output comparison, calibration, and acceptable deviation thresholds.\n"
            "- Put prediction, optimization, autonomous decision-making, or prescriptive control into future work instead of the current trust boundary.\n"
        )
    elif current_target_level == "R3":
        target_specific = (
            "- The current 4R target is R3. Cover the trust evidence needed for R1, R2, and R3.\n"
            "- Include representation and replication evidence, plus independent scenario execution, what-if behavior, predictive or decision-support model checks, calibration, and validation metrics tied to the intended decision use.\n"
            "- Do not drift into R4 autonomy, adaptive control, or relational behavior unless the supplied 4R result explicitly supports it.\n"
        )
    elif current_target_level == "R4":
        target_specific = (
            "- The current 4R target is R4. Cover the trust evidence needed for R1 through R4, including override conditions, human-in-the-loop boundaries, trust controls, and evidence for adaptive or relational behavior where applicable.\n"
        )
    else:
        target_specific = (
            "- Use the supplied 4R result to determine the active trust boundary. Cover the current target level and all lower levels it depends on.\n"
        )

    prompt = f"""
Revise the DTV output so it becomes a stronger, clearer, more evidence-driven verification and validation guide for the use case. Keep the current 4R target unless the provided evidence clearly contradicts it. Do not redo 4R. Do not create a separate development workflow. Improve the DTV output by explaining how each major current-level 4R action item should be verified, validated, and supported with trust evidence.

Return JSON with EXACTLY these top-level keys:
{{
  "section1_4r_context_summary": "...",
  "section2_dtv_role_for_this_use_case": "...",
  "section3_current_target_trust_boundary": "...",
  "dtv_development_and_vv_table": [
    {{
      "existing_4r_action_item": "...",
      "dtv_stage_or_focus_area": "...",
      "what_should_be_verified": "...",
      "what_should_be_validated": "...",
      "evidence_to_collect": "...",
      "suggested_acceptance_criteria": "...",
      "use_case_specific_example": "..."
    }}
  ],
  "verification_guidance": ["..."],
  "validation_guidance": ["..."],
  "gaps_and_risks": ["..."],
  "dtv_aligned_action_items": ["..."],
  "section9_future_dtv_work_beyond_current_target": ["..."]
}}

Revision requirements:
- Keep Section 1 as a short 4R context summary.
- In Section 2, explain DTV's role as a trust-evidence layer for the current 4R target.
- In Section 3, explain what the current DTV guidance should and should not cover for the current target level and its lower-level dependencies.
- In the table, each row must clearly include what should be verified, what should be validated, what evidence should be collected, what measurable acceptance criteria should be used, and a use-case-specific example.
- Remove or revise examples that imply higher-maturity prediction or prescription unless they are clearly labeled as future work.
- Add strong current-target evidence requirements, including checking whether live or recorded system data drives the virtual model correctly, comparing virtual model outputs to real system outputs, checking synchronization and latency, testing state transitions, calibrating model parameters, documenting acceptable error thresholds, and verifying that data streams are traceable to components, states, or decisions.
- Make verification and validation guidance separate and clear.
- Rewrite the final DTV-aligned action items so they are not just repeated 4R titles. Each should say exactly what should be checked and what evidence should be produced.
- Use measurable acceptance criteria whenever possible. Example patterns: timestamp alignment is within the required update interval; missing data rate is below the agreed threshold; measured values match trusted logs within the agreed tolerance; state labels match authoritative logs with the required accuracy; replicated cycle time or service time matches recorded behavior within the agreed deviation; data latency remains below the required limit; every data stream is traceable to a component, state, or decision.
- If the current 4R target is R1, keep validation at the representation boundary: validate that the selected variables, data sources, schemas, and system boundaries accurately reflect the real system and are useful for the intended decisions. Do not treat full virtual-model-output validation as a current requirement at R1.
- Use use-case-specific examples and evidence drawn directly from the provided domain, systems, variables, records, interfaces, and decisions. Do not import examples from unrelated domains.
{target_specific}

DTV knowledge base:
{json.dumps(kb_compact, indent=2)}

Workflow evidence bundle:
{evidence_bundle}
""".strip()

    messages = [
        {
            "role": "system",
            "content": (
                "Return ONLY JSON. You are improving a generated Digital Twin V (DTV) guidance output for a digital twin that already has an existing 4R classification. "
                "Do not redo 4R. Do not create a new workflow. Treat DTV as a verification, validation, and trust-evidence layer that explains how the existing 4R action items should be checked, tested, validated, and supported with evidence."
            ),
        },
        {
            "role": "user",
            "content": prompt,
        },
    ]

    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=DTV_GUIDANCE_SCHEMA,
        max_tokens=3200,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        return dtv_safe_json_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=DTV_GUIDANCE_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=3200,
        )
        try:
            return dtv_safe_json_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"DTV guidance JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error


def dtv_validate_result(obj: Dict[str, Any]) -> Dict[str, Any]:
    result = {
        "section1_4r_context_summary": str(obj.get("section1_4r_context_summary", "")).strip(),
        "section2_dtv_role_for_this_use_case": str(obj.get("section2_dtv_role_for_this_use_case", "")).strip(),
        "section3_current_target_trust_boundary": str(obj.get("section3_current_target_trust_boundary", obj.get("section3_current_r2_trust_boundary", ""))).strip(),
        "dtv_development_and_vv_table": [],
        "verification_guidance": [str(x).strip() for x in obj.get("verification_guidance", []) if str(x).strip()],
        "validation_guidance": [str(x).strip() for x in obj.get("validation_guidance", []) if str(x).strip()],
        "gaps_and_risks": [str(x).strip() for x in obj.get("gaps_and_risks", []) if str(x).strip()],
        "dtv_aligned_action_items": [str(x).strip() for x in obj.get("dtv_aligned_action_items", []) if str(x).strip()],
        "section9_future_dtv_work_beyond_current_target": [str(x).strip() for x in obj.get("section9_future_dtv_work_beyond_current_target", obj.get("section9_future_dtv_work_beyond_r2", [])) if str(x).strip()],
    }

    raw_rows = obj.get("dtv_development_and_vv_table", [])
    if isinstance(raw_rows, list):
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            norm = {
                "existing_4r_action_item": str(row.get("existing_4r_action_item", "")).strip(),
                "dtv_stage_or_focus_area": str(row.get("dtv_stage_or_focus_area", "")).strip(),
                "what_should_be_verified": str(row.get("what_should_be_verified", "")).strip(),
                "what_should_be_validated": str(row.get("what_should_be_validated", "")).strip(),
                "evidence_to_collect": str(row.get("evidence_to_collect", "")).strip(),
                "suggested_acceptance_criteria": str(row.get("suggested_acceptance_criteria", "")).strip(),
                "use_case_specific_example": str(row.get("use_case_specific_example", "")).strip(),
            }
            if any(norm.values()):
                result["dtv_development_and_vv_table"].append(norm)

    return result


DTV_GENERIC_RULES: Dict[str, Dict[str, Any]] = {
    "purpose_scope": {
        "stage": "Decomposition: Purpose and Scope",
        "verify": "Verify that the digital twin purpose, scope, supported decisions, and included and excluded system boundaries are explicitly documented and traceable to the selected 4R target.",
        "validate": "Validate that the selected scope and supported decisions are sufficient for the intended operational use case and acceptable to stakeholders.",
        "evidence": ["scope statement", "stakeholder review notes", "decision traceability matrix"],
        "criteria": [
            "all intended decisions are documented",
            "included and excluded system boundaries are approved",
            "stakeholders confirm the digital twin scope is sufficient for intended use",
        ],
    },
    "system_boundary_and_mapping": {
        "stage": "Decomposition: System Boundary and Mapping",
        "verify": "Verify that each required physical or logical system element, state, and interface is correctly mapped into the digital representation.",
        "validate": "Validate that the digital representation reflects the real system structure, relevant states, and key interactions closely enough for the intended use.",
        "evidence": ["physical-to-digital mapping table", "state and interface inventory", "reviewed architecture diagram"],
        "criteria": [
            "all required components and states are mapped",
            "unmapped critical elements are zero",
            "stakeholders approve the mapping as sufficient for the intended decisions",
        ],
    },
    "data_pipeline": {
        "stage": "Development: Data Pipeline and Data Layer",
        "verify": "Verify that each required variable is mapped to a real data source, timestamped correctly, stored in the expected format, and retrievable without corruption.",
        "validate": "Validate that the collected data is sufficient and trustworthy for representing the real system in the intended context of use.",
        "evidence": ["data-source map", "sample records", "timestamp audit", "schema validation results"],
        "criteria": [
            "missing data rate is below the agreed threshold",
            "timestamps align within the required interval",
            "units and naming conventions are consistent",
        ],
    },
    "data_quality": {
        "stage": "Development: Data Quality and Preparation",
        "verify": "Verify that data cleaning, preprocessing, naming, units, and metadata rules are implemented according to the defined schema and ingestion logic.",
        "validate": "Validate that the prepared data is accurate and interpretable enough to support analysis, visualization, or later modeling.",
        "evidence": ["schema validation report", "quality-check logs", "sample before-and-after preprocessing records"],
        "criteria": [
            "required fields are populated above the agreed completeness threshold",
            "invalid records remain below the agreed threshold",
            "quality checks pass for the required variables",
        ],
    },
    "synchronization": {
        "stage": "Development Integration: Data Integration and Synchronization",
        "verify": "Verify that live or recorded data is correctly ingested into the digital twin and updates the correct model variables, states, or interfaces.",
        "validate": "Validate that the digital representation stays sufficiently synchronized with the real system for the intended 4R target.",
        "evidence": ["latency test logs", "timestamp alignment report", "data-to-model mapping table"],
        "criteria": [
            "latency remains below the required limit",
            "timestamp alignment is within the required update interval",
            "all mapped variables update the correct model fields",
        ],
    },
    "replication_accuracy": {
        "stage": "Integration and Testing: Replication Accuracy",
        "verify": "Verify that model inputs, logic, synchronization, and output calculations are implemented according to the digital twin design.",
        "validate": "Validate that the replicated digital twin output matches recorded real-system behavior within agreed tolerances for the intended use.",
        "evidence": ["comparison table", "calibration notes", "test-run logs", "state-transition comparison report"],
        "criteria": [
            "key output deviation is within the agreed threshold",
            "state or event match rate meets the required accuracy",
            "calibration changes are documented and traceable",
        ],
    },
    "interface_and_visualization": {
        "stage": "Development: Interface and Visualization",
        "verify": "Verify that operator-facing views, dashboards, and interfaces display the correct values, labels, timestamps, and status indicators.",
        "validate": "Validate that the interface supports the intended monitoring and decision tasks without misleading users.",
        "evidence": ["interface screenshots", "field-to-source mapping table", "user review notes"],
        "criteria": [
            "displayed values match source data",
            "timestamps are visible and correct",
            "users confirm the interface supports intended decisions",
        ],
    },
    "decision_support_readiness": {
        "stage": "Integration and Testing: Decision Support Readiness",
        "verify": "Verify that the digital twin outputs, thresholds, and business or engineering rules are implemented according to the documented design.",
        "validate": "Validate that the outputs are useful and trustworthy enough to support the intended operational decision in context.",
        "evidence": ["decision traceability table", "reviewed threshold table", "comparison cases", "user evaluation notes"],
        "criteria": [
            "decision-support outputs are traceable to source data and rules",
            "reviewers accept the output as useful for the intended decision",
            "decision logic remains within the documented scope of the current target level",
        ],
    },
    "general": {
        "stage": "Integration and Testing: Action-Specific Verification and Validation",
        "verify": "Verify that the relevant digital twin elements were built according to the documented design, mappings, schemas, or logic.",
        "validate": "Validate that the resulting representation is accurate and useful enough for the intended operational purpose.",
        "evidence": ["review notes", "traceability records", "comparison examples"],
        "criteria": [
            "the implementation matches the documented design",
            "the result is accepted as sufficiently accurate for intended use",
        ],
    },
}


def dtv_compose_list_text(items: Any, fallback: str = "") -> str:
    if isinstance(items, str):
        txt = normalize_ws(items)
        return txt or fallback
    if isinstance(items, list):
        vals = [normalize_ws(x) for x in items if normalize_ws(x)]
        return ", ".join(vals[:6]) if vals else fallback
    return fallback


def dtv_extract_domain_context_fallback(
    *,
    sector: str,
    problem_statement: str,
    fourr_result: Dict[str, Any],
) -> Dict[str, Any]:
    ps = normalize_ws(problem_statement)
    terms = extract_use_case_focus_terms(sector, problem_statement, limit=10)
    action_titles = extract_fourr_action_titles(fourr_result)
    system_type = sector.strip() or "digital twin system"
    primary_decisions: List[str] = []

    lower_ps = ps.lower()
    if "schedule" in lower_ps:
        primary_decisions.append("scheduling decision support")
    if "capability" in lower_ps or "capacity" in lower_ps:
        primary_decisions.append("feasibility and capacity assessment")
    if "quality" in lower_ps or "cost" in lower_ps or "time" in lower_ps:
        primary_decisions.append("quality, cost, and time decision support")
    if "maint" in lower_ps:
        primary_decisions.append("maintenance timing support")
    if not primary_decisions:
        primary_decisions = ["the intended operational decisions"]

    data_sources: List[str] = []
    source_keywords = [
        ("sensor", "sensor streams"),
        ("controller", "controller or equipment logs"),
        ("plc", "control-system data"),
        ("erp", "enterprise records"),
        ("mes", "execution-system records"),
        ("api", "API feeds"),
        ("inspection", "inspection records"),
        ("historical", "historical records"),
    ]
    for key, label in source_keywords:
        if key in lower_ps and label not in data_sources:
            data_sources.append(label)
    if not data_sources:
        data_sources = ["operational records", "sensor or system data streams"]

    future_goals: List[str] = []
    if any(x in lower_ps for x in ["predict", "forecast", "remaining useful life", "rul"]):
        future_goals.append("predictive outputs")
    if any(x in lower_ps for x in ["optimiz", "recommend", "prescrib"]):
        future_goals.append("optimized or recommended actions")
    if any(x in lower_ps for x in ["automate", "autonom", "closed-loop"]):
        future_goals.append("automated decision or control behavior")

    return {
        "domain": sector.strip() or "generic",
        "system_type": system_type,
        "target_4r_level": get_current_4r_target_level_for_dtv(fourr_result),
        "primary_decisions": primary_decisions,
        "physical_components": terms[:6],
        "candidate_variables": terms[:8],
        "data_sources": data_sources,
        "future_goals": future_goals,
        "source_action_titles": action_titles,
    }


def dtv_extract_domain_context_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    sector: str,
    problem_statement: str,
    fourr_result: Dict[str, Any],
    raw_outdir: Optional[Path] = None,
    stage_name: str = "dtv_domain_context",
) -> Dict[str, Any]:
    target_level = get_current_4r_target_level_for_dtv(fourr_result)
    prompt = f"""
Return JSON only.

Task:
Extract a structured domain-context object for a digital twin use case.

Rules:
- Stay generic. Do not assume any specific sector beyond what is stated.
- Use the actual use case language.
- Keep future-only goals separate from the current boundary.
- If some fields are uncertain, still return your best concise extraction.

Schema:
{{
  "domain": "",
  "system_type": "",
  "target_4r_level": "{target_level}",
  "primary_decisions": [],
  "physical_components": [],
  "candidate_variables": [],
  "data_sources": [],
  "future_goals": []
}}

Sector:
{sector}

Problem statement:
{problem_statement}
""".strip()
    messages = [
        {"role": "system", "content": "Return ONLY JSON. Extract a domain context object for the digital twin use case."},
        {"role": "user", "content": prompt},
    ]
    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=DTV_DOMAIN_CONTEXT_SCHEMA,
        max_tokens=1200,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        obj = dtv_safe_json_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=DTV_DOMAIN_CONTEXT_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=1200,
        )
        try:
            obj = dtv_safe_json_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"DTV domain context JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error
    if not isinstance(obj, dict):
        raise ValueError("Domain context extraction did not return a JSON object")
    return {
        "domain": normalize_ws(obj.get("domain", sector)),
        "system_type": normalize_ws(obj.get("system_type", sector or "digital twin system")),
        "target_4r_level": normalize_ws(obj.get("target_4r_level", target_level)),
        "primary_decisions": [normalize_ws(x) for x in obj.get("primary_decisions", []) if normalize_ws(x)],
        "physical_components": [normalize_ws(x) for x in obj.get("physical_components", []) if normalize_ws(x)],
        "candidate_variables": [normalize_ws(x) for x in obj.get("candidate_variables", []) if normalize_ws(x)],
        "data_sources": [normalize_ws(x) for x in obj.get("data_sources", []) if normalize_ws(x)],
        "future_goals": [normalize_ws(x) for x in obj.get("future_goals", []) if normalize_ws(x)],
    }


def dtv_extract_functions_fallback(
    *,
    problem_statement: str,
    current_target_level: str,
    fourr_result: Dict[str, Any],
    domain_context: Dict[str, Any],
) -> Dict[str, Any]:
    action_titles = extract_fourr_action_titles(fourr_result)
    vars_ = domain_context.get("candidate_variables", [])[:6]
    comps = domain_context.get("physical_components", [])[:6]
    decs = domain_context.get("primary_decisions", [])[:4]

    current_functions: List[Dict[str, Any]] = []
    for title in action_titles[:8]:
        current_functions.append({
            "name": normalize_ws(title),
            "purpose": normalize_ws(title),
            "related_system_elements": comps[:4],
            "related_variables": vars_[:6],
            "related_decisions": decs[:3],
        })

    lvl = str(current_target_level).strip().upper()
    if not current_functions:
        current_functions.append({
            "name": "System representation and boundary definition",
            "purpose": "Represent the system, its boundaries, and its key elements for the selected 4R target.",
            "related_system_elements": comps[:4],
            "related_variables": vars_[:6],
            "related_decisions": decs[:3],
        })
        current_functions.append({
            "name": "Data acquisition and data-quality readiness",
            "purpose": "Capture and organize the key variables needed for the intended use case.",
            "related_system_elements": comps[:4],
            "related_variables": vars_[:6],
            "related_decisions": decs[:3],
        })
        if lvl in {"R2", "R3", "R4"}:
            current_functions.append({
                "name": "Synchronized replication of observed system behavior",
                "purpose": "Use live or recorded data to drive the digital twin and compare its outputs to real behavior.",
                "related_system_elements": comps[:4],
                "related_variables": vars_[:6],
                "related_decisions": decs[:3],
            })

    future_functions: List[Dict[str, Any]] = []
    lower_ps = problem_statement.lower()
    if lvl in {"R1", "R2"} and any(x in lower_ps for x in ["predict", "forecast", "remaining useful life", "rul"]):
        future_functions.append({"name": "Predictive or scenario-exploration behavior", "reason_future": "Predictive behavior is beyond the current target boundary."})
    if lvl in {"R1", "R2", "R3"} and any(x in lower_ps for x in ["optimiz", "recommend", "automate", "autonom", "prescrib"]):
        future_functions.append({"name": "Recommended or autonomous action selection", "reason_future": "Prescriptive or adaptive action logic is beyond the current target boundary."})

    return {"current_functions": current_functions, "future_functions": future_functions}


def dtv_extract_functions_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    problem_statement: str,
    current_target_level: str,
    domain_context: Dict[str, Any],
    fourr_result: Dict[str, Any],
    raw_outdir: Optional[Path] = None,
    stage_name: str = "dtv_function_inventory",
) -> Dict[str, Any]:
    prompt = f"""
Return JSON only.

Task:
Extract the major digital twin functions implied by this use case.

Current 4R target: {current_target_level}

Rules:
- Focus on functions relevant to the current 4R target.
- Put future-only functions into a separate "future_functions" list.
- Stay domain-agnostic.
- Use the actual use case language.
- Do not import examples from unrelated domains.

Useful context:
{json.dumps(domain_context, indent=2)}

Existing 4R action items:
{json.dumps(extract_fourr_action_titles(fourr_result), indent=2)}

Schema:
{{
  "current_functions": [
    {{
      "name": "",
      "purpose": "",
      "related_system_elements": [],
      "related_variables": [],
      "related_decisions": []
    }}
  ],
  "future_functions": [
    {{
      "name": "",
      "reason_future": ""
    }}
  ]
}}

Use case:
{problem_statement}
""".strip()
    messages = [
        {"role": "system", "content": "Return ONLY JSON. Extract digital twin functions for later verification and validation guidance."},
        {"role": "user", "content": prompt},
    ]
    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=DTV_FUNCTION_INVENTORY_SCHEMA,
        max_tokens=1800,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        obj = dtv_safe_json_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=DTV_FUNCTION_INVENTORY_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=1800,
        )
        try:
            obj = dtv_safe_json_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"DTV function inventory JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error
    if not isinstance(obj, dict):
        raise ValueError("Function extraction did not return a JSON object")
    current_functions = []
    for item in obj.get("current_functions", []):
        if not isinstance(item, dict):
            continue
        current_functions.append({
            "name": normalize_ws(item.get("name", "")),
            "purpose": normalize_ws(item.get("purpose", "")),
            "related_system_elements": [normalize_ws(x) for x in item.get("related_system_elements", []) if normalize_ws(x)],
            "related_variables": [normalize_ws(x) for x in item.get("related_variables", []) if normalize_ws(x)],
            "related_decisions": [normalize_ws(x) for x in item.get("related_decisions", []) if normalize_ws(x)],
        })
    future_functions = []
    for item in obj.get("future_functions", []):
        if not isinstance(item, dict):
            continue
        future_functions.append({
            "name": normalize_ws(item.get("name", "")),
            "reason_future": normalize_ws(item.get("reason_future", "")),
        })
    return {"current_functions": current_functions, "future_functions": future_functions}


def classify_dtv_focus_generic(function_name: str, purpose: str) -> str:
    t = f"{function_name} {purpose}".lower()
    if any(x in t for x in ["purpose", "scope", "decision", "boundary"]):
        return "purpose_scope"
    if any(x in t for x in ["mapping", "component", "state", "entity", "boundary"]):
        return "system_boundary_and_mapping"
    if any(x in t for x in ["data", "pipeline", "stream", "storage", "schema", "source", "record"]):
        return "data_pipeline"
    if any(x in t for x in ["quality", "clean", "metadata", "preprocess", "completeness"]):
        return "data_quality"
    if any(x in t for x in ["sync", "latency", "update", "alignment"]):
        return "synchronization"
    if any(x in t for x in ["replication", "comparison", "match", "deviation", "calibration", "reproduce"]):
        return "replication_accuracy"
    if any(x in t for x in ["dashboard", "view", "visual", "interface", "display"]):
        return "interface_and_visualization"
    if any(x in t for x in ["decision", "recommend", "threshold", "alert", "support"]):
        return "decision_support_readiness"
    return "general"


def dtv_match_related_action_items(function_obj: Dict[str, Any], action_titles: List[str], limit: int = 2) -> List[str]:
    name = normalize_ws(function_obj.get("name", "")).lower()
    purpose = normalize_ws(function_obj.get("purpose", "")).lower()
    related_bits = [normalize_ws(x).lower() for x in function_obj.get("related_decisions", []) if normalize_ws(x)]
    related_bits += [normalize_ws(x).lower() for x in function_obj.get("related_variables", []) if normalize_ws(x)]
    related_bits += [normalize_ws(x).lower() for x in function_obj.get("related_system_elements", []) if normalize_ws(x)]
    tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9\-/]+", " ".join([name, purpose] + related_bits)))
    ranked = []
    for title in action_titles:
        title_l = title.lower()
        title_tokens = set(re.findall(r"[a-zA-Z][a-zA-Z0-9\-/]+", title_l))
        overlap = len(tokens & title_tokens)
        if overlap:
            ranked.append((overlap, title))
    ranked.sort(reverse=True)
    out = [title for _, title in ranked[:limit]]
    if not out and action_titles:
        out = action_titles[:1]
    return out


def dtv_build_example_from_context(
    *,
    domain_context: Dict[str, Any],
    function_obj: Dict[str, Any],
    focus_area: str,
    current_target_level: str,
) -> str:
    system_type = normalize_ws(domain_context.get("system_type", "")) or "system"
    vars_text = dtv_compose_list_text(function_obj.get("related_variables", []), dtv_compose_list_text(domain_context.get("candidate_variables", []), "key variables"))
    elems_text = dtv_compose_list_text(function_obj.get("related_system_elements", []), dtv_compose_list_text(domain_context.get("physical_components", []), "key system elements"))
    decisions_text = dtv_compose_list_text(function_obj.get("related_decisions", []), dtv_compose_list_text(domain_context.get("primary_decisions", []), "the intended operational decisions"))
    sources_text = dtv_compose_list_text(domain_context.get("data_sources", []), "available operational data sources")
    lvl = str(current_target_level).strip().upper()

    if focus_area == "purpose_scope":
        return f"For this {system_type} use case, confirm that the digital twin scope is sufficient to support {decisions_text} and that the included and excluded boundaries are explicitly agreed."
    if focus_area == "system_boundary_and_mapping":
        return f"For this {system_type} use case, map elements such as {elems_text} into the digital representation and confirm that the required states and interfaces are included."
    if focus_area == "data_pipeline":
        return f"For this {system_type} use case, confirm that variables such as {vars_text} are captured from {sources_text} with consistent timestamps and stored in the expected schema."
    if focus_area == "data_quality":
        return f"For this {system_type} use case, check that records for {vars_text} remain complete, correctly named, and usable for the intended decisions."
    if focus_area == "synchronization":
        return f"For this {system_type} use case, verify that incoming updates from {sources_text} keep the digital twin aligned closely enough for the current {lvl} boundary."
    if focus_area == "replication_accuracy":
        return f"For this {system_type} use case, compare the digital twin output for {vars_text} against recorded real-system behavior and document any deviation and calibration changes."
    if focus_area == "interface_and_visualization":
        return f"For this {system_type} use case, confirm that the interface presents {vars_text} clearly enough for users making {decisions_text}."
    if focus_area == "decision_support_readiness":
        return f"For this {system_type} use case, check that the digital twin outputs are traceable and useful enough to support {decisions_text} within the current {lvl} boundary."
    return f"For this {system_type} use case, apply verification and validation to elements such as {elems_text} and variables such as {vars_text} for {decisions_text}."


def dtv_make_row_from_action_item(
    *,
    action_row: Dict[str, Any],
    domain_context: Dict[str, Any],
    current_target_level: str,
) -> Dict[str, str]:
    title = normalize_ws(action_row.get("action_item", ""))
    what_to_do = normalize_ws(action_row.get("what_to_do", ""))
    why = normalize_ws(action_row.get("why_it_matters", ""))
    focus = classify_dtv_focus_generic(title, what_to_do or why)
    rule = DTV_GENERIC_RULES.get(focus, DTV_GENERIC_RULES["general"])
    decisions_text = dtv_compose_list_text(domain_context.get("primary_decisions", []), "the intended operational decisions")
    expected = normalize_ws(action_row.get("expected_output_or_evidence", ""))
    dependencies = normalize_ws(action_row.get("dependencies_or_gaps", ""))
    example = normalize_ws(action_row.get("use_case_specific_example", ""))
    if not example:
        example = dtv_build_example_from_context(
            domain_context=domain_context,
            function_obj={
                "name": title,
                "purpose": what_to_do or why or title,
                "related_system_elements": domain_context.get("physical_components", []),
                "related_variables": action_row.get("required_data_or_inputs", []) or domain_context.get("candidate_variables", []),
                "related_decisions": domain_context.get("primary_decisions", []),
            },
            focus_area=focus,
            current_target_level=current_target_level,
        )
    verify = rule["verify"]
    validate = rule["validate"]
    if title:
        verify += f" This row supports the 4R action item: {title}."
        validate += f" Confirm that this action item is sufficient for {decisions_text}."
    if what_to_do:
        verify += f" Implementation focus: {what_to_do}"
    if str(current_target_level).strip().upper() == "R1":
        validate = "Validate that the selected variables, data sources, schemas, and system boundaries accurately reflect the real system and are useful enough for the intended decisions, even if full replication validation is not yet applicable."
    evidence_parts = list(rule.get("evidence", []))
    if expected:
        evidence_parts.insert(0, expected)
    if dependencies:
        evidence_parts.append(f"dependency or gap note: {dependencies}")
    evidence_text = "; ".join(dict.fromkeys([normalize_ws(x) for x in evidence_parts if normalize_ws(x)]))
    criteria_text = default_acceptance_for_dtv(title + " " + what_to_do, current_target_level)
    return {
        "existing_4r_action_item": title,
        "dtv_stage_or_focus_area": rule["stage"],
        "what_should_be_verified": verify,
        "what_should_be_validated": validate,
        "evidence_to_collect": evidence_text,
        "suggested_acceptance_criteria": criteria_text,
        "use_case_specific_example": example,
    }


def dtv_make_row_from_function(
    *,
    function_obj: Dict[str, Any],
    domain_context: Dict[str, Any],
    current_target_level: str,
    related_action_titles: List[str],
) -> Dict[str, str]:
    focus = classify_dtv_focus_generic(function_obj.get("name", ""), function_obj.get("purpose", ""))
    rule = DTV_GENERIC_RULES.get(focus, DTV_GENERIC_RULES["general"])
    system_type = normalize_ws(domain_context.get("system_type", "")) or "system"
    decisions_text = dtv_compose_list_text(function_obj.get("related_decisions", []), dtv_compose_list_text(domain_context.get("primary_decisions", []), "the intended operational decisions"))
    variables_text = dtv_compose_list_text(function_obj.get("related_variables", []), dtv_compose_list_text(domain_context.get("candidate_variables", []), "the required variables"))
    sources_text = dtv_compose_list_text(domain_context.get("data_sources", []), "the available data sources")
    elements_text = dtv_compose_list_text(function_obj.get("related_system_elements", []), dtv_compose_list_text(domain_context.get("physical_components", []), "the relevant system elements"))
    verify = rule["verify"].replace("the real system", f"the real {system_type}").replace("the digital twin", "the digital twin")
    validate = rule["validate"].replace("the real system", f"the real {system_type}").replace("the intended operational use case", decisions_text or "the intended operational use case")
    if focus == "data_pipeline":
        verify += f" Focus on variables such as {variables_text} and sources such as {sources_text}."
        validate += f" Confirm that the resulting data can support {decisions_text or 'the intended operational decisions'}."
    elif focus == "system_boundary_and_mapping":
        verify += f" Focus on elements such as {elements_text}."
        validate += f" Confirm that the selected representation supports {decisions_text or 'the intended operational decisions'}."
    elif focus == "replication_accuracy":
        verify += f" Focus on the outputs and state behavior associated with {variables_text}."
        validate += f" Compare the replicated behavior to recorded real-system behavior relevant to {decisions_text or 'the intended operational decisions'}."
    elif focus == "decision_support_readiness":
        verify += f" Focus on the outputs that inform {decisions_text or 'the intended operational decisions'}."

    if str(current_target_level).strip().upper() == "R1":
        validate = "Validate that the selected variables, data sources, schemas, and system boundaries accurately reflect the real system and are useful for the intended decisions."
    evidence = "; ".join(rule["evidence"])
    criteria = "; ".join(rule["criteria"])
    example = dtv_build_example_from_context(
        domain_context=domain_context,
        function_obj=function_obj,
        focus_area=focus,
        current_target_level=current_target_level,
    )
    return {
        "existing_4r_action_item": " / ".join(related_action_titles) if related_action_titles else normalize_ws(function_obj.get("name", "")),
        "dtv_stage_or_focus_area": rule["stage"],
        "what_should_be_verified": verify,
        "what_should_be_validated": validate,
        "evidence_to_collect": evidence,
        "suggested_acceptance_criteria": criteria,
        "use_case_specific_example": example,
    }


def dtv_generate_generic_result(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    fourr_result: Dict[str, Any],
    fours_result: Dict[str, Any],
    domain_context: Dict[str, Any],
    functions_payload: Dict[str, Any],
) -> Dict[str, Any]:
    current_target_level = get_current_4r_target_level_for_dtv(fourr_result)
    baseline_level = str(fourr_result.get("current_supported_target_level", "")).strip()
    action_titles = extract_fourr_action_titles(fourr_result)
    action_rows = extract_fourr_action_rows(fourr_result, max_level=current_target_level)
    current_functions = [x for x in functions_payload.get("current_functions", []) if isinstance(x, dict) and normalize_ws(x.get("name", ""))]
    future_functions = [x for x in functions_payload.get("future_functions", []) if isinstance(x, dict) and normalize_ws(x.get("name", ""))]

    rows: List[Dict[str, str]] = []
    if action_rows:
        for action_row in action_rows:
            rows.append(dtv_make_row_from_action_item(action_row=action_row, domain_context=domain_context, current_target_level=current_target_level))
    else:
        for fn in current_functions[:8]:
            related = dtv_match_related_action_items(fn, action_titles, limit=1)
            rows.append(dtv_make_row_from_function(function_obj=fn, domain_context=domain_context, current_target_level=current_target_level, related_action_titles=related))

    current_summary = build_fallback_4r_context_summary_for_dtv(fourr_result)
    trust_boundary = build_fallback_target_boundary_for_dtv(current_target_level)
    system_type = normalize_ws(domain_context.get("system_type", sector or "system"))
    decisions_text = dtv_compose_list_text(domain_context.get("primary_decisions", []), "the intended operational decisions")
    data_sources = dtv_compose_list_text(domain_context.get("data_sources", []), "the available data sources")
    if baseline_level and baseline_level != current_target_level:
        role = (
            f"DTV should act as a verification, validation, and trust-evidence layer that supports the recommended {current_target_level} build target while first closing the lower-level trust-evidence gaps reflected by the current evidence baseline of {baseline_level}. "
            f"For this {system_type} use case, DTV should connect each lower-level and current-level 4R action item to concrete checks, evidence artifacts, and measurable acceptance criteria using data and records from {data_sources} where applicable."
        )
    else:
        role = (
            f"DTV should act as a verification, validation, and trust-evidence layer for the current {current_target_level or 'active'} 4R target. "
            f"For this {system_type} use case, that means connecting each current-level 4R action item to concrete checks, evidence artifacts, and measurable acceptance criteria so the digital twin can be trusted for {decisions_text}."
        )

    verification_guidance = list(dict.fromkeys([row["what_should_be_verified"] for row in rows]))
    validation_guidance = list(dict.fromkeys([row["what_should_be_validated"] for row in rows]))

    gaps = []
    if not domain_context.get("data_sources"):
        gaps.append("The use case does not clearly identify the data sources needed to support verification and validation.")
    if not domain_context.get("candidate_variables"):
        gaps.append("The use case does not clearly define the key variables needed for evidence-driven verification and validation.")
    if current_target_level == "R2":
        gaps.append("Replication cannot be trusted until the modeling platform, physical-to-digital mapping, live or recorded data integration, and controlled comparison cases are documented with acceptable deviation thresholds.")
        gaps.append("Scheduling, optimization, or predictive-maintenance outcomes cannot be validated until the required records, constraints, and comparison datasets are linked to the digital twin inputs and outputs.")
    elif current_target_level == "R1":
        gaps.append("Representation cannot be trusted until the selected variables, data sources, schemas, and system boundaries are explicitly reviewed and shown to support the intended decisions.")
    for action_row in action_rows:
        deps = normalize_ws(action_row.get("dependencies_or_gaps", ""))
        if deps:
            gaps.append(deps)
    for f in future_functions[:6]:
        reason = normalize_ws(f.get("reason_future", ""))
        if reason:
            gaps.append(reason)

    dtv_actions = []
    for row in rows[:12]:
        dtv_actions.append(f"{row['existing_4r_action_item']}: verify {row['what_should_be_verified'].lower()} Evidence: {row['evidence_to_collect']}. Acceptance criteria: {row['suggested_acceptance_criteria']}")

    future_work = []
    for f in future_functions[:8]:
        name = normalize_ws(f.get("name", ""))
        reason = normalize_ws(f.get("reason_future", ""))
        if name:
            future_work.append(f"{name}: {reason}" if reason else name)

    return {
        "section1_4r_context_summary": current_summary,
        "section2_dtv_role_for_this_use_case": role,
        "section3_current_target_trust_boundary": trust_boundary,
        "dtv_development_and_vv_table": rows,
        "verification_guidance": verification_guidance,
        "validation_guidance": validation_guidance,
        "gaps_and_risks": list(dict.fromkeys(gaps)),
        "dtv_aligned_action_items": dtv_actions,
        "section9_future_dtv_work_beyond_current_target": future_work,
    }


def run_dtv_assessment_addon(
    *,
    dtc_outdir: Path,
    log_path: Path,
    dtv_kb_path: Path,
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_outdir: Optional[Path],
    fourr_outdir: Optional[Path],
    fours_outdir: Optional[Path],
    extra_evidence: str,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    strict_generation: bool = False,
) -> Path:
    if fourr_outdir is None or not fourr_outdir.exists():
        raise RuntimeError("DTV assessment requires an existing 4R result directory. Do not skip 4R if you want to run DTV.")

    kb = load_dtv_kb(dtv_kb_path)
    outdir = dtc_outdir / f"{DTV_DIR_PREFIX}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    ensure_dir(outdir)
    dtaf_inputs = load_dtaf_4r_inputs(dtaf_outdir)
    fourr_inputs = load_4r_inputs_for_4s(fourr_outdir)
    fours_inputs = load_4s_inputs_for_dtv(fours_outdir)

    current_target_level = get_current_4r_target_level_for_dtv(fourr_inputs.get("result", {}))

    evidence_bundle = build_dtv_evidence_bundle(
        kb=kb,
        sector=sector,
        problem_statement=problem_statement,
        outputs=outputs,
        priorities=priorities,
        dtaf_inputs=dtaf_inputs,
        fourr_inputs=fourr_inputs,
        fours_inputs=fours_inputs,
        extra_evidence=extra_evidence,
    )

    # Generic, domain-adaptive DTV pipeline:
    # 1) extract domain context
    # 2) extract DT functions relevant to the current 4R boundary
    # 3) generate deterministic DTV rows from generic templates
    raw_obj: Dict[str, Any] = {}
    try:
        domain_context = dtv_extract_domain_context_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            sector=sector,
            problem_statement=problem_statement,
            fourr_result=fourr_inputs.get("result", {}),
            raw_outdir=outdir,
            stage_name="dtv_domain_context",
        )
    except Exception:
        if strict_generation:
            raise
        domain_context = dtv_extract_domain_context_fallback(
            sector=sector,
            problem_statement=problem_statement,
            fourr_result=fourr_inputs.get("result", {}),
        )

    try:
        function_inventory = dtv_extract_functions_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            problem_statement=problem_statement,
            current_target_level=current_target_level,
            domain_context=domain_context,
            fourr_result=fourr_inputs.get("result", {}),
            raw_outdir=outdir,
            stage_name="dtv_function_inventory",
        )
    except Exception:
        if strict_generation:
            raise
        function_inventory = dtv_extract_functions_fallback(
            problem_statement=problem_statement,
            current_target_level=current_target_level,
            fourr_result=fourr_inputs.get("result", {}),
            domain_context=domain_context,
        )

    raw_obj = {
        "domain_context": domain_context,
        "function_inventory": function_inventory,
    }

    result = dtv_generate_generic_result(
        kb=kb,
        sector=sector,
        problem_statement=problem_statement,
        fourr_result=fourr_inputs.get("result", {}),
        fours_result=fours_inputs.get("result", {}),
        domain_context=domain_context,
        functions_payload=function_inventory,
    )
    result = dtv_validate_result(result)
    if not result.get("section1_4r_context_summary"):
        result["section1_4r_context_summary"] = build_fallback_4r_context_summary_for_dtv(fourr_inputs.get("result", {}))
    if not result.get("section3_current_target_trust_boundary"):
        result["section3_current_target_trust_boundary"] = build_fallback_target_boundary_for_dtv(current_target_level)
    result = dtv_postprocess_result(result, fourr_inputs.get("result", {}), sector, problem_statement, current_target_level)

    write_text(outdir / "dtv_kb_compact.json", json.dumps(compact_dtv_kb_for_prompt(kb), indent=2))
    write_text(outdir / "dtv_inputs.json", json.dumps({
        "dtaf_inputs": dtaf_inputs,
        "fourr_inputs": fourr_inputs,
        "fours_inputs": fours_inputs,
        "selected_capabilities": compact_priorities_for_4s(priorities),
    }, indent=2))
    write_text(outdir / "dtv_evidence_bundle.txt", evidence_bundle)
    write_text(outdir / "dtv_domain_context.json", json.dumps(domain_context, indent=2))
    write_text(outdir / "dtv_function_inventory.json", json.dumps(function_inventory, indent=2))
    write_text(outdir / "dtv_assessment_raw.json", json.dumps(raw_obj, indent=2))
    write_text(outdir / "dtv_assessment_result.json", json.dumps(result, indent=2))
    write_text(outdir / "dtv_assessment_summary.md", dtv_result_to_markdown(result, current_target_level=current_target_level))

    append_jsonl(
        log_path,
        {
            "step": "DTV_assessment_addon",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "output_path": str((outdir / "dtv_assessment_summary.md").name),
        },
    )

    print("\nDTV assessment complete.")
    print(f"Saved: {outdir.resolve()}")
    print(f" - {outdir / 'dtv_assessment_summary.md'}")
    print(f" - {outdir / 'dtv_assessment_result.json'}\n")
    return outdir
