"""The Fusion desktop entry point."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from fusion import __version__
from fusion.core.runtime import configure_native_libraries
from fusion.core.settings import data_dir

log = logging.getLogger(__name__)


def configure_logging() -> None:
    try:
        directory = data_dir()
        directory.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = RotatingFileHandler(
            directory / "fusion.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
    except OSError:
        handler = logging.StreamHandler()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=[handler],
    )


def main() -> int:
    configure_logging()
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Fusion.MediaPlayer")
    elif (
        sys.platform == "linux" and os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY")
    ):
        # libmpv's foreign window embedding uses X11 on Linux.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    QCoreApplication.setApplicationName("Fusion")
    QCoreApplication.setOrganizationName("Fusion")
    QCoreApplication.setApplicationVersion(__version__)
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("Fusion")
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "assets", "fusion.ico")))
    configure_native_libraries()

    try:
        from fusion.core.database import LibraryDatabase
        from fusion.core.playback import Playback
        from fusion.core.settings import Settings
        from fusion.ui.main_window import MainWindow

        settings = Settings()
        database = LibraryDatabase(data_dir() / "library.sqlite3")
        engine = Playback()
        try:
            window = MainWindow(database, settings, engine)
        except Exception:
            engine.close()
            raise
    except Exception:
        log.exception("Fusion initialization failed")
        QMessageBox.critical(
            None,
            "Fusion couldn’t start",
            "Fusion couldn’t initialize its library or media engine. "
            "Check the installation and your Fusion data folder, then try again.\n\n"
            f"Log folder: {data_dir()}",
        )
        return 1

    window.show()
    return app.exec()
