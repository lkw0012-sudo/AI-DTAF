"""Checklist regression and full pipelines with recorded local-model responses."""
from __future__ import annotations

import ast
import importlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from dtafai.cli import main
from dtafai.config import DATA_DIR, FEASIBILITY_RESULT, FEASIBILITY_SUMMARY, OLLAMA_RUNTIME_OPTIONS, set_runtime_options
from dtafai.feasibility.checklist import ChecklistFeasibilityAssessment
from dtafai.feasibility.gates import dtaf_fallback_gates, dtaf_score
from dtafai.feasibility.inputs import load_dtaf_4r_inputs
from dtafai.feasibility.service import run_feasibility
from dtafai.models.capabilities import CAP_NAME
from dtafai.pipeline.dtc import parse_priorities_from_text
from dtafai.pipeline.fourr_assessment import build_4r_evidence_bundle
from dtafai.reporting.feasibility import write_assessment

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'EXAMPLE/EXAMPLE OUTPUTS'


class RegressionTests(unittest.TestCase):
    def test_every_existing_fallback_gate_and_score_matches_baseline(self):
        baseline = json.loads((ROOT / 'tests/fixtures/checklist_baseline.json').read_text(encoding='utf-8'))
        self.assertEqual(set(CAP_NAME), set(baseline))
        for cid, expected in baseline.items():
            with self.subTest(cid=cid):
                cap = dtaf_fallback_gates(cid, 'E')
                self.assertEqual(expected['gate'], cap)
                self.assertEqual(expected['scores'], [dtaf_score(cap, []), dtaf_score(cap, list(range(len(cap['prerequisites'])))), dtaf_score(cap, [0])])

    def test_existing_example_priority_parser(self):
        parsed = parse_priorities_from_text((EXAMPLES / 'step2_capability_selector.md').read_text(encoding='utf-8'))
        expected = json.loads((EXAMPLES / 'priorities.json').read_text())
        self.assertEqual(expected, parsed)

    def test_checklist_provider_preserves_pass_block_skip_and_top_k(self):
        with tempfile.TemporaryDirectory() as temp, patch('builtins.input', side_effect=['all', 'none', 'skip']), redirect_stdout(io.StringIO()):
            root = Path(temp)
            path = run_feasibility(method='checklist', dtc_outdir=root, log_path=root / 'log.jsonl', priorities={'DS.ST': 'E', 'DS.TR': 'E', 'MG.DM': 'E'},
                step1='', step2='', step3='', base_url='http://localhost:11434/v1', model='unused', timeout=1, retries=0, keep=1, use_llm=False, extend_to_high=False)
            data = load_dtaf_4r_inputs(path)
            self.assertEqual('checklist', data['assessment_method'])
            self.assertEqual(1, len(data['recommended']))
            states = {r['cap_id']: r for r in data['screen_results']}
            self.assertEqual('Feasible', states['DS.ST']['status'])
            self.assertEqual('Not Feasible', states['DS.TR']['status'])
            self.assertEqual('Insufficient Evidence', states['MG.DM']['status'])
            self.assertIsNone(states['MG.DM']['readiness_score'])
            self.assertTrue((path / 'capability_feasibility_checklist_result.json').exists())

    def test_high_value_extension_still_works(self):
        with tempfile.TemporaryDirectory() as temp, patch('builtins.input', side_effect=['none', 'all']), redirect_stdout(io.StringIO()):
            root = Path(temp)
            path = run_feasibility(method='checklist', dtc_outdir=root, log_path=root / 'log.jsonl', priorities={'DS.ST': 'E', 'DS.TR': 'H'},
                step1='', step2='', step3='', base_url='http://localhost:11434/v1', model='unused', timeout=1, retries=0, keep=1, use_llm=False, extend_to_high=True)
            self.assertEqual('DS.TR', load_dtaf_4r_inputs(path)['recommended'][0]['cap_id'])

    def test_old_assessment_output_is_still_readable(self):
        data = load_dtaf_4r_inputs(EXAMPLES / 'dtaf_addon_20260429_004326')
        self.assertTrue(data['screen_results'])
        self.assertTrue(data['feasible_capabilities'])

    def test_unknown_readiness_is_not_rendered_as_zero(self):
        text = build_4r_evidence_bundle(kb={}, sector='Test', problem_statement='Test', outputs={}, priorities={}, dtaf_summary_text='', extra_evidence='',
            feasible_capabilities=[], screen_results=[{'cap_id': 'DS.ST', 'status': 'Insufficient Evidence', 'feasible_now': None, 'readiness_score': None}], criterion_evidence_index={})
        self.assertIn('readiness=Unknown', text)
        self.assertNotIn('readiness=0.00', text)

    def test_runtime_options_are_immutable_and_scoped(self):
        token = set_runtime_options({'num_thread': 2})
        try:
            with self.assertRaises(TypeError):
                OLLAMA_RUNTIME_OPTIONS.get()['num_thread'] = 100
        finally:
            OLLAMA_RUNTIME_OPTIONS.reset(token)
        self.assertEqual({}, dict(OLLAMA_RUNTIME_OPTIONS.get()))

    def test_package_has_no_circular_imports(self):
        graph = {}
        for p in (ROOT / 'dtafai').rglob('*.py'):
            name = '.'.join(p.relative_to(ROOT).with_suffix('').parts)
            tree = ast.parse(p.read_text(encoding='utf-8'))
            graph[name] = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith('dtafai.')}
        def visit(name, stack):
            self.assertNotIn(name, stack, f'Circular import: {stack} -> {name}')
            for child in graph.get(name, set()):
                visit(child, stack + [name])
        for name in graph:
            visit(name, [])


class PipelineTests(unittest.TestCase):
    def structured_response(self, **kwargs):
        properties = kwargs['format_schema']['properties']
        if 'levels' in properties:
            path = EXAMPLES / 'fourr_assessment_20260429_004422/4r_assessment_raw.json'
        elif 'section4_tailored_4r_action_items' in properties:
            path = EXAMPLES / 'fourr_assessment_20260429_004422/4r_action_items_raw.json'
        elif 'recommended_4s_level' in properties:
            path = EXAMPLES / 'fours_assessment_20260429_004441/4s_assessment_raw.json'
        elif 'domain' in properties:
            path = EXAMPLES / 'dtv_assessment_20260429_004451/dtv_domain_context.json'
        elif 'current_functions' in properties:
            path = EXAMPLES / 'dtv_assessment_20260429_004451/dtv_function_inventory.json'
        else:
            self.fail(f'Unexpected model schema: {list(properties)}')
        self.model_calls.append(path.name)
        return path.read_text(encoding='utf-8')

    def run_pipeline(self, method):
        self.model_calls = []
        with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
            root = Path(temp)
            output = io.StringIO()
            stack.enter_context(redirect_stdout(output))
            stack.enter_context(patch('builtins.input', return_value='all'))
            stack.enter_context(patch('dtafai.orchestrator.resolve_model_for_hardware', return_value={'selected_model': 'recorded-local-model', 'runtime_options': {}}))
            stack.enter_context(patch('dtafai.orchestrator.print_model_selection'))
            dtc = [EXAMPLES / f for f in ('step0_use_case_suitability.md', 'step1_business_requirements.md', 'step2_capability_selector.md', 'step3_part1.md', 'step3_part2.md')]
            stack.enter_context(patch('dtafai.orchestrator.chat_completions', side_effect=[p.read_text(encoding='utf-8') for p in dtc]))
            stack.enter_context(patch('dtafai.llm.client.ollama_native_chat', side_effect=self.structured_response))
            stack.enter_context(patch('dtafai.reporting.html.try_render_html_to_png', return_value=False))
            args = ['--feasibility-method', method, '--sector', 'Manufacturing', '--problem-file', str(ROOT / 'examples/dema/problem.txt'), '--outdir', str(root), '--no-warmup', '--no-dtaf-use-llm']
            if method == 'dema':
                args += ['--dema-file', str(ROOT / 'tests/fixtures/operate_cnc.xlsx'), '--dema-mapping', str(ROOT / 'examples/dema/operate_cnc_mapping.json')]
            result = main(args)
            self.assertEqual(0, result, output.getvalue())
            for filename in ('4r_assessment_result.json', '4s_assessment_result.json', 'dtv_assessment_result.json', FEASIBILITY_RESULT):
                self.assertEqual(1, len(list(root.rglob(filename))), f'{filename}\n{output.getvalue()}')
            self.assertEqual(5, len(self.model_calls), self.model_calls)
            report = (root / 'dtaf_digital_twin_build_guide.html').read_text(encoding='utf-8')
            self.assertIn('Data Element Mapping and Analysis (DEMA)' if method == 'dema' else 'Capability Feasibility Checklist', report)
            self.assertIn('capability_feasibility_result.json', report)
            fourr = json.loads(next(root.rglob('4r_capability_feasibility_inputs.json')).read_text(encoding='utf-8'))
            self.assertEqual(method, fourr['assessment_method'])
            self.assertTrue(fourr['normalized_results'])
            fours = json.loads(next(root.rglob('4s_inputs.json')).read_text(encoding='utf-8'))
            self.assertEqual(method, fours['dtaf_inputs']['assessment_method'])
            if method == 'dema':
                self.assertEqual([], fourr['feasible_capabilities'])
                final_4r = json.loads(next(root.rglob('4r_assessment_result.json')).read_text(encoding='utf-8'))
                self.assertTrue(all(not ids for ids in final_4r['capability_alignment_by_level'].values()))
                self.assertIn('Insufficient Evidence', report)
                self.assertIn('dema_source_records.json', report)
            else:
                self.assertTrue(fourr['feasible_capabilities'])
            self.assertNotIn('assessment failed', output.getvalue())
            self.assertEqual({}, dict(OLLAMA_RUNTIME_OPTIONS.get()))

    def test_checklist_to_normalized_to_4r_4s_dtv_report(self):
        self.run_pipeline('checklist')

    def test_dema_to_normalized_to_4r_4s_dtv_report(self):
        self.run_pipeline('dema')

    def test_all_launchers(self):
        for command in ([str(ROOT / 'DTAFAI.py')], [str(ROOT / 'DTAF.py')], ['-m', 'dtafai']):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, *command, '--help'], capture_output=True, text=True, cwd=ROOT)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn('--feasibility-method', result.stdout)

    def test_bad_dema_fails_before_model_calls(self):
        with patch('dtafai.orchestrator.resolve_model_for_hardware') as model, self.assertLogs(level='ERROR'):
            self.assertEqual(1, main(['--feasibility-method', 'dema', '--dema-file', 'missing.xlsx']))
            model.assert_not_called()

    def test_dema_mapping_option_selects_dema_without_file(self):
        with patch('dtafai.orchestrator.run_workflow') as workflow:
            self.assertEqual(0, main(['--dema-mapping', str(ROOT / 'examples/dema/operate_cnc_mapping.json')]))
        self.assertEqual('dema', workflow.call_args.args[0].feasibility_method)

    def test_dema_method_cannot_be_silently_skipped(self):
        with patch('sys.stderr', new_callable=io.StringIO), self.assertRaises(SystemExit) as caught:
            main(['--feasibility-method', 'dema', '--skip-dtaf'])
        self.assertEqual(2, caught.exception.code)


if __name__ == '__main__':
    unittest.main()
