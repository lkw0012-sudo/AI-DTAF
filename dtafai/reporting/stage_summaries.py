"""reporting / stage_summaries responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
from dtafai.models.frameworks import get_4r_levels_in_order
from dtafai.utils.evidence import coerce_preferred_text

def fourr_result_to_markdown(result: Dict[str, Any], kb: Dict[str, Any]) -> str:
    levels = get_4r_levels_in_order(kb)
    lines = []
    recommended_level = str(result.get("recommended_target_level") or "R1")
    recommended_name = str(result.get("recommended_target_name") or recommended_level)
    current_level = str(result.get("current_supported_target_level") or recommended_level)
    current_name = str(result.get("current_supported_target_name") or current_level)
    next_level = str(result.get("near_term_next_target_level") or "").strip()
    next_name = str(result.get("near_term_next_target_name") or next_level).strip()
    explanation = f"The recommended pre-build 4R target for this use case is {recommended_level} ({recommended_name})."
    if current_level and current_level != recommended_level:
        explanation += f" The current evidence baseline is {current_level} ({current_name}), so some {recommended_level} evidence still needs to be produced during implementation."
    if next_level and next_level not in {recommended_level, current_level}:
        explanation += f" The next level beyond the current recommendation is {next_level} ({next_name}) once the remaining evidence and implementation gaps are closed."

    lines.append("# 4R Pre-Build Target Assessment")
    lines.append("")
    lines.append("This is a planning assessment for a digital twin before it is built. It distinguishes the recommended pre-build 4R target from the current evidence baseline, so the workflow can keep the intended build target while still showing which evidence is already explicit and which evidence is still missing.")
    lines.append("")
    lines.append("## Recommended Target Level")
    lines.append(f"- Recommended target level: **{recommended_level}** ({recommended_name})")
    lines.append(f"- Target support status: **{result.get('target_support_status', '')}**")
    if current_level:
        lines.append(f"- Current evidence baseline: **{current_level}** ({current_name})")
        lines.append(f"- Evidence baseline status: **{result.get('current_target_support_status', '')}**")
    lines.append(f"- Target confidence: **{result.get('target_confidence', '')}**")
    lines.append(f"- Explanation: {explanation}")
    if result.get("intended_target_note"):
        lines.append(f"- Intended target note: {result.get('intended_target_note')}")
    if next_level and next_level != recommended_level:
        lines.append(f"- Near-term next target beyond the recommendation: **{next_level}** ({next_name})")
    lines.append("")

    lines.append("## Planning Summary")
    plan_summary = coerce_preferred_text(result.get("tailored_planning_summary") or result.get("planning_summary") or "", preferred_keys=['planning_summary'])
    if plan_summary:
        if next_level and next_level != current_level:
            lines.append(f"The recommended build target is {recommended_level}. The current evidence baseline is {current_level}. {plan_summary}")
        else:
            lines.append(plan_summary)
    else:
        lines.append(f"The current supported target is {current_level}.")
    lines.append("")

    lines.append("## Desired Future Vision vs. Current Feasible Target")
    if current_level and current_level != recommended_level:
        lines.append(f"The recommended pre-build target is {recommended_level}, while the current evidence baseline is {current_level}. This means the workflow should keep aiming at {recommended_level} while explicitly tracking which gate evidence still needs to be produced during implementation.")
    elif next_level and next_level != recommended_level:
        lines.append(f"The recommended pre-build target is {recommended_level}. The next level beyond that is {next_level}. Future work beyond the recommendation should stay clearly separated from the current build boundary.")
    else:
        lines.append(coerce_preferred_text(result.get("desired_future_vision_vs_current_feasible_target") or "No separate future-vision note was generated.", preferred_keys=['gap_explanation','rationale','future_vision','current_feasible_target']))
    lines.append("")

    lines.append("## Feasible capabilities used")
    if result.get("feasible_capabilities_used"):
        lines.append("| Capability | Priority | Readiness |")
        lines.append("|---|---:|---:|")
        for item in result["feasible_capabilities_used"]:
            cap_label = f"{item.get('cap_id', '')} - {item.get('cap_name', '')}".replace("|", "\\|")
            lines.append(f"| {cap_label} | {item.get('priority', '')} | {float(item.get('readiness_score', 0.0) or 0.0):.2f} |")
    else:
        lines.append("- No feasible capability list was available from the Capability Feasibility Checklist.")
    lines.append("")

    lines.append("## 4R Level Support Status")
    lines.append("| 4R Level | Supported as Build Target | Evidence Strength | Main Reason | Key Gaps |")
    lines.append("|---|---|---|---|---|")
    for lvl in levels:
        lid = str(lvl["id"])
        st = result["level_status"].get(lid, {})
        evidence_strength = "strong" if st.get("current_supported") else ("partial" if st.get("partial_or_better", 0) > 0 else "weak")
        lvl_eval = result.get("level_evaluations", {}).get(lid, {})
        main_reason = (lvl_eval.get("summary", "") or "No strong supporting evidence.").replace("|", "\\|")
        gaps = []
        for g in lvl_eval.get("gate_scores", []):
            if int(g.get("score", 0)) < 2:
                gaps.append(str(g.get("criterion", "")))
        gap_text = "; ".join(gaps[:3]).replace("|", "\\|") if gaps else "None"
        if st.get('current_supported'):
            support_label = 'Yes'
        elif lid == recommended_level and str(result.get('target_support_status','')).lower().startswith('supported in planning'):
            support_label = 'Partial'
        elif st.get('planning_ready') or st.get('partial_or_better', 0) > 0:
            support_label = 'Partial'
        else:
            support_label = 'No'
        lines.append(f"| {lid} | {support_label} | {evidence_strength} | {main_reason} | {gap_text} |")
    lines.append("")

    complete_rows = result.get("comprehensive_action_items_to_reach_target", [])
    lines.append("## Complete Beginner Build Roadmap")
    if complete_rows:
        lines.append(f"This roadmap expands the short priority list into the full set of concrete tasks needed to build toward **{recommended_level}**. A beginner should treat each row as a work package with an artifact or evidence output, not as a quick reminder.")
        lines.append("")
        lines.append("| # | 4R Level | Build Step | Action Item | What the User Should Produce | Evidence or Acceptance Check |")
        lines.append("|---:|---|---|---|---|---|")
        for i, row in enumerate(complete_rows, 1):
            level = str(row.get("fourr_level", "")).replace("|", "/")
            step_bits = [str(row.get("step_id", "")).strip(), str(row.get("step_title", "")).strip()]
            step_label = " - ".join(x for x in step_bits if x).replace("|", "/")
            action = str(row.get("action_item", "")).replace("|", "/")
            produce = str(row.get("expected_output_or_evidence") or row.get("what_to_do") or "").replace("|", "/")
            acceptance = str(row.get("acceptance_check") or row.get("implementation_status") or "").replace("|", "/")
            lines.append(f"| {i} | {level} | {step_label} | {action} | {produce} | {acceptance} |")
    else:
        lines.append("- No complete build roadmap was generated.")
    lines.append("")

    lines.append("## Revised Gate Criteria Assessment")
    lines.append("| 4R Level | Gate Criterion | Score | Evidence | Rationale | Needed Improvement |")
    lines.append("|---|---|---:|---|---|---|")
    for lvl in levels:
        lid = str(lvl["id"])
        for g in result["level_evaluations"].get(lid, {}).get("gate_scores", []):
            evidence = (g.get("evidence", "") or "").replace("|", "\\|")
            rationale = (g.get("rationale", "") or "").replace("|", "\\|")
            criterion = (g.get("criterion", "") or "").replace("|", "\\|")
            score = int(g.get("score", 0))
            needed = "None" if score == 2 else ("Strengthen with direct, use-case-specific evidence and a reviewable deliverable." if score == 1 else "Add explicit evidence, data, or design detail before claiming support.")
            lines.append(f"| {lid} | {criterion} | {score} | {evidence} | {rationale} | {needed} |")
    lines.append("")

    tailored = result.get("tailored_action_items", {}) if isinstance(result.get("tailored_action_items", {}), dict) else {}
    lines.append("## Tailored 4R Action Items")
    if tailored.get("section4_tailored_4r_action_items"):
        lines.append("| 4R Level | Action Item | What to Do | Why It Matters | Use-Case-Specific Example | Required Data or Inputs | Expected Output or Evidence | Dependencies or Gaps |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for item in tailored.get("section4_tailored_4r_action_items", []):
            req = "; ".join(item.get("required_data_or_inputs", []))
            lines.append(
                f"| {item.get('fourr_level','')} | {item.get('action_item','').replace('|','/')} | {item.get('what_to_do','').replace('|','/')} | {item.get('why_it_matters','').replace('|','/')} | {item.get('use_case_specific_example','').replace('|','/')} | {req.replace('|','/')} | {item.get('expected_output_or_evidence','').replace('|','/')} | {item.get('dependencies_or_gaps','').replace('|','/')} |"
            )
    else:
        fallback_actions = result.get("priority_action_items_to_reach_target") or result.get("action_items_to_reach_target")
        if fallback_actions:
            for item in fallback_actions:
                lines.append(f"- {item}")
        else:
            lines.append("- No tailored 4R action items were generated.")
    lines.append("")

    lines.append("## Priority Action List")
    if tailored.get("section5_priority_action_list"):
        for i, item in enumerate(tailored.get("section5_priority_action_list", []), 1):
            lines.append(f"{i}. {item}")
    else:
        for i, item in enumerate(result.get("priority_action_items_to_reach_target") or result.get("action_items_to_reach_target", []), 1):
            lines.append(f"{i}. {item}")
    lines.append("")

    lines.append("## Missing Information or Data Gaps")
    gaps = tailored.get("section6_missing_information_or_data_gaps", []) or result.get("gaps_to_reach_target", [])
    if gaps:
        for item in gaps:
            lines.append(f"- {item}")
    else:
        lines.append("- None")
    lines.append("")

    future = tailored.get("section7_future_work_beyond_current_level", []) or result.get("future_work_beyond_current_level", [])
    if future or (next_level and next_level != current_level):
        lines.append("## Future Work Beyond Current 4R Level")
        if next_level and next_level != current_level:
            lines.append(f"- Advance from {current_level} to {next_level} by closing the remaining evidence and implementation gaps for the next level.")
        for item in future:
            lines.append(f"- {item}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def fours_result_to_markdown(result: Dict[str, Any], kb: Dict[str, Any], current_target_level: str = "") -> str:
    lines: List[str] = []
    lines.append("# 4S Simulation Classification")
    lines.append("")
    lines.append("This step uses the existing 4R output and selected digital twin capabilities to determine what simulation capability is needed. It does not redo 4R and it does not restart the digital twin development workflow.")
    lines.append("")

    target_level = str(current_target_level).strip().upper()
    target_label = target_level if target_level else "Current Target"
    lines.append("## Section 1: 4R Context Summary")
    lines.append("")
    lines.append(result.get("section1_4r_context_summary", "") or "No 4R context summary was produced.")
    lines.append("")

    lines.append("## Section 2: Recommended 4S Classification")
    lines.append("")
    lines.append(f"- **Recommended 4S level:** {result.get('recommended_4s_level', '')} ({result.get('recommended_4s_name', '')})")
    lines.append(f"- **Simulation required?:** {result.get('simulation_required', 'Partial')}")
    lines.append(f"- **Reason:** {result.get('reason', '')}")
    lines.append(f"- **Why S1 is included:** {result.get('why_s1_is_included', '')}")
    s2_label = "Why S2 is the near-term next target" if str(result.get('recommended_4s_level','')).strip().upper() == 'S1' else "Why S2 is the current target"
    lines.append(f"- **{s2_label}:** {result.get('why_s2_is_the_current_target', '')}")
    lines.append(f"- **Why S3 is future work:** {result.get('why_s3_is_future_work', '')}")
    lines.append(f"- **Why S4 is future work:** {result.get('why_s4_is_future_work', '')}")
    lines.append("")

    if target_level:
        lines.append(f"## Section 3: Current Feasible Simulation Target vs. Future Simulation Vision ({target_label})")
    else:
        lines.append("## Section 3: Current Feasible Simulation Target vs. Future Simulation Vision")
    lines.append("")
    lines.append(result.get("current_feasible_simulation_target_vs_future_simulation_vision", "") or "No current-versus-future simulation interpretation was produced.")
    lines.append("")

    lines.append("## Section 4: 4S Interpretation for This Use Case")
    lines.append("")
    lines.append("| 4S Level | Needed? | Use-Case-Specific Interpretation | Required Data or Model Evidence | Notes or Gaps |")
    lines.append("|---|---|---|---|---|")
    for row in result.get("interpretation_table", []):
        lvl = f"{row.get('level_id', '')} ({row.get('level_name', '')})"
        lines.append(
            f"| {lvl} | {row.get('needed', '')} | {row.get('use_case_specific_interpretation', '').replace('|', '/')} | {row.get('required_data_or_model_evidence', '').replace('|', '/')} | {row.get('notes_or_gaps', '').replace('|', '/')} |"
        )
    lines.append("")

    lines.append("## Section 5: Connection to Existing 4R Action Items")
    lines.append("")
    if result.get("connection_to_4r_action_items"):
        lines.append("| Existing 4R Action Item | Related 4S Level | How 4S Clarifies the Action Item | Use-Case-Specific Example |")
        lines.append("|---|---|---|---|")
        for row in result.get("connection_to_4r_action_items", []):
            lines.append(
                f"| {row.get('existing_4r_action_item', '').replace('|', '/')} | {row.get('related_4s_level', '')} | {row.get('how_4s_modifies_or_clarifies_the_action_item', '').replace('|', '/')} | {row.get('use_case_specific_example', '').replace('|', '/')} |"
            )
    else:
        lines.append("No specific 4R action items were linked to 4S in this run.")
    lines.append("")

    lines.append("## Section 6: Implementation Guidance")
    lines.append("")
    if result.get("implementation_guidance"):
        for item in result.get("implementation_guidance", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No additional 4S implementation guidance was generated.")
    lines.append("")

    lines.append("## Section 7: Gaps Before Advancing to Higher 4S Levels")
    lines.append("")
    if result.get("gaps_before_advancing_to_higher_4s_levels"):
        for item in result.get("gaps_before_advancing_to_higher_4s_levels", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No major gaps were listed for advancing to a higher 4S level.")
    lines.append("")

    return "\n".join(lines).strip() + "\n"


def dtv_result_to_markdown(result: Dict[str, Any], current_target_level: str = "") -> str:
    lines: List[str] = []
    lines.append("# Digital Twin V (DTV) Guidance")
    lines.append("")
    lines.append("This step uses the existing 4R output to explain how the proposed digital twin should be verified, validated, and trusted for the specific use case. It does not redo 4R and it does not replace the existing 4R development path.")
    lines.append("")
    target_level = str(current_target_level).strip().upper()
    target_label = target_level if target_level else "Current Target"
    lines.append("## Section 1: 4R Context Summary")
    lines.append("")
    lines.append(result.get("section1_4r_context_summary", "") or "No 4R context summary was produced.")
    lines.append("")
    lines.append("## Section 2: DTV Role for This Use Case")
    lines.append("")
    lines.append(result.get("section2_dtv_role_for_this_use_case", "") or "No DTV role description was produced.")
    lines.append("")
    lines.append(f"## Section 3: Current {target_label} Trust Boundary")
    lines.append("")
    lines.append(result.get("section3_current_target_trust_boundary", "") or "No current trust-boundary description was produced.")
    lines.append("")
    lines.append("## Section 4: DTV Development and V&V Table")
    lines.append("")
    if result.get("dtv_development_and_vv_table"):
        lines.append("| Existing 4R Action Item | DTV Stage or Focus Area | What Should Be Verified | What Should Be Validated | Evidence to Collect | Suggested Acceptance Criteria | Use-Case-Specific Example |")
        lines.append("|---|---|---|---|---|---|---|")
        for row in result.get("dtv_development_and_vv_table", []):
            lines.append(
                f"| {row.get('existing_4r_action_item', '').replace('|', '/')} | {row.get('dtv_stage_or_focus_area', '').replace('|', '/')} | {row.get('what_should_be_verified', '').replace('|', '/')} | {row.get('what_should_be_validated', '').replace('|', '/')} | {row.get('evidence_to_collect', '').replace('|', '/')} | {row.get('suggested_acceptance_criteria', '').replace('|', '/')} | {row.get('use_case_specific_example', '').replace('|', '/')} |"
            )
    else:
        lines.append("No DTV development and V&V rows were produced.")
    lines.append("")
    lines.append("## Section 5: Verification Guidance")
    lines.append("")
    if result.get("verification_guidance"):
        for item in result.get("verification_guidance", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No verification guidance was generated.")
    lines.append("")
    lines.append("## Section 6: Validation Guidance")
    lines.append("")
    if result.get("validation_guidance"):
        for item in result.get("validation_guidance", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No validation guidance was generated.")
    lines.append("")
    lines.append("## Section 7: Gaps and Risks")
    lines.append("")
    if result.get("gaps_and_risks"):
        for item in result.get("gaps_and_risks", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No major DTV gaps or risks were listed.")
    lines.append("")
    lines.append("## Section 8: DTV-Aligned Action Items")
    lines.append("")
    if result.get("dtv_aligned_action_items"):
        for item in result.get("dtv_aligned_action_items", []):
            lines.append(f"- {item}")
    else:
        lines.append("- No DTV-aligned action items were generated.")
    lines.append("")
    lines.append(f"## Section 9: Future DTV Work Beyond {target_label}")
    lines.append("")
    if result.get("section9_future_dtv_work_beyond_current_target"):
        for item in result.get("section9_future_dtv_work_beyond_current_target", []):
            lines.append(f"- {item}")
    else:
        lines.append(f"- No future DTV work beyond the current {target_label} boundary was listed.")
    lines.append("")
    return "\n".join(lines).strip() + "\n"
