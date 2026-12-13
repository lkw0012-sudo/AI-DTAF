"""Verify runtime resources and explicit data allowlist before distribution."""
from pathlib import Path
import hashlib,json,sys
root = Path(sys.argv[1]).resolve()
required = ['DTAFAI.exe','_internal/python312.dll','_internal/PySide6/plugins/platforms/qwindows.dll',
            '_internal/PySide6/QtWebEngineProcess.exe','_internal/dtafai/data/DTAFAI.ico',
            '_internal/dtafai/data/cpt.md','_internal/dtafai/data/DTV_Framework_Knowledge_Base.json']
for name in required:
    if not (root/name).is_file(): raise SystemExit('Missing bundled resource: '+name)
for path in root.rglob('*'):
    if path.is_file() and path.name.lower() == 'icuuc.dll':
        raise SystemExit('Unexpected bundled ICU DLL; Qt must use the Windows ICU API.')
    if path.is_file() and (path.name in {'desktop_demo.json','.env'} or path.name.endswith('.dtaf.json') or any(p in {'EXAMPLE','tests','examples','.git','.codex'} for p in path.relative_to(root).parts)):
        raise SystemExit('Forbidden release content: '+str(path))
manifest = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file() and p.name != 'manifest.sha256.json'}
(root/'manifest.sha256.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
print(f'Verified {len(manifest)} release files; runtime, Qt and application resources present.')
