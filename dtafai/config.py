"""config responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any
from pathlib import Path
from contextvars import ContextVar
from types import MappingProxyType

DATA_DIR = Path(__file__).resolve().parent / "data"
FEASIBILITY_RESULT = "capability_feasibility_result.json"
FEASIBILITY_SUMMARY = "capability_feasibility_summary.md"


OUTPUT_FORMATTING = "Markdown with clear headings, bullet lists, and tables where requested."


ARTIFACTS_HINT = (
    "\n\nNote on formatting: When the prompt says 'Please use Claude artifacts', "
    "treat that as 'use clean, structured Markdown with clear section headings; "
    "use fenced code blocks for any code/HTML; and tables where requested.'"
)


DETERMINISTIC_COMPLETION_FIELDS = {
    "seed": 42,
    "top_p": 0.1,
}


OLLAMA_RUNTIME_OPTIONS: ContextVar = ContextVar("ollama_runtime_options", default=MappingProxyType({}))


def set_runtime_options(options: dict[str, Any]):
    """Bind immutable runtime options to this run; CLI resets the returned token."""
    return OLLAMA_RUNTIME_OPTIONS.set(MappingProxyType(dict(options)))


def resolve_resource_path(value: str) -> Path:
    """Prefer explicit/current-directory files, then the bundled knowledge base."""
    path = Path(value).expanduser()
    return path if path.is_absolute() or path.exists() else DATA_DIR / path


STRUCTURED_JSON_NUM_CTX = 16384


RUN_DIR_PREFIX = "dtaf_workflow_run"


FINAL_REPORT_FILENAME = "dtaf_digital_twin_build_guide.html"


CAPABILITY_FEASIBILITY_DIR_PREFIX = "capability_feasibility_checklist"


CAPABILITY_FEASIBILITY_SUMMARY = "capability_feasibility_checklist_summary.md"


CAPABILITY_FEASIBILITY_RESULT = "capability_feasibility_checklist_result.json"


CAPABILITY_FEASIBILITY_GATES = "capability_feasibility_gates.json"


CAPABILITY_FEASIBILITY_ANSWERS = "capability_feasibility_answers.json"


CAPABILITY_FEASIBILITY_SCREEN_RESULTS = "capability_feasibility_screen_results.json"


CAPABILITY_FEASIBILITY_SOURCE = "capability_feasibility_questions_source.txt"


HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE = "high_value_capability_feasibility_questions_source.txt"


FOURR_DIR_PREFIX = "4r_build_target_assessment"


FOURS_DIR_PREFIX = "4s_simulation_classification"


DTV_DIR_PREFIX = "dtv_verification_validation_trust"


MODEL_SELECTION_TIERS = [
    {
        "label": "low-memory",
        "primary": "qwen2.5:3b",
        "models": ["qwen2.5:3b", "phi3.5:3.8b", "gemma2:2b"],
        "reason": "limited RAM or CPU; favors responsiveness and successful local runs",
    },
    {
        "label": "safe-balanced",
        "primary": "qwen2.5:7b",
        "models": ["qwen2.5:7b", "llama3.1:8b", "mistral:7b"],
        "reason": "default safe local profile; good quality while leaving resources for the user",
    },
    {
        "label": "high",
        "primary": "qwen2.5:14b",
        "models": ["qwen2.5:14b", "mistral-nemo:12b"],
        "reason": "opt-in higher quality profile for systems where temporary slowdown is acceptable",
    },
    {
        "label": "workstation",
        "primary": "qwen2.5:32b",
        "models": ["qwen2.5:32b"],
        "reason": "explicit performance profile only; can consume substantial local resources",
    },
]


DTAF_FILES = {
    "priorities": "priorities.json",
    "step1": "step1_business_requirements.md",
    "step2": "step2_capability_selector.md",
    "step3": "step3_capability_deep_dives.md",
    "step3p1": "step3_part1.md",
    "step3p2": "step3_part2.md",
}
