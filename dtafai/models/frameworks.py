"""models / frameworks responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import json
import re


def get_4r_levels_in_order(kb: Dict[str, Any]) -> List[Dict[str, Any]]:
    levels = [lvl for lvl in kb.get("levels", []) if isinstance(lvl, dict) and lvl.get("id")]
    levels.sort(key=lambda x: int(x.get("order", 999)))
    return levels


def fourr_normalize_action_level(level: Any) -> str:
    m = re.search(r"\bR\s*([1-4])\b", str(level or ""), flags=re.I)
    return f"R{m.group(1)}" if m else ""


def fourr_safe_action_items_extract(s: str) -> Dict[str, Any]:
    s = s.strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    m = re.search(r"\{.*\}", s, flags=re.S)
    if not m:
        raise ValueError("Model did not return JSON for the 4R action items")
    return json.loads(m.group(0))


def fourr_validate_action_items(obj: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(obj, dict):
        obj = {}
    items = obj.get("section4_tailored_4r_action_items", obj.get("section2_tailored_4r_action_items", []))
    if not isinstance(items, list):
        items = []
    normalized_items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        req = item.get("required_data_or_inputs", [])
        if not isinstance(req, list):
            req = [str(req)] if str(req).strip() else []
        req = [str(x).strip() for x in req if str(x).strip()][:12]
        normalized_items.append({
            "fourr_level": str(item.get("fourr_level", "")).strip(),
            "action_item": str(item.get("action_item", "")).strip(),
            "what_to_do": str(item.get("what_to_do", "")).strip(),
            "why_it_matters": str(item.get("why_it_matters", "")).strip(),
            "use_case_specific_example": str(item.get("use_case_specific_example", "")).strip(),
            "required_data_or_inputs": req,
            "expected_output_or_evidence": str(item.get("expected_output_or_evidence", "")).strip(),
            "dependencies_or_gaps": str(item.get("dependencies_or_gaps", "")).strip(),
        })
    def _norm_list(value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return [str(x).strip() for x in value if str(x).strip()][:25]
    return {
        "section1_4r_target_summary": str(obj.get("section1_4r_target_summary", "")).strip(),
        "section2_planning_summary": str(obj.get("section2_planning_summary", "")).strip(),
        "section3_desired_future_vision_vs_current_feasible_target": str(obj.get("section3_desired_future_vision_vs_current_feasible_target", "")).strip(),
        "section4_tailored_4r_action_items": normalized_items,
        "section5_priority_action_list": _norm_list(obj.get("section5_priority_action_list", obj.get("section3_priority_action_list", []))),
        "section6_missing_information_or_data_gaps": _norm_list(obj.get("section6_missing_information_or_data_gaps", obj.get("section4_missing_information_or_data_gaps", []))),
        "section7_future_work_beyond_current_level": _norm_list(obj.get("section7_future_work_beyond_current_level", obj.get("section5_future_work_beyond_current_level", []))),
    }


def get_4s_levels_in_order(kb: Dict[str, Any]) -> List[Dict[str, Any]]:
    levels = [lvl for lvl in kb.get("levels", []) if isinstance(lvl, dict) and lvl.get("level_id")]
    def sort_key(x: Dict[str, Any]) -> int:
        m = re.search(r"(\d+)", str(x.get("level_id", "")))
        return int(m.group(1)) if m else 999
    levels.sort(key=sort_key)
    return levels
