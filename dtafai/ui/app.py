"""Lazy native application entrypoint; startup performs no model discovery."""
import argparse
import logging
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description="DTAFAI native desktop workspace")
    parser.add_argument("--demo", action="store_true", help="Open clearly labelled sample outputs without calling AI")
    parser.add_argument("--project", type=Path, help="Open a saved assessment")
    parser.add_argument("--gui", action="store_true", help="Launch native desktop mode")
    parser.add_argument("--smoke-test",type=Path,help="Run isolated UI/resource checks and write results to this directory")
    args = parser.parse_args(argv)
    from PySide6.QtCore import QStandardPaths, QTimer
    from PySide6.QtWidgets import QApplication
    from .main_window import MainWindow
    from .theme import theme_manager, ThemeManager
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("DTAFAI")
    app.setOrganizationName("DTAFAI")
    app.setApplicationVersion("2.1.1")
    from PySide6.QtGui import QIcon
    from dtafai.config import DATA_DIR
    app.setWindowIcon(QIcon(str(DATA_DIR/'DTAFAI.ico')))
    app.setStyle("Fusion")
    if args.smoke_test:
        from PySide6.QtCore import QSettings
        args.smoke_test.mkdir(parents=True, exist_ok=True)
        app._dtaf_theme_manager = ThemeManager(app, QSettings(
            str(args.smoke_test.resolve() / "appearance.ini"), QSettings.Format.IniFormat))
    theme_manager()
    data = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    data.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=data / "desktop.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    def exception_handler(kind, value, tb):
        logging.getLogger('dtafai.desktop').error('Unhandled desktop error',exc_info=(kind,value,tb))
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(None,'DTAFAI needs attention','The operation could not be completed. Existing saved files are preserved. Open About → Open log directory for diagnostics.')
    sys.excepthook = exception_handler
    window = MainWindow()
    screen = app.primaryScreen()
    if screen:
        available = screen.availableGeometry()
        window.resize(min(1600, int(available.width() * .94)), min(960, int(available.height() * .94)))
    window.show()
    if args.smoke_test:
        from .release_smoke import run
        QTimer.singleShot(0,lambda:run(app,window,args.smoke_test))
    elif args.project:
        QTimer.singleShot(0, lambda: window.open_path(args.project))
    elif args.demo:
        QTimer.singleShot(0, window.demo)
    return app.exec()
