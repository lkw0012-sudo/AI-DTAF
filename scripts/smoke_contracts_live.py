"""Opt-in local generation check with fictional data, no assumed human approval."""
from pathlib import Path
import sys,json,argparse
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from dtafai.core.demo import synthetic_project
from dtafai.core.services import StageService
from dtafai.llm.providers import ProviderConfig
p = synthetic_project(); p.demo = False; p.provider = ProviderConfig(model='qwen2.5:7b')
parser = argparse.ArgumentParser(); parser.add_argument('--stage',choices=['requirements','capabilities'],default='requirements')
stage = parser.parse_args().stage
payload = StageService(ROOT/'tmp/gui/live-contracts').execute(p,stage)
p.publish(stage,payload,'Local live verification',ai=True)
from dtafai.core.project import save_project
save_project(p,ROOT/f'tmp/gui/live-contracts-{stage}.dtaf.json')
print(json.dumps({'stage':stage,'records':len(payload['requirements' if stage == 'requirements' else 'mappings']),'validation':payload['validation_status'],'model':payload['generation_config'],'status':p.status(stage).value,'dependent_execution_blocked':not p.can_run('capabilities' if stage == 'requirements' else 'feasibility')},indent=2))
