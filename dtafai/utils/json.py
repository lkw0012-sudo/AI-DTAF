"""utils / json responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import ast
import json
import re


def dtaf_strip_json_fence(s: str) -> str:
    s = (s or "").strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, flags=re.S | re.I)
    return fence.group(1).strip() if fence else s


def dtaf_json_loads_relaxed(s: str) -> Any:
    s = dtaf_strip_json_fence(s)
    try:
        return json.loads(s)
    except Exception:
        pass

    cleaned = re.sub(r",\s*([}\]])", r"\1", s)
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    try:
        return ast.literal_eval(cleaned)
    except Exception:
        raise


def dtaf_json_object_candidates(s: str) -> List[str]:
    text = dtaf_strip_json_fence(s)
    candidates: List[str] = [text]
    in_string = False
    escape = False
    start: Optional[int] = None
    depth = 0
    quote = ""

    for i, ch in enumerate(text):
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == quote:
                in_string = False
            continue

        if ch == '"':
            in_string = True
            quote = ch
            continue

        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                candidates.append(text[start:i + 1])
                start = None

    # Longest objects first; they are more likely to contain the full schema.
    return sorted(dict.fromkeys(candidates), key=len, reverse=True)


def dtaf_safe_json_extract(s: str) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for candidate in dtaf_json_object_candidates(s):
        try:
            obj = dtaf_json_loads_relaxed(candidate)
            if isinstance(obj, dict):
                return obj
        except Exception as e:
            last_err = e
    if last_err is not None:
        raise ValueError(f"Model returned text, but no valid JSON object could be parsed: {last_err}") from last_err
    raise ValueError("Model did not return a JSON object.")
