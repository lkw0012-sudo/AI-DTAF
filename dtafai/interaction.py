"""interaction responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
import re
from dtafai.feasibility.gates import dtaf_sanitize_cap_for_display
from pathlib import Path


def select_feasibility_method(method: str | None, dema_file: str) -> tuple[str, str]:
    if method is None:
        print("\nSelect Capability Feasibility Method:\n  1. Import DEMA Results\n  2. Capability Feasibility Checklist")
        choice = input("Selection [2]: ").strip() or "2"
        while choice not in {"1", "2"}:
            choice = input("Enter 1 or 2: ").strip()
        method = "dema" if choice == "1" else "checklist"
    if method == "dema" and not dema_file:
        dema_file = ask_input_nonempty("Path to DEMA .xlsx or .csv file: ").strip('"')
    return method, dema_file


def show_feasibility_summary(outdir: Path) -> None:
    from dtafai.config import FEASIBILITY_SUMMARY
    print((outdir / FEASIBILITY_SUMMARY).read_text(encoding="utf-8"))

def ask_input_nonempty(prompt: str) -> str:
    val = input(prompt).strip()
    while not val:
        val = input(prompt).strip()
    return val


def ask_multiline(prompt: str, end_token: str = "END") -> str:
    print(prompt)
    print(f"(Paste text, then type {end_token} on its own line and press Enter)\n")
    lines = []
    while True:
        line = input()
        if line.strip() == end_token:
            break
        lines.append(line)
    text = "\n".join(lines).strip()
    while not text:
        print("Input was empty. Try again.")
        return ask_multiline(prompt, end_token=end_token)
    return text


def print_model_selection(selection: Dict[str, Any]) -> None:
    hardware = selection.get("hardware", {})
    ram = hardware.get("ram_gb")
    vram = hardware.get("gpu_vram_gb")
    ram_text = f"{ram} GB" if ram is not None else "unknown"
    vram_text = f"{vram} GB" if vram is not None else "unknown"

    print("\nAI model selection:")
    print(f" - Model: {selection.get('selected_model')}")
    if selection.get("auto"):
        print(f" - Mode: auto ({selection.get('recommended_tier')}, resource profile={selection.get('resource_profile')})")
    else:
        print(f" - Mode: user override (resource profile={selection.get('resource_profile')})")
    print(f" - Hardware: RAM={ram_text}, GPU VRAM={vram_text}, logical CPUs={hardware.get('cpu_logical')}")
    if selection.get("runtime_options"):
        print(f" - Ollama runtime options: {selection.get('runtime_options')}")
    if selection.get("tier_reason"):
        print(f" - Reason: {selection.get('tier_reason')}")
    for warning in selection.get("warnings", []):
        print(f"[warn] {warning}")


def dtaf_ask_checklist(cap: Dict[str, Any]) -> Optional[List[int]]:
    cap = dtaf_sanitize_cap_for_display(cap)
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    prereq = cap["prerequisites"]
    hard = set(cap["hard_gates"])

    print(f"\nCapability: {cap['cap_id']} ({cap['priority']}) — {cap['cap_name']}")
    if cap.get("notes"):
        print(f"Notes: {cap['notes']}")

    for i, item in enumerate(prereq):
        mark = "HARD" if i in hard else ""
        print(f"  {letters[i]}) {item}" + (f" [{mark}]" if mark else ""))

    print("Answer with letters you HAVE (e.g., A C). Or: all / none / skip")
    ans = input("A: ").strip().lower()
    if ans == "skip":
        return None
    if ans == "all":
        return list(range(len(prereq)))
    if ans in {"none", ""}:
        return []

    picked = re.findall(r"[a-z]", ans)
    have: List[int] = []
    for ch in picked:
        idx = letters.lower().find(ch)
        if 0 <= idx < len(prereq) and idx not in have:
            have.append(idx)
    return sorted(have)
