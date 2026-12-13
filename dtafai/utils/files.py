"""utils / files responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Any
import json
import re
from dtafai.utils.evidence import normalize_ws

def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def append_jsonl(path: Path, obj: Dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def safe_stage_name(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(name or "").strip())
    safe = safe.strip("._-")
    return safe or "json_stage"


def write_raw_json_response(outdir: Optional[Path], stage_name: str, text: str, suffix: str = "response") -> None:
    """Save raw model text before parsing so JSON failures can be diagnosed."""
    if outdir is None:
        return
    try:
        ensure_dir(outdir)
        write_text(outdir / f"raw_{safe_stage_name(stage_name)}_{safe_stage_name(suffix)}.txt", str(text or ""))
    except Exception as e:
        print(f"[warn] could not write raw JSON response log for {stage_name}: {e}")


def compact_text_for_prompt(text: Any, limit: int = 1400) -> str:
    """Keep enough signal for later stages without carrying full markdown outputs."""
    compact = normalize_ws(text)
    if len(compact) <= limit:
        return compact
    return compact[:limit].rstrip() + "..."


def compact_dtc_outputs_for_prompt(outputs: Dict[str, str]) -> Dict[str, str]:
    step3 = outputs.get("3_combined") or (outputs.get("3_part1", "") + "\n\n" + outputs.get("3_part2", ""))
    return {
        "step0_use_case_suitability_summary": compact_text_for_prompt(outputs.get("0", ""), 1200),
        "step1_business_requirements_summary": compact_text_for_prompt(outputs.get("1", ""), 1600),
        "step2_capability_selection_summary": compact_text_for_prompt(outputs.get("2", ""), 1800),
        "step3_capability_deep_dive_summary": compact_text_for_prompt(step3, 1800),
    }


def read_required_text(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {path.name} (expected in {path.parent})")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Required file is empty: {path.name}")
    return text


def first_existing_path(*paths: Optional[Path]) -> Optional[Path]:
    """Return the first existing path from a preferred-name/legacy-name list."""
    for path in paths:
        if path is not None and path.exists():
            return path
    return None


def read_first_existing_text(*paths: Optional[Path]) -> str:
    path = first_existing_path(*paths)
    return read_text(path) if path else ""


def load_required_files(script_dir: Path) -> Dict[str, str]:
    files = {
        "step0": script_dir / "DTCstep0.md",
        "step1": script_dir / "DTCstep1.md",
        "step2": script_dir / "DTCstep2.md",
        "step3_part1": script_dir / "DTCstep3_part1.md",
        "step3_part2": script_dir / "DTCstep3_part2.md",
    }
    return {k: read_required_text(p) for k, p in files.items()}
