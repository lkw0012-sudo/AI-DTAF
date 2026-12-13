"""Navigation follows review checkpoints and does not mistake drafts for decisions."""
import unittest
from dtafai.core.frameworks import next_step, simulation_decision, PATHWAY_ORDER, STAGE_FRAMEWORK
from dtafai.core.project import Project


def reviewed_project():
    p = Project()
    p.set_inputs("Education", "Fictional laboratory pump.")
    for key in PATHWAY_ORDER[1:]:
        p.publish(key, {"result": {}, "priorities": {"DS.ST":"E"}}, "Synthetic fixture")
        p.approve(key)
    return p


class PathwayTests(unittest.TestCase):
    def test_new_project_starts_with_inputs(self):
        self.assertEqual("inputs", next_step(Project())[0])

    def test_review_and_stale_outputs_take_priority_over_downstream_steps(self):
        p = reviewed_project()
        p.outputs["requirements"].approved = False
        self.assertEqual("requirements", next_step(p)[0])
        self.assertIn("Review", next_step(p)[1])
        p.approve("requirements")
        p.invalidate("fourr", "Changed evidence", include_self=True)
        self.assertEqual("fourr", next_step(p)[0])

    def test_missing_feasibility_answers_routes_to_evidence(self):
        p = reviewed_project()
        p.outputs["feasibility"].revision = 0
        self.assertEqual(("feasibility","Provide feasibility evidence"), next_step(p)[:2])

    def test_only_approved_current_decisions_activate_a_branch(self):
        for value in ("Yes","No","Partial"):
            p = reviewed_project()
            p.outputs["fours"].payload["result"]["simulation_required"] = value
            self.assertEqual(value, simulation_decision(p))
            p.outputs["fours"].approved = False
            self.assertIsNone(simulation_decision(p))
            p.approve("fours")
            p.outputs["fours"].stale_reasons = ["Evidence changed"]
            self.assertIsNone(simulation_decision(p))

    def test_absent_or_invalid_decision_does_not_assume_no(self):
        p = reviewed_project()
        self.assertIsNone(simulation_decision(p))
        for value in ("", "unknown", False):
            p.outputs["fours"].payload["result"]["simulation_required"] = value
            self.assertIsNone(simulation_decision(p))

    def test_completed_project_routes_to_guide_and_all_stages_are_navigable(self):
        p = reviewed_project()
        self.assertEqual(("guide","Your build guide is ready"), next_step(p)[:2])
        self.assertTrue(set(PATHWAY_ORDER).issubset(STAGE_FRAMEWORK))


if __name__ == "__main__":
    unittest.main()
