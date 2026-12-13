"""Verify the shipped archive and record exact release checksums."""
from pathlib import Path
import hashlib,json,zipfile
import pefile
root = Path(__file__).resolve().parents[1]
exe = root/'dist/DTAFAI/DTAFAI.exe'; archive = root/'dist/DTAFAI-2.1.1-win64.zip'
if pefile.PE(str(exe)).OPTIONAL_HEADER.Subsystem != 2:
    raise SystemExit('The production executable must use the Windows GUI subsystem.')
with zipfile.ZipFile(archive) as z:
    bad = z.testzip()
    if bad: raise SystemExit('Archive integrity error: '+bad)
    if any(n.endswith(('desktop_demo.json','.dtaf.json','.env','icuuc.dll')) for n in z.namelist()):
        raise SystemExit('Forbidden content in portable archive.')
    count = len(z.namelist())
result = {'version':'2.1.1','subsystem':'Windows GUI','zip_files':count,'zip_bytes':archive.stat().st_size,
          'zip_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'exe_sha256':hashlib.sha256(exe.read_bytes()).hexdigest()}
out = root/'build/release-verification'; out.mkdir(exist_ok=True,parents=True)
(out/'distribution.json').write_text(json.dumps(result,indent=2),encoding='utf8')
archive.with_suffix('.zip.sha256').write_text(result['zip_sha256']+'  '+archive.name+'\n',encoding='ascii')
print(json.dumps(result,indent=2))
