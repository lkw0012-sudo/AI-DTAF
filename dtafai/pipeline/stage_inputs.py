"""pipeline / stage_inputs responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
from dtafai.models.capabilities import CAP_NAME, CAP_ORDER
from dtafai.utils.files import read_json, read_text

def load_4r_inputs_for_4s(fourr_outdir: Optional[Path]) -> Dict[str, Any]:
    out = {
        "summary_text": "",
        "result": {},
    }
    if fourr_outdir is None or not fourr_outdir.exists():
        return out

    summary_path = fourr_outdir / "4r_assessment_summary.md"
    result_path = fourr_outdir / "4r_assessment_result.json"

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


def compact_priorities_for_4s(priorities: Dict[str, str]) -> List[Dict[str, str]]:
    rows = []
    for cid, pri in priorities.items():
        rows.append({
            "cap_id": cid,
            "cap_name": CAP_NAME.get(cid, ""),
            "priority": str(pri).strip(),
        })
    rows.sort(key=lambda x: (CAP_ORDER.get(x["cap_id"], 10_000), x["cap_id"]))
    return rows
