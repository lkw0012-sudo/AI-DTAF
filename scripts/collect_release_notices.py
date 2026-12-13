"""Retain installed distribution notices and source locations in portable releases."""
from importlib.metadata import distribution
from pathlib import Path
import shutil,sys
root = Path(__file__).resolve().parents[1]
target = Path(sys.argv[1]); notices = target/'licenses'; notices.mkdir(exist_ok=True)
packages = ['PySide6','PySide6_Essentials','PySide6_Addons','shiboken6','openpyxl','et_xmlfile','jsonschema','jsonschema-specifications','attrs','referencing','rpds-py','typing_extensions','pyinstaller']
for package in packages:
    dist = distribution(package); folder = notices/package; folder.mkdir(exist_ok=True)
    (folder/'METADATA.txt').write_text(dist.read_text('METADATA') or '',encoding='utf8')
    for relative in dist.files or []:
        path = dist.locate_file(relative)
        if path.is_file() and any(marker in path.name.lower() for marker in ['license','copying','notice']):
            shutil.copyfile(path,folder/path.name)
license_root = root/'packaging/licenses'
if license_root.exists(): shutil.copytree(license_root,notices/'Qt',dirs_exist_ok=True)
shutil.copyfile(Path(sys.base_prefix)/'LICENSE.txt',notices/'Python-LICENSE.txt')
(target/'THIRD_PARTY.txt').write_text('DTAFAI uses unmodified CPython 3.12.14, PySide6/Qt 6.11.2, OpenPyXL and JSON Schema libraries.\nDistribution metadata and supplied notices are in licenses/.\nQt/PySide sources: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/\nQt sources: https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/\nQt WebEngine/Chromium attributions: https://doc.qt.io/qt-6/qtwebengine-licensing.html\nQt libraries are dynamically linked in _internal/PySide6 and can be replaced with compatible modified builds.\nThe PyInstaller bootloader is distributed under its bundled license and exception.\n',encoding='utf8')
