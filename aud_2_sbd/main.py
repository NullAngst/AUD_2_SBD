"""Start AUD_2_SBD. An optional argument opens a project folder."""
import multiprocessing
import sys
from pathlib import Path


def main():
    multiprocessing.freeze_support()
    # chunk workers must not inherit the Qt event loop through fork
    multiprocessing.set_start_method("spawn", force=True)
    from PyQt6.QtWidgets import QApplication

    from aud_2_sbd import constants
    from aud_2_sbd.ui.main_window import MainWindow
    app = QApplication(sys.argv)
    app.setApplicationName(constants.APP_NAME)
    app.setDesktopFileName("aud_2_sbd")
    window = MainWindow(app)
    window.show()
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir():
        window._open(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
