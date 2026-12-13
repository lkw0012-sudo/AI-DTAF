"""pipeline / fourr_evidence responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
import re
from dtafai.models.capabilities import CAP_ORDER
from dtafai.models.frameworks import get_4r_levels_in_order
from dtafai.utils.evidence import audit_score_with_evidence, build_use_case_example, default_expected_evidence, sanitize_domain_text
from dtafai.utils.files import read_json, read_text

def fourr_postprocess_evaluated(evaluated: Dict[str, Any], sector: str, problem_statement: str) -> Dict[str, Any]:
    evaluated = dict(evaluated or {})
    evaluated['planning_summary'] = sanitize_domain_text(evaluated.get('planning_summary', ''), sector, problem_statement)
    risks = []
    for item in evaluated.get('risks_or_notes', []):
        txt = sanitize_domain_text(item, sector, problem_statement)
        if txt:
            risks.append(txt)
    evaluated['risks_or_notes'] = risks
    levels = evaluated.get('levels', {}) if isinstance(evaluated.get('levels', {}), dict) else {}
    for lid, lvl in levels.items():
        if not isinstance(lvl, dict):
            continue
        lvl['summary'] = sanitize_domain_text(lvl.get('summary', ''), sector, problem_statement)
        new_gates = []
        for gate in lvl.get('gate_scores', []):
            if not isinstance(gate, dict):
                continue
            score, evidence, rationale = audit_score_with_evidence(
                gate.get('score', 0),
                gate.get('evidence', ''),
                gate.get('rationale', ''),
                sector,
                problem_statement,
            )
            evidence = sanitize_domain_text(evidence, sector, problem_statement)
            rationale = sanitize_domain_text(rationale, sector, problem_statement)
            if score == 2 and not evidence:
                score = 1 if rationale else 0
            new_gates.append({
                **({'criterion_id': gate['criterion_id']} if 'criterion_id' in gate else {}),
                'criterion': str(gate.get('criterion', '')).strip(),
                'score': score,
                'evidence': evidence,
                'rationale': rationale,
            })
        lvl['gate_scores'] = new_gates
        lvl['action_items_tailored'] = [sanitize_domain_text(x, sector, problem_statement) for x in lvl.get('action_items_tailored', []) if sanitize_domain_text(x, sector, problem_statement)]
    evaluated['levels'] = levels
    return evaluated


def fourr_postprocess_tailored_action_items(tailored: Dict[str, Any], sector: str, problem_statement: str) -> Dict[str, Any]:
    if not isinstance(tailored, dict):
        return {}
    out = dict(tailored)
    out['section1_4r_target_summary'] = sanitize_domain_text(out.get('section1_4r_target_summary', ''), sector, problem_statement)
    out['section2_planning_summary'] = sanitize_domain_text(out.get('section2_planning_summary', ''), sector, problem_statement)
    out['section3_desired_future_vision_vs_current_feasible_target'] = sanitize_domain_text(out.get('section3_desired_future_vision_vs_current_feasible_target', ''), sector, problem_statement)
    items = []
    for item in out.get('section4_tailored_4r_action_items', []):
        if not isinstance(item, dict):
            continue
        action_item = sanitize_domain_text(item.get('action_item', ''), sector, problem_statement)
        what = sanitize_domain_text(item.get('what_to_do', ''), sector, problem_statement, action_item)
        why = sanitize_domain_text(item.get('why_it_matters', ''), sector, problem_statement)
        example = sanitize_domain_text(item.get('use_case_specific_example', ''), sector, problem_statement, action_item)
        if not example:
            example = build_use_case_example(sector, problem_statement, action_item)
        req = [sanitize_domain_text(x, sector, problem_statement) for x in item.get('required_data_or_inputs', []) if sanitize_domain_text(x, sector, problem_statement)]
        expected = sanitize_domain_text(item.get('expected_output_or_evidence', ''), sector, problem_statement)
        if not expected:
            expected = default_expected_evidence(action_item or what, sector, problem_statement)
        deps = sanitize_domain_text(item.get('dependencies_or_gaps', ''), sector, problem_statement)
        items.append({
            'fourr_level': str(item.get('fourr_level', '')).strip(),
            'action_item': action_item,
            'what_to_do': what,
            'why_it_matters': why,
            'use_case_specific_example': example,
            'required_data_or_inputs': req,
            'expected_output_or_evidence': expected,
            'dependencies_or_gaps': deps,
        })
    out['section4_tailored_4r_action_items'] = items
    out['section5_priority_action_list'] = [sanitize_domain_text(x, sector, problem_statement) for x in out.get('section5_priority_action_list', []) if sanitize_domain_text(x, sector, problem_statement)]
    out['section6_missing_information_or_data_gaps'] = [sanitize_domain_text(x, sector, problem_statement) for x in out.get('section6_missing_information_or_data_gaps', []) if sanitize_domain_text(x, sector, problem_statement)]
    out['section7_future_work_beyond_current_level'] = [sanitize_domain_text(x, sector, problem_statement) for x in out.get('section7_future_work_beyond_current_level', []) if sanitize_domain_text(x, sector, problem_statement)]
    return out


def fourr_postprocess_result(result: Dict[str, Any], sector: str, problem_statement: str) -> Dict[str, Any]:
    result = dict(result or {})
    result['sector'] = sector
    result['problem_statement'] = problem_statement
    for key in ['planning_summary', 'target_action_summary', 'tailored_planning_summary', 'desired_future_vision_vs_current_feasible_target', 'intended_target_note']:
        result[key] = sanitize_domain_text(result.get(key, ''), sector, problem_statement)
    result['criteria_supported_for_target'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('criteria_supported_for_target', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['gaps_to_reach_target'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('gaps_to_reach_target', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['action_items_to_reach_target'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('action_items_to_reach_target', []) if sanitize_domain_text(x, sector, problem_statement)]
    result['priority_action_items_to_reach_target'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('priority_action_items_to_reach_target', []) if sanitize_domain_text(x, sector, problem_statement)]
    comprehensive_rows = []
    for row in result.get('comprehensive_action_items_to_reach_target', []):
        if not isinstance(row, dict):
            continue
        cleaned = dict(row)
        for key in [
            'level_goal',
            'action_item',
            'what_to_do',
            'why_it_matters',
            'beginner_guidance',
            'use_case_specific_example',
            'expected_output_or_evidence',
            'acceptance_check',
            'implementation_status',
        ]:
            cleaned[key] = sanitize_domain_text(cleaned.get(key, ''), sector, problem_statement)
        cleaned['required_data_or_inputs'] = [
            sanitize_domain_text(x, sector, problem_statement)
            for x in cleaned.get('required_data_or_inputs', [])
            if sanitize_domain_text(x, sector, problem_statement)
        ]
        comprehensive_rows.append(cleaned)
    result['comprehensive_action_items_to_reach_target'] = comprehensive_rows
    result['risks_or_notes'] = [sanitize_domain_text(x, sector, problem_statement) for x in result.get('risks_or_notes', []) if sanitize_domain_text(x, sector, problem_statement)]
    return result


def load_4r_kb(path: Path) -> Dict[str, Any]:
    obj = read_json(path)
    if not isinstance(obj, dict):
        raise ValueError("4R knowledge base JSON must be an object at the top level")
    if "levels" not in obj or not isinstance(obj["levels"], list) or not obj["levels"]:
        raise ValueError("4R knowledge base JSON must contain a non-empty 'levels' list")
    return obj


def compact_4r_kb_for_prompt(kb: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "framework_name": kb.get("framework_name", "4R Framework"),
        "framework_summary": kb.get("framework_summary", ""),
        "assessment_rules": kb.get("assessment_rules", {}),
        "levels": [
            {
                "id": lvl.get("id"),
                "name": lvl.get("name"),
                "order": lvl.get("order"),
                "description": lvl.get("description", ""),
                "minimum_gate_criteria": lvl.get("minimum_gate_criteria", []),
                "diagnostic_checks": lvl.get("diagnostic_checks", []),
                "action_items_to_reach_this_level": lvl.get("action_items_to_reach_this_level", []),
                "evidence_expected": lvl.get("evidence_expected", []),
                "target_if_not_met": lvl.get("target_if_not_met", ""),
            }
            for lvl in get_4r_levels_in_order(kb)
        ],
    }


def read_optional_extra_evidence(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str)
    if not p.exists():
        raise FileNotFoundError(f"Extra 4R evidence file not found: {p}")
    return read_text(p)


def fourr_sentence_split(text: str) -> List[str]:
    text = (text or "").replace("\r", " ")
    raw = re.split(r"(?<=[.!?])\s+|\n+|(?<=:)\s+", text)
    out: List[str] = []
    seen = set()
    for item in raw:
        s = re.sub(r"\s+", " ", item).strip(" -\t")
        if len(s) < 25:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


def fourr_profile_for_criterion(criterion: str) -> Dict[str, Any]:
    c = (criterion or "").lower()
    profiles = [
        {
            "match": ["purpose, scope", "supported decisions"],
            "keywords": ["purpose", "scope", "decision", "supported decisions", "objective", "goal", "outcome", "kpi", "business requirement", "problem statement"],
            "caps": ["IC.PR", "IC.PS", "UX.DB", "UX.BV", "IC.SM"],
        },
        {
            "match": ["system boundaries", "major components", "inputs/outputs", "important states"],
            "keywords": ["boundary", "boundaries", "component", "components", "asset", "equipment", "resource", "process step", "input", "output", "state", "states", "architecture", "workflow", "interface", "subsystem"],
            "caps": ["DS.CX", "IR.EG", "IR.IO", "IC.SM", "UX.ER"],
        },
        {
            "match": ["critical variables are selected", "over-instrumentation", "missing context"],
            "keywords": ["critical variable", "variable", "variables", "parameter", "parameters", "monitor", "measure", "sensor", "degradation", "condition", "performance", "vibration", "temperature", "position", "throughput", "quality", "cycle time", "service level", "utilization"],
            "caps": ["DS.AI", "DS.TR", "UX.RM", "IC.AA"],
        },
        {
            "match": ["repeatable data collection", "storage pipeline"],
            "keywords": ["pipeline", "ingest", "ingestion", "collect", "collection", "stream", "batch", "database", "historian", "storage", "archive", "api", "mqtt", "file drop", "repeatable", "automated", "real-time"],
            "caps": ["DS.AI", "DS.ST", "DS.BP", "DS.SA", "IR.IO", "IR.ET", "IR.EG"],
        },
        {
            "match": ["structured, usable", "verified against known system behavior"],
            "keywords": ["structured", "clean", "normalize", "normalized", "transformation", "wrangling", "contextual", "validated", "validation", "verified", "verification", "compare", "comparison", "reference", "known behavior", "calibration"],
            "caps": ["DS.TR", "DS.CX", "IC.AA", "IC.SM"],
        },
        {
            "match": ["replication targets", "acceptable error thresholds"],
            "keywords": ["replication", "replicate", "acceptable error", "error threshold", "acceptable deviation", "target output", "fidelity", "accuracy", "match real behavior"],
            "caps": ["IC.SM", "IC.MA"],
        },
        {
            "match": ["modeling platform", "digital architecture"],
            "keywords": ["modeling platform", "simulation platform", "platform", "digital architecture", "architecture", "model repository", "simulation model", "digital model"],
            "caps": ["DS.RP", "DS.SR", "IC.SM", "IR.DT", "UX.AV"],
        },
        {
            "match": ["live or recorded data", "drive model inputs"],
            "keywords": ["live data", "recorded data", "playback", "model input", "model inputs", "updates", "synchronization", "streaming", "batch", "historical data"],
            "caps": ["DS.ST", "DS.BP", "IR.IO", "DS.AI", "IC.SM"],
        },
        {
            "match": ["tested against real behavior", "acceptable deviation"],
            "keywords": ["tested", "validated", "verification", "validation", "deviation", "error threshold", "reproduce", "accuracy", "compare to real", "real behavior"],
            "caps": ["IC.SM", "IC.MA", "IC.AA"],
        },
        {
            "match": ["prediction targets", "objective functions"],
            "keywords": ["predict", "prediction", "forecast", "remaining useful life", "rul", "scenario", "objective", "optimization", "decision variable"],
            "caps": ["IC.PR", "IC.PS", "IC.MA", "IC.AI"],
        },
        {
            "match": ["without continuous live dependency"],
            "keywords": ["offline", "historical data", "recorded data", "batch", "asynchronous", "without continuous", "not continuous", "decoupled"],
            "caps": ["DS.BP", "DS.SA", "DS.AS", "IC.SM"],
        },
        {
            "match": ["predictive or scenario-exploration models"],
            "keywords": ["predictive", "what-if", "scenario", "simulation", "model", "forecast", "scenario exploration"],
            "caps": ["IC.PR", "IC.SM", "IC.AI", "IC.MA"],
        },
        {
            "match": ["actionable recommendations", "optimized results"],
            "keywords": ["what-if", "scenario", "recommendation", "recommendations", "optimize", "optimized", "scheduling", "prescriptive", "actionable"],
            "caps": ["IC.PS", "IC.PR", "UX.DB", "UX.BI", "IC.OS"],
        },
        {
            "match": ["autonomy scope", "human-in-the-loop", "override conditions"],
            "keywords": ["autonomy", "human-in-the-loop", "override", "approval", "guardrail", "operator", "escalation"],
            "caps": ["IC.CC", "IC.OS", "IC.BR", "TW.SF", "TW.SC"],
        },
        {
            "match": ["detect anomalies", "real time"],
            "keywords": ["anomaly", "alert", "real-time", "monitoring", "event", "detect", "condition change"],
            "caps": ["UX.RM", "IC.AL", "IC.AI", "MG.EL", "MG.SM"],
        },
        {
            "match": ["choose among actions", "learned or adaptive logic"],
            "keywords": ["choose among actions", "adaptive", "policy", "learned", "learning", "business rules", "decision logic"],
            "caps": ["IC.AI", "IC.BR", "IC.PS", "IC.FL"],
        },
        {
            "match": ["past outcomes are stored", "improve future decisions"],
            "keywords": ["feedback", "history", "outcomes", "stored", "used to improve", "future decisions", "learning loop", "event log"],
            "caps": ["MG.EL", "DS.SA", "DS.AR", "IC.FL", "IC.AI"],
        },
        {
            "match": ["make or execute decisions", "trust and safety controls"],
            "keywords": ["command", "control", "execute", "automation", "safe", "safety", "security", "trust", "override", "governance"],
            "caps": ["IC.CC", "TW.SF", "TW.SC", "TW.RL", "MG.DG"],
        },
    ]
    for profile in profiles:
        if any(m in c for m in profile["match"]):
            return profile
    return {"match": [], "keywords": [], "caps": []}


def fourr_collect_criterion_evidence(
    *,
    criterion: str,
    source_texts: Dict[str, str],
    priorities: Dict[str, str],
    feasible_capabilities: List[Dict[str, Any]],
) -> Dict[str, Any]:
    profile = fourr_profile_for_criterion(criterion)
    keywords = [k.lower() for k in profile.get("keywords", [])]
    target_caps = set(profile.get("caps", []))
    snippets: List[str] = []
    seen = set()

    for source_name, text in source_texts.items():
        if not text:
            continue
        for sent in fourr_sentence_split(text):
            sl = sent.lower()
            hits = sum(1 for kw in keywords if kw and kw in sl)
            if hits <= 0:
                continue
            snippet = f"[{source_name}] {sent[:280]}"
            key = snippet.lower()
            if key in seen:
                continue
            seen.add(key)
            snippets.append(snippet)
            if len(snippets) >= 4:
                break
        if len(snippets) >= 4:
            break

    feasible_ids = []
    for item in feasible_capabilities:
        cid = str(item.get("cap_id", "")).strip()
        if cid in target_caps and cid not in feasible_ids:
            feasible_ids.append(cid)

    selected_ids = []
    for cid, lvl in sorted(priorities.items(), key=lambda x: CAP_ORDER.get(x[0], 10_000)):
        if cid in target_caps and lvl in {"E", "H"} and cid not in selected_ids:
            selected_ids.append(cid)

    if len(snippets) >= 2 or (len(snippets) >= 1 and len(feasible_ids) >= 1):
        strength = "explicit"
    elif len(snippets) >= 1 or len(feasible_ids) >= 1 or len(selected_ids) >= 2:
        strength = "partial"
    else:
        strength = "none"

    return {
        "criterion": criterion,
        "keywords": profile.get("keywords", []),
        "feasible_caps": feasible_ids,
        "selected_caps": selected_ids[:6],
        "snippets": snippets,
        "strength": strength,
    }


def build_4r_criterion_evidence_index(
    *,
    kb: Dict[str, Any],
    sector: str,
    problem_statement: str,
    outputs: Dict[str, str],
    priorities: Dict[str, str],
    dtaf_summary_text: str,
    extra_evidence: str,
    feasible_capabilities: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    source_texts = {
        "sector": sector,
        "problem_statement": problem_statement,
        "step0": outputs.get("0", ""),
        "step1": outputs.get("1", ""),
        "step2": outputs.get("2", ""),
        "step3_part1": outputs.get("3_part1", ""),
        "step3_part2": outputs.get("3_part2", ""),
        "dtaf_summary": dtaf_summary_text,
        "extra_evidence": extra_evidence,
    }
    index: Dict[str, Dict[str, Any]] = {}
    for lvl in get_4r_levels_in_order(kb):
        lid = str(lvl["id"])
        index[lid] = {}
        for criterion in lvl.get("minimum_gate_criteria", []):
            index[lid][criterion] = fourr_collect_criterion_evidence(
                criterion=criterion,
                source_texts=source_texts,
                priorities=priorities,
                feasible_capabilities=feasible_capabilities,
            )
    return index


def fourr_reconcile_evaluation_with_evidence(
    *,
    kb: Dict[str, Any],
    evaluated: Dict[str, Any],
    criterion_evidence_index: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    for lvl in get_4r_levels_in_order(kb):
        lid = str(lvl["id"])
        gates = evaluated.get("levels", {}).get(lid, {}).get("gate_scores", [])
        for gate in gates:
            criterion = str(gate.get("criterion", "")).strip()
            if not criterion or criterion.lower().endswith("already satisfied."):
                continue
            if lid in {"R3", "R4"}:
                # Do not auto-promote high-maturity levels from broad keyword evidence.
                # R3/R4 require explicit problem intent and direct model scores.
                continue
            evidence_info = criterion_evidence_index.get(lid, {}).get(criterion, {})
            strength = evidence_info.get("strength", "none")
            score = int(gate.get("score", 0))
            snippets = evidence_info.get("snippets", [])
            feasible_caps = evidence_info.get("feasible_caps", [])
            if strength == "explicit" and score < 2:
                gate["score"] = 2
                extra_bits = []
                if snippets:
                    extra_bits.append("evidence found in prior outputs")
                if feasible_caps:
                    extra_bits.append("aligned feasible capabilities: " + ", ".join(feasible_caps[:4]))
                note = "; ".join(extra_bits) if extra_bits else "evidence found in prior outputs"
                gate["rationale"] = ((gate.get("rationale", "").strip() + " | ") if gate.get("rationale") else "") + note
                if not gate.get("evidence") and snippets:
                    gate["evidence"] = snippets[0]
            elif strength == "partial" and score < 1:
                gate["score"] = 1
                note = "partial evidence found in prior outputs"
                gate["rationale"] = ((gate.get("rationale", "").strip() + " | ") if gate.get("rationale") else "") + note
                if not gate.get("evidence") and snippets:
                    gate["evidence"] = snippets[0]
    return evaluated
