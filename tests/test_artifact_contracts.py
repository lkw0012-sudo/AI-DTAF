import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from dtafai.core.project import Project,Status,load_project,save_project
from dtafai.core.demo import synthetic_project
from dtafai.core.services import StageService,contract_payload
from dtafai.core.contracts import validate_dtc,validate_result,generation_contract
from dtafai.core.frameworks import FRAMEWORKS,framework_status

class ArtifactContractTests(unittest.TestCase):
    def test_generation_schema_constrains_requirement_references(self):
        p = synthetic_project()
        schema = generation_contract('capabilities',p)
        self.assertEqual({'enum':['BR-001']},schema['properties']['mappings']['items']['properties']['requirement_ids']['items'])
    def test_ids_provenance_history_and_approval(self):
        p = synthetic_project(); old = p.outputs['requirements']
        data = {'requirements':[{'id':'BR-001','text':'Updated flow requirement','rationale':'Engineer corrected scope','source_ids':['PROBLEM-001']}]}
        payload = contract_payload(p,'requirements',data)
        payload['generation_config'] = {'mode':'local','model':'test-model','attempt':'attempt-1'}
        p.publish('requirements',payload,'local / test-model',ai=True)
        out = p.outputs['requirements']
        self.assertEqual(old.artifact_id,out.artifact_id)
        self.assertEqual('test-model',out.model)
        self.assertEqual('AI',out.generated_by)
        self.assertEqual('semantically_valid',out.metadata['validation_status'])
        self.assertEqual('attempt-1',out.metadata['generation_attempt'])
        self.assertEqual(old.payload,out.history[-1]['payload'])
        self.assertEqual(Status.NEEDS_REVIEW,p.status('requirements'))
        self.assertFalse(p.can_run('capabilities'))
        self.assertIn('approve',p.prerequisites('capabilities')[0]['message'])
        p.approve('requirements'); self.assertTrue(p.can_run('capabilities'))
        for i in range(5): p.publish('requirements',payload,'User edit',edited=True)
        self.assertEqual(6,len(p.outputs['requirements'].history))
        self.assertEqual('USER',p.audit[-1]['source'])

    def test_trace_ids_and_canonical_reference_round_trip(self):
        p = synthetic_project()
        trace = p.outputs['capabilities'].metadata['trace_records'][0]
        self.assertEqual('CAP-DS.ST',trace['id']); self.assertEqual(['BR-001'],trace['source_ids'])
        self.assertEqual(p.outputs['requirements'].payload,p.outputs['requirements'].content)
        restored = Project.from_dict(p.to_dict())
        self.assertEqual(p.current_artifact_refs,restored.current_artifact_refs)
        self.assertEqual(p.to_dict(),restored.to_dict())

    def test_semantics_reject_unknown_ids_empty_requirements_and_wrong_types(self):
        p = synthetic_project()
        for rows in ([],[{'id':'BR-001','text':'x','rationale':'x','source_ids':['invented-source']}],
                     [{'id':'BR-001','text':3,'rationale':'x','source_ids':[]}]):
            with self.assertRaises(ValueError): validate_dtc('requirements',{'requirements':rows},p)
        row = dict(p.outputs['capabilities'].payload['mappings'][0]); row['capability_id'] = 'FAKE.XX'
        with self.assertRaises(ValueError): validate_dtc('capabilities',{'mappings':[row]},p)
        row['capability_id'] = 'DS.ST'; row['requirement_ids'] = ['BR-999']
        with self.assertRaises(ValueError): validate_dtc('capabilities',{'mappings':[row]},p)
        with self.assertRaises(ValueError): validate_result('fours',{'recommended_4s_level':'S9','reason':'x','interpretation_table':[{}]})

    def test_missing_preflight_never_calls_provider(self):
        with tempfile.TemporaryDirectory() as tmp, patch('dtafai.core.services.resolve_model_for_hardware') as resolve:
            with self.assertRaises(ValueError): StageService(tmp).execute(Project(),'fourr')
            resolve.assert_not_called()

    def test_uncertainty_remains_visible_and_requires_review(self):
        p = synthetic_project(); row = dict(p.outputs['capabilities'].payload['mappings'][0])
        row.update(confidence='unknown',evidence=[],requirement_ids=[])
        p.publish('capabilities',contract_payload(p,'capabilities',{'mappings':[row]}),'AI',ai=True)
        self.assertTrue(p.outputs['capabilities'].metadata['review_warnings'])
        self.assertFalse(p.can_run('feasibility'))
        p.approve('capabilities'); self.assertTrue(p.can_run('feasibility'))
        self.assertEqual('unknown',p.outputs['capabilities'].payload['mappings'][0]['confidence'])

    def test_major_framework_aggregation_and_refresh_order(self):
        p = synthetic_project()
        self.assertEqual(8,len(FRAMEWORKS)); self.assertEqual(Status.NEEDS_REVIEW,framework_status(p,'dtc'))
        p.outputs['analysis'].running = True
        self.assertEqual(Status.RUNNING,framework_status(p,'dtc'))
        p.outputs['analysis'].running = False
        p.publish('requirements',p.outputs['requirements'].payload,'User edit',edited=True)
        self.assertEqual(Status.STALE,framework_status(p,'dtc'))
        plan = p.refresh_plan('requirements')
        self.assertLess(plan.index('fourr'),plan.index('fours')); self.assertEqual('guide',plan[-1])

    def test_constraints_preserve_previous_guide(self):
        p = synthetic_project(); p.publish('guide',{'text':'Existing guide'},'fixture')
        p.set_constraints({'budget':'Teaching laboratory budget'})
        self.assertEqual(Status.STALE,p.status('guide'))
        self.assertEqual('Existing guide',p.outputs['guide'].payload['text'])
        self.assertEqual('constraints_edited',p.audit[-1]['event'])

if __name__ == '__main__': unittest.main()
