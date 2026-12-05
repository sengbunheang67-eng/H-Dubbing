"""
H Dubbing - Entry Point
"""
import utils.no_console  # noqa: F401  (first: no terminal windows for ffmpeg/Demucs/... under pythonw)
import sys
import ctypes
import faulthandler
import traceback
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from ui.main_window import MainWindow
from config.settings import get_app_icon, WORKSPACE_DIR
from utils.logger import setup_logger

logger = setup_logger("H_Main")


def _install_crash_guards():
    log_dir = WORKSPACE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    crash_file = open(log_dir / "crash.log", "a", encoding="utf-8")
    try:
        faulthandler.enable(file=crash_file, all_threads=True)
    except Exception:
        pass

    def _excepthook(exc_type, exc_value, exc_tb):
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.error(f"Unhandled exception:\n{msg}")
        try:
            crash_file.write(f"\n--- Unhandled Python Exception ---\n{msg}\n")
            crash_file.flush()
        except Exception:
            pass

    sys.excepthook = _excepthook


def main():
    _install_crash_guards()
    # Set Windows Taskbar AppUserModelID to ensure standalone taskbar icon
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("h.dubbing.studio.app.v1")
    except Exception:
        pass

    logger.info("Starting H Dubbing...")

    # Clean temp folders left by failed / cancelled / crashed runs (background, non-blocking)
    try:
        import threading
        from core.batch_manager import purge_stale_temp_dirs
        threading.Thread(target=purge_stale_temp_dirs, kwargs={"max_age_hours": 24}, daemon=True).start()
    except Exception as e:
        logger.warning(f"Temp purge not started: {e}")
    app = QApplication(sys.argv)
    app.setApplicationName("H Dubbing")
    
    # Set application-wide icon
    icon = get_app_icon()
    if icon:
        app.setWindowIcon(icon)

    window = MainWindow()
    if icon:
        window.setWindowIcon(icon)
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
