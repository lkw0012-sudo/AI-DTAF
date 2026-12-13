# Application data uses an explicit allowlist. Never collect the repository tree.
from pathlib import Path
import os
from PyInstaller.utils.hooks import collect_submodules
root = Path(SPECPATH).parent
diagnostic = os.environ.get('DTAFAI_DIAGNOSTIC_BUILD') == '1'
resources = ['cpt.md','DTCstep0.md','DTCstep1.md','DTCstep2.md',
             'DTCstep3_part1.md','DTCstep3_part2.md','4R_AI_Assessment_Knowledge_Base.json',
             '4S_Framework_Knowledge_Base.json','DTV_Framework_Knowledge_Base.json',
             'dema_evidence_rules.json','DTAFAI.ico']
datas = [(str(root/'dtafai'/'data'/name),'dtafai/data') for name in resources]
a = Analysis([str(root/'packaging'/'entrypoint.py')],pathex=[str(root)],datas=datas,
             hiddenimports=collect_submodules('dtafai'),
             excludes=['tkinter','matplotlib','pandas','numpy','PIL','pypdf','pytest','PyQt5','PyQt6'],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz,a.scripts,[],exclude_binaries=True,name='DTAFAI',debug=False,
          bootloader_ignore_signals=False,strip=False,upx=False,console=diagnostic,
          icon=str(root/'dtafai/data/DTAFAI.ico'),version=str(root/'packaging/version_info.txt'))
coll = COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='DTAFAI')
