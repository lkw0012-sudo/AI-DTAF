"""models / llm_schemas responsibilities for the local DTAFAI workflow."""
from __future__ import annotations

from typing import Dict, List, Optional, Any


STRING_ARRAY_SCHEMA = {"type": "array", "items": {"type": "string"}}


def dtaf_gate_json_schema(cap_ids: List[str]) -> Dict[str, Any]:
    gate_entry = {
        "type": "object",
        "properties": {
            "prerequisites": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 3,
                "maxItems": 10,
            },
            "hard_gates": {
                "type": "array",
                "items": {"type": "integer"},
                "minItems": 1,
                "maxItems": 4,
            },
            "notes": {"type": "string"},
        },
        "required": ["prerequisites", "hard_gates", "notes"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "capabilities": {
                "type": "object",
                "properties": {cid: gate_entry for cid in cap_ids},
                "required": cap_ids,
                "additionalProperties": False,
            }
        },
        "required": ["capabilities"],
        "additionalProperties": False,
    }


FOURR_LEVEL_SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "planning_summary": {"type": "string"},
        "risks_or_notes": STRING_ARRAY_SCHEMA,
        "levels": {
            "type": "object",
            "properties": {
                level: {
                    "type": "object",
                    "properties": {
                        "summary": {"type": "string"},
                        "supporting_capabilities": STRING_ARRAY_SCHEMA,
                        "gate_scores": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "score": {"type": "integer"},
                                    "evidence": {"type": "string"},
                                    "rationale": {"type": "string"},
                                },
                                "required": ["score", "evidence", "rationale"],
                                "additionalProperties": False,
                            },
                        },
                        "action_items_tailored": STRING_ARRAY_SCHEMA,
                    },
                    "required": ["summary", "supporting_capabilities", "gate_scores", "action_items_tailored"],
                    "additionalProperties": False,
                }
                for level in ("R1", "R2", "R3", "R4")
            },
            "required": ["R1", "R2", "R3", "R4"],
            "additionalProperties": False,
        },
    },
    "required": ["planning_summary", "risks_or_notes", "levels"],
    "additionalProperties": False,
}


FOURR_ACTION_ITEMS_SCHEMA = {
    "type": "object",
    "properties": {
        "section1_4r_target_summary": {"type": "string"},
        "section2_planning_summary": {"type": "string"},
        "section3_desired_future_vision_vs_current_feasible_target": {"type": "string"},
        "section4_tailored_4r_action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "fourr_level": {"type": "string"},
                    "action_item": {"type": "string"},
                    "what_to_do": {"type": "string"},
                    "why_it_matters": {"type": "string"},
                    "use_case_specific_example": {"type": "string"},
                    "required_data_or_inputs": STRING_ARRAY_SCHEMA,
                    "expected_output_or_evidence": {"type": "string"},
                    "dependencies_or_gaps": {"type": "string"},
                },
                "required": [
                    "fourr_level",
                    "action_item",
                    "what_to_do",
                    "why_it_matters",
                    "use_case_specific_example",
                    "required_data_or_inputs",
                    "expected_output_or_evidence",
                    "dependencies_or_gaps",
                ],
                "additionalProperties": False,
            },
        },
        "section5_priority_action_list": STRING_ARRAY_SCHEMA,
        "section6_missing_information_or_data_gaps": STRING_ARRAY_SCHEMA,
        "section7_future_work_beyond_current_level": STRING_ARRAY_SCHEMA,
    },
    "required": [
        "section1_4r_target_summary",
        "section2_planning_summary",
        "section3_desired_future_vision_vs_current_feasible_target",
        "section4_tailored_4r_action_items",
        "section5_priority_action_list",
        "section6_missing_information_or_data_gaps",
        "section7_future_work_beyond_current_level",
    ],
    "additionalProperties": False,
}


FOURS_CLASSIFICATION_SCHEMA = {
    "type": "object",
    "properties": {
        "section1_4r_context_summary": {"type": "string"},
        "recommended_4s_level": {"type": "string"},
        "recommended_4s_name": {"type": "string"},
        "simulation_required": {"type": "string"},
        "reason": {"type": "string"},
        "why_s1_is_included": {"type": "string"},
        "why_s2_is_the_current_target": {"type": "string"},
        "why_s3_is_future_work": {"type": "string"},
        "why_s4_is_future_work": {"type": "string"},
        "current_feasible_simulation_target_vs_future_simulation_vision": {"type": "string"},
        "interpretation_table": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "level_id": {"type": "string"},
                    "level_name": {"type": "string"},
                    "needed": {"type": "string"},
                    "use_case_specific_interpretation": {"type": "string"},
                    "required_data_or_model_evidence": {"type": "string"},
                    "notes_or_gaps": {"type": "string"},
                },
                "required": [
                    "level_id",
                    "level_name",
                    "needed",
                    "use_case_specific_interpretation",
                    "required_data_or_model_evidence",
                    "notes_or_gaps",
                ],
                "additionalProperties": False,
            },
        },
        "connection_to_4r_action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "existing_4r_action_item": {"type": "string"},
                    "related_4s_level": {"type": "string"},
                    "how_4s_modifies_or_clarifies_the_action_item": {"type": "string"},
                    "use_case_specific_example": {"type": "string"},
                },
                "required": [
                    "existing_4r_action_item",
                    "related_4s_level",
                    "how_4s_modifies_or_clarifies_the_action_item",
                    "use_case_specific_example",
                ],
                "additionalProperties": False,
            },
        },
        "implementation_guidance": STRING_ARRAY_SCHEMA,
        "gaps_before_advancing_to_higher_4s_levels": STRING_ARRAY_SCHEMA,
    },
    "required": [
        "section1_4r_context_summary",
        "recommended_4s_level",
        "recommended_4s_name",
        "simulation_required",
        "reason",
        "why_s1_is_included",
        "why_s2_is_the_current_target",
        "why_s3_is_future_work",
        "why_s4_is_future_work",
        "current_feasible_simulation_target_vs_future_simulation_vision",
        "interpretation_table",
        "connection_to_4r_action_items",
        "implementation_guidance",
        "gaps_before_advancing_to_higher_4s_levels",
    ],
    "additionalProperties": False,
}


DTV_GUIDANCE_SCHEMA = {
    "type": "object",
    "properties": {
        "section1_4r_context_summary": {"type": "string"},
        "section2_dtv_role_for_this_use_case": {"type": "string"},
        "section3_current_target_trust_boundary": {"type": "string"},
        "dtv_development_and_vv_table": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "existing_4r_action_item": {"type": "string"},
                    "dtv_stage_or_focus_area": {"type": "string"},
                    "what_should_be_verified": {"type": "string"},
                    "what_should_be_validated": {"type": "string"},
                    "evidence_to_collect": {"type": "string"},
                    "suggested_acceptance_criteria": {"type": "string"},
                    "use_case_specific_example": {"type": "string"},
                },
                "required": [
                    "existing_4r_action_item",
                    "dtv_stage_or_focus_area",
                    "what_should_be_verified",
                    "what_should_be_validated",
                    "evidence_to_collect",
                    "suggested_acceptance_criteria",
                    "use_case_specific_example",
                ],
                "additionalProperties": False,
            },
        },
        "verification_guidance": STRING_ARRAY_SCHEMA,
        "validation_guidance": STRING_ARRAY_SCHEMA,
        "gaps_and_risks": STRING_ARRAY_SCHEMA,
        "dtv_aligned_action_items": STRING_ARRAY_SCHEMA,
        "section9_future_dtv_work_beyond_current_target": STRING_ARRAY_SCHEMA,
    },
    "required": [
        "section1_4r_context_summary",
        "section2_dtv_role_for_this_use_case",
        "section3_current_target_trust_boundary",
        "dtv_development_and_vv_table",
        "verification_guidance",
        "validation_guidance",
        "gaps_and_risks",
        "dtv_aligned_action_items",
        "section9_future_dtv_work_beyond_current_target",
    ],
    "additionalProperties": False,
}


DTV_DOMAIN_CONTEXT_SCHEMA = {
    "type": "object",
    "properties": {
        "domain": {"type": "string"},
        "system_type": {"type": "string"},
        "target_4r_level": {"type": "string"},
        "primary_decisions": STRING_ARRAY_SCHEMA,
        "physical_components": STRING_ARRAY_SCHEMA,
        "candidate_variables": STRING_ARRAY_SCHEMA,
        "data_sources": STRING_ARRAY_SCHEMA,
        "future_goals": STRING_ARRAY_SCHEMA,
    },
    "required": [
        "domain",
        "system_type",
        "target_4r_level",
        "primary_decisions",
        "physical_components",
        "candidate_variables",
        "data_sources",
        "future_goals",
    ],
    "additionalProperties": False,
}


DTV_FUNCTION_INVENTORY_SCHEMA = {
    "type": "object",
    "properties": {
        "current_functions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "purpose": {"type": "string"},
                    "related_system_elements": STRING_ARRAY_SCHEMA,
                    "related_variables": STRING_ARRAY_SCHEMA,
                    "related_decisions": STRING_ARRAY_SCHEMA,
                },
                "required": [
                    "name",
                    "purpose",
                    "related_system_elements",
                    "related_variables",
                    "related_decisions",
                ],
                "additionalProperties": False,
            },
        },
        "future_functions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "reason_future": {"type": "string"},
                },
                "required": ["name", "reason_future"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["current_functions", "future_functions"],
    "additionalProperties": False,
}
