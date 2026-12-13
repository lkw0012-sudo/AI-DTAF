"""feasibility / inputs responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
from dtafai.config import CAPABILITY_FEASIBILITY_RESULT, CAPABILITY_FEASIBILITY_SCREEN_RESULTS, CAPABILITY_FEASIBILITY_SUMMARY
from dtafai.models.capabilities import CAP_NAME, CAP_ORDER
from dtafai.utils.files import first_existing_path, read_json, read_text
from dtafai.config import FEASIBILITY_RESULT, FEASIBILITY_SUMMARY
from dtafai.feasibility.base import CapabilityFeasibilityResult

def load_dtaf_4r_inputs(dtaf_outdir: Optional[Path]) -> Dict[str, Any]:
    out = {
        "summary_text": "",
        "recommended": [],
        "screen_results": [],
        "feasible_capabilities": [],
    }
    if dtaf_outdir is None or not dtaf_outdir.exists():
        return out

    normalized_path = dtaf_outdir / FEASIBILITY_RESULT
    if normalized_path.exists():
        data = read_json(normalized_path)
        if data.get("schema_version") != 1:
            raise ValueError(f"Unsupported feasibility schema in {normalized_path}")
        results = [CapabilityFeasibilityResult(**row) for row in data["results"]]
        rows = [result.downstream_row() for result in results]
        feasible = [r for r in rows if r["feasible_now"] is True]
        recommended_ids = data.get("metadata", {}).get("recommended_ids")
        return {"assessment_method": data["method"], "summary_text": read_text(dtaf_outdir / FEASIBILITY_SUMMARY),
                "screen_results": rows, "feasible_capabilities": feasible,
                "recommended": [r for r in feasible if recommended_ids is None or r["cap_id"] in recommended_ids],
                "metadata": data.get("metadata", {}), "normalized_results": data["results"]}

    summary_path = first_existing_path(
        dtaf_outdir / CAPABILITY_FEASIBILITY_SUMMARY,
        dtaf_outdir / "summary.md",
    )
    recommended_path = first_existing_path(
        dtaf_outdir / CAPABILITY_FEASIBILITY_RESULT,
        dtaf_outdir / "recommended.json",
    )
    screen_results_path = first_existing_path(
        dtaf_outdir / CAPABILITY_FEASIBILITY_SCREEN_RESULTS,
        dtaf_outdir / "screen_results.json",
    )

    def coerce_result_list(data: Any, preferred_keys: List[str]) -> List[Dict[str, Any]]:
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for key in preferred_keys:
                value = data.get(key)
                if isinstance(value, list):
                    return [x for x in value if isinstance(x, dict)]
        return []

    if summary_path and summary_path.exists():
        out["summary_text"] = read_text(summary_path)
    if recommended_path and recommended_path.exists():
        try:
            data = read_json(recommended_path)
            out["recommended"] = coerce_result_list(
                data,
                ["recommended", "recommended_capabilities", "feasible_capabilities", "results"],
            )
        except Exception:
            pass
    if screen_results_path and screen_results_path.exists():
        try:
            data = read_json(screen_results_path)
            out["screen_results"] = coerce_result_list(
                data,
                ["screen_results", "results", "capabilities", "recommended"],
            )
        except Exception:
            pass

    feasible = [r for r in out["screen_results"] if isinstance(r, dict) and r.get("feasible_now")]
    if not feasible:
        feasible = [r for r in out["recommended"] if isinstance(r, dict)]

    norm = []
    seen = set()
    for r in feasible:
        cid = str(r.get("cap_id", "")).strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        norm.append({
            "cap_id": cid,
            "cap_name": str(r.get("cap_name", CAP_NAME.get(cid, ""))).strip(),
            "priority": str(r.get("priority", "")).strip(),
            "feasible_now": bool(r.get("feasible_now", True)),
            "readiness_score": float(r.get("readiness_score", 0.0) or 0.0),
        })

    norm.sort(key=lambda x: (-x["readiness_score"], CAP_ORDER.get(x["cap_id"], 10_000)))
    out["feasible_capabilities"] = norm
    return out
