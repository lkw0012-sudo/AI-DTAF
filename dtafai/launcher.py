"""GUI by default; existing command-line flags still select the legacy CLI."""
import sys


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--cli" in args or (args and not any(a in {"--gui", "--demo", "--project"} for a in args)):
        from dtafai.cli import main as cli_main
        return cli_main([a for a in args if a != "--cli"])
    try:
        from dtafai.ui.app import main as gui_main
        return gui_main(args)
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            print('Desktop dependencies are missing. Run: python -m pip install -e ".[desktop]"\nCLI remains available with --cli.', file=sys.stderr)
            return 2
        raise
