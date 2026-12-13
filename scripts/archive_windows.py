from pathlib import Path
import zipfile
root = Path(__file__).resolve().parents[1]
with zipfile.ZipFile(root/'dist/DTAFAI-2.1.1-win64.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for p in sorted((root/'dist/DTAFAI').rglob('*')):
        if p.is_file(): z.write(p,p.relative_to(root/'dist'))
print('Portable ZIP created.')
