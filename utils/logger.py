"""
Centralized logger setup

Everything is printed to the console AND kept in workspace/logs/app.log (rotated, max ~3 x 2 MB),
so the reason an episode failed can still be read after the app is closed.
"""
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMATTER = logging.Formatter(
    "[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
_FILE_HANDLER = None


def _file_handler():
    """One shared handler for every logger (several handlers on one file break rotation on Windows)."""
    global _FILE_HANDLER
    if _FILE_HANDLER is None:
        try:
            log_dir = Path(__file__).resolve().parent.parent / "workspace" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            h = RotatingFileHandler(log_dir / "app.log", maxBytes=2 * 1024 * 1024, backupCount=2,
                                    encoding="utf-8", delay=True)
            h.setFormatter(_FORMATTER)
            _FILE_HANDLER = h
        except Exception:
            _FILE_HANDLER = False
    return _FILE_HANDLER or None


def setup_logger(name: str = "H_Dubbing", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(level)
        if sys.stdout is not None:  # pythonw has no console
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(_FORMATTER)
            logger.addHandler(handler)
        fh = _file_handler()
        if fh is not None:
            logger.addHandler(fh)
    return logger
