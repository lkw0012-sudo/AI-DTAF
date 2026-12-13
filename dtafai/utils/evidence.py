"""utils / evidence responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import ast
import json
import re


UNRELATED_EXAMPLE_TERMS = [
    r"octoprint", r"3d printer", r"printer", r"printing bed", r"print bed", r"extruder", r"thermocouple",
    r"pallet elevator", r"pallet", r"conveyor", r"head install", r"head load", r"head return", r"head buffer",
    r"additive manufacturing", r"fdm", r"simio", r"raspberry pi", r"humidity sensor", r"distance sensor",
    r"customer preferences", r"marketing efforts", r"market conditions"
]


UNRELATED_EXAMPLE_RE = re.compile(r"(" + "|".join(UNRELATED_EXAMPLE_TERMS) + r")", re.I)


NO_EVIDENCE_RE = re.compile(r"\b(no\s+(explicit\s+)?evidence|no\s+clear\s+evidence|not\s+provided|missing\s+evidence|none\b|not\s+available|not\s+implemented|not\s+yet\s+implemented|no\s+predictive\s+models|no\s+real-?time\s+anomaly\s+detection|no\s+real-?time\s+decision-?making|lacks\b|does\s+not\s+provide|not\s+clearly\s+defined)\b", re.I)


PARTIAL_EVIDENCE_RE = re.compile(r"\b(partial|partially|implied|limited|weak|incomplete|suggests|some\s+evidence|not\s+fully|not\s+direct|unclear|not\s+explicit|not\s+detailed|not\s+fully\s+detailed|not\s+yet\s+verified|not\s+yet\s+validated|still\s+needs)\b", re.I)


GENERIC_ACTION_RE = re.compile(r"\b(ensure|check|verify|validate|map|define|build|develop|implement)\b", re.I)


GENERIC_STOPWORDS = {
    'digital','twin','system','systems','provide','providing','accurate','data','driven','insight','before','begins',
    'must','need','needed','should','would','could','will','using','used','based','from','into','with','that','this',
    'their','there','which','about','support','supports','supporting','quality','cost','time','process','processes',
    'real','world','current','future','level','target','build','planned','planning','decision','decisions','making',
    'determine','whether','create','complete','enable','enables','develop','implement','implementation','analysis',
    'assessment','workflow','workflows','capability','capabilities','use','case','specific','business','value',
    'high','low','medium','required','requirement','requirements','want','wants','help','guide','guidance'
}


def normalize_ws(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def contains_unrelated_example_text(text: Any, sector: str = "", problem_statement: str = "") -> bool:
    s = str(text or "")
    context = f"{sector} {problem_statement}".lower()
    for match in UNRELATED_EXAMPLE_RE.finditer(s):
        term = match.group(0).lower()
        if term and term not in context:
            return True
    return False


def coerce_preferred_text(value: Any, preferred_keys: Optional[List[str]] = None) -> str:
    preferred_keys = preferred_keys or []
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        parsed = None
        if (s.startswith('{') and s.endswith('}')) or (s.startswith('[') and s.endswith(']')):
            for parser in (json.loads, ast.literal_eval):
                try:
                    parsed = parser(s)
                    break
                except Exception:
                    parsed = None
        if parsed is not None:
            value = parsed
        else:
            return s
    if isinstance(value, dict):
        for key in preferred_keys:
            if key in value and str(value.get(key, '')).strip():
                return normalize_ws(value.get(key, ''))
        for v in value.values():
            txt = normalize_ws(v)
            if txt:
                return txt
        return ""
    if isinstance(value, list):
        bits = [normalize_ws(v) for v in value if normalize_ws(v)]
        return '; '.join(bits)
    return normalize_ws(value)


def extract_use_case_focus_terms(sector: str, problem_statement: str, limit: int = 6) -> List[str]:
    text = f"{sector} {problem_statement}".lower()
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9\-/]+", text)
    out: List[str] = []
    seen = set()
    for tok in tokens:
        if len(tok) < 4:
            continue
        if tok in GENERIC_STOPWORDS:
            continue
        if tok in seen:
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= limit:
            break
    return out


def extract_use_case_focus_phrase(sector: str, problem_statement: str) -> str:
    text = f"{sector} {problem_statement}".lower()
    phrase_groups = [
        ["spindle speed", "feed rate", "cycle time", "inspection results", "controller logs", "machine state", "tool wear", "g-code"],
        ["patient state", "device readings", "alarm state", "treatment status", "clinical records"],
        ["asset status", "location", "order id", "shipment id", "throughput", "delay events"],
    ]
    for group in phrase_groups:
        found = [phrase for phrase in group if phrase in text]
        if found:
            return ", ".join(found[:6])
    terms = extract_use_case_focus_terms(sector, problem_statement, limit=6)
    return ", ".join(terms[:6]) if terms else "the use-case assets, states, data streams, and decisions"


def build_use_case_example(sector: str, problem_statement: str, action_hint: str = "") -> str:
    ps = normalize_ws(problem_statement)
    ps_l = ps.lower()
    action_hint = normalize_ws(action_hint).lower()

    cnc_terms = [
        "spindle speed", "feed rate", "spindle load", "vibration", "tool id", "machine state",
        "job id", "part number", "axis position", "g-code", "cycle time", "inspection results"
    ]
    general_terms = extract_use_case_focus_terms(sector, problem_statement, limit=8)

    if any(k in ps_l for k in ["cnc", "machining", "spindle", "feed rate", "g-code", "tool wear"]):
        if any(k in action_hint for k in ["variable", "state", "signal", "sensor", "data"]):
            preferred = cnc_terms[:6]
        elif any(k in action_hint for k in ["model", "replic", "sync", "scenario", "simulation"]):
            preferred = ["axis position", "machine state", "cycle time", "spindle load", "controller timestamps", "job id"]
        elif any(k in action_hint for k in ["decision", "objective", "prediction", "optimiz"]):
            preferred = ["job feasibility", "machine assignment", "cycle time", "quality risk", "controller logs", "inspection results"]
        else:
            preferred = cnc_terms
        focus_text = ", ".join(preferred[:6])
        return f"For this CNC machining use case, apply this step to variables and records such as {focus_text}."

    if any(k in ps_l for k in ["patient", "hospital", "clinical", "medical", "healthcare"]):
        focus = ["patient state", "device readings", "alarm state", "treatment status", "timestamped events", "clinical records"]
        return f"For this healthcare use case, apply this step to variables and records such as {', '.join(focus[:6])}."

    if any(k in ps_l for k in ["warehouse", "fleet", "logistics", "shipment", "delivery"]):
        focus = ["asset status", "location", "order id", "shipment id", "throughput", "delay events"]
        return f"For this logistics use case, apply this step to variables and records such as {', '.join(focus[:6])}."

    generic = general_terms[:6] if general_terms else ["key variables", "states", "data sources", "timestamps"]
    if any(k in action_hint for k in ["variable", "state", "signal", "sensor", "data"]):
        preferred = generic or ["key variables", "states", "data sources", "timestamps"]
    elif any(k in action_hint for k in ["model", "replic", "sync", "scenario", "simulation"]):
        preferred = generic or ["physical-to-digital mapping", "state transitions", "timing", "output comparison"]
    elif any(k in action_hint for k in ["decision", "objective", "prediction", "optimiz"]):
        preferred = generic or ["decision variables", "objective logic", "comparison cases", "acceptance thresholds"]
    else:
        preferred = generic or ["system components", "states", "data flows", "decision needs"]
    focus_text = ", ".join(preferred[:6])
    return f"For this {sector} use case, apply this step to the specific assets, states, data streams, and decisions described in the use case. Example focus: {focus_text}."


def sanitize_domain_text(text: Any, sector: str, problem_statement: str, replacement_hint: str = "") -> str:
    s = normalize_ws(coerce_preferred_text(text))
    if not s:
        return ""
    if contains_unrelated_example_text(s, sector, problem_statement):
        repl = build_use_case_example(sector, problem_statement, replacement_hint)
        return repl
    return s


def audit_score_with_evidence(
    score: Any,
    evidence: Any,
    rationale: Any,
    sector: str = "",
    problem_statement: str = "",
) -> tuple[int, str, str]:
    try:
        score_int = int(score)
    except Exception:
        score_int = 0
    if score_int not in {0,1,2}:
        score_int = 0
    evidence_s = normalize_ws(evidence)
    rationale_s = normalize_ws(rationale)
    combined = f"{evidence_s} {rationale_s}".strip()
    if contains_unrelated_example_text(evidence_s, sector, problem_statement):
        evidence_s = ""
        score_int = min(score_int, 1)
    if contains_unrelated_example_text(rationale_s, sector, problem_statement):
        rationale_s = normalize_ws(UNRELATED_EXAMPLE_RE.sub('', rationale_s))
        score_int = min(score_int, 1)
    if NO_EVIDENCE_RE.search(combined):
        score_int = 0
    elif PARTIAL_EVIDENCE_RE.search(combined):
        score_int = min(score_int, 1)
    if not evidence_s:
        if NO_EVIDENCE_RE.search(rationale_s) or not rationale_s:
            score_int = 0
        else:
            score_int = min(score_int, 1)
    return score_int, evidence_s, rationale_s


def default_expected_evidence(action_text: str, sector: str, problem_statement: str) -> str:
    txt = action_text.lower()
    if 'data' in txt or 'map' in txt or 'source' in txt:
        return 'A reviewed data-source map, sample records, field definitions, and a traceability table.'
    if 'model' in txt or 'replic' in txt or 'scenario' in txt or 'simulation' in txt:
        return 'A model specification, test-run logs, comparison plots or tables, and calibration notes.'
    if 'threshold' in txt or 'error' in txt or 'accept' in txt:
        return 'A documented threshold table with rationale, example calculations, and review sign-off.'
    return 'A reviewable artifact, test record, or comparison table showing the step was completed for the use case.'
