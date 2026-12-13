"""feasibility / checklist responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any
import json
from dtafai.config import CAPABILITY_FEASIBILITY_ANSWERS, CAPABILITY_FEASIBILITY_DIR_PREFIX, CAPABILITY_FEASIBILITY_GATES, CAPABILITY_FEASIBILITY_RESULT, CAPABILITY_FEASIBILITY_SCREEN_RESULTS, CAPABILITY_FEASIBILITY_SOURCE, CAPABILITY_FEASIBILITY_SUMMARY, HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE
from dtafai.feasibility.gates import dtaf_fallback_gates, dtaf_generate_gates_with_ollama, dtaf_sanitize_cap_for_display, dtaf_score
from dtafai.interaction import dtaf_ask_checklist
from dtafai.models.capabilities import CAP_NAME, CAP_ORDER, dtaf_chunks, dtaf_priority_rank, dtaf_select_essential_and_high
from dtafai.utils.files import append_jsonl, ensure_dir, write_text
from dtafai.feasibility.base import CapabilityFeasibilityResult, FeasibilityAssessment


class ChecklistFeasibilityAssessment:
    """Adapt the unchanged checklist gates and scores to the shared contract."""
    def __init__(self, payload: dict[str, Any]):
        self.payload = payload

    def assess(self) -> FeasibilityAssessment:
        results = []
        for row in self.payload["screen_results"]:
            cid = row["cap_id"]
            skipped = self.payload.get("answers", {}).get(cid, {}).get("skipped", False)
            gate = self.payload.get("gates", {}).get(cid, {})
            results.append(CapabilityFeasibilityResult(
                cid, row["cap_name"], "checklist", "Insufficient Evidence" if skipped else "Feasible" if row["feasible_now"] else "Not Feasible",
                row["priority"], None if skipped else row["feasible_now"], None if skipped else row["readiness_score"],
                evidence={"source_facts": {"gates": gate, "answer": self.payload.get("answers", {}).get(cid, {})},
                          "derived_metrics": row, "dtafai_interpretation": {"rule_id": "checklist_hard_gates", "explanation": "Feasible when all hard gates are satisfied; readiness is the fraction of checked prerequisites."}},
                rationale="Checklist skipped; readiness unknown." if skipped else "All hard gates satisfied." if row["feasible_now"] else "One or more hard gates are missing.",
                source_references=(f"{CAPABILITY_FEASIBILITY_GATES}#{cid}", f"{CAPABILITY_FEASIBILITY_ANSWERS}#{cid}")))
        return FeasibilityAssessment("checklist", results, {"recommended_ids": [r["cap_id"] for r in self.payload.get("recommended", [])], "checklist_batch_size": self.payload.get("checklist_batch_size")})

def run_capability_feasibility_checklist(
    *,
    dtc_outdir: Path,
    log_path: Path,
    priorities: Dict[str, str],
    step1: str,
    step2: str,
    step3: str,
    base_url: str,
    model: str,
    timeout: float,
    retries: int,
    keep: int,
    use_llm: bool,
    extend_to_high: bool,
    answer_provider=None,
    prepared_gates=None,
) -> Path:
    essential, high = dtaf_select_essential_and_high(priorities)

    # Screen count is based on number of Essential capabilities
    selected = essential[:]

    # Generate the Capability Feasibility Checklist artifact folder inside the
    # main DTAF workflow run directory.
    outdir = dtc_outdir / f"{CAPABILITY_FEASIBILITY_DIR_PREFIX}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
    ensure_dir(outdir)

    gates: Dict[str, Dict[str, Any]] = {}

    # Main batching setting
    batch_size = 4

    def store_llm_gate_map(cap_ids: list[str], llm_map: Dict[str, Dict[str, Any]]) -> None:
        for cid in cap_ids:
            gates[cid] = {
                "cap_id": cid,
                "cap_name": CAP_NAME.get(cid, "(unknown)"),
                "priority": priorities.get(cid, ""),
                "prerequisites": llm_map[cid]["prerequisites"],
                "hard_gates": llm_map[cid]["hard_gates"],
                "notes": llm_map[cid].get("notes", ""),
            }

    def recover_failed_gate_batch(batch: list[str], label: str, original_error: Exception) -> tuple[bool, bool]:
        print(f"[warn] LLM gating failed for {label} batch {batch}; retrying one capability at a time. Reason: {original_error}")
        any_single_success = False
        any_single_failure = False

        for cid in batch:
            try:
                llm_map = dtaf_generate_gates_with_ollama(
                    base_url=base_url,
                    model=model,
                    timeout=timeout,
                    retries=retries,
                    step1=step1,
                    step2=step2,
                    step3=step3,
                    cap_ids=[cid],
                    raw_outdir=outdir,
                    stage_name=f"{label.lower()}_single_{cid.replace('.', '_')}",
                )
                store_llm_gate_map([cid], llm_map)
                any_single_success = True
            except Exception as single_error:
                any_single_failure = True
                print(f"[warn] LLM gating failed for {label} capability {cid}; using fallback. Reason: {single_error}")
                gates[cid] = dtaf_fallback_gates(cid, priorities.get(cid, ""))

        return any_single_success, any_single_failure

    # -----------------------------
    # Generate Essential gates
    # -----------------------------
    if use_llm and selected:
        any_llm_success = False
        any_llm_failure = False

        for batch in dtaf_chunks(selected, batch_size):
            try:
                llm_map = dtaf_generate_gates_with_ollama(
                    base_url=base_url,
                    model=model,
                    timeout=timeout,
                    retries=retries,
                    step1=step1,
                    step2=step2,
                    step3=step3,
                    cap_ids=batch,
                    raw_outdir=outdir,
                    stage_name=f"essential_batch_{'_'.join(cid.replace('.', '_') for cid in batch)}",
                )

                store_llm_gate_map(batch, llm_map)

                any_llm_success = True

            except Exception as e:
                single_success, single_failure = recover_failed_gate_batch(batch, "Essential", e)
                any_llm_success = any_llm_success or single_success
                any_llm_failure = any_llm_failure or single_failure

        if any_llm_success and any_llm_failure:
            write_text(outdir / CAPABILITY_FEASIBILITY_SOURCE, f"ollama_json_batched_size_{batch_size}_partial_fallback")
        elif any_llm_success:
            write_text(outdir / CAPABILITY_FEASIBILITY_SOURCE, f"ollama_json_batched_size_{batch_size}")
        else:
            write_text(outdir / CAPABILITY_FEASIBILITY_SOURCE, "fallback")

    else:
        for cid in selected:
            gates[cid] = dtaf_fallback_gates(cid, priorities.get(cid, ""))

        write_text(outdir / CAPABILITY_FEASIBILITY_SOURCE, "fallback")

    answers: Dict[str, Any] = {}
    results: List[Dict[str, Any]] = []

    print("\n==============================")
    print("Capability Feasibility Checklist")
    print("==============================")
    print(f"Screening Essential capabilities: {len(selected)}")
    print(f"Ranking all {len(selected)} Essential capabilities by readiness.\n")

    for cid in selected:
        cap = gates.get(cid) or dtaf_fallback_gates(cid, priorities.get(cid, ""))
        cap = dtaf_sanitize_cap_for_display(cap)

        if len(cap.get("prerequisites", [])) < 3:
            fallback = dtaf_fallback_gates(cid, priorities.get(cid, ""))

            for item in fallback.get("prerequisites", []):
                if item not in cap["prerequisites"]:
                    cap["prerequisites"].append(item)

                if len(cap["prerequisites"]) >= 3:
                    break

            if not cap.get("hard_gates"):
                cap["hard_gates"] = [0]

        gates[cid] = cap

    def screen_list(cap_list: list[str]) -> None:
        nonlocal gates, answers, results

        for cid in cap_list:
            cap = (prepared_gates or {}).get(cid) or gates.get(cid) or dtaf_fallback_gates(cid, priorities.get(cid, ""))
            cap = dtaf_sanitize_cap_for_display(cap)
            gates[cid] = cap

            have = (answer_provider or dtaf_ask_checklist)(cap)

            if have is None:
                answers[cid] = {"skipped": True}
                results.append({
                    "cap_id": cap["cap_id"],
                    "cap_name": cap["cap_name"],
                    "priority": cap["priority"],
                    "feasible_now": False,
                    "readiness_score": 0.0,
                    "have_indices": [],
                    "missing_indices": list(range(len(cap["prerequisites"]))),
                    "missing_hard_gate_indices": cap["hard_gates"],
                })
            else:
                answers[cid] = {
                    "have_indices": have,
                    "prerequisites": cap["prerequisites"],
                    "hard_gates": cap["hard_gates"],
                }
                results.append(dtaf_score(cap, have))

    screen_list(selected)

    # Rank
    def rank_key(r: Dict[str, Any]) -> tuple:
        return (
            0 if r["feasible_now"] else 1,
            -r["readiness_score"],
            -dtaf_priority_rank(r["priority"]),
            CAP_ORDER.get(r["cap_id"], 10_000),
        )

    results_sorted = sorted(results, key=rank_key)
    recommended = [r for r in results_sorted if r["feasible_now"]][:keep]

    # -----------------------------
    # Optionally extend to High Value
    # -----------------------------
    if extend_to_high and len(recommended) < keep:
        remaining = [cid for cid in high if cid not in selected]

        if remaining:
            print(f"\nNot enough feasible Essentials to fill Top {keep}. Screening High Value.\n")

        if use_llm and remaining:
            high_llm_success = False
            high_llm_failure = False

            for batch in dtaf_chunks(remaining, batch_size):
                try:
                    llm_map = dtaf_generate_gates_with_ollama(
                        base_url=base_url,
                        model=model,
                        timeout=timeout,
                        retries=retries,
                        step1=step1,
                        step2=step2,
                        step3=step3,
                        cap_ids=batch,
                        raw_outdir=outdir,
                        stage_name=f"high_value_batch_{'_'.join(cid.replace('.', '_') for cid in batch)}",
                    )

                    store_llm_gate_map(batch, llm_map)

                    high_llm_success = True

                except Exception as e:
                    single_success, single_failure = recover_failed_gate_batch(batch, "High Value", e)
                    high_llm_success = high_llm_success or single_success
                    high_llm_failure = high_llm_failure or single_failure

            if high_llm_success and high_llm_failure:
                write_text(outdir / HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE, f"ollama_json_batched_size_{batch_size}_partial_fallback")
            elif high_llm_success:
                write_text(outdir / HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE, f"ollama_json_batched_size_{batch_size}")
            else:
                write_text(outdir / HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE, "fallback")

        else:
            for cid in remaining:
                gates[cid] = dtaf_fallback_gates(cid, priorities.get(cid, ""))

            if remaining:
                write_text(outdir / HIGH_VALUE_CAPABILITY_FEASIBILITY_SOURCE, "fallback")

        if remaining:
            screen_list(remaining)

            results_sorted = sorted(results, key=rank_key)
            recommended = [r for r in results_sorted if r["feasible_now"]][:keep]

    # -----------------------------
    # Save outputs
    # -----------------------------
    write_text(outdir / CAPABILITY_FEASIBILITY_GATES, json.dumps(gates, indent=2))
    write_text(outdir / CAPABILITY_FEASIBILITY_ANSWERS, json.dumps(answers, indent=2))
    write_text(outdir / CAPABILITY_FEASIBILITY_SCREEN_RESULTS, json.dumps(results_sorted, indent=2))

    recommended_payload = {
        "recommended": recommended,
        "screen_results": results_sorted,
        "selected_essential": selected,
        "checklist_batch_size": batch_size,
        "gates": gates,
        "answers": answers,
    }

    write_text(outdir / CAPABILITY_FEASIBILITY_RESULT, json.dumps(recommended_payload, indent=2))

    lines = []
    lines.append("# Capability Feasibility Checklist Summary\n")
    lines.append(f"- Essential capabilities screened: {len(selected)}")
    lines.append(f"- Batch size: {batch_size}")
    lines.append(f"- Recommendation limit: {keep}\n")

    lines.append("## Recommended capabilities you can do now\n")
    if recommended:
        for r in recommended:
            lines.append(
                f"- **{r['cap_id']} ({r['priority']})** - {r['cap_name']} "
                f"| readiness={r['readiness_score']}"
            )
    else:
        lines.append("- None feasible with current answers.")

    lines.append("\n## Full readiness ranking\n")
    if results_sorted:
        lines.append("| Rank | Capability | Priority | Feasible now | Readiness | Missing hard gates |")
        lines.append("|---:|---|---|---|---:|---|")

        for i, r in enumerate(results_sorted, start=1):
            missing_hard = ", ".join(str(x) for x in r.get("missing_hard_gate_indices", []))
            if not missing_hard:
                missing_hard = "None"

            lines.append(
                f"| {i} | {r['cap_id']} - {r['cap_name']} | {r['priority']} | "
                f"{'Yes' if r['feasible_now'] else 'No'} | {r['readiness_score']} | {missing_hard} |"
            )
    else:
        lines.append("- No checklist results were recorded.")

    write_text(outdir / CAPABILITY_FEASIBILITY_SUMMARY, "\n".join(lines))

    append_jsonl(log_path, {
        "step": "capability_feasibility_checklist",
        "time_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "output_path": str((outdir / CAPABILITY_FEASIBILITY_SUMMARY).name),
        "batch_size": batch_size,
    })

    print("\nCapability Feasibility Checklist complete.")
    print(f"Saved: {outdir.resolve()}")
    print(f" - {outdir / CAPABILITY_FEASIBILITY_SUMMARY}")
    print(f" - {outdir / CAPABILITY_FEASIBILITY_RESULT}")
    print(f" - {outdir / CAPABILITY_FEASIBILITY_GATES}")
    print(f" - {outdir / CAPABILITY_FEASIBILITY_SCREEN_RESULTS}\n")
    return outdir


run_dtaf_addon_after_step4 = run_capability_feasibility_checklist
