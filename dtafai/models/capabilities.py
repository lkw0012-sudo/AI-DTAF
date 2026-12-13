"""models / capabilities responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any


CAPS = [
    (1, 1, "DS.AI", "Data Acquisition & Ingestion"),
    (1, 2, "DS.SG", "Synthetic Data Generation"),
    (1, 3, "IR.ET", "Enterprise System Integration"),
    (1, 4, "IC.SR", "Search"),
    (1, 5, "IC.PR", "Prediction"),
    (1, 6, "UX.BV", "Basic Visualization"),
    (1, 7, "UX.DB", "Dashboards"),

    (2, 1, "DS.ST", "Data Streaming"),
    (2, 2, "DS.ON", "Ontology Management"),
    (2, 3, "IR.EG", "Eng. System Integration"),
    (2, 4, "IC.CC", "Command & Control"),
    (2, 5, "IC.AI", "Artificial Intelligence"),
    (2, 6, "UX.AV", "Advanced Visualization"),
    (2, 7, "UX.CI", "Continuous Intelligence"),

    (3, 1, "DS.TR", "Data Transformation"),
    (3, 2, "DS.RP", "Digital Twin (DT) Model Repository"),
    (3, 3, "IR.IO", "OT/IoT System Integration"),
    (3, 4, "IC.OS", "Orchestration"),
    (3, 5, "IC.PS", "Prescriptive Recommendations"),
    (3, 6, "UX.RM", "Real-time Monitoring"),
    (3, 7, "UX.BI", "Business Intelligence"),

    (4, 1, "DS.CX", "Data Contextualization"),
    (4, 2, "DS.IR", "DT Instance Repository"),
    (4, 3, "IR.DT", "Digital Twin Integration"),
    (4, 4, "IC.AL", "Alerts & Notifications"),
    (4, 5, "IC.FL", "Federated Learning"),
    (4, 6, "IC.BR", "Business Rules"),
    (4, 7, "UX.ER", "Entity Relationship Visualization"),
    (4, 8, "UX.BP", "BPM & Workflow"),

    (5, 1, "DS.BP", "Batch Processing"),
    (5, 2, "DS.DS", "Domain Specific Data Management"),
    (5, 3, "IR.CL", "Collab Platform Integration"),
    (5, 4, "IC.RP", "Reporting"),
    (5, 5, "IC.SM", "Simulation"),
    (5, 6, "IC.DL", "Distributed Ledger & Smart Contracts"),
    (5, 7, "UX.XR", "Extended Reality (AV/VR/MR)"),
    (5, 8, "UX.GE", "Gaming Engine Visualization"),

    (6, 1, "DS.RT", "Real-time Processing"),
    (6, 2, "DS.SA", "Data Storage & Archive Services"),
    (6, 3, "IR.AS", "API Services"),
    (6, 4, "IC.AA", "Data Analysis & Analytics"),
    (6, 5, "IC.MA", "Mathematical Analytics"),
    (6, 6, "IC.CS", "Composition"),
    (6, 7, "UX.GM", "Gamification"),
    (6, 8, "UX.3R", "3D Rendering"),

    (7, 1, "DS.AS", "Asynchronous Integration"),
    (7, 2, "DS.SR", "Simulation Model Repository"),
    (7, 3, "MG.DM", "Device Management"),
    (7, 4, "MG.EL", "Event Logging"),
    (7, 5, "TW.EX", "Data Encryption"),
    (7, 6, "TW.SC", "Security"),
    (7, 7, "TW.SF", "Safety"),
    (7, 8, "TW.RP", "Responsibility"),

    (8, 1, "DS.AG", "Data Aggregation"),
    (8, 2, "DS.AR", "AI Model Repository"),
    (8, 3, "MG.SM", "System Monitoring"),
    (8, 4, "MG.DG", "Data Governance"),
    (8, 5, "TW.DS", "Device Security"),
    (8, 6, "TW.PR", "Privacy"),
    (8, 7, "TW.RL", "Reliability"),
    (8, 8, "TW.RS", "Resilience"),
]


CATEGORY_STYLE = {
    "DS": {"bg": "#D1DCEA", "border": "#7A9BC4", "text": "#13386D"},
    "IR": {"bg": "#FAEAD5", "border": "#D4A571", "text": "#945911"},
    "IC": {"bg": "#E3DDEC", "border": "#A18DB5", "text": "#4E3D6F"},
    "UX": {"bg": "#EEEEEE", "border": "#999999", "text": "#404040"},
    "MG": {"bg": "#D5E3E1", "border": "#7FA596", "text": "#295548"},
    "TW": {"bg": "#EDD9D5", "border": "#C78275", "text": "#792D21"},
}


CATEGORY_DESCRIPTION = {
    "DS": "Data access, ingestion, processing, storage, management, and contextualization.",
    "IR": "Integration with enterprise, engineering, OT, IoT, API, and collaboration systems.",
    "IC": "Computation, analytics, AI, simulation, orchestration, rules, reporting, and control logic.",
    "UX": "User interaction, visualization, dashboards, monitoring, workflows, and immersive interfaces.",
    "MG": "System management, device management, event logging, monitoring, and governance.",
    "TW": "Trustworthiness, security, privacy, safety, reliability, resilience, and responsibility.",
}


PRIORITY_LABEL = {"E": "ESSENTIAL", "H": "HIGH VALUE", "F": "FUTURE"}


CAP_NAME = {cap_id: name for _, _, cap_id, name in CAPS}


CAP_ORDER = {cap_id: i for i, (_, _, cap_id, _) in enumerate(CAPS)}


def dtaf_priority_rank(p: str) -> int:
    return {"E": 3, "H": 2, "F": 1}.get((p or "").strip().upper(), 0)


def dtaf_select_essential_and_high(priorities: Dict[str, str]) -> tuple[list[str], list[str]]:
    essential = [cid for cid, lvl in priorities.items() if (lvl or "").strip().upper() == "E"]
    high = [cid for cid, lvl in priorities.items() if (lvl or "").strip().upper() == "H"]
    essential.sort(key=lambda c: CAP_ORDER.get(c, 10_000))
    high.sort(key=lambda c: CAP_ORDER.get(c, 10_000))
    return essential, high


def dtaf_chunks(items: list[str], size: int) -> list[list[str]]:
    if size <= 0:
        size = 4

    return [items[i:i + size] for i in range(0, len(items), size)]
