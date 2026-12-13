"""Windowed release entry; the user never needs a Python installation."""
import sys
from dtafai.ui.app import main

if __name__ == '__main__':
    try:
        code = main(sys.argv[1:])
    except Exception:
        import os,traceback,ctypes
        from pathlib import Path
        logs = Path(os.environ['LOCALAPPDATA'])/'DTAFAI'/'DTAFAI'
        logs.mkdir(parents=True,exist_ok=True)
        (logs/'startup.log').write_text(traceback.format_exc(),encoding='utf8')
        ctypes.windll.user32.MessageBoxW(None,'DTAFAI could not start. Extract the complete distribution and keep _internal beside DTAFAI.exe. Diagnostics: '+str(logs/'startup.log'),'DTAFAI startup',0x10)
        code = 1
    raise SystemExit(code)
