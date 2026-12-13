"""4R response regressions exercised through the real structured-output client."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

from dtafai.llm.providers import STRICT_ARTIFACT_SCHEMAS, ACTIVE_PROVIDER
from dtafai.models.llm_schemas import FOURR_LEVEL_SCORE_SCHEMA
from dtafai.pipeline.fourr_assessment import (
    fourr_generate_level_scores_with_ollama, fourr_level_score_contract, fourr_validate_evaluation,
)
from dtafai.pipeline.fourr_evidence import fourr_postprocess_evaluated

ROOT = Path(__file__).resolve().parents[1]


class FourRGenerationTests(unittest.TestCase):
    def setUp(self):
        self.kb = json.loads((ROOT / 'dtafai/data/4R_AI_Assessment_Knowledge_Base.json').read_text(encoding='utf8'))
        self.valid = {'planning_summary': 'Synthetic planning assessment', 'risks_or_notes': [], 'levels': {}}
        for level in self.kb['levels']:
            lid = level['id']
            self.valid['levels'][lid] = {
                'summary': 'Synthetic evidence only', 'supporting_capabilities': [], 'action_items_tailored': [],
                'gate_scores': [
                    {'criterion_id': f'{lid}-G{i:02}', 'score': 0,
                     'evidence': '', 'rationale': f'No evidence supplied for criterion {i}.'}
                    for i, _ in enumerate(level['minimum_gate_criteria'], 1)
                ],
            }
        token = STRICT_ARTIFACT_SCHEMAS.set(True)
        self.addCleanup(STRICT_ARTIFACT_SCHEMAS.reset, token)

    def generate(self, outdir=None):
        return fourr_generate_level_scores_with_ollama(
            base_url='http://localhost:11434/v1', model='test', timeout=10, retries=1,
            kb=self.kb, evidence_bundle='SYNTHETIC ORIGINAL EVIDENCE', raw_outdir=outdir,
        )

    def test_incomplete_r4_is_repaired_with_original_evidence_and_raw_attempts(self):
        incomplete = deepcopy(self.valid)
        incomplete['levels']['R4']['gate_scores'].pop(2)
        with tempfile.TemporaryDirectory() as tmp, patch(
            'dtafai.llm.client.ollama_native_chat', side_effect=[json.dumps(incomplete), json.dumps(self.valid)]
        ) as model:
            result = self.generate(Path(tmp))
            self.assertEqual(self.valid, result)
            self.assertEqual(2, model.call_count)
            repair = model.call_args.kwargs['messages']
            self.assertIn('SYNTHETIC ORIGINAL EVIDENCE', repair[1]['content'])
            self.assertIn('R4-G06', repair[2]['content'])
            self.assertIn('failed validation', repair[-1]['content'])
            raw = Path(tmp) / 'raw_4r_level_scores_response.txt'
            self.assertEqual(incomplete, json.loads(raw.read_text()))
            self.assertTrue((Path(tmp) / 'raw_4r_level_scores_repair_1_response.txt').exists())
            self.assertTrue((Path(tmp) / 'raw_4r_level_scores_validation_error.txt').exists())

    def test_identity_preserves_scores_when_response_is_reordered(self):
        data = deepcopy(self.valid)
        gates = data['levels']['R4']['gate_scores']
        gates[1].update(score=2, evidence='Explicit autonomy boundary', rationale='Operator approval and override boundaries are defined.')
        gates.reverse()
        evaluated = fourr_validate_evaluation(self.kb, data)
        normalized = fourr_postprocess_evaluated(evaluated, 'Manufacturing', 'Pump monitoring')['levels']['R4']['gate_scores']
        self.assertEqual('R4-G02', normalized[1]['criterion_id'])
        self.assertEqual(2, normalized[1]['score'])
        self.assertEqual('Explicit autonomy boundary', normalized[1]['evidence'])
        self.assertEqual(self.kb['levels'][3]['minimum_gate_criteria'][1], normalized[1]['criterion'])

    def test_duplicate_ids_trigger_semantic_repair_even_with_correct_count(self):
        duplicate = deepcopy(self.valid)
        duplicate['levels']['R4']['gate_scores'][2]['criterion_id'] = 'R4-G02'
        with patch('dtafai.llm.client.ollama_native_chat', side_effect=[json.dumps(duplicate), json.dumps(self.valid)]) as model:
            self.assertEqual(self.valid, self.generate())
            self.assertEqual(2, model.call_count)
            self.assertIn('exactly once', model.call_args.kwargs['messages'][-1]['content'])

    def test_exhausted_repairs_do_not_publish_or_fill_missing_scores(self):
        incomplete = deepcopy(self.valid)
        incomplete['levels']['R4']['gate_scores'].pop()
        with patch('dtafai.llm.client.ollama_native_chat', return_value=json.dumps(incomplete)) as model:
            with self.assertRaisesRegex(ValueError, 'No new assessment was published'):
                self.generate()
            self.assertEqual(3, model.call_count)
            self.assertEqual(5, len(incomplete['levels']['R4']['gate_scores']))

    def test_malformed_json_and_invalid_scores_recover(self):
        invalid = deepcopy(self.valid)
        invalid['levels']['R1']['gate_scores'][0]['score'] = True
        with patch('dtafai.llm.client.ollama_native_chat', side_effect=['{"levels":', json.dumps(invalid), json.dumps(self.valid)]) as model:
            self.assertEqual(self.valid, self.generate())
            self.assertEqual(3, model.call_count)

    def test_cloud_path_uses_same_validation_and_repair(self):
        class Provider:
            def __init__(self, responses):
                self.responses = iter(responses)
            def complete(self, **kwargs):
                return next(self.responses)
        bad = deepcopy(self.valid)
        bad['levels']['R4']['gate_scores'][0]['criterion_id'] = 'R3-G01'
        token = ACTIVE_PROVIDER.set(Provider([json.dumps(bad), json.dumps(self.valid)]))
        try:
            self.assertEqual(self.valid, self.generate())
        finally:
            ACTIVE_PROVIDER.reset(token)

    def test_contract_follows_kb_without_mutating_shared_legacy_schema(self):
        original = deepcopy(FOURR_LEVEL_SCORE_SCHEMA)
        self.kb['levels'][3]['minimum_gate_criteria'].append('Additional criterion')
        schema, criteria = fourr_level_score_contract(self.kb)
        Draft202012Validator.check_schema(schema)
        gates = schema['properties']['levels']['properties']['R4']['properties']['gate_scores']
        self.assertEqual(7, gates['minItems'])
        self.assertEqual(7, gates['maxItems'])
        self.assertEqual('Additional criterion', criteria['R4']['R4-G07'])
        self.assertEqual(original, FOURR_LEVEL_SCORE_SCHEMA)

    def test_existing_positional_assessments_remain_readable(self):
        positional = deepcopy(self.valid)
        for level in positional['levels'].values():
            for gate in level['gate_scores']:
                del gate['criterion_id']
        result = fourr_validate_evaluation(self.kb, positional)
        self.assertEqual(6, len(result['levels']['R4']['gate_scores']))


if __name__ == '__main__':
    unittest.main()
