"""pipeline / dtc responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import json
import re
from dtafai.config import ARTIFACTS_HINT, OUTPUT_FORMATTING
from dtafai.models.capabilities import CAPS, CATEGORY_DESCRIPTION
from dtafai.utils.files import compact_text_for_prompt

def parse_priorities_from_text(md: str) -> Dict[str, str]:
    """
    Robustly parses priorities from Step 2 output.

    Supports:
    - Inline: DS.AI [E], DS.AI (E), DS.AI - E
    - Section lists under:
        ### Essential (must have)
        ### High Value (important for full business value)
        ### Future Enhancement (beneficial for long-term evolution)

    Conflict handling:
    - Highest priority wins: E > H > F
    """
    def rank(p: str) -> int:
        return {"E": 3, "H": 2, "F": 1}.get(p, 0)

    def set_pri(d: Dict[str, str], cap: str, p: str) -> None:
        cap = cap.strip()
        p = p.strip().upper()
        if cap and p in {"E", "H", "F"}:
            if rank(p) > rank(d.get(cap, "")):
                d[cap] = p

    def priority_from_text(text: str) -> str:
        low = text.lower()
        bracket = re.search(r"[\[(]\s*([ehf])\s*[\])]", text, flags=re.I)
        if bracket:
            return bracket.group(1).upper()

        cells = [c.strip().lower() for c in text.strip().strip("|").split("|")]
        for cell in reversed(cells):
            cleaned = re.sub(r"[*_`]", "", cell).strip()
            if cleaned in {"e", "essential"}:
                return "E"
            if cleaned in {"h", "high", "high value", "high-value"}:
                return "H"
            if cleaned in {"f", "future", "future enhancement", "future-enhancement"}:
                return "F"

        if re.search(r"\bessential\b|\bmust[-\s]?have\b", low):
            return "E"
        if re.search(r"\bhigh[-\s]?value\b", low):
            return "H"
        if re.search(r"\bfuture\b|\benhancement\b|\blater\b", low):
            return "F"
        return ""

    priorities: Dict[str, str] = {}
    lines = md.splitlines()
    cap_pat = re.compile(r"\b([A-Z]{2}\.[A-Z0-9]{2})\b")

    # Inline patterns
    inline_patterns = [
        r"\b([A-Z]{2}\.[A-Z0-9]{2})\s*\[\s*([EHF])\s*\]",
        r"\b([A-Z]{2}\.[A-Z0-9]{2})\s*\(\s*([EHF])\s*\)",
        r"\b([A-Z]{2}\.[A-Z0-9]{2})\s*[-:]\s*([EHF])\b",
        r"\|\s*([A-Z]{2}\.[A-Z0-9]{2})\s*\[\s*([EHF])\s*\]",
    ]
    for pat in inline_patterns:
        for cap_id, level in re.findall(pat, md):
            set_pri(priorities, cap_id, level)

    # Markdown tables often put the capability code in one cell and the priority
    # in a different cell, optionally bolded. Parse priority from the whole row.
    for line in lines:
        caps_in_line = cap_pat.findall(line)
        if not caps_in_line:
            continue
        pri = priority_from_text(line)
        if not pri:
            continue
        for cap_id in caps_in_line:
            set_pri(priorities, cap_id, pri)

    # Section bullet lists
    section_specs = [
        ("Essential (must have)", "E"),
        ("High Value (important for full business value)", "H"),
        ("Future Enhancement (beneficial for long-term evolution)", "F"),
    ]

    def find_heading_index(heading_text: str) -> Optional[int]:
        expected_priority = priority_from_text(heading_text)
        for i, line in enumerate(lines):
            stripped = line.strip()
            if not stripped.startswith("#"):
                continue
            heading = stripped.lstrip("#").strip()
            if heading.lower() == heading_text.strip().lower():
                return i
            if expected_priority and priority_from_text(heading) == expected_priority:
                return i
        return None

    for heading, pri in section_specs:
        start = find_heading_index(heading)
        if start is None:
            continue
        i = start + 1
        while i < len(lines):
            line = lines[i]
            if line.strip().startswith("### "):
                break
            if line.strip().startswith(("-", "*")):
                for cap_id in cap_pat.findall(line):
                    set_pri(priorities, cap_id, pri)
            i += 1

    return priorities


def apply_capability_priority_floor(
    priorities: Dict[str, str],
    *,
    sector: str,
    problem_statement: str,
) -> tuple[Dict[str, str], Dict[str, Dict[str, str]]]:
    """Stabilize Step 2's capability profile from explicit use-case language.

    The local model still selects and explains capabilities, but these floors keep
    core capabilities from drifting between priority levels when the user's own
    problem statement clearly requires them.
    """
    out = dict(priorities or {})
    applied: Dict[str, Dict[str, str]] = {}
    text = f"{sector} {problem_statement}".lower()

    def has_any(*patterns: str) -> bool:
        return any(re.search(pattern, text, flags=re.I) for pattern in patterns)

    def promote(cap_id: str, priority: str, reason: str) -> None:
        priority = priority.upper()
        if priority not in {"E", "H", "F"}:
            return
        current = out.get(cap_id, "")
        if {"": 0, "F": 1, "H": 2, "E": 3}.get(priority, 0) > {"": 0, "F": 1, "H": 2, "E": 3}.get(current, 0):
            out[cap_id] = priority
            applied[cap_id] = {
                "from": current,
                "to": priority,
                "reason": reason,
            }

    if has_any(r"\bdata[-\s]?driven\b", r"\breal[-\s]?time\b", r"\bmonitor", r"\bpredict", r"\banaly"):
        promote("DS.AI", "E", "Use case requires data acquisition or data-driven analysis.")
        promote("DS.TR", "E", "Use case requires usable data for analysis, monitoring, prediction, or reporting.")
        promote("UX.BV", "E", "Use case requires basic human-readable outputs or insight.")

    if has_any(r"\breal[-\s]?time\b", r"\bcontinuous", r"\bstream", r"\blow[-\s]?latency\b", r"\bupdates?\b"):
        promote("DS.ST", "E", "Use case requires continuous or real-time data movement.")
        promote("DS.RT", "E", "Use case requires low-latency processing or action.")
        promote("DS.AS", "E", "Use case requires distributing updates or events across services.")
        promote("UX.RM", "E", "Use case requires continuously updated monitoring.")

    if has_any(r"\bsensor", r"\biot\b", r"\bscada\b", r"\bplc\b", r"\bmachine\b", r"\bequipment\b", r"\basset\b", r"\bdevice\b"):
        promote("IR.IO", "E", "Use case involves equipment, devices, sensors, or control-system data.")
        promote("MG.DM", "E", "Use case involves connected equipment, devices, or assets that need lifecycle management.")

    if has_any(r"\berp\b", r"\bmes\b", r"\bcmms\b", r"\beam\b", r"\benterprise\b", r"\bscheduling software\b", r"\bbusiness system"):
        promote("IR.ET", "E", "Use case requires enterprise-system integration.")

    if has_any(r"\bcad\b", r"\bcam\b", r"\bbim\b", r"\bengineering\b", r"\bcnc\b", r"\bmachining\b", r"\bproduction job\b"):
        promote("IR.EG", "E", "Use case references engineering, production, or machining systems.")

    if has_any(r"\bschedule", r"\boptim", r"\borchestrat", r"\bworkflow", r"\bautomate", r"\bdecision[-\s]?making\b"):
        promote("IC.OS", "E", "Use case requires scheduling, optimization, orchestration, or automation.")

    if has_any(r"\bsearch\b", r"\bquery\b", r"\bretrieve\b", r"\binsight\b", r"\bdetermine whether\b", r"\bcapability and capacity\b"):
        promote("IC.SR", "E", "Use case requires finding or retrieving operational evidence for decisions.")

    if has_any(r"\bai\b", r"\bmachine learning\b", r"\bpredict", r"\bforecast", r"\bremaining useful life\b", r"\brul\b", r"\badaptive\b"):
        promote("IC.AI", "E", "Use case explicitly requires AI, learning, prediction, or adaptive reasoning.")
        promote("IC.PR", "H", "Use case includes prediction or forecasting needs.")
        promote("DS.BP", "E", "Use case likely needs historical or batch records to support prediction and validation.")
        promote("DS.SG", "H", "Predictive use cases may benefit from synthetic data for model testing or coverage.")

    if has_any(r"\bsimulation\b", r"\bmodel\b", r"\bwhat[-\s]?if\b", r"\bscenario\b", r"\breplicat"):
        promote("IC.SM", "E", "Use case explicitly requires modeling, simulation, scenario work, or replication.")
        promote("DS.SR", "F", "Simulation-heavy use cases may later need a simulation model repository.")

    if has_any(r"\bmonitor", r"\bhealth\b", r"\bdegradation\b", r"\bmaintenance\b", r"\bavailability\b", r"\bperformance\b"):
        promote("MG.SM", "E", "Use case requires monitoring system, asset, or operational health.")
        promote("UX.DB", "H", "Monitoring use cases benefit from dashboard views for KPIs and status.")

    if has_any(r"\bkpi\b", r"\bquality\b", r"\bcost\b", r"\btime\b", r"\breport", r"\bsummary\b", r"\bthroughput\b"):
        promote("DS.AG", "H", "Use case includes summarized operating, KPI, quality, cost, time, or throughput views.")

    if has_any(r"\bsecurity\b", r"\bprivacy\b", r"\bconfidential", r"\bunauthorized\b", r"\baccess\b", r"\bdata\b"):
        promote("TW.SC", "E", "Use case uses operational data and needs basic digital-twin security.")
    if has_any(r"\bprivacy\b", r"\bpersonal\b", r"\bgdpr\b", r"\bphi\b", r"\bpii\b"):
        promote("TW.PR", "H", "Use case includes privacy-sensitive data or compliance concerns.")

    return out, applied


def build_step0(loaded: Dict[str, str], sector: str) -> str:
    return loaded["step0"].replace("[Blank]", sector) + "\n\n" + OUTPUT_FORMATTING + ARTIFACTS_HINT


def build_step1(loaded: Dict[str, str], problem_statement: str) -> str:
    return loaded["step1"].replace("[Blank]", problem_statement) + "\n\n" + OUTPUT_FORMATTING + ARTIFACTS_HINT


def build_step_simple(loaded: Dict[str, str], key: str) -> str:
        extra = ""
        if key == "step2":
            extra = (
                "\n\nIMPORTANT FORMATTING REQUIREMENT: For every capability row in every table, "
                "you MUST append a priority tag as the final column.\n"
                "Keep the capability rationale generic to the user's stated sector and problem. "
                "Do not introduce example assets, devices, systems, or workflows that were not supplied by the user.\n"
                "Priority tags:\n"
                "- [E] = Essential (must have for core functionality)\n"
                "- [H] = High Value (important for full business value)\n"
                "- [F] = Future Enhancement (beneficial for long-term evolution)\n\n"
                "Every single capability row must end with [E], [H], or [F]. "
                "Do not use words like 'Essential' or 'Important' in place of these tags.\n"
                "Example row format:\n"
                "| **DS.AI** | Data Acquisition & Ingestion | Required for repeatable source-data collection | Data acquisition layer | [E] |"
            )
        return loaded[key] + extra + "\n\n" + OUTPUT_FORMATTING + ARTIFACTS_HINT


def compact_cpt_catalog() -> List[Dict[str, str]]:
    """Deterministic CPT catalog used instead of injecting full cpt.md."""
    rows: List[Dict[str, str]] = []
    for _, _, cap_id, name in CAPS:
        category = cap_id.split(".")[0]
        rows.append({
            "capability_id": cap_id,
            "name": name,
            "category": category,
            "category_description": CATEGORY_DESCRIPTION.get(category, ""),
            "short_description": f"{name}. {CATEGORY_DESCRIPTION.get(category, '')}".strip(),
        })
    return rows


def compact_cpt_summary_text() -> str:
    categories = [
        {"category": key, "description": CATEGORY_DESCRIPTION[key]}
        for key in ("DS", "IR", "IC", "UX", "MG", "TW")
    ]
    payload = {
        "note": "Compact deterministic CPT catalog. Use these IDs and names; do not invent capability IDs.",
        "categories": categories,
        "capabilities": compact_cpt_catalog(),
    }
    return json.dumps(payload, indent=2)


def candidate_capability_details(cap_ids: List[str]) -> List[Dict[str, str]]:
    details: List[Dict[str, str]] = []
    catalog = {row["capability_id"]: row for row in compact_cpt_catalog()}
    for cid in cap_ids:
        if cid in catalog:
            details.append(catalog[cid])
    return details


def dtc_base_messages() -> List[Dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "You are a precise, structured digital twin analyst and technical writer. "
                "Follow instructions exactly. Use concise, actionable language. "
                "When asked for tables, provide tables."
            ),
        },
        {
            "role": "system",
            "content": (
                "Keep the analysis generic to the user's stated sector and problem statement. "
                "Do not import assets, technologies, workflows, examples, or assumptions from unrelated domains. "
                "If the use case lacks detail, name the missing information instead of inventing domain specifics."
            ),
        },
    ]


def build_dtc_step_messages(
    *,
    step_id: str,
    prompt_text: str,
    outputs: Dict[str, str],
    cpt_summary: str,
) -> List[Dict[str, str]]:
    """Build focused per-step context instead of carrying the full conversation."""
    step_label = str(step_id)
    if step_label == "0":
        content = (
            "Compact CPT reference:\n"
            f"{cpt_summary}\n\n"
            "Step 0 prompt:\n"
            f"{prompt_text}"
        )
    elif step_label == "1":
        content = (
            "Step 0 output summary:\n"
            f"{compact_text_for_prompt(outputs.get('0', ''), 1200)}\n\n"
            "Step 1 prompt:\n"
            f"{prompt_text}"
        )
    elif step_label == "2":
        content = (
            "Short CPT summary:\n"
            f"{cpt_summary}\n\n"
            "Step 1 output:\n"
            f"{compact_text_for_prompt(outputs.get('1', ''), 5000)}\n\n"
            "Step 2 prompt:\n"
            f"{prompt_text}"
        )
    elif step_label.startswith("3"):
        content = (
            "Step 2 output:\n"
            f"{compact_text_for_prompt(outputs.get('2', ''), 6000)}\n\n"
            "Step 3 prompt:\n"
            f"{prompt_text}"
        )
    else:
        content = prompt_text
    return dtc_base_messages() + [{"role": "user", "content": content}]
