from importlib.metadata import version
from pathlib import Path
root = Path(__file__).resolve().parents[1]
for line in (root/'packaging/requirements-windows.lock').read_text().splitlines():
    if line and not line.startswith('#'):
        package,expected = line.split('==')
        if version(package) != expected: raise SystemExit('Build lock mismatch: '+package)
print('Exact build dependency versions verified.')
