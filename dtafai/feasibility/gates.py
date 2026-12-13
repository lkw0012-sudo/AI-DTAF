"""feasibility / gates responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import re
from dtafai.llm.client import repair_json_response_with_ollama, structured_json_chat
from dtafai.models.capabilities import CAP_NAME
from dtafai.models.llm_schemas import dtaf_gate_json_schema
from dtafai.pipeline.dtc import candidate_capability_details
from dtafai.utils.evidence import coerce_preferred_text, normalize_ws
from dtafai.utils.files import compact_text_for_prompt
from dtafai.utils.json import dtaf_safe_json_extract

def dtaf_clean_prerequisite_item(value: Any) -> str:
    """Return a user-facing checklist item, or '' for placeholders/numbers.

    Local models sometimes return placeholder indexes like 1, 2, 3 for the
    checklist. Those must never be shown to users as readiness questions.
    """
    if isinstance(value, dict):
        value = coerce_preferred_text(
            value,
            preferred_keys=["text", "check", "question", "prerequisite", "requirement", "description"],
        )
    if isinstance(value, (int, float)):
        return ""

    item = normalize_ws(value)
    if not item:
        return ""

    item = re.sub(r"^\s*(?:[-*]\s*)?(?:\(?[A-Za-z]\)?|(?:item|check|prerequisite|requirement)?\s*\d+)[\).:\-]\s+", "", item, flags=re.I)
    item = normalize_ws(item)
    low = item.lower().strip()

    if re.fullmatch(r"(?:[a-z]|\d+|#?\d+|item\s*\d+|check\s*\d+|prerequisite\s*\d+|requirement\s*\d+)", low):
        return ""
    if "..." in item or low in {"n/a", "none", "null", "todo", "tbd"}:
        return ""
    if re.search(r"\b(concrete yes/no prerequisite|placeholder|example prerequisite)\b", low):
        return ""

    words = re.findall(r"[A-Za-z][A-Za-z0-9'/-]*", item)
    alpha_count = len(re.findall(r"[A-Za-z]", item))
    if len(words) < 3 or alpha_count < 12:
        return ""

    return item


def dtaf_sanitize_prerequisites(items: Any) -> List[str]:
    if not isinstance(items, list):
        return []

    cleaned: List[str] = []
    seen = set()
    for item in items:
        text = dtaf_clean_prerequisite_item(item)
        key = text.lower()
        if text and key not in seen:
            cleaned.append(text)
            seen.add(key)
    return cleaned


def dtaf_validate_gates(obj: Dict[str, Any], cap_ids: list[str]) -> Dict[str, Dict[str, Any]]:
    """
    Expected schema:
    {
      "capabilities": {
        "DS.AI": {"prerequisites":[...], "hard_gates":[0,2], "notes":"..."},
        ...
      }
    }

    Guarantees every capability has at least 3 checklist items.
    """
    caps_obj = obj.get("capabilities", {})
    if not isinstance(caps_obj, dict):
        raise ValueError("JSON missing 'capabilities' dict")

    out: Dict[str, Dict[str, Any]] = {}

    for cid in cap_ids:
        entry = caps_obj.get(cid, {})
        if not isinstance(entry, dict):
            entry = {}

        prereq = entry.get("prerequisites", [])
        hard = entry.get("hard_gates", [])
        notes = entry.get("notes", "")

        prereq = dtaf_sanitize_prerequisites(prereq)

        # NEW: treat 1 or 2 item lists as incomplete
        if len(prereq) < 3:
            fallback = dtaf_fallback_gates(cid, "")
            fallback_items = fallback.get("prerequisites", [])

            for item in fallback_items:
                item = dtaf_clean_prerequisite_item(item)
                if item and item not in prereq:
                    prereq.append(item)

                if len(prereq) >= 3:
                    break

        # Final backup, just in case fallback itself is short
        while len(prereq) < 3:
            prereq.append(f"You can define the data, access, and implementation needs for {cid}")

        if len(prereq) > 10:
            prereq = prereq[:10]

        if not isinstance(hard, list):
            hard = []

        hard2: list[int] = []

        for x in hard:
            if isinstance(x, int):
                hard2.append(x)
            elif isinstance(x, str) and x.isdigit():
                hard2.append(int(x))

        hard2 = sorted(set([h for h in hard2 if 0 <= h < len(prereq)]))

        if len(hard2) == 0:
            hard2 = [0]

        if len(hard2) > 4:
            hard2 = hard2[:4]

        out[cid] = {
            "prerequisites": prereq,
            "hard_gates": hard2,
            "notes": str(notes).strip(),
        }

    return out


def dtaf_repair_gate_json_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    cap_ids: list[str],
    raw_text: str,
    raw_outdir: Optional[Path] = None,
    stage_name: str = "capability_feasibility_gates",
) -> Dict[str, Any]:
    schema = dtaf_gate_json_schema(list(cap_ids))
    repaired = repair_json_response_with_ollama(
        base_url=base_url,
        model=model,
        timeout=timeout,
        retries=retries,
        raw_text=raw_text,
        schema=schema,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
        max_tokens=min(8192, 1200 + 700 * len(cap_ids)),
    )
    return dtaf_safe_json_extract(repaired)


def dtaf_generate_gates_with_ollama(
    *,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    step1: str,
    step2: str,
    step3: str,
    cap_ids: list[str],
    raw_outdir: Optional[Path] = None,
    stage_name: str = "capability_feasibility_gates",
) -> Dict[str, Dict[str, Any]]:
    cap_list = candidate_capability_details(cap_ids)
    compact_evidence = {
        "step1_summary": compact_text_for_prompt(step1, 1600),
        "step2_summary": compact_text_for_prompt(step2, 1800),
        "step3_summary": compact_text_for_prompt(step3, 1800),
    }
    schema = dtaf_gate_json_schema(list(cap_ids))

    messages = [
        {"role": "system", "content": "Return exactly one valid JSON object matching the provided schema. No markdown, no code fence, no explanation."},
        {"role": "user", "content": (
            "Generate capability-specific readiness checklists.\n"
            "Rules:\n"
            "- For EACH capability: 3 to 8 prerequisites (max 10), phrased as concrete yes/no checks.\n"
            "- Every prerequisite must be a full sentence or clear checklist phrase. Never return bare numbers, item IDs, placeholders, or labels like 1, 2, 3.\n"
            "- Mark 1 to 4 items as HARD GATES (missing => not feasible now).\n"
            "- Use Step 1/2/3 text to tailor to the use case.\n"
            "- Use exactly the capability IDs provided in Capability list; do not add or rename IDs.\n"
            "- hard_gates must be zero-based integer indexes into that capability's prerequisites list.\n"
            "- Return a raw JSON object only. Do not wrap it in ```json fences.\n"
            "- Output JSON exactly:\n"
            "{\n"
            '  "capabilities": {\n'
            '    "DS.AI": {"prerequisites":["The required source data can be accessed repeatedly by the project team", "The team can identify stable asset or job IDs for joining records", "The data owner can verify sample records before production use"], "hard_gates":[0,1], "notes":"Use concrete checklist text, never numbers."}\n'
            "  }\n"
            "}\n\n"
            f"Candidate capability details:\n{json.dumps(cap_list, indent=2)}\n\n"
            f"Compact workflow evidence:\n{json.dumps(compact_evidence, indent=2)}\n"
        )},
    ]

    out = structured_json_chat(
        base_url=base_url,
        model=model,
        messages=messages,
        schema=schema,
        max_tokens=min(8192, 1200 + 900 * len(cap_ids)),
        timeout=timeout,
        retries=retries,
        raw_outdir=raw_outdir,
        stage_name=stage_name,
    )
    try:
        obj = dtaf_safe_json_extract(out)
        return dtaf_validate_gates(obj, cap_ids)
    except Exception as first_error:
        repaired_obj = dtaf_repair_gate_json_with_ollama(
            base_url=base_url,
            model=model,
            timeout=timeout,
            retries=retries,
            cap_ids=cap_ids,
            raw_text=out,
            raw_outdir=raw_outdir,
            stage_name=stage_name,
        )
        try:
            return dtaf_validate_gates(repaired_obj, cap_ids)
        except Exception as repair_error:
            raise ValueError(
                f"Model did not return valid DTAF gate JSON after repair. "
                f"Initial parse/validation error: {first_error}; repair error: {repair_error}"
            ) from repair_error


def dtaf_fallback_gates(cap_id: str, priority: str) -> Dict[str, Any]:
    """
    Lightweight fallback (generic by category) if LLM JSON fails.
    """
    cat = cap_id.split(".")[0]
    prereq = []
    hard = [0]
    if cat == "DS":
        prereq = [
            "You can access the needed source data in a repeatable way (not manual retyping)",
            "You can move data into a usable store (files/db/historian) consistently",
            "You can identify assets/jobs with stable IDs to join data later",
            "You can define the required fields, timestamps, update frequency, and data owner for this capability",
        ]
        hard = [0, 1, 2]
    elif cat == "IR":
        prereq = [
            "You have credentials/export/API access to the target system",
            "You can map identifiers between systems (job IDs, part numbers, machine IDs)",
            "Policy/security allows the integration in production",
            "You can test the integration with a small sample transaction or data extract",
        ]
        hard = [0, 1]
    elif cat == "IC":
        prereq = [
            "You have enough data to compute/derive the outputs for this capability",
            "You can define success criteria/labels for the analytics",
            "You have a place to run analytics and store results",
            "You can review generated outputs with a domain owner before using them for decisions",
        ]
        hard = [0]
    elif cat == "UX":
        prereq = [
            "You have a tool to display the results (dashboard/BI/web/SCADA/Excel)",
            "You know the target user and what decision they will make from the display",
            "You can define the key measures, refresh rate, and alert thresholds the user needs",
        ]
        hard = [0]
    elif cat in {"MG", "TW"}:
        prereq = [
            "You can meet the required governance/security needs for the data/services",
            "You can monitor and log the pipeline/service health at a basic level",
            "You can assign an owner to review incidents, exceptions, access, or reliability issues",
        ]
        hard = [0]
    else:
        prereq = ["You have the data and access needed to implement this capability"]
        hard = [0]

    return {
        "cap_id": cap_id,
        "cap_name": CAP_NAME.get(cap_id, "(unknown)"),
        "priority": priority,
        "prerequisites": prereq,
        "hard_gates": hard,
        "notes": "(fallback)",
    }


def dtaf_sanitize_cap_for_display(cap: Dict[str, Any]) -> Dict[str, Any]:
    cid = str(cap.get("cap_id", "")).strip()
    fallback = dtaf_fallback_gates(cid, str(cap.get("priority", "")))
    prereq = dtaf_sanitize_prerequisites(cap.get("prerequisites", []))

    for item in fallback.get("prerequisites", []):
        cleaned = dtaf_clean_prerequisite_item(item)
        if cleaned and cleaned not in prereq:
            prereq.append(cleaned)
        if len(prereq) >= 3:
            break

    while len(prereq) < 3:
        prereq.append(f"You can define the data, access, and implementation needs for {cid or 'this capability'}.")

    hard = cap.get("hard_gates", [])
    if not isinstance(hard, list):
        hard = []
    hard2: List[int] = []
    for item in hard:
        if isinstance(item, int):
            hard2.append(item)
        elif isinstance(item, str) and item.strip().isdigit():
            hard2.append(int(item.strip()))
    hard2 = sorted(set([idx for idx in hard2 if 0 <= idx < len(prereq)]))
    if not hard2:
        hard2 = [0]

    out = dict(cap)
    out["cap_id"] = cid or fallback.get("cap_id", "")
    out["cap_name"] = str(cap.get("cap_name") or fallback.get("cap_name", "")).strip()
    out["priority"] = str(cap.get("priority") or fallback.get("priority", "")).strip()
    out["prerequisites"] = prereq[:10]
    out["hard_gates"] = hard2[:4]
    return out


def dtaf_score(cap: Dict[str, Any], have: List[int]) -> Dict[str, Any]:
    n = len(cap["prerequisites"])
    have_set = set(have)
    missing = [i for i in range(n) if i not in have_set]
    missing_hard = [i for i in cap["hard_gates"] if i not in have_set]
    feasible = len(missing_hard) == 0
    readiness = (len(have_set) / n) if n else 0.0
    return {
        "cap_id": cap["cap_id"],
        "cap_name": cap["cap_name"],
        "priority": cap["priority"],
        "feasible_now": feasible,
        "readiness_score": round(readiness, 3),
        "have_indices": sorted(list(have_set)),
        "missing_indices": missing,
        "missing_hard_gate_indices": missing_hard,
    }
