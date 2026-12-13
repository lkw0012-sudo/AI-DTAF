"""pipeline / fourr_planning responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import re
from dtafai.models.capabilities import CAP_NAME
from dtafai.models.frameworks import fourr_normalize_action_level, get_4r_levels_in_order
from dtafai.utils.evidence import build_use_case_example, default_expected_evidence, extract_use_case_focus_phrase, normalize_ws

def infer_related_4s_level(action_text: str) -> str:
    txt = action_text.lower()
    if any(k in txt for k in ['predict', 'forecast', 'remaining useful life', 'rul', 'future behavior']):
        return 'S3'
    if any(k in txt for k in ['optimiz', 'prescrib', 'objective function', 'decision rule', 'select actions']):
        return 'S4'
    if any(k in txt for k in ['model', 'mapping', 'map physical', 'representation', 'platform']):
        return 'S1'
    return 'S2'


def extract_fourr_action_titles(fourr_result: Dict[str, Any]) -> List[str]:
    titles: List[str] = []
    tailored = fourr_result.get('tailored_action_items', {}) if isinstance(fourr_result.get('tailored_action_items', {}), dict) else {}
    for row in tailored.get('section4_tailored_4r_action_items', []):
        if isinstance(row, dict):
            title = normalize_ws(row.get('action_item', ''))
            if title:
                titles.append(title)
    if not titles:
        for item in fourr_result.get('action_items_to_reach_target', []):
            title = normalize_ws(item.split(':',1)[0])
            if title:
                titles.append(title)
    return list(dict.fromkeys(titles))


def fourr_level_rank(level: str) -> int:
    return {"R1": 1, "R2": 2, "R3": 3, "R4": 4}.get(str(level).strip().upper(), 99)


def extract_fourr_action_rows(fourr_result: Dict[str, Any], max_level: str = "") -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    max_rank = fourr_level_rank(max_level) if str(max_level).strip() else 99
    for row in fourr_result.get('comprehensive_action_items_to_reach_target', []):
        if not isinstance(row, dict):
            continue
        level = normalize_ws(row.get('fourr_level', ''))
        if level and fourr_level_rank(level) > max_rank:
            continue
        title = normalize_ws(row.get('action_item', ''))
        if not title:
            continue
        rows.append({
            'fourr_level': level,
            'action_item': title,
            'what_to_do': normalize_ws(row.get('what_to_do', title)),
            'why_it_matters': normalize_ws(row.get('why_it_matters', '')),
            'use_case_specific_example': normalize_ws(row.get('use_case_specific_example', '')),
            'required_data_or_inputs': [normalize_ws(x) for x in row.get('required_data_or_inputs', []) if normalize_ws(x)],
            'expected_output_or_evidence': normalize_ws(row.get('expected_output_or_evidence', '')),
            'dependencies_or_gaps': normalize_ws(row.get('acceptance_check', '')),
        })
    if rows:
        return rows

    tailored = fourr_result.get('tailored_action_items', {}) if isinstance(fourr_result.get('tailored_action_items', {}), dict) else {}
    for row in tailored.get('section4_tailored_4r_action_items', []):
        if not isinstance(row, dict):
            continue
        level = normalize_ws(row.get('fourr_level', ''))
        if level and fourr_level_rank(level) > max_rank:
            continue
        title = normalize_ws(row.get('action_item', ''))
        if not title:
            continue
        rows.append({
            'fourr_level': level,
            'action_item': title,
            'what_to_do': normalize_ws(row.get('what_to_do', '')),
            'why_it_matters': normalize_ws(row.get('why_it_matters', '')),
            'use_case_specific_example': normalize_ws(row.get('use_case_specific_example', '')),
            'required_data_or_inputs': [normalize_ws(x) for x in row.get('required_data_or_inputs', []) if normalize_ws(x)],
            'expected_output_or_evidence': normalize_ws(row.get('expected_output_or_evidence', '')),
            'dependencies_or_gaps': normalize_ws(row.get('dependencies_or_gaps', '')),
        })
    if rows:
        return rows
    for item in fourr_result.get('action_items_to_reach_target', []):
        title = normalize_ws(str(item).split(':', 1)[0])
        if title:
            rows.append({
                'fourr_level': '',
                'action_item': title,
                'what_to_do': normalize_ws(item),
                'why_it_matters': '',
                'use_case_specific_example': '',
                'required_data_or_inputs': [],
                'expected_output_or_evidence': '',
                'dependencies_or_gaps': '',
            })
    return rows


def fourr_level_support(gate_scores: List[Dict[str, Any]]) -> bool:
    if not gate_scores:
        return False
    scores = [int(g.get("score", 0)) for g in gate_scores]
    all_at_least_partial = all(s >= 1 for s in scores)
    explicit_ratio = sum(1 for s in scores if s == 2) / len(scores)
    return all_at_least_partial and explicit_ratio >= 0.80


def fourr_level_fill_metrics(gate_scores: List[Dict[str, Any]]) -> Dict[str, Any]:
    scores = [int(g.get("score", 0)) for g in gate_scores] if gate_scores else []
    total = len(scores)
    if not total:
        return {"total": 0, "zeros": 0, "ones": 0, "twos": 0, "explicit_ratio": 0.0, "average": 0.0}
    zeros = sum(1 for s in scores if s == 0)
    ones = sum(1 for s in scores if s == 1)
    twos = sum(1 for s in scores if s == 2)
    return {
        "total": total,
        "zeros": zeros,
        "ones": ones,
        "twos": twos,
        "explicit_ratio": twos / total,
        "average": sum(scores) / total,
    }


def fourr_level_filled_or_close(gate_scores: List[Dict[str, Any]]) -> bool:
    """A level must be full or very close before the next level can be recommended."""
    m = fourr_level_fill_metrics(gate_scores)
    if not m["total"]:
        return False
    return m["zeros"] == 0 and m["average"] >= 1.65 and m["explicit_ratio"] >= 0.65


def fourr_level_planning_ready(gate_scores: List[Dict[str, Any]]) -> bool:
    """A candidate target level must be substantially filled, not merely aspirational."""
    if not gate_scores:
        return False
    m = fourr_level_fill_metrics(gate_scores)
    return m["zeros"] == 0 and m["average"] >= 1.50 and m["explicit_ratio"] >= 0.50


def fourr_level_planning_ready_for_id(level_id: str, gate_scores: List[Dict[str, Any]]) -> bool:
    m = fourr_level_fill_metrics(gate_scores)
    level_id = str(level_id or "").strip().upper()
    if level_id == "R4":
        return m["total"] > 0 and m["zeros"] == 0 and m["ones"] == 0 and m["explicit_ratio"] >= 1.0
    if level_id == "R3":
        return m["total"] > 0 and m["zeros"] == 0 and m["average"] >= 1.75 and m["explicit_ratio"] >= 0.75
    return fourr_level_planning_ready(gate_scores)


def fourr_problem_supports_level(problem_statement: str, level_id: str) -> bool:
    """Prevent high 4R recommendations when the use case never asks for that behavior."""
    text = normalize_ws(problem_statement).lower()
    level_id = str(level_id or "").strip().upper()
    if level_id in {"", "R1", "R2"}:
        return True
    if level_id == "R3":
        return any(term in text for term in [
            "predict", "forecast", "what-if", "what if", "scenario", "simulate future",
            "early warning", "remaining useful life", "rul", "failure risk", "decision support",
        ])
    if level_id == "R4":
        action_intent = any(term in text for term in [
            "autonomous", "autonomy", "automate", "automated", "prescribe", "prescriptive",
            "optimize", "optimization", "recommend action", "control action", "closed loop",
            "self-adjust", "self adjust",
        ])
        safeguard_intent = any(term in text for term in [
            "override", "human-in-the-loop", "human in the loop", "approval", "constraint",
            "safety", "trust", "allowed action", "autonomy boundary", "control boundary",
        ])
        return action_intent and safeguard_intent
    return True


def fourr_confidence_label(gate_scores: List[Dict[str, Any]]) -> str:
    if not gate_scores:
        return "low"
    avg = sum(int(g.get("score", 0)) for g in gate_scores) / len(gate_scores)
    if avg >= 1.75:
        return "high"
    if avg >= 1.25:
        return "medium"
    return "low"


def fourr_target_order(kb: Dict[str, Any], target_id: str) -> int:
    for lvl in get_4r_levels_in_order(kb):
        if str(lvl.get("id")) == str(target_id):
            try:
                return int(lvl.get("order", 999))
            except Exception:
                return 999
    return 999


def fourr_capability_floor_target_id(feasible_capabilities: List[Dict[str, Any]]) -> Optional[str]:
    cap_ids = {
        str(item.get("cap_id", "")).strip()
        for item in feasible_capabilities
        if isinstance(item, dict) and str(item.get("cap_id", "")).strip()
    }
    if not cap_ids:
        return None

    representation_signals = {"DS.AI", "DS.TR", "IR.ET", "IR.IO", "UX.BV", "UX.RM", "MG.DM", "TW.SC"}
    replication_signals = {"IC.SM", "DS.ST", "DS.BP", "DS.RT", "IR.EG", "IR.IO", "DS.AS"}
    has_representation_base = len(cap_ids & representation_signals) >= 4
    has_replication_base = len(cap_ids & replication_signals) >= 2 or "IC.SM" in cap_ids

    if has_representation_base and has_replication_base:
        return "R2"
    return None


def fourr_build_plan_for_target(
    kb: Dict[str, Any],
    evaluated: Dict[str, Any],
    feasible_capabilities: List[Dict[str, Any]],
    target_id: str,
) -> Dict[str, Any]:
    levels = get_4r_levels_in_order(kb)
    target_order = fourr_target_order(kb, target_id)
    cap_map: Dict[str, Dict[str, Any]] = {}
    for item in feasible_capabilities:
        if not isinstance(item, dict):
            continue
        cid = str(item.get("cap_id", "")).strip()
        if not cid:
            continue
        cap_map[cid] = {
            "cap_id": cid,
            "cap_name": str(item.get("cap_name", CAP_NAME.get(cid, ""))).strip(),
            "priority": str(item.get("priority", "")).strip(),
            "readiness_score": float(item.get("readiness_score", 0.0) or 0.0),
        }

    phases: List[Dict[str, Any]] = []
    rolled_up_caps: List[str] = []
    seen_caps = set()

    for lvl in levels:
        try:
            order = int(lvl.get("order", 999))
        except Exception:
            order = 999
        if order > target_order:
            break

        lid = str(lvl.get("id"))
        lvl_eval = evaluated.get("levels", {}).get(lid, {})
        gate_scores = lvl_eval.get("gate_scores", [])
        supported = fourr_level_support(gate_scores)
        partial_count = sum(1 for g in gate_scores if int(g.get("score", 0)) >= 1)
        total_count = len(gate_scores)

        if supported:
            planning_status = "supported in planning evidence"
            task_status = "planning evidence present, implementation still required"
        elif partial_count > 0:
            planning_status = "partially supported in planning evidence"
            task_status = "partially covered in planning evidence, implementation still required"
        else:
            planning_status = "not yet supported in planning evidence"
            task_status = "needs planning and implementation"

        phase_caps = []
        for cid in lvl_eval.get("supporting_capabilities", []):
            if cid in cap_map:
                phase_caps.append(cap_map[cid])
                if cid not in seen_caps:
                    seen_caps.add(cid)
                    rolled_up_caps.append(cid)

        steps = []
        for wf in lvl.get("workflow_steps", []) or []:
            if not isinstance(wf, dict):
                continue
            step_tasks = []
            for task in wf.get("tasks", []) or []:
                if not isinstance(task, dict):
                    continue
                task_text = str(task.get("task_text", "")).strip()
                if not task_text:
                    continue
                step_tasks.append({
                    "task_id": str(task.get("task_id", "")).strip(),
                    "task_text": task_text,
                    "example": str(task.get("example", "")).strip(),
                    "implementation_status": task_status,
                })
            steps.append({
                "step_id": str(wf.get("step_id", "")).strip(),
                "step_title": str(wf.get("step_title", "")).strip(),
                "tasks": step_tasks,
            })

        completion_checks = []
        for gate in gate_scores:
            completion_checks.append({
                "criterion": str(gate.get("criterion", "")).strip(),
                "score": int(gate.get("score", 0)),
                "status": "supported" if int(gate.get("score", 0)) == 2 else ("partial" if int(gate.get("score", 0)) == 1 else "missing"),
                "evidence": str(gate.get("evidence", "")).strip(),
            })

        phases.append({
            "level_id": lid,
            "level_name": str(lvl.get("name", lid)),
            "level_description": str(lvl.get("description", "")).strip(),
            "core_outcome": str(lvl.get("core_outcome", "")).strip(),
            "planning_support_status": planning_status,
            "relevant_capabilities": phase_caps,
            "workflow_steps": steps,
            "completion_checks": completion_checks,
            "tailored_actions": [str(x).strip() for x in lvl_eval.get("action_items_tailored", []) if str(x).strip()],
        })

    cross_cutting_caps = []
    for cid in rolled_up_caps:
        item = cap_map.get(cid)
        if item:
            cross_cutting_caps.append(item)

    return {
        "target_level": str(target_id),
        "target_level_name": next((str(l.get("name", target_id)) for l in levels if str(l.get("id")) == str(target_id)), str(target_id)),
        "phases": phases,
        "cross_cutting_capabilities": cross_cutting_caps,
    }


def fourr_build_plan_phases(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    build_plan = result.get("build_plan", {}) if isinstance(result, dict) else {}
    phases = build_plan.get("phases", []) if isinstance(build_plan, dict) else []
    return [p for p in phases if isinstance(p, dict) and str(p.get("level_id", "")).strip()]


def fourr_action_level_order(result: Dict[str, Any]) -> List[str]:
    """Return the ordered 4R levels that must be covered to reach the recommendation."""
    levels: List[str] = []
    for phase in fourr_build_plan_phases(result):
        lid = str(phase.get("level_id", "")).strip().upper()
        if lid and lid not in levels:
            levels.append(lid)
    recommended = str(result.get("recommended_target_level", "")).strip().upper()
    if recommended and recommended not in levels:
        levels.append(recommended)
    return levels


def fourr_short_action_text(item: Dict[str, Any]) -> str:
    title = normalize_ws(item.get("action_item", ""))
    what = normalize_ws(item.get("what_to_do", ""))
    if title and what:
        return f"{title}: {what}"
    return title or what


def fourr_fallback_tailored_action_for_level(result: Dict[str, Any], level_id: str) -> Dict[str, Any]:
    """Create a reviewable action row when the model omits a required 4R level."""
    level_id = str(level_id or "").strip().upper()
    phases = {str(p.get("level_id", "")).strip().upper(): p for p in fourr_build_plan_phases(result)}
    phase = phases.get(level_id, {})
    level_name = normalize_ws(phase.get("level_name", level_id)) or level_id
    action_text = ""

    for item in phase.get("tailored_actions", []) or []:
        action_text = normalize_ws(item)
        if action_text:
            break

    if not action_text:
        for step in phase.get("workflow_steps", []) or []:
            if not isinstance(step, dict):
                continue
            for task in step.get("tasks", []) or []:
                if not isinstance(task, dict):
                    continue
                action_text = normalize_ws(task.get("task_text", ""))
                if action_text:
                    break
            if action_text:
                break

    if not action_text:
        missing = []
        for check in phase.get("completion_checks", []) or []:
            if not isinstance(check, dict):
                continue
            if str(check.get("status", "")).strip().lower() != "supported":
                criterion = normalize_ws(check.get("criterion", ""))
                if criterion:
                    missing.append(criterion)
        if missing:
            action_text = "Produce direct implementation evidence for: " + "; ".join(missing[:3])

    if not action_text:
        action_text = f"Define and produce the implementation evidence needed to reach {level_id}."

    caps = []
    for cap in phase.get("relevant_capabilities", []) or []:
        if not isinstance(cap, dict):
            continue
        cid = normalize_ws(cap.get("cap_id", ""))
        name = normalize_ws(cap.get("cap_name", ""))
        if cid:
            caps.append(f"{cid} {name}".strip())

    return {
        "fourr_level": level_id,
        "action_item": f"Complete {level_id} {level_name} evidence",
        "what_to_do": action_text,
        "why_it_matters": f"This closes the required {level_id} work needed to reach the recommended {result.get('recommended_target_level', level_id)} target.",
        "use_case_specific_example": "Apply this action to the user's stated use case using the selected capabilities, available data, and system boundaries from the DTC profile.",
        "required_data_or_inputs": caps[:8] or ["Use-case data sources", "System boundary definition", "Reviewable implementation evidence"],
        "expected_output_or_evidence": f"A {level_id} evidence package with completed tasks, reviewable outputs, and acceptance checks.",
        "dependencies_or_gaps": f"Any unsupported or partial {level_id} gate criteria must be closed before claiming this level is reached.",
    }


def fourr_ensure_tailored_actions_cover_target(
    result: Dict[str, Any],
    tailored: Dict[str, Any],
) -> Dict[str, Any]:
    """Guarantee current action rows stop at the recommended target level."""
    if not isinstance(tailored, dict):
        tailored = {}
    tailored = dict(tailored)
    items = tailored.get("section4_tailored_4r_action_items", [])
    if not isinstance(items, list):
        items = []

    allowed_levels = set(fourr_action_level_order(result))
    future_items = tailored.get("section7_future_work_beyond_current_level", [])
    if not isinstance(future_items, list):
        future_items = []

    normalized: List[Dict[str, Any]] = []
    seen_levels = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        level_id = fourr_normalize_action_level(row.get("fourr_level", ""))
        if level_id:
            row["fourr_level"] = level_id
            if allowed_levels and level_id not in allowed_levels:
                text = fourr_short_action_text(row)
                if text:
                    future_items.append(f"{level_id} future work beyond current {result.get('recommended_target_level', '')} build target: {text}")
                continue
            seen_levels.add(level_id)
        elif allowed_levels:
            text = fourr_short_action_text(row)
            inferred = fourr_normalize_action_level(text)
            if inferred and inferred not in allowed_levels:
                future_items.append(f"{inferred} future work beyond current {result.get('recommended_target_level', '')} build target: {text}")
                continue
        normalized.append(row)

    for level_id in fourr_action_level_order(result):
        if level_id not in seen_levels:
            normalized.append(fourr_fallback_tailored_action_for_level(result, level_id))
            seen_levels.add(level_id)

    level_order = {level_id: idx for idx, level_id in enumerate(fourr_action_level_order(result))}
    normalized.sort(key=lambda row: (level_order.get(fourr_normalize_action_level(row.get("fourr_level", "")), 999), normalize_ws(row.get("action_item", ""))))
    tailored["section4_tailored_4r_action_items"] = normalized
    tailored["section7_future_work_beyond_current_level"] = list(dict.fromkeys([normalize_ws(x) for x in future_items if normalize_ws(x)]))
    return tailored


def fourr_select_action_items_through_target(
    result: Dict[str, Any],
    tailored: Dict[str, Any],
    max_actions: int,
) -> List[str]:
    """Select a concise list without dropping the target-level action."""
    levels = fourr_action_level_order(result)
    limit = max(int(max_actions or 0), len(levels), 1)
    items = tailored.get("section4_tailored_4r_action_items", []) if isinstance(tailored, dict) else []
    by_level: Dict[str, List[str]] = {level_id: [] for level_id in levels}
    overflow: List[str] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        text = fourr_short_action_text(item)
        if not text:
            continue
        level_id = fourr_normalize_action_level(item.get("fourr_level", ""))
        if level_id in by_level:
            by_level[level_id].append(text)
        else:
            overflow.append(text)

    selected: List[str] = []
    seen = set()
    for level_id in levels:
        candidates = by_level.get(level_id) or [fourr_short_action_text(fourr_fallback_tailored_action_for_level(result, level_id))]
        for text in candidates:
            key = text.lower()
            if text and key not in seen:
                selected.append(text)
                seen.add(key)
                break

    for level_id in levels:
        for text in by_level.get(level_id, []):
            key = text.lower()
            if len(selected) >= limit:
                break
            if key not in seen:
                selected.append(text)
                seen.add(key)
        if len(selected) >= limit:
            break

    for text in overflow:
        key = text.lower()
        if len(selected) >= limit:
            break
        if key not in seen:
            selected.append(text)
            seen.add(key)

    return selected[:limit]


def fourr_phase_completion_summary(phase: Dict[str, Any]) -> str:
    checks = []
    for check in phase.get("completion_checks", []) or []:
        if not isinstance(check, dict):
            continue
        criterion = normalize_ws(check.get("criterion", ""))
        status = normalize_ws(check.get("status", ""))
        if criterion and status != "supported":
            checks.append(f"{criterion} ({status or 'not checked'})")
    if checks:
        return "Open level checks: " + "; ".join(checks[:3])
    return ""


def fourr_phase_capability_labels(phase: Dict[str, Any]) -> List[str]:
    labels: List[str] = []
    for cap in phase.get("relevant_capabilities", []) or []:
        if not isinstance(cap, dict):
            continue
        cid = normalize_ws(cap.get("cap_id", ""))
        name = normalize_ws(cap.get("cap_name", ""))
        if cid:
            labels.append(f"{cid} - {name}" if name else cid)
    return labels


def fourr_roadmap_context(
    *,
    sector: str,
    problem_statement: str,
    phase: Dict[str, Any],
) -> Dict[str, str]:
    focus = extract_use_case_focus_phrase(sector, problem_statement)
    capabilities = fourr_phase_capability_labels(phase)
    caps = ", ".join(capabilities[:6]) if capabilities else "the selected DTC capabilities"
    system = normalize_ws(sector) or "the user's operating environment"
    return {
        "system": system,
        "focus": focus,
        "capabilities": caps,
        "example": build_use_case_example(system, problem_statement, normalize_ws(phase.get("level_id", ""))),
    }


def fourr_task_category(level_id: str, step_title: str, task_text: str) -> str:
    title = str(step_title or "").lower()
    text = f"{level_id} {step_title} {task_text}".lower()
    if "relational intelligence" in title or "system memory" in title:
        return "system_memory"
    if "autonomous decision" in title or "autonomous" in title:
        return "autonomy"
    if "anomaly detection" in title or "anomaly" in title:
        return "anomaly_response"
    if any(k in text for k in ["autonomous", "autonomy", "decision-making", "decision making", "choose among actions", "learned logic", "adaptive logic", "override", "human-in-the-loop"]):
        return "autonomy"
    if any(k in text for k in ["relational intelligence", "system memory", "memory", "learned", "adaptive", "historical pattern"]):
        return "system_memory"
    if any(k in text for k in ["objective", "optim", "prescrib", "recommend", "control", "constraint", "allowed action"]):
        return "prescription"
    if any(k in text for k in ["anomaly", "detect", "response", "changing condition", "real time", "real-time"]):
        return "anomaly_response"
    if any(k in text for k in ["predict", "forecast", "what-if", "what if", "future", "risk"]):
        return "prediction"
    if any(k in text for k in ["simulation", "scenario", "replication", "compare", "comparison", "calibration"]):
        return "replication"
    if any(k in text for k in ["purpose", "scope", "boundary", "stakeholder", "user", "decision"]):
        return "scope"
    if any(k in text for k in ["data", "source", "variable", "schema", "field", "timestamp", "quality", "record"]):
        return "data"
    if any(k in text for k in ["integration", "interface", "connect", "api", "stream", "sync", "synchron"]):
        return "integration"
    if any(k in text for k in ["model", "representation", "mapping", "asset", "state", "entity"]):
        return "model"
    if any(k in text for k in ["validate", "verify", "test", "evidence", "acceptance", "metric"]):
        return "evidence"
    if str(level_id).upper() == "R4":
        return "prescription"
    if str(level_id).upper() == "R3":
        return "prediction"
    if str(level_id).upper() == "R2":
        return "replication"
    return "model"


def fourr_use_case_action_from_framework_task(
    *,
    level_id: str,
    step_title: str,
    task_id: str,
    task_text: str,
    sector: str,
    problem_statement: str,
    phase: Dict[str, Any],
) -> Dict[str, str]:
    """Translate a framework task into a concrete action for this specific twin."""
    ctx = fourr_roadmap_context(sector=sector, problem_statement=problem_statement, phase=phase)
    category = fourr_task_category(level_id, step_title, task_text)
    system = ctx["system"]
    focus = ctx["focus"]
    caps = ctx["capabilities"]
    level = str(level_id or "").upper()

    if category == "scope":
        action = f"Define the {system} digital twin scope around {focus}"
        produce = f"Create a scope sheet that names the included assets/processes, excluded boundaries, target users, decisions supported, and success criteria for {focus}."
        evidence = "Approved scope sheet, stakeholder list, decision list, in-scope/out-of-scope boundary diagram, and success criteria."
        acceptance = "A non-expert reader can tell what the twin represents, who will use it, what decision it supports, and what is intentionally excluded."
    elif category == "data":
        action = f"Build the use-case data inventory for {focus}"
        produce = f"List each required variable, source system, owner, timestamp, update frequency, unit, quality rule, and access method needed by {caps}."
        evidence = "Data inventory, sample records, field dictionary, source-owner map, quality checks, and access confirmation."
        acceptance = "Every required variable has an owner, source, format, refresh expectation, quality rule, and sample record that can be reviewed."
    elif category == "integration":
        action = f"Design and test the data/interface connections for {focus}"
        produce = f"Specify how data will move from the real system into the twin, including APIs/files/streams, identifiers, refresh timing, error handling, and security constraints."
        evidence = "Interface map, connection test log, identifier mapping table, latency/update record, and access/security approval."
        acceptance = "A small end-to-end data sample can move through the planned connection and be traced back to the real source."
    elif category == "model":
        action = f"Create the first digital representation of {focus}"
        produce = f"Map real-world entities, states, relationships, and calculations into the digital twin structure using {caps}."
        evidence = "Entity-state model, relationship map, calculation notes, sample populated twin record, and reviewer sign-off."
        acceptance = "The representation matches the real system well enough that stakeholders can locate each key asset/state/data element in the twin."
    elif category == "replication":
        action = f"Make the twin compare virtual behavior against real or recorded {system} behavior"
        produce = f"Define comparison cases for {focus}, run the twin against real or historical records, and document deviations, timing gaps, and calibration changes."
        evidence = "Comparison case list, run logs, real-versus-virtual output table, calibration notes, and accepted error thresholds."
        acceptance = "The twin can reproduce or compare the selected behavior within agreed tolerances, or the remaining gaps are explicitly documented."
    elif category == "prediction":
        action = f"Define prediction or what-if scenarios for {focus}"
        produce = f"Identify the prediction target, input variables, scenario conditions, evaluation metric, training/validation data, and decision that the prediction will support."
        evidence = "Prediction target definition, scenario catalog, model/data split, performance metric table, and review notes."
        acceptance = "Each predictive or what-if output has a named decision use, validation metric, test data, and threshold for usefulness."
    elif category == "anomaly_response":
        action = f"Design anomaly detection and response behavior for {focus}"
        produce = f"Define what counts as abnormal for {focus}, how the twin detects it, what response options are allowed, who is notified, and how each response is reviewed before use."
        evidence = "Anomaly definition table, detection logic, response playbook, alert routing map, test cases, false-positive review, and response approval criteria."
        acceptance = "Each anomaly has a measurable trigger, a tested detection path, an approved response, and a human review or override point."
    elif category == "autonomy":
        if "1.2" in task_id or "actionable" in task_text.lower():
            action = f"Convert {focus} model outputs into an approved action workflow"
            produce = f"Define how each output becomes a specific operator recommendation, approval request, or controlled action for {focus}."
            evidence = "Output-to-action mapping, operator workflow, escalation rule, approval record, and action test cases."
            acceptance = "Each model output has a clear action path, owner, approval requirement, and evidence trail."
        else:
            action = f"Specify the autonomous decision boundaries for {focus}"
            produce = f"Document which decisions the twin may recommend or execute, which decisions require human approval, what overrides exist, and what evidence is required before autonomy is enabled."
            evidence = "Decision-rights matrix, allowed-action list, override workflow, safety/trust review, autonomy test log, and approval sign-off."
            acceptance = "The twin cannot recommend or execute any action outside documented limits, and every autonomous path has an owner, override, and validation record."
    elif category == "system_memory":
        task_l = task_text.lower()
        if "4.1" in task_id or "store" in task_l:
            action = f"Design the historical memory store for {focus}"
            produce = f"Define which events, decisions, outcomes, model changes, and user feedback are stored for {focus}, including retention rules and traceability."
            evidence = "Memory schema, event/outcome log design, retention rule, feedback capture process, and retrieval test."
            acceptance = "A reviewer can retrieve a past event, its outcome, and the linked twin decision or recommendation."
        elif "4.2" in task_id or "new information" in task_l:
            action = f"Define how new {focus} outcomes update future twin recommendations"
            produce = f"Specify how new records, operator feedback, validation results, and outcome data update the twin's future recommendations or response thresholds."
            evidence = "Update rule, retraining/recalibration trigger, feedback review log, before-and-after recommendation examples, and rollback rule."
            acceptance = "A new reviewed outcome can change a future recommendation through a documented and reversible update path."
        else:
            action = f"Create the relational-intelligence acceptance test for {focus}"
            produce = f"Write tests that prove the twin can use prior outcomes, detect changing behavior, choose among allowed actions, and explain why its recommendation changed."
            evidence = "Relational-intelligence test script, historical cases, changed-recommendation examples, explanation records, and approval checklist."
            acceptance = "The twin demonstrates learning from prior outcomes without bypassing constraints, overrides, or human approval rules."
    elif category == "prescription":
        action = f"Define recommendation, optimization, or control rules for {focus}"
        produce = f"Write the objective, constraints, allowed actions, human override rules, safety/trust controls, and evidence needed before the twin can recommend or take action."
        evidence = "Objective-function note, constraint list, action/override matrix, safety review, recommendation test cases, and approval criteria."
        acceptance = "No recommendation or automated action can occur without documented constraints, override paths, trust checks, and stakeholder approval."
    else:
        action = f"Produce reviewable evidence for the {level} {system} digital twin work package"
        produce = f"Convert the framework task into a concrete artifact for {focus}, using {caps}, and document what is complete versus still missing."
        evidence = default_expected_evidence(task_text, sector, problem_statement)
        acceptance = f"The work package has an owner, a reviewed output, and evidence showing how it supports {level}."

    return {
        "category": category,
        "action": action,
        "produce": produce,
        "evidence": evidence,
        "acceptance": acceptance,
        "example": ctx["example"],
    }


def fourr_build_comprehensive_action_items(result: Dict[str, Any], sector: str = "", problem_statement: str = "") -> List[Dict[str, Any]]:
    """Create a beginner-facing task roadmap from every 4R workflow step up to the target."""
    rows: List[Dict[str, Any]] = []
    seen_action_keys: Dict[str, int] = {}
    sector = sector or str(result.get("sector", "")).strip()
    problem_statement = problem_statement or str(result.get("problem_statement", "")).strip()
    for phase in fourr_build_plan_phases(result):
        level_id = normalize_ws(phase.get("level_id", ""))
        level_name = normalize_ws(phase.get("level_name", level_id))
        level_goal = normalize_ws(phase.get("core_outcome", ""))
        support_status = normalize_ws(phase.get("planning_support_status", ""))
        capabilities = fourr_phase_capability_labels(phase)
        completion_summary = fourr_phase_completion_summary(phase)

        for step in phase.get("workflow_steps", []) or []:
            if not isinstance(step, dict):
                continue
            step_id = normalize_ws(step.get("step_id", ""))
            step_title = normalize_ws(step.get("step_title", ""))
            for task in step.get("tasks", []) or []:
                if not isinstance(task, dict):
                    continue
                task_text = normalize_ws(task.get("task_text", ""))
                if not task_text:
                    continue
                task_id = normalize_ws(task.get("task_id", ""))
                status = normalize_ws(task.get("implementation_status", support_status))
                translated = fourr_use_case_action_from_framework_task(
                    level_id=level_id,
                    step_title=step_title,
                    task_id=task_id,
                    task_text=task_text,
                    sector=sector,
                    problem_statement=problem_statement,
                    phase=phase,
                )
                action_key = re.sub(r"[^a-z0-9]+", " ", translated["action"].lower()).strip()
                if action_key in seen_action_keys:
                    seen_action_keys[action_key] += 1
                    step_ref = step_title or f"{level_id} work package"
                    package_ref = task_id or f"artifact {seen_action_keys[action_key]}"
                    translated["action"] = f"{translated['action']} - {step_ref} deliverable {package_ref}"
                    translated["evidence"] = f"{translated['evidence']} Keep this as a separate artifact for {step_ref}."
                    translated["acceptance"] = f"{translated['acceptance']} This row must be reviewed separately from similar roadmap items."
                else:
                    seen_action_keys[action_key] = 1
                rows.append({
                    "fourr_level": level_id,
                    "level_name": level_name,
                    "level_goal": level_goal,
                    "step_id": step_id,
                    "step_title": step_title,
                    "task_id": task_id,
                    "framework_task_intent": task_text,
                    "action_category": translated["category"],
                    "action_item": translated["action"],
                    "what_to_do": translated["produce"],
                    "why_it_matters": level_goal or f"This task is required to reach {level_id}.",
                    "beginner_guidance": (
                        "Treat this as a work package: assign an owner, create the listed artifact, review it with a domain stakeholder, "
                        "and keep the evidence in the digital twin build package."
                    ),
                    "use_case_specific_example": translated["example"],
                    "required_data_or_inputs": capabilities[:10],
                    "expected_output_or_evidence": translated["evidence"],
                    "acceptance_check": translated["acceptance"] + (f" Level check: {completion_summary}" if completion_summary else ""),
                    "implementation_status": status,
                })

    return rows


def fourr_comprehensive_action_strings(rows: List[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    for row in rows:
        level_id = normalize_ws(row.get("fourr_level", ""))
        step_title = normalize_ws(row.get("step_title", ""))
        action = normalize_ws(row.get("action_item", ""))
        evidence = normalize_ws(row.get("expected_output_or_evidence", ""))
        if not action:
            continue
        prefix = f"{level_id} - " if level_id else ""
        if step_title:
            text = f"{prefix}{step_title}: {action}"
        else:
            text = f"{prefix}{action}"
        if evidence:
            text += f" Evidence: {evidence}"
        out.append(text)
    return out


def fourr_compute_result(
    *,
    kb: Dict[str, Any],
    evaluated: Dict[str, Any],
    feasible_capabilities: List[Dict[str, Any]],
    sector: str = "",
    problem_statement: str = "",
    max_actions: int = 8,
    intended_target_level: Optional[str] = None,
) -> Dict[str, Any]:
    levels = get_4r_levels_in_order(kb)
    level_status: Dict[str, Any] = {}
    highest_feasible_def: Optional[Dict[str, Any]] = None
    highest_current_supported_def: Optional[Dict[str, Any]] = None

    for lvl in levels:
        lid = str(lvl["id"])
        gate_scores = evaluated["levels"][lid]["gate_scores"]
        feasible_supported = fourr_level_support(gate_scores)
        metrics = fourr_level_fill_metrics(gate_scores)
        problem_supported = fourr_problem_supports_level(problem_statement, lid)
        current_supported = bool(gate_scores) and all(int(g.get("score", 0)) == 2 for g in gate_scores) and problem_supported
        filled_or_close = fourr_level_filled_or_close(gate_scores) and problem_supported
        planning_ready = fourr_level_planning_ready_for_id(lid, gate_scores) and problem_supported
        level_status[lid] = {
            "supported": feasible_supported,
            "planning_ready": planning_ready,
            "current_supported": current_supported,
            "filled_or_close": filled_or_close,
            "problem_statement_supports_level": problem_supported,
            "explicit_ratio": round(float(metrics["explicit_ratio"]), 3),
            "average_score": round(float(metrics["average"]), 3),
            "missing_gate_count": int(metrics["zeros"]),
            "partial_or_better": int(metrics["ones"]) + int(metrics["twos"]),
            "total": int(metrics["total"]),
            "supporting_capabilities": evaluated["levels"][lid].get("supporting_capabilities", []),
        }
        if feasible_supported and problem_supported:
            highest_feasible_def = lvl
        else:
            break

    for lvl in levels:
        lid = str(lvl["id"])
        st = level_status.get(lid, {})
        if st.get("current_supported"):
            highest_current_supported_def = lvl
        else:
            break

    if highest_current_supported_def is None:
        evidence_baseline_def = levels[0] if levels else {"id": "R1", "name": "Representation"}
        evidence_baseline_status = "partial"
    else:
        evidence_baseline_def = highest_current_supported_def
        evidence_baseline_status = "supported"

    # Recommended pre-build target: prefer an explicit intended target when provided.
    # Otherwise, allow the next level beyond the evidence baseline when it is planning-ready,
    # even if not yet fully evidenced as implemented.
    baseline_order = fourr_target_order(kb, str(evidence_baseline_def.get("id", "R1")))
    intended_target_level = (str(intended_target_level).strip().upper() if intended_target_level else "")
    valid_level_ids = {str(l.get("id", "")).upper(): l for l in levels}

    recommended_target_def = evidence_baseline_def
    recommended_support_status = evidence_baseline_status

    intended_target_note = ""
    if intended_target_level and intended_target_level in valid_level_ids:
        intended_order = fourr_target_order(kb, intended_target_level)
        candidate_def = evidence_baseline_def
        if intended_order >= baseline_order:
            for lvl in levels:
                lid = str(lvl.get("id", ""))
                order = fourr_target_order(kb, lid)
                if order <= baseline_order:
                    continue
                if order > intended_order:
                    break
                st = level_status.get(lid, {})
                lower_levels_ready = True
                for prev in levels:
                    prev_id = str(prev.get("id", ""))
                    prev_order = fourr_target_order(kb, prev_id)
                    if prev_order >= order:
                        break
                    if not level_status.get(prev_id, {}).get("filled_or_close"):
                        lower_levels_ready = False
                        break
                if lower_levels_ready and st.get("planning_ready"):
                    candidate_def = lvl
                    recommended_support_status = "supported in sequential planning"
                else:
                    recommended_support_status = f"intended {intended_target_level} capped below {lid}; lower/current 4R levels are not filled or close enough"
                    break
            recommended_target_def = candidate_def
            if str(recommended_target_def.get("id", "")).upper() != intended_target_level:
                intended_target_note = (
                    f"The intended target {intended_target_level} is treated as a future target until each preceding 4R level "
                    "is filled or close enough to support advancement."
                )
    else:
        candidate_def = evidence_baseline_def
        for lvl in levels:
            lid = str(lvl.get("id", ""))
            order = fourr_target_order(kb, lid)
            if order <= baseline_order:
                continue
            st = level_status.get(lid, {})
            lower_levels_ready = True
            for prev in levels:
                prev_id = str(prev.get("id", ""))
                prev_order = fourr_target_order(kb, prev_id)
                if prev_order >= order:
                    break
                if not level_status.get(prev_id, {}).get("filled_or_close"):
                    lower_levels_ready = False
                    break
            if not lower_levels_ready:
                recommended_support_status = f"capped below {lid}; lower 4R levels are not filled or close enough"
                break
            if st.get("planning_ready"):
                candidate_def = lvl
                recommended_support_status = "supported in sequential planning"
            else:
                if st.get("problem_statement_supports_level") is False:
                    recommended_support_status = f"capped below {lid}; use case does not explicitly require {lid} behavior"
                else:
                    recommended_support_status = f"capped below {lid}; {lid} is not filled or close enough"
                break
        recommended_target_def = candidate_def

    if not intended_target_level:
        capability_floor_target_id = fourr_capability_floor_target_id(feasible_capabilities)
        if capability_floor_target_id and capability_floor_target_id in valid_level_ids:
            current_recommended_order = fourr_target_order(kb, str(recommended_target_def.get("id", "R1")))
            floor_order = fourr_target_order(kb, capability_floor_target_id)
            lower_levels_ready = all(
                level_status.get(str(l.get("id", "")), {}).get("filled_or_close")
                for l in levels
                if fourr_target_order(kb, str(l.get("id", ""))) < floor_order
            )
            if floor_order > current_recommended_order and lower_levels_ready:
                recommended_target_def = valid_level_ids[capability_floor_target_id]
                recommended_support_status = "supported in planning by feasible capabilities"
                level_status.setdefault(capability_floor_target_id, {})
                level_status[capability_floor_target_id]["planning_ready"] = True
                level_status[capability_floor_target_id]["capability_floor_applied"] = True

    recommended_target_id = str(recommended_target_def["id"])
    evidence_baseline_id = str(evidence_baseline_def["id"])

    target_eval = evaluated["levels"].get(recommended_target_id, {"gate_scores": [], "supporting_capabilities": [], "action_items_tailored": []})

    criteria_supported = []
    gaps_to_reach = []
    for g in target_eval.get("gate_scores", []):
        criterion = g.get("criterion", "")
        score = int(g.get("score", 0))
        if score == 2:
            criteria_supported.append(criterion)
        elif score == 1:
            gaps_to_reach.append(f"{criterion} (partial evidence)")
        else:
            gaps_to_reach.append(f"{criterion} (no explicit evidence)")

    capability_alignment = {}
    for lvl in levels:
        lid = str(lvl["id"])
        capability_alignment[lid] = evaluated["levels"].get(lid, {}).get("supporting_capabilities", [])

    build_plan = fourr_build_plan_for_target(
        kb=kb,
        evaluated=evaluated,
        feasible_capabilities=feasible_capabilities,
        target_id=recommended_target_id,
    )
    comprehensive_action_rows = fourr_build_comprehensive_action_items({
        "recommended_target_level": recommended_target_id,
        "build_plan": build_plan,
    }, sector=sector, problem_statement=problem_statement)
    comprehensive_action_items = fourr_comprehensive_action_strings(comprehensive_action_rows)

    base_action_rows: List[Dict[str, Any]] = []
    recommended_order = fourr_target_order(kb, recommended_target_id)
    for lvl in levels:
        lid = str(lvl.get("id", "")).strip()
        if fourr_target_order(kb, lid) > recommended_order:
            break
        lvl_eval = evaluated["levels"].get(lid, {})
        raw_actions = [str(x).strip() for x in lvl_eval.get("action_items_tailored", []) if str(x).strip()]
        if not raw_actions:
            raw_actions = [str(x).strip() for x in lvl.get("action_items_to_reach_this_level", []) if str(x).strip()]
        for action in raw_actions:
            base_action_rows.append({
                "fourr_level": lid,
                "action_item": f"{lid} action",
                "what_to_do": action,
                "why_it_matters": f"This work is required to reach {recommended_target_id}.",
                "use_case_specific_example": "",
                "required_data_or_inputs": [],
                "expected_output_or_evidence": "",
                "dependencies_or_gaps": "",
            })

    action_item_seed_result = {
        "recommended_target_level": recommended_target_id,
        "build_plan": build_plan,
    }
    base_tailored = fourr_ensure_tailored_actions_cover_target(
        action_item_seed_result,
        {"section4_tailored_4r_action_items": base_action_rows},
    )
    priority_action_items = fourr_select_action_items_through_target(
        action_item_seed_result,
        base_tailored,
        max_actions,
    )

    near_term_next_target_level = None
    near_term_next_target_name = None
    target_order = fourr_target_order(kb, recommended_target_id)
    for lvl in levels:
        try:
            order = int(lvl.get("order", 999))
        except Exception:
            order = 999
        if order == target_order + 1:
            near_term_next_target_level = str(lvl.get("id", "")).strip() or None
            near_term_next_target_name = str(lvl.get("name", near_term_next_target_level or "")).strip() or near_term_next_target_level
            break

    return {
        "assessment_type": "pre_build_4r_target_assessment_with_build_plan",
        "highest_supported_target_level": recommended_target_id if highest_feasible_def is not None else None,
        "highest_supported_target_name": str(highest_feasible_def.get("name")) if highest_feasible_def is not None else None,
        "recommended_target_level": recommended_target_id,
        "recommended_target_name": str(recommended_target_def.get("name", recommended_target_id)),
        "current_supported_target_level": evidence_baseline_id,
        "current_supported_target_name": str(evidence_baseline_def.get("name", evidence_baseline_id)),
        "current_target_support_status": evidence_baseline_status,
        "near_term_next_target_level": near_term_next_target_level,
        "near_term_next_target_name": near_term_next_target_name,
        "feasible_next_target_level": recommended_target_id,
        "feasible_next_target_name": str(recommended_target_def.get("name", recommended_target_id)),
        "target_support_status": recommended_support_status,
        "intended_target_level": intended_target_level,
        "intended_target_note": intended_target_note,
        "target_confidence": fourr_confidence_label(target_eval.get("gate_scores", [])),
        "planning_summary": evaluated.get("planning_summary", ""),
        "feasible_capabilities_used": feasible_capabilities,
        "capability_alignment_by_level": capability_alignment,
        "criteria_supported_for_target": criteria_supported,
        "gaps_to_reach_target": gaps_to_reach,
        "action_items_to_reach_target": comprehensive_action_items,
        "priority_action_items_to_reach_target": priority_action_items,
        "comprehensive_action_items_to_reach_target": comprehensive_action_rows,
        "build_plan": build_plan,
        "risks_or_notes": evaluated.get("risks_or_notes", []),
        "level_status": level_status,
        "level_evaluations": evaluated["levels"],
    }


def compact_4r_steps_up_to_target(kb: Dict[str, Any], target_id: str) -> List[Dict[str, Any]]:
    levels = get_4r_levels_in_order(kb)
    target_order = fourr_target_order(kb, target_id)
    out: List[Dict[str, Any]] = []
    for lvl in levels:
        try:
            order = int(lvl.get("order", 999))
        except Exception:
            order = 999
        if order > target_order:
            break
        wf_steps = []
        for wf in lvl.get("workflow_steps", []) or []:
            if not isinstance(wf, dict):
                continue
            wf_steps.append({
                "step_id": str(wf.get("step_id", "")).strip(),
                "step_title": str(wf.get("step_title", "")).strip(),
                "tasks": [
                    {
                        "task_id": str(t.get("task_id", "")).strip(),
                        "task_text": str(t.get("task_text", "")).strip(),
                        "example": str(t.get("example", "")).strip(),
                    }
                    for t in (wf.get("tasks", []) or []) if isinstance(t, dict) and str(t.get("task_text", "")).strip()
                ],
            })
        out.append({
            "id": str(lvl.get("id", "")).strip(),
            "name": str(lvl.get("name", "")).strip(),
            "description": str(lvl.get("description", "")).strip(),
            "core_outcome": str(lvl.get("core_outcome", "")).strip(),
            "workflow_steps": wf_steps,
            "minimum_gate_criteria": [str(x).strip() for x in (lvl.get("minimum_gate_criteria", []) or []) if str(x).strip()],
            "action_items_to_reach_this_level": [str(x).strip() for x in (lvl.get("action_items_to_reach_this_level", []) or []) if str(x).strip()],
        })
    return out
