"""orchestrator responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any
import argparse
import json
import logging
from dtafai.config import DATA_DIR, FEASIBILITY_SUMMARY, set_runtime_options, resolve_resource_path, CAPABILITY_FEASIBILITY_SUMMARY, DETERMINISTIC_COMPLETION_FIELDS, OLLAMA_RUNTIME_OPTIONS, RUN_DIR_PREFIX
from dtafai.feasibility.service import run_feasibility
from dtafai.interaction import select_feasibility_method, show_feasibility_summary, ask_input_nonempty, ask_multiline, print_model_selection
from dtafai.llm.client import chat_completions, resolve_model_for_hardware, warmup_model
from dtafai.pipeline.dtc import apply_capability_priority_floor, build_dtc_step_messages, build_step0, build_step1, build_step_simple, compact_cpt_summary_text, parse_priorities_from_text
from dtafai.pipeline.dtv import run_dtv_assessment_addon
from dtafai.pipeline.fourr_assessment import run_4r_assessment_addon
from dtafai.pipeline.fours import run_4s_assessment_addon
from dtafai.reporting.cpt import generate_cpt_html
from dtafai.reporting.html import generate_final_html_report
from dtafai.utils.files import append_jsonl, ensure_dir, first_existing_path, load_required_files, read_text, write_text
from dtafai.core.services import run_dtc_output

def run_workflow(args: argparse.Namespace) -> None:


    script_dir = DATA_DIR
    loaded = load_required_files(script_dir)

    fourr_kb_path = resolve_resource_path(args.fourr_kb)

    fours_kb_path = resolve_resource_path(args.fours_kb)

    dtv_kb_path = resolve_resource_path(args.dtv_kb)

    stage_errors: list[str] = []

    # Inputs for blanks
    sector = args.sector or ask_input_nonempty("Step 0 blank: What sector should be analyzed (e.g., 'manufacturing', 'energy', 'healthcare')? ")
    problem_statement = read_text(Path(args.problem_file)) if args.problem_file else ask_multiline("Step 1 blank: Paste the problem statement for the digital twin use case:")

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    outdir = Path(args.outdir) if args.outdir else Path(f"{RUN_DIR_PREFIX}_{ts}")
    ensure_dir(outdir)
    log_path = outdir / "run_log.jsonl"
    dtaf_outdir: Optional[Path] = None
    fourr_outdir: Optional[Path] = None
    fours_outdir: Optional[Path] = None
    dtv_outdir: Optional[Path] = None

    model_selection = resolve_model_for_hardware(
        requested_model=args.model,
        base_url=args.base_url,
        timeout=args.timeout,
        resource_profile=args.auto_model_profile,
        requested_num_thread=args.ollama_num_thread,
    )
    args.model = str(model_selection["selected_model"])
    set_runtime_options(model_selection.get("runtime_options", {}))
    print_model_selection(model_selection)
    append_jsonl(
        log_path,
        {
            "step": "run_configuration",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "model_selection": model_selection,
            "deterministic_completion_fields": DETERMINISTIC_COMPLETION_FIELDS,
        },
    )

    cpt_summary = compact_cpt_summary_text()
    write_text(outdir / "compact_cpt_catalog.json", cpt_summary)

    print("Using compact deterministic CPT catalog for prompt context; full cpt.md is not injected into model messages.")

    if not args.no_warmup:
        print("Warming up model (first run can take a while on some machines)...")
        warmup_model(base_url=args.base_url, model=args.model, timeout=args.timeout, retries=args.retries)

    # DTC prompt steps 0-3 generate the use-case summary, requirements,
    # selected capabilities, and capability deep dives.
    plan = [
        ("0", lambda: build_step0(loaded, sector), 1200, outdir / "step0_use_case_suitability.md"),
        ("1", lambda: build_step1(loaded, problem_statement), 2400, outdir / "step1_business_requirements.md"),
        ("2", lambda: build_step_simple(loaded, "step2"), 2400, outdir / "step2_capability_selector.md"),
        ("3_part1", lambda: build_step_simple(loaded, "step3_part1"), 2200, outdir / "step3_part1.md"),
        ("3_part2", lambda: build_step_simple(loaded, "step3_part2"), 2600, outdir / "step3_part2.md"),
    ]

    outputs: Dict[str, str] = {}
    dtaf_outdir: Optional[Path] = None
    fourr_outdir: Optional[Path] = None
    fours_outdir: Optional[Path] = None
    dtv_outdir: Optional[Path] = None

    for step_id, builder, max_tokens, out_path in plan:
        out = run_dtc_output(step_id, loaded, sector, problem_statement, outputs,
            dict(base_url=args.base_url, model=args.model, timeout=args.timeout, retries=args.retries), chat=chat_completions)
        write_text(out_path, out)
        outputs[step_id] = out

        append_jsonl(
            log_path,
            {
                "step": step_id,
                "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "output_path": out_path.name,
            },
        )

    # Combine Step 3
    combined_step3 = (
        f"# Step 3 (part1)\n\n{read_text(outdir / 'step3_part1.md')}\n\n"
        f"---\n\n"
        f"# Step 3 (part2)\n\n{read_text(outdir / 'step3_part2.md')}\n"
    )
    write_text(outdir / "step3_capability_deep_dives.md", combined_step3)

    # Deterministic DTC Step 4: render the Capability Periodic Table from the
    # parsed Step 2 priorities, with a small rule-based stability floor.
    step2_text = outputs.get("2", read_text(outdir / "step2_capability_selector.md"))
    parsed_priorities = parse_priorities_from_text(step2_text)
    priorities, priority_floor_applied = apply_capability_priority_floor(
        parsed_priorities,
        sector=sector,
        problem_statement=problem_statement,
    )
    priority_counts = {p: sum(1 for v in priorities.values() if v == p) for p in ("E", "H", "F")}
    if not priorities:
        print("[warn] No capability priorities were parsed from Step 2. Step 4 will still render, but no priority badges will be shown.")
    else:
        print(f"Parsed capability priorities: E={priority_counts['E']}, H={priority_counts['H']}, F={priority_counts['F']}")
        if priority_floor_applied:
            print(f"Applied capability priority floors to stabilize {len(priority_floor_applied)} capabilities from explicit use-case language.")
    write_text(outdir / "priorities.json", json.dumps(priorities, indent=2))
    if priority_floor_applied:
        write_text(outdir / "priority_floor_applied.json", json.dumps(priority_floor_applied, indent=2))
    det_html = generate_cpt_html(priorities)
    write_text(outdir / "step4_cpt_table.html", det_html)

    append_jsonl(
        log_path,
        {
            "step": "4_deterministic",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "output_path": "step4_cpt_table.html",
            "priority_count": len(priorities),
            "priority_counts": priority_counts,
            "parsed_priority_count": len(parsed_priorities),
            "priority_floor_applied": priority_floor_applied,
            "priority_parse_warning": "" if priorities else "No E/H/F capability priorities parsed from Step 2 output.",
        },
    )

    # -----------------------------
    # Capability Feasibility Checklist: screen selected DTC capabilities with
    # practical yes/no readiness gates before 4R/4S/DTV planning.
    # -----------------------------
    if not args.skip_dtaf:
        method, dema_file = select_feasibility_method(args.feasibility_method, args.dema_file)
        dtaf_outdir = run_feasibility(
            method=method, dema_file=dema_file, dema_mapping=args.dema_mapping,
            dema_sheet=args.dema_sheet, dema_strict=args.dema_strict,
            dema_rules=args.dema_rules, dema_suggest_mappings=args.dema_suggest_mappings,
            dtc_outdir=outdir,
            log_path=log_path,
            priorities=priorities,
            step1=outputs.get("1", ""),
            step2=outputs.get("2", ""),
            step3=read_text(outdir / "step3_capability_deep_dives.md") if (outdir / "step3_capability_deep_dives.md").exists() else "",
            base_url=args.base_url,
            model=args.model,
            timeout=args.timeout,
            retries=args.retries,
            keep=args.dtaf_keep,
            use_llm=not args.no_dtaf_use_llm,
            extend_to_high=args.dtaf_extend_to_high,
        )
        show_feasibility_summary(dtaf_outdir)

    if not args.skip_4r:
        try:
            extra_evidence = ""
            if args.fourr_extra_evidence:
                extra_path = resolve_resource_path(args.fourr_extra_evidence)
                if extra_path.exists():
                    extra_evidence = read_text(extra_path)
                else:
                    extra_evidence = args.fourr_extra_evidence

            fourr_outdir = run_4r_assessment_addon(
                dtc_outdir=outdir,
                log_path=log_path,
                fourr_kb_path=fourr_kb_path,
                sector=sector,
                problem_statement=problem_statement,
                outputs=outputs,
                priorities=priorities,
                dtaf_outdir=dtaf_outdir,
                extra_evidence=extra_evidence,
                base_url=args.base_url,
                model=args.model,
                timeout=args.timeout,
                retries=args.retries,
                max_actions=args.fourr_max_actions,
                intended_target_level=args.intended_4r_target,
            )
        except KeyboardInterrupt:
            print("\n4R assessment interrupted (Ctrl+C). Continuing...")
        except (OSError, ValueError, RuntimeError) as e:
            logging.getLogger(__name__).exception("4R assessment failed")
            stage_errors.append("4R: " + str(e))

    if not args.skip_4s:
        try:
            extra_evidence = ""
            if args.fours_extra_evidence:
                extra_path = resolve_resource_path(args.fours_extra_evidence)
                if extra_path.exists():
                    extra_evidence = read_text(extra_path)
                else:
                    extra_evidence = args.fours_extra_evidence

            fours_outdir = run_4s_assessment_addon(
                dtc_outdir=outdir,
                log_path=log_path,
                fours_kb_path=fours_kb_path,
                sector=sector,
                problem_statement=problem_statement,
                outputs=outputs,
                priorities=priorities,
                dtaf_outdir=dtaf_outdir,
                fourr_outdir=fourr_outdir,
                extra_evidence=extra_evidence,
                base_url=args.base_url,
                model=args.model,
                timeout=args.timeout,
                retries=args.retries,
            )
        except KeyboardInterrupt:
            print("\n4S assessment interrupted (Ctrl+C). Continuing...")
        except (OSError, ValueError, RuntimeError) as e:
            logging.getLogger(__name__).exception("4S assessment failed")
            stage_errors.append("4S: " + str(e))

    if not args.skip_dtv:
        try:
            extra_evidence = ""
            if args.dtv_extra_evidence:
                extra_path = resolve_resource_path(args.dtv_extra_evidence)
                if extra_path.exists():
                    extra_evidence = read_text(extra_path)
                else:
                    extra_evidence = args.dtv_extra_evidence

            dtv_outdir = run_dtv_assessment_addon(
                dtc_outdir=outdir,
                log_path=log_path,
                dtv_kb_path=dtv_kb_path,
                sector=sector,
                problem_statement=problem_statement,
                outputs=outputs,
                priorities=priorities,
                dtaf_outdir=dtaf_outdir,
                fourr_outdir=fourr_outdir,
                fours_outdir=fours_outdir,
                extra_evidence=extra_evidence,
                base_url=args.base_url,
                model=args.model,
                timeout=args.timeout,
                retries=args.retries,
            )
        except KeyboardInterrupt:
            print("\nDTV assessment interrupted (Ctrl+C). Continuing...")
        except (OSError, ValueError, RuntimeError) as e:
            logging.getLogger(__name__).exception("DTV assessment failed")
            stage_errors.append("DTV: " + str(e))

    
    final_html_path = generate_final_html_report(
        outdir=outdir,
        sector=sector,
        problem_statement=problem_statement,
        dtaf_outdir=dtaf_outdir,
        fourr_outdir=fourr_outdir,
        fours_outdir=fours_outdir,
        dtv_outdir=dtv_outdir,
    )
    
    append_jsonl(
        log_path,
        {
            "step": "final_html_report",
            "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "output_path": final_html_path.name,
        },
    )
    
    print("\nDONE.")
    print(f"Outputs written to: {outdir.resolve()}")
    print("Primary file:")
    print(f" - {final_html_path}")
    print("Supporting files:")
    print(f" - {outdir / 'step0_use_case_suitability.md'}")
    print(f" - {outdir / 'step1_business_requirements.md'}")
    print(f" - {outdir / 'step2_capability_selector.md'}")
    print(f" - {outdir / 'step3_capability_deep_dives.md'}")
    print(f" - {outdir / 'priorities.json'}")
    print(f" - {outdir / 'step4_cpt_table.html'}")
    print(f" - {outdir / 'run_log.jsonl'}")
    if dtaf_outdir is not None:
        print(f" - {first_existing_path(dtaf_outdir / FEASIBILITY_SUMMARY,
            dtaf_outdir / CAPABILITY_FEASIBILITY_SUMMARY, dtaf_outdir / 'summary.md')}")
    if fourr_outdir is not None:
        print(f" - {fourr_outdir / '4r_assessment_summary.md'}")
        print(f" - {fourr_outdir / '4r_assessment_result.json'}")
    if fours_outdir is not None:
        print(f" - {fours_outdir / '4s_assessment_summary.md'}")
        print(f" - {fours_outdir / '4s_assessment_result.json'}")
    if dtv_outdir is not None:
        print(f" - {dtv_outdir / 'dtv_assessment_summary.md'}")
        print(f" - {dtv_outdir / 'dtv_assessment_result.json'}")

    if stage_errors:
        raise RuntimeError("Report saved with incomplete stages: " + "; ".join(stage_errors))
