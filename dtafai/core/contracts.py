"""Explicit desktop artifact contracts and semantic validation."""
import json
import re
from copy import deepcopy
from jsonschema import Draft202012Validator
from dtafai.models.capabilities import CAP_NAME

def obj(properties, required=None):
    return {"type":"object", "properties":properties, "required":required or list(properties), "additionalProperties":False}

TEXT = {"type":"string", "minLength":1}
STRINGS = {"type":"array", "items":TEXT}
REQUIREMENT_SCHEMA = obj({"requirements":{"type":"array", "minItems":1, "items":obj({"id":{"type":"string","pattern":"^BR-[0-9]{3,}$"},"text":TEXT,"rationale":TEXT,"source_ids":STRINGS})}})
CAPABILITY_SCHEMA = obj({"mappings":{"type":"array","minItems":1,"items":obj({"capability_id":{"enum":list(CAP_NAME)},"priority":{"enum":["E","H","F"]},"requirement_ids":STRINGS,"justification":TEXT,"confidence":{"enum":["high","medium","low","unknown"]},"evidence":STRINGS})}})
CONTRACTS = {"requirements":REQUIREMENT_SCHEMA,"capabilities":CAPABILITY_SCHEMA}

def generation_contract(key,project):
    schema = deepcopy(CONTRACTS[key])
    if key == 'capabilities':
        ids = [r['id'] for r in project.outputs['requirements'].payload.get('requirements',[])]
        schema['properties']['mappings']['items']['properties']['requirement_ids']['items'] = {'enum':ids} if ids else False
    else:
        schema['properties']['requirements']['items']['properties']['source_ids']['items'] = {'enum':['PROBLEM-001']}
    return schema

def validate_dtc(key, data, project):
    errors = list(Draft202012Validator(CONTRACTS[key]).iter_errors(data))
    if errors:
        raise ValueError("Artifact schema rejected: " + "; ".join(f"{'/'.join(map(str,e.path))}: {e.message}" for e in errors[:3]))
    warnings = []
    if key == "requirements":
        rows = data["requirements"]; ids = [r["id"] for r in rows]
        for r in rows:
            if set(r["source_ids"]) - {"PROBLEM-001"}:
                raise ValueError("Requirement references an unknown source ID.")
            if not r["source_ids"]: warnings.append(r["id"] + ": no supported source; verify this requirement.")
    else:
        rows = data["mappings"]; ids = [r["capability_id"] for r in rows]
        known = {r["id"] for r in project.outputs["requirements"].payload.get("requirements",[])}
        for r in rows:
            if set(r["requirement_ids"]) - known:
                raise ValueError("Capability mapping references an unknown business requirement ID.")
            if not r["requirement_ids"] or r["confidence"] in {"low","unknown"} or not r["evidence"]:
                warnings.append(r["capability_id"] + ": mapping evidence is incomplete or uncertain; verify before approval.")
        if not any(r["priority"] == "E" for r in rows):
            raise ValueError("Select at least one Essential capability.")
    if len(ids) != len(set(ids)): raise ValueError("Duplicate artifact record IDs.")
    return warnings

def decode_contract(key, text, project):
    try: data = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))
    except ValueError as exc: raise ValueError("Expected structured JSON; retry the stage. Previous output is preserved.") from exc
    warnings = validate_dtc(key,data,project)
    return data,warnings

def validate_result(key, result):
    """Validate normalized framework outputs without changing DTAF calculations."""
    if not isinstance(result,dict): raise ValueError("Framework result must be an object.")
    required = {
        "feasibility":{"results":list,"method":str},
        "fourr":{"recommended_target_level":str,"level_evaluations":dict},
        "fours":{"recommended_4s_level":str,"reason":str,"interpretation_table":list},
        "dtv":{"dtv_development_and_vv_table":list,"section2_dtv_role_for_this_use_case":str},
    }[key]
    for name,kind in required.items():
        if not isinstance(result.get(name),kind) or not result[name]:
            raise ValueError(f"{key}: missing or invalid {name}.")
    if key == "fourr" and result["recommended_target_level"] not in {"R1","R2","R3","R4"}: raise ValueError("Unknown 4R target ID.")
    if key == "fourr":
        if set(result['level_evaluations']) != {'R1','R2','R3','R4'}:
            raise ValueError('4R must contain all four level assessments.')
        for level,row in result['level_evaluations'].items():
            if not isinstance(row,dict) or not isinstance(row.get('gate_scores'),list): raise ValueError('4R level requires a gate score list.')
            for gate in row['gate_scores']:
                if not isinstance(gate,dict) or type(gate.get('score')) is not int or gate['score'] not in {0,1,2}:
                    raise ValueError('4R gate score must be an integer from 0 to 2.')
    if key == "fours" and result["recommended_4s_level"] not in {"S1","S2","S3","S4"}: raise ValueError("Unknown 4S target ID.")
    def visit(value):
        if isinstance(value,dict):
            for field,v in value.items():
                if field in {"capability_id","cap_id"} and v not in CAP_NAME: raise ValueError("Unknown capability ID: " + str(v))
                if field == "supporting_capabilities" and (not isinstance(v,list) or set(v)-set(CAP_NAME)): raise ValueError("Invalid supporting capability IDs.")
                if field in {"readiness_score","readiness"} and v is not None and (type(v) not in {int,float} or not 0<=v<=1): raise ValueError("Readiness must be between 0 and 1 or unknown.")
                visit(v)
        elif isinstance(value,list):
            for v in value: visit(v)
    visit(result)

def trace_records(project, key, payload):
    """Trace named records at production time; no guessed prose associations."""
    rows = []
    def record(identifier, sources, rationale, **extra):
        rows.append(dict(id=identifier,source_ids=sources,rationale=rationale,**extra))
    if key == "inputs": record("PROBLEM-001",[],"User problem statement")
    if key == "requirements":
        for r in payload.get("requirements",[]): record(r["id"],r["source_ids"],r["rationale"])
    if key == "capabilities":
        for r in payload.get("mappings",[]): record("CAP-"+r["capability_id"],r["requirement_ids"],r["justification"],confidence=r["confidence"],evidence=r["evidence"])
    result = payload.get("result",{})
    if key == "feasibility":
        for r in result.get("results",[]):
            record("FEAS-"+r["capability_id"],["CAP-"+r["capability_id"]],r.get("rationale",""),evidence=r.get("source_references",[]))
    if key == "fourr":
        for level,r in result.get("level_evaluations",{}).items():
            record("4R-"+level,["FEAS-"+c for c in r.get("supporting_capabilities",[])],r.get("summary",""))
        for i,r in enumerate(result.get("tailored_action_items",{}).get("section4_tailored_4r_action_items",[]),1):
            if isinstance(r,dict): record(f"4R-ACTION-{i:03}",["4R-"+r.get("fourr_level","")] if r.get("fourr_level") in result.get("level_evaluations",{}) else [],r.get("action_item",""))
    if key in {"fours","dtv"}:
        table = result.get("interpretation_table" if key == "fours" else "dtv_development_and_vv_table",[])
        actions = {r['rationale']:r['id'] for r in project.outputs['fourr'].metadata.get('trace_records',[]) if r['id'].startswith('4R-ACTION-')}
        for i,r in enumerate(table,1):
            action = r.get('existing_4r_action_item','')
            sources = [actions[action]] if action in actions else []
            record(f"{key.upper()}-{i:03}",sources,"Exact existing-action reference." if sources else "Derived from framework input artifacts; no record-level association asserted.",details=r)
        if key == 'fours':
            for i,r in enumerate(result.get('connection_to_4r_action_items',[]),1):
                action = r.get('existing_4r_action_item','')
                record(f'4S-ACTION-{i:03}',[actions[action]] if action in actions else [],r.get('how_4s_modifies_or_clarifies_the_action_item',''),details=r)
    if key == "guide":
        for stage in ("requirements","capabilities","feasibility","fourr","fours","dtv"):
            for r in project.outputs[stage].metadata.get("trace_records",[]):
                record(f"BUILD-{len(rows)+1:03}",[r["id"]],f"Included from {stage}: "+r.get("rationale", ""),source_stage=stage)
    return rows
