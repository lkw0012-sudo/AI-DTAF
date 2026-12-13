"""Build the existing DTAF.zip distribution from the single maintained package."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    paths = [root / name for name in ('DTAFAI.py', 'DTAF.py', 'pyproject.toml', 'README.md', 'DTAF_AI_Guideline.pdf')]
    for directory in ('dtafai', 'examples', 'tests', 'docs', 'scripts', 'packaging', 'EXAMPLE'):
        paths.extend(p for p in (root / directory).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    temporary = root / 'DTAF.zip.new'
    with ZipFile(temporary, 'w', ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            archive.write(path, path.relative_to(root).as_posix())
    temporary.replace(root / 'DTAF.zip')
    print(f'Built {root / "DTAF.zip"} from {len(paths)} files')


if __name__ == '__main__':
    main()
