"""Clearly synthetic demo; no archived assessments or customer material."""
from .project import Project
from .services import normalize_dtc, contract_payload, prepare_checklist

def synthetic_project():
    p = Project(name="Synthetic example · Laboratory pump",demo=True)
    p.set_inputs("Education","I want a digital twin of a laboratory water pump to compare measured flow with its expected operating range. This is fictional demonstration data.")
    p.publish("suitability",normalize_dtc("suitability","A laboratory pump demonstration can connect measured flow to a simple virtual representation. Verify sensor accuracy and intended learning outcomes.",p),"Synthetic demonstration")
    p.approve("suitability")
    p.publish("requirements",contract_payload(p,"requirements",{"requirements":[{"id":"BR-001","text":"Display measured pump flow for classroom comparison.","rationale":"Supports the stated educational comparison.","source_ids":["PROBLEM-001"]}]}),"Synthetic demonstration")
    p.approve("requirements")
    p.publish("capabilities",contract_payload(p,"capabilities",{"mappings":[{"capability_id":"DS.ST","priority":"E","requirement_ids":["BR-001"],"justification":"A stream carries measured flow to the display.","confidence":"medium","evidence":["Synthetic scenario specifies measured flow."]}]}),"Synthetic demonstration")
    p.approve("capabilities")
    p.publish("analysis",normalize_dtc("analysis","Review sensor calibration, sample timestamps and data transport before using this demonstration for decisions.",p,parts={"3_part1":"Flow stream and timestamps.","3_part2":"Calibration evidence required."}),"Synthetic demonstration")
    gates = prepare_checklist({"DS.ST":"E"})
    p.checklist = {cid:{"complete":True,"skipped":False,"have_indices":list(range(len(g['prerequisites']))),"questions":g['prerequisites']} for cid,g in gates.items()}
    return p
