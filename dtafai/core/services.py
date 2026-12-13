"""Reusable stage adapters. All engineering functions are the existing CLI services.

Each attempt materializes an immutable project snapshot in its own directory.
Only successful payloads are published by the controller; failed attempts never
overwrite the previous project output or another attempt's files.
"""
from __future__ import annotations

from dataclasses import asdict
from copy import deepcopy
import json
from pathlib import Path
import re
from uuid import uuid4

from dtafai.config import DATA_DIR, FEASIBILITY_RESULT, FEASIBILITY_SUMMARY, set_runtime_options, OLLAMA_RUNTIME_OPTIONS
from dtafai.llm.client import chat_completions, resolve_model_for_hardware, structured_json_chat
from dtafai.llm.providers import provider_session, STRICT_ARTIFACT_SCHEMAS
from dtafai.pipeline.dtc import (build_step0, build_step1, build_step_simple, build_dtc_step_messages,
    compact_cpt_summary_text, parse_priorities_from_text, apply_capability_priority_floor)
from dtafai.pipeline.fourr_assessment import run_4r_assessment_addon
from dtafai.pipeline.fours import run_4s_assessment_addon
from dtafai.pipeline.dtv import run_dtv_assessment_addon
from dtafai.reporting.cpt import generate_cpt_html
from dtafai.reporting.html import generate_final_html_report
from dtafai.reporting.feasibility import write_assessment
from dtafai.feasibility.service import run_feasibility
from dtafai.feasibility.dema import DEMAFeasibilityAssessment, load_rules
from dtafai.feasibility.gates import dtaf_fallback_gates, dtaf_sanitize_cap_for_display
from dtafai.dema.importer import import_dema
from dtafai.dema.capability_mapper import load_mapping, map_capabilities, ActivityMapping
from dtafai.dema.schema import DEMADataset, DEMARecord, Issue, DEMAImportError
from dtafai.dema.analyzer import analyze as analyze_dataset
from dtafai.utils.files import load_required_files
from .graph import ORDER
from .contracts import CONTRACTS, decode_contract, validate_dtc, validate_result, trace_records, generation_contract


DTC_FILES = {"suitability": "step0_use_case_suitability.md", "requirements": "step1_business_requirements.md",
             "capabilities": "step2_capability_selector.md", "analysis": "step3_capability_deep_dives.md"}
STEP_IDS = {"suitability": "0", "requirements": "1", "capabilities": "2"}
STAGE_DIRS = {"feasibility": "feasibility", "fourr": "fourr", "fours": "fours", "dtv": "dtv"}
RESULT_FILES = {"fourr": "4r_assessment_result.json", "fours": "4s_assessment_result.json", "dtv": "dtv_assessment_result.json", "feasibility": FEASIBILITY_RESULT}
SUMMARY_FILES = {"fourr": "4r_assessment_summary.md", "fours": "4s_assessment_summary.md", "dtv": "dtv_assessment_summary.md", "feasibility": FEASIBILITY_SUMMARY}


def run_dtc_output(step_id, loaded, sector, problem, outputs, ai_args, *, chat=None, contract=None, raw_outdir=None):
    """Shared CLI/desktop DTC prompt, context and completion operation."""
    prompt = build_step0(loaded, sector) if step_id == "0" else build_step1(loaded, problem) if step_id == "1" else build_step_simple(loaded, "step" + step_id)
    if contract:
        prompt += "\nOUTPUT CONTRACT: Return only JSON matching this schema, retaining the DTAF engineering instructions above. Use only supplied IDs. The problem statement source ID is PROBLEM-001. Do not invent evidence. Use empty source/evidence arrays and unknown confidence where unsupported.\n" + json.dumps(contract)
    messages = build_dtc_step_messages(step_id=step_id,prompt_text=prompt,outputs=outputs,cpt_summary=compact_cpt_summary_text())
    if contract:
        text = structured_json_chat(**ai_args,messages=messages,schema=contract,max_tokens=6000 if step_id == '2' else 3500,raw_outdir=raw_outdir,stage_name='dtc_step'+step_id)
    else:
        text = (chat or chat_completions)(**ai_args,messages=messages,max_tokens={"0":1200,"1":2400,"2":2400,"3_part1":2200,"3_part2":2600}[step_id],temperature=0.0)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The model returned an empty output. Retry this stage.")
    return text


def safe_artifact_path(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root or ":" in relative or "\\" in relative:
        raise ValueError("Invalid artifact path in assessment.")
    return path


def materialize(project, root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for key in ORDER:
        for name, content in project.outputs[key].payload.get("files", {}).items():
            path = safe_artifact_path(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    return root


def collect_files(directory, prefix=""):
    return {prefix + p.relative_to(directory).as_posix(): p.read_text(encoding="utf-8", errors="replace")
            for p in Path(directory).rglob("*") if p.is_file() and p.suffix in {".md", ".json", ".txt", ".html"}}


def prepare_checklist(priorities):
    return {cid: dtaf_sanitize_cap_for_display(dtaf_fallback_gates(cid, priority))
            for cid, priority in priorities.items() if priority == "E"}


def inspect_dema(path, mapping_path=""):
    try:
        dataset = import_dema(path)
    except DEMAImportError as exc:
        if exc.dataset is None:
            raise
        dataset = exc.dataset
    config = load_mapping(mapping_path or None)
    mappings = map_capabilities(dataset, config)
    snapshot = {"path": str(Path(path).resolve()), "mapping_path": mapping_path, "dataset": dataset.to_dict(),
            "valid": dataset.valid, "mappings": [asdict(m) for m in mappings], "mapping_config": config,
            "metrics": analyze_dataset(dataset)}
    return json.loads(json.dumps(snapshot, default=str))


def dataset_from_snapshot(value):
    return DEMADataset(value["source_file"], value["sha256"], [DEMARecord(**r) for r in value["records"]],
                       [Issue(**i) for i in value["issues"]], value["sheets"])


def normalize_dtc(key, text, project, *, parts=None, priorities=None):
    payload = {"text": text, "files": {DTC_FILES[key]: text}}
    if key == "requirements":
        payload["blocks"] = text.split("\n\n")
    if key == "capabilities":
        if priorities is None:
            priorities, floor = apply_capability_priority_floor(parse_priorities_from_text(text), sector=project.sector, problem_statement=project.problem)
            payload["priority_floor"] = floor
        from dtafai.models.capabilities import CAP_NAME
        if not priorities or any(cid not in CAP_NAME or p not in {"E", "H", "F"} for cid, p in priorities.items()):
            raise ValueError("No valid capability selection was returned. Retry or edit the capability selections.")
        payload["priorities"] = priorities
        payload["files"]["priorities.json"] = json.dumps(priorities, indent=2)
        # Make deterministic floors and user changes part of downstream prompt context.
        payload["selection_rationale"] = text
        canonical = "\n".join(f"- {cid} [{p}] - {CAP_NAME[cid]}" for cid, p in priorities.items())
        payload["text"] = canonical + "\n\n## Selection rationale\n\n" + text
        payload["files"][DTC_FILES[key]] = payload["text"]
    if parts:
        payload["parts"] = parts
        payload["files"].update({f"step{k}.md": v for k, v in parts.items()})
    return payload


class StageService:
    def __init__(self, work_root):
        self.work_root = Path(work_root)

    def execute(self, project, key, api_key=""):
        issues = project.prerequisites(key)
        if issues:
            raise ValueError("\n".join(i["message"] for i in issues))
        project.provider.validate()
        work = self.work_root / project.id / (key + "_" + uuid4().hex)
        materialize(project, work)
        config = project.provider
        options = {}
        model = config.model
        ai_stage = key in {*STEP_IDS, "analysis", "fourr", "fours", "dtv"}
        if project.demo and ai_stage:
            raise ValueError("Demo projects do not call AI. Create a new assessment for a real run.")
        if ai_stage and config.mode == "local":
            selection = resolve_model_for_hardware(requested_model=model, base_url=config.endpoint, timeout=min(config.timeout, 15),
                                                  resource_profile=config.profile, requested_num_thread=0)
            model, options = selection["selected_model"], selection.get("runtime_options", {})
        token = set_runtime_options(options)
        schema_token = STRICT_ARTIFACT_SCHEMAS.set(True)
        try:
            # Deterministic/import/report tasks do not require a cloud credential.
            if ai_stage:
                with provider_session(config, api_key):
                    payload = self._execute(project, key, work, model)
            else:
                payload = self._execute(project, key, work, model)
            if key in {"feasibility","fourr","fours","dtv"}:
                validate_result(key,payload["result"])
            if key == 'feasibility':
                expected = {cid for cid,priority in project.outputs['capabilities'].payload.get('priorities',{}).items() if priority == 'E'}
                actual = [r['capability_id'] for r in payload['result']['results']]
                if set(actual) != expected or len(actual) != len(expected):
                    raise ValueError('Feasibility results must cover every Essential capability exactly once.')
            payload["validation_status"] = "semantically_valid" if key in {*CONTRACTS,"feasibility","fourr","fours","dtv","cpt","guide"} else "narrative_review_required"
            payload["generation_config"] = {"mode": config.mode, "model": model,"attempt":work.name} if ai_stage else {"mode": "deterministic","attempt":work.name}
            if key == "feasibility":
                payload["review_warnings"] = [r["capability_id"]+": "+r.get("rationale","") for r in payload["result"]["results"] if r.get("feasible_now") is None or r.get("warnings")]
            return payload
        finally:
            STRICT_ARTIFACT_SCHEMAS.reset(schema_token)
            OLLAMA_RUNTIME_OPTIONS.reset(token)

    def _execute(self, project, key, work, model):
        config = project.provider
        ai = dict(base_url=config.endpoint, model=model, timeout=config.timeout, retries=2)
        outputs = {sid: project.outputs[k].payload.get("text", "") for k, sid in STEP_IDS.items()}
        outputs.update(project.outputs["analysis"].payload.get("parts", {}))
        priorities = project.outputs["capabilities"].payload.get("priorities", {})
        if key in STEP_IDS or key == "analysis":
            loaded = load_required_files(DATA_DIR)
            if key == "analysis":
                parts = {sid: run_dtc_output(sid, loaded, project.sector, project.problem, outputs, ai) for sid in ("3_part1", "3_part2")}
                text = "\n\n---\n\n".join(parts.values())
                return normalize_dtc(key, text, project, parts=parts)
            text = run_dtc_output(STEP_IDS[key], loaded, project.sector, project.problem, outputs, ai, contract=generation_contract(key,project) if key in CONTRACTS else None,raw_outdir=work)
            if key in CONTRACTS:
                data,warnings = decode_contract(key,text,project)
                if key == 'capabilities':
                    # Preserve the original deterministic priority floor. Newly added
                    # mappings remain explicitly uncertain until human review.
                    _,floor = apply_capability_priority_floor({r['capability_id']:r['priority'] for r in data['mappings']},sector=project.sector,problem_statement=project.problem)
                    by_id = {r['capability_id']:r for r in data['mappings']}
                    for cid,change in floor.items():
                        if cid in by_id:
                            by_id[cid]['priority'] = change['to']
                            by_id[cid]['justification'] += ' Deterministic priority floor: '+change['reason']
                        else:
                            data['mappings'].append({'capability_id':cid,'priority':change['to'],'requirement_ids':[],
                                'justification':'Deterministic priority floor: '+change['reason'],'confidence':'unknown',
                                'evidence':['PROBLEM-001: '+change['reason']]})
                    payload = contract_payload(project,key,data)
                    payload['priority_floor'] = floor
                    return payload
                return contract_payload(project,key,data,warnings)
            return normalize_dtc(key, text, project)
        if key == "cpt":
            html = generate_cpt_html(priorities)
            return {"text": "Capability periodic table generated from the current capability selections.", "html": html,
                    "files": {"step4_cpt_table.html": html}}
        common = dict(dtc_outdir=work, log_path=work / "run_log.jsonl", priorities=priorities, **ai)
        if key == "feasibility":
            if project.feasibility_method == "dema":
                snapshot = project.dema
                dataset = dataset_from_snapshot(snapshot["dataset"])
                if not dataset.valid:
                    raise ValueError("Fix DEMA validation errors and reimport before assessing.")
                mappings = [ActivityMapping(**m) for m in snapshot["mappings"]]
                assessment = DEMAFeasibilityAssessment(dataset, mappings, priorities, load_rules()).assess()
                result_dir = work / "dema_attempt"
                write_assessment(result_dir, assessment)
                (result_dir / "dema_source_records.json").write_text(json.dumps(snapshot["dataset"], indent=2, default=str), encoding="utf-8")
            else:
                gates = prepare_checklist(priorities)
                def answer(cap):
                    value = project.checklist.get(cap["cap_id"], {})
                    if not value.get("complete") or value.get("questions") != cap["prerequisites"]:
                        raise ValueError("Checklist questions changed. Review the answers and complete the checklist again.")
                    return None if value.get("skipped") else value.get("have_indices", [])
                result_dir = run_feasibility(method="checklist", **common, step1=outputs.get("1", ""), step2=outputs.get("2", ""),
                    step3=project.outputs["analysis"].payload.get("text", ""), keep=999, use_llm=False, extend_to_high=False,
                    answer_provider=answer, prepared_gates=gates)
        elif key in {"fourr", "fours", "dtv"}:
            common.update(sector=project.sector, problem_statement=project.problem, outputs=outputs,
                          dtaf_outdir=work / "feasibility", extra_evidence="", strict_generation=True)
            if key == "fourr":
                result_dir = run_4r_assessment_addon(**common, fourr_kb_path=DATA_DIR / "4R_AI_Assessment_Knowledge_Base.json", max_actions=8, intended_target_level="")
            elif key == "fours":
                result_dir = run_4s_assessment_addon(**common, fours_kb_path=DATA_DIR / "4S_Framework_Knowledge_Base.json", fourr_outdir=work / "fourr")
            else:
                result_dir = run_dtv_assessment_addon(**common, dtv_kb_path=DATA_DIR / "DTV_Framework_Knowledge_Base.json", fourr_outdir=work / "fourr", fours_outdir=work / "fours")
        elif key == "guide":
            path = generate_final_html_report(outdir=work, sector=project.sector, problem_statement=project.problem,
                dtaf_outdir=work / "feasibility", fourr_outdir=work / "fourr", fours_outdir=work / "fours", dtv_outdir=work / "dtv", render_cpt_preview=False)
            html = path.read_text(encoding="utf-8")
            from html import escape
            traces = trace_records(project,"guide",{})
            appendix = '<section><h2>Artifact traceability and implementation constraints</h2><p>Record links identify included source material; they do not independently verify engineering claims.</p>'
            appendix += '<table><tr><th>Guide ID</th><th>Source ID</th><th>Origin</th></tr>' + ''.join('<tr><td>'+escape(r['id'])+'</td><td>'+escape(', '.join(r['source_ids']))+'</td><td>'+escape(r['rationale'])+'</td></tr>' for r in traces) + '</table>'
            appendix += '<h3>Implementation constraints (user supplied)</h3>'+''.join('<p><b>'+escape(k.replace('_',' ').title())+'</b>: '+escape(v)+'</p>' for k,v in project.constraints.items() if v.strip())
            appendix += '<h3>Source review status</h3>'+''.join('<p>'+escape(k)+': revision '+str(o.revision)+' · '+('Approved' if o.approved else 'Needs review')+'</p>' for k,o in project.outputs.items() if k != 'guide' and o.revision)+'</section>'
            html = html.replace('</body>',appendix+'</body>')
            return {"text": "Build guide compiled. Review the guide and upstream approval states before sharing.", "html": html,
                    "files": {path.name: html,"artifact_traceability.json":json.dumps({"current_artifacts":project.current_artifact_refs,"records":traces,"constraints":project.constraints},indent=2)}}
        else:
            raise ValueError("No execution handler for " + key)
        prefix = STAGE_DIRS[key] + "/"
        files = collect_files(result_dir, prefix)
        result = json.loads(files[prefix + RESULT_FILES[key]])
        return {"text": files[prefix + SUMMARY_FILES[key]], "result": result, "files": files}


def edit_narrative(project, key, text):
    payload = deepcopy(project.outputs[key].payload)
    if key in DTC_FILES:
        if key == "analysis":
            # Both legacy readers and direct prompt context consume the edited version.
            return normalize_dtc(key, text, project, parts={"3_part1": text, "3_part2": ""})
        return normalize_dtc(key, text, project)
    raise ValueError("Use the structured editor for this assessment.")


def edit_structured(project, key, result):
    """Preserve object structure and rebuild the same summary the CLI uses."""
    from dtafai.reporting.stage_summaries import fourr_result_to_markdown, fours_result_to_markdown, dtv_result_to_markdown
    payload = deepcopy(project.outputs[key].payload)
    validate_result(key,result)
    if key == "fourr":
        text = fourr_result_to_markdown(result, json.loads((DATA_DIR / "4R_AI_Assessment_Knowledge_Base.json").read_text()))
    elif key == "fours":
        text = fours_result_to_markdown(result, json.loads((DATA_DIR / "4S_Framework_Knowledge_Base.json").read_text()))
    elif key == "dtv":
        text = dtv_result_to_markdown(result)
    else:
        raise ValueError("Feasibility evidence is edited through its source checklist or DEMA import.")
    payload["result"], payload["text"] = result, text
    prefix = STAGE_DIRS[key] + "/"
    payload["files"][prefix + RESULT_FILES[key]] = json.dumps(result, indent=2)
    payload["files"][prefix + SUMMARY_FILES[key]] = text
    return payload


def contract_payload(project,key,data,warnings=None):
    warnings = validate_dtc(key,data,project) if warnings is None else warnings
    if key == "requirements":
        text = "\n\n".join(f"### {r['id']}\n{r['text']}\nRationale: {r['rationale']}\nSources: {', '.join(r['source_ids'])}" for r in data["requirements"])
        payload = normalize_dtc(key,text,project)
    else:
        text = "\n\n".join(f"{r['capability_id']}: {r['justification']}\nRequirements: {', '.join(r['requirement_ids'])}\nConfidence: {r['confidence']}" for r in data["mappings"])
        payload = normalize_dtc(key,text,project,priorities={r['capability_id']:r['priority'] for r in data['mappings']})
    payload.update(data)
    payload.update(validation_status="semantically_valid",review_warnings=warnings)
    payload["files"][key+"_artifact.json"] = json.dumps(data,indent=2)
    return payload
