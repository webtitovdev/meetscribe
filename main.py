import sys
import os
import logging
from pathlib import Path
from datetime import datetime

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from PySide6.QtCore import Qt


def setup_logging():
    from platform_utils import get_log_dir
    log_dir = get_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"meetscribe_{datetime.now().strftime('%Y%m%d')}.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(str(log_file), encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def get_base_path() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys._MEIPASS)
    return Path(__file__).parent


def load_stylesheet(app: QApplication):
    style_path = get_base_path() / "resources" / "styles.qss"
    if style_path.exists():
        with open(style_path, "r", encoding="utf-8") as f:
            app.setStyleSheet(f.read())


def main():
    setup_logging()
    logger = logging.getLogger("meetscribe")
    logger.info("Starting MeetScribe")

    app = QApplication(sys.argv)
    app.setApplicationName("MeetScribe")
    app.setOrganizationName("MeetScribe")

    load_stylesheet(app)

    # Initialize database
    from storage.database import Database
    db = Database()

    # Check if first run
    if db.get_setting("setup_complete") != "true":
        from ui.setup_wizard import SetupWizard
        wizard = SetupWizard(db)
        result = wizard.exec()
        if result != wizard.DialogCode.Accepted:
            # User cancelled wizard — mark as complete anyway to not show again
            db.set_setting("setup_complete", "true")

    # Show main window
    from ui.main_window import MainWindow
    window = MainWindow(db)
    window.show()

    exit_code = app.exec()
    db.close()
    logger.info("MeetScribe closed")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
