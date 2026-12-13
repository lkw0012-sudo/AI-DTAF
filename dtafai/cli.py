"""Command-line parsing and user-facing errors for DTAFAI."""
from __future__ import annotations
import argparse
import logging
from pathlib import Path
from dtafai.config import RUN_DIR_PREFIX, OLLAMA_RUNTIME_OPTIONS, set_runtime_options


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=(
            "Run the local Digital Twin Analytical Framework workflow: DTC capability profile, "
            "Capability Feasibility Checklist, 4R build target, 4S simulation classification, and DTV trust guidance."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    # Runtime/model arguments control the local Ollama endpoint and how much of
    # the user's machine the workflow is allowed to use.
    ap.add_argument("--base-url", default="http://localhost:11434/v1",
                    help="Ollama OpenAI-compatible base URL, e.g. http://localhost:11434/v1")
    ap.add_argument("--model", default="auto",
                    help="Ollama model name, or 'auto' to select one from detected hardware and installed Ollama models")
    ap.add_argument("--auto-model-profile", default="safe", choices=["safe", "balanced", "performance"],
                    help="Auto-model resource profile. safe caps auto-selection at 7B-class models; balanced can use 14B-class models; performance can use larger workstation models")
    ap.add_argument("--ollama-num-thread", type=int, default=0,
                    help="CPU threads to request from Ollama. 0 = safe automatic cap; -1 = leave unset")
    ap.add_argument("--outdir", default="", help=f"Output directory. If omitted, uses {RUN_DIR_PREFIX}_<timestamp>")
    ap.add_argument("--timeout", type=float, default=600.0, help="HTTP timeout seconds")
    ap.add_argument("--retries", type=int, default=3, help="Retries on timeout/transient failure")
    ap.add_argument("--no-warmup", action="store_true", help="Disable model warm-up call before Step 0")
    # Capability Feasibility Checklist arguments keep the post-DTC readiness
    # screening configurable while preserving the original CLI option names.
    ap.add_argument("--dtaf-keep", type=int, default=999,
                    help="Capability Feasibility Checklist: how many feasible capabilities to recommend")
    ap.add_argument("--skip-dtaf", action="store_true",
                    help="Skip the Capability Feasibility Checklist after the DTC capability profile")
    ap.add_argument("--no-dtaf-use-llm", action="store_true",
                    help="Disable Ollama-generated checklist questions and use deterministic fallback questions")
    ap.add_argument("--dtaf-extend-to-high", action="store_true",
                    help="If not enough feasible Essential caps, screen High Value caps to fill Top-K")
    # 4R arguments govern target-level planning after feasibility screening.
    ap.add_argument("--skip-4r", action="store_true",
                    help="Skip 4R build-target assessment after the DTC profile and Capability Feasibility Checklist")
    ap.add_argument("--fourr-kb", default="4R_AI_Assessment_Knowledge_Base.json",
                    help="4R assessment knowledge base JSON file in the script folder, unless a full path is provided")
    ap.add_argument("--fourr-extra-evidence", default="",
                    help="Optional extra text or markdown file with evidence for the 4R assessment")
    ap.add_argument("--fourr-max-actions", type=int, default=8,
                    help="Maximum number of priority 4R action items. The complete beginner build roadmap is still generated through the recommended 4R level")
    ap.add_argument("--intended-4r-target", default="", choices=["", "R1", "R2", "R3", "R4"],
                    help="Optional intended pre-build 4R target to preserve in planning, even if the current explicit evidence baseline is lower")
    # 4S arguments classify simulation needs from the selected 4R target.
    ap.add_argument("--skip-4s", action="store_true",
                    help="Skip 4S assessment after the 4R step")
    ap.add_argument("--fours-kb", default="4S_Framework_Knowledge_Base.json",
                    help="4S framework knowledge base JSON file in the script folder, unless a full path is provided")
    ap.add_argument("--fours-extra-evidence", default="",
                    help="Optional extra text or markdown file with evidence for the 4S assessment")
    # DTV arguments produce verification, validation, and trust guidance.
    ap.add_argument("--skip-dtv", action="store_true",
                    help="Skip DTV assessment after the 4R step")
    ap.add_argument("--dtv-kb", default="DTV_Framework_Knowledge_Base.json",
                    help="DTV framework knowledge base JSON file in the script folder, unless a full path is provided")
    ap.add_argument("--dtv-extra-evidence", default="",
                    help="Optional extra text or markdown file with evidence for the DTV assessment")
    ap.add_argument("--feasibility-method", choices=["dema", "checklist"], default=None)
    ap.add_argument("--dema-file", default="", help="External DEMA XLSX or UTF-8 CSV file")
    ap.add_argument("--dema-mapping", default="", help="Reviewed activity-to-DTC mapping JSON; absent mappings remain unmapped")
    ap.add_argument("--dema-sheet", default="", help="Explicit XLSX worksheet; otherwise inspect every sheet")
    ap.add_argument("--dema-strict", action="store_true", help="Stop on any DEMA warning")
    ap.add_argument("--dema-rules", default="", help="DTAFAI evidence-completeness rules JSON")
    ap.add_argument("--dema-suggest-mappings", action="store_true", help="Ask the local model for unreviewed mapping proposals")
    ap.add_argument("--sector", default="", help="Use-case sector; prompt when omitted")
    ap.add_argument("--problem-file", default="", help="UTF-8 problem statement file; prompt when omitted")
    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    dema_options = args.dema_file or args.dema_mapping or args.dema_sheet or args.dema_strict or args.dema_rules or args.dema_suggest_mappings
    if dema_options and args.feasibility_method is None:
        args.feasibility_method = "dema"
    if args.feasibility_method == "dema" and args.skip_dtaf:
        parser.error("--feasibility-method dema cannot be combined with --skip-dtaf")
    if dema_options and (args.feasibility_method == "checklist" or args.skip_dtaf):
        parser.error("DEMA options cannot be combined with checklist or --skip-dtaf")
    if args.dtaf_keep < 0:
        parser.error("--dtaf-keep must be nonnegative")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    token = set_runtime_options({})
    try:
        # Validate supplied DEMA inputs before spending time on local model stages.
        if args.feasibility_method == "dema":
            from dtafai.dema.importer import import_dema
            from dtafai.dema.capability_mapper import load_mapping
            from dtafai.feasibility.dema import load_rules
            if args.dema_file:
                import_dema(args.dema_file, sheet=args.dema_sheet or None, strict=args.dema_strict)
            load_mapping(args.dema_mapping or None)
            load_rules(args.dema_rules or None)
        from dtafai.orchestrator import run_workflow
        run_workflow(args)
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        logging.error("%s", exc)
        return 1
    except (KeyboardInterrupt, EOFError):
        logging.error("Assessment cancelled; completed artifacts are retained.")
        return 130
    finally:
        OLLAMA_RUNTIME_OPTIONS.reset(token)
