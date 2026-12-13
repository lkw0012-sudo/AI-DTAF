"""Opt-in 4R local-model check using only fictional evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dtafai.llm.providers import STRICT_ARTIFACT_SCHEMAS
from dtafai.pipeline.fourr_assessment import fourr_generate_level_scores_with_ollama, fourr_validate_evaluation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', default='qwen2.5:7b')
    args = parser.parse_args()
    outdir = ROOT / 'build' / ('fourr-live-' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S'))
    outdir.mkdir(parents=True)
    kb = json.loads((ROOT / 'dtafai/data/4R_AI_Assessment_Knowledge_Base.json').read_text(encoding='utf8'))
    evidence = (
        'Fictional laboratory pump planning case. Purpose: monitor pump temperature and flow. '
        'Scope: one pump, inlet and outlet temperature sensors, and a flow sensor. '
        'Plan to sample temperature and flow once per second and store timestamped readings. '
        'Feasible capabilities: DS.AI Data Acquisition and Ingestion, UX.BV Basic Visualization. '
        'No implementation, model validation, prediction objectives, control interface, autonomy '
        'policy, learning history, or safety/override plan has been supplied. '
        'Assess supplied planning evidence only; do not invent implementation evidence.'
    )
    token = STRICT_ARTIFACT_SCHEMAS.set(True)
    try:
        raw = fourr_generate_level_scores_with_ollama(
            base_url='http://localhost:11434/v1', model=args.model, timeout=240, retries=1,
            kb=kb, evidence_bundle=evidence, raw_outdir=outdir,
        )
        evaluated = fourr_validate_evaluation(kb, raw)
    finally:
        STRICT_ARTIFACT_SCHEMAS.reset(token)
    result = {'model': args.model, 'synthetic_evidence_only': True, 'validated': True,
              'criteria_counts': {lid: len(level['gate_scores']) for lid, level in evaluated['levels'].items()},
              'raw_attempts': len(list(outdir.glob('raw_*_response.txt')))}
    (outdir / 'evaluated.json').write_text(json.dumps(evaluated, indent=2), encoding='utf8')
    (outdir / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf8')
    print(json.dumps({'directory': str(outdir), **result}, indent=2))


if __name__ == '__main__':
    main()
