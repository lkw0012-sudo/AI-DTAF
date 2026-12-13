"""pipeline / fourr_assessment responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from datetime import datetime, timezone
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import re
from dtafai.config import FOURR_DIR_PREFIX
from dtafai.feasibility.inputs import load_dtaf_4r_inputs
from dtafai.llm.client import repair_json_response_with_ollama, structured_json_chat
from dtafai.models.capabilities import CAP_NAME, CAP_ORDER
from dtafai.models.frameworks import fourr_safe_action_items_extract, fourr_validate_action_items, get_4r_levels_in_order
from dtafai.models.llm_schemas import FOURR_ACTION_ITEMS_SCHEMA, FOURR_LEVEL_SCORE_SCHEMA
from dtafai.pipeline.fourr_evidence import build_4r_criterion_evidence_index, compact_4r_kb_for_prompt, fourr_postprocess_evaluated, fourr_postprocess_result, fourr_postprocess_tailored_action_items, fourr_reconcile_evaluation_with_evidence, load_4r_kb
from dtafai.pipeline.fourr_planning import compact_4r_steps_up_to_target, fourr_action_level_order, fourr_build_comprehensive_action_items, fourr_comprehensive_action_strings, fourr_compute_result, fourr_ensure_tailored_actions_cover_target, fourr_select_action_items_through_target
from dtafai.reporting.stage_summaries import fourr_result_to_markdown
from dtafai.utils.files import append_jsonl, compact_dtc_outputs_for_prompt, ensure_dir, write_text, write_raw_json_response


def fourr_level_score_contract(kb: Dict[str, Any]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Bind generated scores to the criteria in this knowledge base, not array positions."""
    schema = deepcopy(FOURR_LEVEL_SCORE_SCHEMA)
    criteria_by_level = {}
    for level in get_4r_levels_in_order(kb):
        lid = str(level["id"])
        criteria = [str(c).strip() for c in level.get("minimum_gate_criteria", []) if str(c).strip()]
        criteria_by_level[lid] = {f"{lid}-G{i:02}": c for i, c in enumerate(criteria, 1)}
        gates = schema["properties"]["levels"]["properties"][lid]["properties"]["gate_scores"]
        gates.update(minItems=len(criteria), maxItems=len(criteria))
        gates["items"]["properties"]["criterion_id"] = {"type": "string", "enum": list(criteria_by_level[lid])}
        gates["items"]["properties"]["score"] = {"type": "integer", "enum": [0, 1, 2]}
        gates["items"]["required"].append("criterion_id")
    return schema, criteria_by_level


def fourr_generate_validated_scores(*, kb, messages, base_url, model, timeout, retries,
                                    raw_outdir, stage_name):
    """Retry response failures with the original evidence; never fill omitted scores."""
    from jsonschema import Draft202012Validator
    schema, criteria = fourr_level_score_contract(kb)
    request_messages = messages + [{"role": "user", "content": (
        "Include criterion_id in every gate score. Return each ID below exactly once in its level, "
        "including criteria with no supporting evidence. A score of 0 means you assessed that "
        "criterion and found no support; it is never a placeholder for an omitted assessment. "
        "Keep evidence and rationale concise. Criterion IDs and definitions:\n" + json.dumps(criteria, indent=2)
    )}]
    validator = Draft202012Validator(schema)
    for attempt in range(3):
        attempt_name = stage_name if attempt == 0 else f"{stage_name}_repair_{attempt}"
        try:
            out = structured_json_chat(
                base_url=base_url, model=model, messages=request_messages, schema=schema,
                max_tokens=6500, timeout=timeout, retries=retries,
                raw_outdir=raw_outdir, stage_name=attempt_name,
            )
            obj = fourr_safe_json_extract(out)
            error = next(validator.iter_errors(obj), None)
            if error:
                raise ValueError(f"{'/'.join(map(str, error.absolute_path))}: {error.message}")
            # Checks ID uniqueness and association as well as score and capability semantics.
            fourr_validate_evaluation(kb, obj)
            return obj
        except ValueError as error:
            write_raw_json_response(raw_outdir, attempt_name, str(error), suffix="validation_error")
            if attempt == 2:
                raise ValueError(
                    "4R AI response could not be validated after two automatic repair attempts. "
                    "No new assessment was published. This is an AI response problem, not a failed "
                    "4R criterion. Retry the 4R stage."
                ) from error
            request_messages = request_messages[:3] + [{"role": "user", "content": (
                "The previous response failed validation: " + str(error)[:4000] + "\n"
                "Regenerate the complete assessment using the original evidence and criterion IDs above. "
                "Correct the validation problem, assess every criterion exactly once, and do not invent "
                "evidence or insert default scores merely to complete the response. Return only JSON."
            )}]

def build_4r_evidence_bundle(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_summary_text: str,
    extra_evidence: str,
    feasible_capabilities: List[Dict[str, Any]],
    screen_results: List[Dict[str, Any]],
    criterion_evidence_index: Dict[str, Dict[str, Any]],
) -> str:
    priority_lines = [f"- {cid}: {lvl}" for cid, lvl in sorted(priorities.items(), key=lambda x: CAP_ORDER.get(x[0], 10_000))]
    feasible_lines = []
    for item in feasible_capabilities[:120]:
        feasible_lines.append(
            f"- {item['cap_id']} ({item.get('priority', '')}) - {item.get('cap_name', '')} | feasible_now={item.get('feasible_now', True)} | readiness={item.get('readiness_score', 0.0):.2f}"
        )

    blocked_lines = []
    for item in screen_results[:200]:
        if isinstance(item, dict) and not item.get("feasible_now"):
            blocked_lines.append(
                f"- {item.get('cap_id', '')} ({item.get('priority', '')}) - {item.get('cap_name', '')} | status={item.get('status', 'Not Feasible')} | readiness={item['readiness_score'] if item.get('readiness_score') is not None else 'Unknown'}"
            )

    compact_outputs = compact_dtc_outputs_for_prompt(outputs)
    parts = [
        "Assessment intent: This is a pre-build planning assessment. There is no current 4R maturity level yet because the digital twin has not been built. Determine the highest 4R target level that the proposed digital twin can realistically be built to, based on the feasible capabilities and planning evidence. Then give action items to reach that target level using those capabilities.",
        "Decision boundary: The DTAF feasible-capability list is authoritative readiness evidence. If feasible capabilities include representation/data capabilities plus model, simulation, live-data, or recorded-data capabilities that support comparing virtual behavior to real or recorded behavior, R2 should normally be treated as the recommended pre-build target while implementation evidence gaps remain tracked separately. R3 requires explicit prediction or scenario-exploration targets plus objective/decision variables. R4 requires explicit autonomy scope, human override boundaries, and trust/safety controls for action execution.",
        f"Sector: {sector}",
        "Problem statement:\n" + problem_statement.strip(),
        "Compact DTC output summaries:\n" + json.dumps(compact_outputs, indent=2),
        "Selected DTC capability priorities:\n" + "\n".join(priority_lines[:120]),
    ]
    if feasible_lines:
        parts.append("Feasible capabilities from the normalized capability feasibility assessment:\n" + "\n".join(feasible_lines))
    if blocked_lines:
        parts.append("Capabilities with unestablished or blocked readiness (unknown is not a zero score or evidence of infeasibility):\n" + "\n".join(blocked_lines[:80]))
    if dtaf_summary_text.strip():
        parts.append("Capability feasibility assessment summary:\n" + dtaf_summary_text[:5000])
    if extra_evidence.strip():
        parts.append("Additional user-provided 4R evidence:\n" + extra_evidence[:8000])
    return "\n\n".join(parts)


def fourr_safe_json_extract(s: str) -> Dict[str, Any]:
    s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, flags=re.S)
    if not m:
        raise ValueError("Model did not return JSON for the 4R assessment")
    return json.loads(m.group(0))


def fourr_generate_level_scores_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    kb: Dict[str, Any],
    evidence_bundle: str,
    raw_outdir: Optional[Path] = None,
    stage_name: str = "4r_level_scores",
) -> Dict[str, Any]:
    kb_compact = compact_4r_kb_for_prompt(kb)
    level_ids = [lvl["id"] for lvl in kb_compact["levels"]]

    messages = [
        {
            "role": "system",
            "content": (
                "Return ONLY JSON. This is a pre-build 4R target assessment for a planned digital twin. "
                "There is no current 4R level because the digital twin has not been built yet. "
                "Use the feasible capabilities and planning evidence to judge which 4R level the planned twin can realistically target. "
                "The evidence bundle includes criterion-specific snippets mined from Step 0 to Step 3. Use those mined snippets first before calling something a gap. "
                "If the earlier outputs already define or describe a criterion, do not list that criterion as a missing gap. "
                "Be conservative, but do not ignore explicit evidence that appears in the prior-step outputs. "
                "Use the scoring rule exactly: 0 = no evidence, 1 = partial or implied evidence, 2 = clear explicit evidence. "
                "Do not assign a 2 unless the evidence clearly and directly supports the gate criterion."
            ),
        },
        {
            "role": "user",
            "content": (
                "Assess the provided evidence against the supplied 4R knowledge base.\n\n"
                "Output JSON EXACTLY in this shape:\n"
                "{\n"
                '  "planning_summary": "...",\n'
                '  "risks_or_notes": ["..."],\n'
                '  "levels": {\n'
                '    "R1": {\n'
                '      "summary": "...",\n'
                '      "supporting_capabilities": ["DS.AI", "UX.BV"],\n'
                '      "gate_scores": [\n'
                '        {"score": 0, "evidence": "...", "rationale": "..."}\n'
                "      ],\n"
                '      "action_items_tailored": ["..."]\n'
                "    },\n"
                '    "R2": {"summary": "...", "supporting_capabilities": [...], "gate_scores": [...], "action_items_tailored": [...]},\n'
                '    "R3": {"summary": "...", "supporting_capabilities": [...], "gate_scores": [...], "action_items_tailored": [...]},\n'
                '    "R4": {"summary": "...", "supporting_capabilities": [...], "gate_scores": [...], "action_items_tailored": [...]}\n'
                "  }\n"
                "}\n\n"
                "Rules:\n"
                "- This is NOT a current maturity assessment. Treat it as a pre-build planning and target-level assessment.\n"
                "- Keep gate_scores in the exact same order as the minimum_gate_criteria listed for each level.\n"
                "- Each gate_scores list must have the same number of items as that level's minimum_gate_criteria.\n"
                "- supporting_capabilities must only include feasible capabilities that directly support the level.\n"
                "- Treat the DTAF feasible-capability list as readiness evidence for what can be built now; do not ignore it when deciding R1 versus R2.\n"
                "- Keep recommended target and current evidence baseline separate: missing implementation artifacts should become action items/gaps, not automatically lower the recommended pre-build target.\n"
                "- Do not recommend R3 or R4 from aspirational language alone. R3 needs explicit prediction/scenario targets and decision variables; R4 needs explicit autonomy scope, override rules, and trust/safety controls.\n"
                "- action_items_tailored should explain what to do to REACH that level using the feasible capabilities and planned architecture.\n"
                "- Keep action items specific, concise, and implementation oriented.\n"
                "- Evidence should be short and quote-like, but paraphrased.\n"
                "- Rationale should be brief and specific.\n"
                "- Note important uncertainty in risks_or_notes.\n\n"
                f"4R knowledge base:\n{json.dumps(kb_compact, indent=2)}\n\n"
                f"Level order: {level_ids}\n\n"
                f"Evidence bundle:\n{evidence_bundle}"
            ),
        },
    ]

    from dtafai.llm.providers import STRICT_ARTIFACT_SCHEMAS
    if STRICT_ARTIFACT_SCHEMAS.get():
        return fourr_generate_validated_scores(
            kb=kb, messages=messages, base_url=base_url, model=model, timeout=timeout,
            retries=retries, raw_outdir=raw_outdir, stage_name=stage_name,
        )

    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=FOURR_LEVEL_SCORE_SCHEMA,
        max_tokens=3800,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        return fourr_safe_json_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=FOURR_LEVEL_SCORE_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=3800,
        )
        try:
            return fourr_safe_json_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"4R level JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error


def fourr_validate_evaluation(kb: Dict[str, Any], obj: Dict[str, Any]) -> Dict[str, Any]:
    from dtafai.llm.providers import STRICT_ARTIFACT_SCHEMAS
    level_defs = get_4r_levels_in_order(kb)
    levels_obj = obj.get("levels", {}) if isinstance(obj, dict) else {}
    out_levels: Dict[str, Any] = {}
    known_caps = set(CAP_NAME.keys())

    for lvl in level_defs:
        lid = str(lvl.get("id"))
        criteria = [str(x).strip() for x in lvl.get("minimum_gate_criteria", []) if str(x).strip()]
        src = levels_obj.get(lid, {}) if isinstance(levels_obj, dict) else {}
        raw_gates = src.get("gate_scores", []) if isinstance(src, dict) else []
        # Older saved responses have positional scores. New responses carry IDs;
        # validate the complete ID set before putting them in knowledge-base order.
        identified = isinstance(raw_gates, list) and any(isinstance(g, dict) and "criterion_id" in g for g in raw_gates)
        if identified:
            expected_ids = [f"{lid}-G{i:02}" for i in range(1, len(criteria) + 1)]
            actual_ids = [g.get("criterion_id") if isinstance(g, dict) else None for g in raw_gates]
            if (any(not isinstance(cid, str) for cid in actual_ids)
                    or len(actual_ids) != len(expected_ids) or set(actual_ids) != set(expected_ids)):
                raise ValueError(f"4R {lid}: each criterion ID must appear exactly once: {', '.join(expected_ids)}.")
            by_id = {g["criterion_id"]: g for g in raw_gates}
            raw_gates = [by_id[cid] for cid in expected_ids]
        if STRICT_ARTIFACT_SCHEMAS.get():
            if len(raw_gates) != len(criteria):
                raise ValueError(f"4R {lid}: expected {len(criteria)} gate scores, received {len(raw_gates)}.")
            if any(not isinstance(g, dict) or type(g.get('score')) is not int or g['score'] not in {0,1,2} for g in raw_gates):
                raise ValueError(f"4R {lid}: gate scores must be integers from 0 to 2.")
            if set(src.get('supporting_capabilities',[])) - known_caps:
                raise ValueError(f"4R {lid}: unknown supporting capability ID.")
        normalized = []

        for i, criterion in enumerate(criteria):
            gate = raw_gates[i] if isinstance(raw_gates, list) and i < len(raw_gates) and isinstance(raw_gates[i], dict) else {}
            score = gate.get("score", 0)
            if isinstance(score, str) and score.isdigit():
                score = int(score)
            if score not in {0, 1, 2}:
                score = 0
            normalized.append({
                **({"criterion_id": gate["criterion_id"]} if identified else {}),
                "criterion": criterion,
                "score": score,
                "evidence": str(gate.get("evidence", "")).strip(),
                "rationale": str(gate.get("rationale", "")).strip(),
            })

        supporting_caps = src.get("supporting_capabilities", []) if isinstance(src, dict) else []
        if not isinstance(supporting_caps, list):
            supporting_caps = []
        supporting_caps = [str(x).strip() for x in supporting_caps if str(x).strip() in known_caps]
        supporting_caps = list(dict.fromkeys(supporting_caps))

        tailored = src.get("action_items_tailored", []) if isinstance(src, dict) else []
        if not isinstance(tailored, list):
            tailored = []
        tailored = [str(x).strip() for x in tailored if str(x).strip()]
        tailored = tailored[:12]

        out_levels[lid] = {
            "summary": str(src.get("summary", "")).strip() if isinstance(src, dict) else "",
            "supporting_capabilities": supporting_caps,
            "gate_scores": normalized,
            "action_items_tailored": tailored,
        }

    risks = obj.get("risks_or_notes", []) if isinstance(obj, dict) else []
    if not isinstance(risks, list):
        risks = [str(risks)]

    return {
        "planning_summary": str(obj.get("planning_summary", obj.get("evidence_summary", ""))).strip() if isinstance(obj, dict) else "",
        "risks_or_notes": [str(x).strip() for x in risks if str(x).strip()],
        "levels": out_levels,
    }


def fourr_build_tailored_action_items_prompt(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    evaluated: Dict[str, Any],
    result: Dict[str, Any],
    dtaf_inputs: Dict[str, Any],
    criterion_evidence_index: Dict[str, Any],
    extra_evidence: str,
) -> str:
    target_id = str(result.get("recommended_target_level", "R1"))
    step_bundle = compact_4r_steps_up_to_target(kb, target_id)
    compact_outputs = compact_dtc_outputs_for_prompt(outputs)
    feasible_caps = result.get("feasible_capabilities_used", []) or []
    feasible_lines = []
    for item in feasible_caps[:120]:
        if not isinstance(item, dict):
            continue
        feasible_lines.append(
            f"- {item.get('cap_id','')} ({item.get('priority','')}) - {item.get('cap_name','')} | readiness={float(item.get('readiness_score',0.0) or 0.0):.2f}"
        )
    lines = [
        f"Use case sector: {sector}",
        "Use case description:\n" + problem_statement.strip(),
        "Target 4R level and justification:\n" + json.dumps({
            "recommended_target_level": result.get("recommended_target_level"),
            "recommended_target_name": result.get("recommended_target_name"),
            "highest_supported_target_level": result.get("highest_supported_target_level"),
            "target_support_status": result.get("target_support_status"),
            "target_confidence": result.get("target_confidence"),
            "planning_summary": result.get("planning_summary", ""),
            "criteria_supported_for_target": result.get("criteria_supported_for_target", []),
            "gaps_to_reach_target": result.get("gaps_to_reach_target", []),
        }, indent=2),
        "Selected digital twin capabilities (feasible capabilities):\n" + ("\n".join(feasible_lines) if feasible_lines else "None"),
        "Compact DTC output summaries:\n" + json.dumps(compact_outputs, indent=2),
        "4R database steps for the required levels:\n" + json.dumps(step_bundle, indent=2),
        "4R evaluation details by level:\n" + json.dumps(evaluated.get("levels", {}), indent=2),
        "Criterion-specific evidence index:\n" + json.dumps(criterion_evidence_index, indent=2)[:12000],
    ]
    if dtaf_inputs.get("summary_text"):
        lines.append("Capability feasibility assessment summary:\n" + str(dtaf_inputs.get("summary_text", ""))[:5000])
    if extra_evidence.strip():
        lines.append("Additional user-provided evidence:\n" + extra_evidence[:5000])
    return "\n\n".join(lines)


def fourr_generate_tailored_action_items_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    prompt_bundle: str,
    raw_outdir: Optional[Path] = None,
    stage_name: str = "4r_tailored_action_items",
) -> Dict[str, Any]:
    messages = [
        {
            "role": "system",
            "content": (
                "Return ONLY JSON. You are improving a generated 4R Digital Twin Framework output inside a larger Digital Twin Analytical Framework workflow. "
                "Do not redo the 4R classification. Keep the recommended target level unless the evidence clearly contradicts it. "
                "Preserve the useful structure of the current output, but improve the specificity, scoring discipline, and use-case tailoring. "
                "Do not simply repeat database steps or generic framework language. Translate each relevant 4R step into practical implementation guidance for the actual system. "
                "Every example, data reference, and action item must be specific to the provided use case and sector. Remove unrelated examples carried over from other domains or prior case studies. "
                "Use the scoring rule exactly: 0 = not supported, 1 = partially supported or implied, 2 = clearly supported. Do not assign a 2 unless the evidence clearly and directly supports the gate criterion. Weak or vague evidence must stay partial or be marked as a gap."
            ),
        },
        {
            "role": "user",
            "content": (
                "Revise the current 4R output so it becomes a stronger, clearer, and more use-case-specific 4R target assessment and action-item plan.\n\n"
                "Important improvement goals:\n"
                "1. Keep the recommended target level unless the evidence clearly contradicts it.\n"
                "2. Do not redo the entire 4R classification from scratch.\n"
                "3. Preserve the useful structure of the current output, but improve the quality and specificity.\n"
                "4. Make the output specific to the actual use case.\n"
                "5. Replace unrelated examples with system-specific examples from the use case and available data.\n"
                "6. Improve every action item so it answers: what exactly should be done, what data/system/model/interface it involves, why it matters for the target level, what output or evidence should be produced, and what gap remains if needed detail is missing.\n\n"
                "Do not copy framework database examples or generic phase wording as final action items. Treat framework text as examples of the type of work to perform, then translate it into the user's specific digital twin, selected features, data sources, decisions, and trust evidence.\n\n"
                "Evidence and scoring rules:\n"
                "- Check consistency between scores, evidence, and rationale.\n"
                "- If the evidence only implies support, score it as partial rather than fully supported.\n"
                "- Do not say a criterion is supported if the evidence does not directly support it.\n"
                "- If the output says R1 is supported, make sure the evidence actually supports purpose, scope, boundaries, variables, data collection, storage, and data quality.\n"
                "- If the use case describes R3 or R4 goals such as prediction, optimization, or automated decision-making, but the feasible target is R1 or R2, clearly explain the distinction between the desired future vision and the current feasible build target.\n\n"
                "Action item improvement rules:\n"
                "- Do not repeat the same action item under multiple 4R levels unless it has a different purpose at each level.\n"
                "- Include action items for every level from R1 through the recommended target level, in order.\n"
                "- Do not put action rows above the recommended target level in section4_tailored_4r_action_items.\n"
                "- If the recommended target is R2, section4_tailored_4r_action_items may include only R1 and R2 rows; R3 and R4 belong only in section7_future_work_beyond_current_level.\n"
                "- If the recommended target is R3 or R4, R3/R4 action items are part of the current target plan and must not be omitted or labeled as future work.\n"
                "- Only label R3 or R4 action items as future work when those levels are beyond the recommended target level.\n"
                "- Every action item must include a use-case-specific example and expected output or evidence.\n"
                "- If data is missing, identify the gap instead of pretending it exists.\n\n"
                "Output JSON EXACTLY in this shape:\n"
                "{\n"
                '  "section1_4r_target_summary": "...",\n'
                '  "section2_planning_summary": "...",\n'
                '  "section3_desired_future_vision_vs_current_feasible_target": "...",\n'
                '  "section4_tailored_4r_action_items": [\n'
                "    {\n"
                '      "fourr_level": "R1",\n'
                '      "action_item": "...",\n'
                '      "what_to_do": "...",\n'
                '      "why_it_matters": "...",\n'
                '      "use_case_specific_example": "...",\n'
                '      "required_data_or_inputs": ["..."],\n'
                '      "expected_output_or_evidence": "...",\n'
                '      "dependencies_or_gaps": "..."\n'
                "    }\n"
                "  ],\n"
                '  "section5_priority_action_list": ["..."],\n'
                '  "section6_missing_information_or_data_gaps": ["..."],\n'
                '  "section7_future_work_beyond_current_level": ["..."]\n'
                "}\n\n"
                "Quality check before finalizing your JSON:\n"
                "- All examples must be specific to the actual use case.\n"
                "- Unrelated examples must be removed.\n"
                "- Scores, evidence, and rationale must remain consistent with the current 4R assessment evidence bundle.\n"
                "- Weak evidence items must stay partial or be listed as gaps.\n"
                "- Action items must be practical, implementation-oriented, and tied to the selected capabilities.\n"
                "- Each action item must explain what evidence should be produced.\n"
                "- The output must clearly separate the current feasible target from future ambitions beyond that level.\n\n"
                f"Inputs:\n{prompt_bundle}"
            ),
        },
    ]
    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=FOURR_ACTION_ITEMS_SCHEMA,
        max_tokens=4200,
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        return fourr_safe_action_items_extract(out)
    except Exception as first_error:
        repaired = repair_json_response_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            raw_text=out,
            schema=FOURR_ACTION_ITEMS_SCHEMA,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
            max_tokens=4200,
        )
        try:
            return fourr_safe_action_items_extract(repaired)
        except Exception as repair_error:
            raise ValueError(f"4R action item JSON failed after repair. Initial error: {first_error}; repair error: {repair_error}") from repair_error


def fourr_attach_tailored_action_items(
    result: Dict[str, Any],
    tailored: Dict[str, Any],
    max_actions: int,
) -> Dict[str, Any]:
    result = dict(result)
    tailored = fourr_ensure_tailored_actions_cover_target(result, tailored)
    short_items = fourr_select_action_items_through_target(result, tailored, max_actions=max_actions)
    comprehensive_rows = result.get("comprehensive_action_items_to_reach_target", [])
    if not isinstance(comprehensive_rows, list) or not comprehensive_rows:
        comprehensive_rows = fourr_build_comprehensive_action_items(result)
    comprehensive_strings = fourr_comprehensive_action_strings(comprehensive_rows)
    if comprehensive_rows:
        result["comprehensive_action_items_to_reach_target"] = comprehensive_rows
    if comprehensive_strings:
        result["action_items_to_reach_target"] = comprehensive_strings
    if short_items:
        result["priority_action_items_to_reach_target"] = short_items
        levels = fourr_action_level_order(result)
        priority_items = tailored.get("section5_priority_action_list", [])
        priority_text = " ".join(str(x) for x in priority_items).upper() if isinstance(priority_items, list) else ""
        if not isinstance(priority_items, list) or any(level_id not in priority_text for level_id in levels):
            tailored["section5_priority_action_list"] = short_items
    result["tailored_action_items"] = tailored
    if tailored.get("section6_missing_information_or_data_gaps"):
        result["missing_information_or_data_gaps"] = tailored.get("section6_missing_information_or_data_gaps", [])
    if tailored.get("section1_4r_target_summary"):
        result["target_action_summary"] = tailored.get("section1_4r_target_summary", "")
    if tailored.get("section2_planning_summary"):
        result["tailored_planning_summary"] = tailored.get("section2_planning_summary", "")
    if tailored.get("section3_desired_future_vision_vs_current_feasible_target"):
        result["desired_future_vision_vs_current_feasible_target"] = tailored.get("section3_desired_future_vision_vs_current_feasible_target", "")
    if tailored.get("section5_priority_action_list"):
        result["priority_action_list"] = tailored.get("section5_priority_action_list", [])
    if tailored.get("section7_future_work_beyond_current_level"):
        result["future_work_beyond_current_level"] = tailored.get("section7_future_work_beyond_current_level", [])
    return result


def run_4r_assessment_addon(
    *,
    dtc_outdir: Path,
    log_path: Path,
    fourr_kb_path: Path,
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_outdir: Optional[Path],
    extra_evidence: str,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    max_actions: int,
    intended_target_level: Optional[str] = None,
    strict_generation: bool = False,
) -> Path:
    kb = load_4r_kb(fourr_kb_path)
    outdir = dtc_outdir / f"{FOURR_DIR_PREFIX}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    ensure_dir(outdir)
    dtaf_inputs = load_dtaf_4r_inputs(dtaf_outdir)
    criterion_evidence_index = build_4r_criterion_evidence_index(
        kb=kb,
        sector=sector,
        problem_statement=problem_statement,
        outputs=outputs,
        priorities=priorities,
        dtaf_summary_text=dtaf_inputs.get("summary_text", ""),
        extra_evidence=extra_evidence,
        feasible_capabilities=dtaf_inputs.get("feasible_capabilities", []),
    )
    evidence_bundle = build_4r_evidence_bundle(
        kb=kb,
        sector=sector,
        problem_statement=problem_statement,
        outputs=outputs,
        priorities=priorities,
        dtaf_summary_text=dtaf_inputs.get("summary_text", ""),
        extra_evidence=extra_evidence,
        feasible_capabilities=dtaf_inputs.get("feasible_capabilities", []),
        screen_results=dtaf_inputs.get("screen_results", []),
        criterion_evidence_index=criterion_evidence_index,
    )

    raw_obj = fourr_generate_level_scores_with_ollama(
        base_url=base_url,
        model=model,
        timeout=timeout,
        retries=retries,
        kb=kb,
        evidence_bundle=evidence_bundle,
        raw_outdir=outdir,
        stage_name="4r_level_scores",
    )
    evaluated = fourr_validate_evaluation(kb, raw_obj)
    evaluated = fourr_reconcile_evaluation_with_evidence(
        kb=kb,
        evaluated=evaluated,
        criterion_evidence_index=criterion_evidence_index,
    )
    evaluated = fourr_postprocess_evaluated(evaluated, sector, problem_statement)
    # Model suggestions cannot promote capabilities whose normalized readiness
    # was not established by the selected feasibility provider.
    feasible_ids = {row["cap_id"] for row in dtaf_inputs.get("feasible_capabilities", [])}
    for level in evaluated.get("levels", {}).values():
        proposed = level.get("supporting_capabilities", [])
        excluded = [cid for cid in proposed if cid not in feasible_ids]
        if excluded:
            level["unverified_supporting_capabilities"] = excluded
            level["supporting_capabilities"] = [cid for cid in proposed if cid in feasible_ids]
            evaluated.setdefault("risks_or_notes", []).append("Excluded unverified model-suggested supporting capabilities: " + ", ".join(excluded))
    result = fourr_compute_result(
        kb=kb,
        evaluated=evaluated,
        feasible_capabilities=dtaf_inputs.get("feasible_capabilities", []),
        sector=sector,
        problem_statement=problem_statement,
        max_actions=max_actions,
        intended_target_level=intended_target_level,
    )
    result = fourr_postprocess_result(result, sector, problem_statement)

    tailored_action_raw: Dict[str, Any] = {}
    tailored_action_items: Dict[str, Any] = {}
    try:
        action_prompt_bundle = fourr_build_tailored_action_items_prompt(
            kb=kb,
            sector=sector,
            problem_statement=problem_statement,
            outputs=outputs,
            evaluated=evaluated,
            result=result,
            dtaf_inputs=dtaf_inputs,
            criterion_evidence_index=criterion_evidence_index,
            extra_evidence=extra_evidence,
        )
        tailored_action_raw = fourr_generate_tailored_action_items_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            prompt_bundle=action_prompt_bundle,
            raw_outdir=outdir,
            stage_name="4r_tailored_action_items",
        )
        tailored_action_items = fourr_validate_action_items(tailored_action_raw)
        tailored_action_items = fourr_postprocess_tailored_action_items(tailored_action_items, sector, problem_statement)
        result = fourr_attach_tailored_action_items(result, tailored_action_items, max_actions=max_actions)
        result = fourr_postprocess_result(result, sector, problem_statement)
    except Exception as e:
        if strict_generation:
            raise
        print(f"[warn] tailored 4R action item generation failed: {e}")
        action_prompt_bundle = ""

    write_text(outdir / "4r_kb_compact.json", json.dumps(compact_4r_kb_for_prompt(kb), indent=2))
    write_text(outdir / "4r_evidence_bundle.txt", evidence_bundle)
    write_text(outdir / "4r_criterion_evidence_index.json", json.dumps(criterion_evidence_index, indent=2))
    write_text(outdir / "4r_capability_feasibility_inputs.json", json.dumps(dtaf_inputs, indent=2))
    write_text(outdir / "4r_assessment_raw.json", json.dumps(raw_obj, indent=2))
    write_text(outdir / "4r_assessment_evaluated.json", json.dumps(evaluated, indent=2))
    if action_prompt_bundle:
        write_text(outdir / "4r_action_items_prompt_bundle.txt", action_prompt_bundle)
    if tailored_action_raw:
        write_text(outdir / "4r_action_items_raw.json", json.dumps(tailored_action_raw, indent=2))
    if tailored_action_items:
        write_text(outdir / "4r_action_items_validated.json", json.dumps(tailored_action_items, indent=2))
    write_text(outdir / "4r_assessment_result.json", json.dumps(result, indent=2))
    write_text(outdir / "4r_assessment_summary.md", fourr_result_to_markdown(result, kb))

    append_jsonl(
        log_path,
        {
            "step": "4R_assessment_addon",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "output_path": str((outdir / "4r_assessment_summary.md").name),
        },
    )

    print("\n4R assessment complete.")
    print(f"Saved: {outdir.resolve()}")
    print(f" - {outdir / '4r_assessment_summary.md'}")
    print(f" - {outdir / '4r_assessment_result.json'}\n")
    return outdir
