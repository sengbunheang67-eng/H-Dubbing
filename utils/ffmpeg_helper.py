"""
FFmpeg discovery and wrapper utilities
"""
import os
import shutil
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

def get_ffmpeg_path() -> str:
    """
    Locates ffmpeg executable:
    1. Checks project root folder (./ffmpeg.exe)
    2. Checks system PATH
    """
    project_root = Path(__file__).resolve().parent.parent
    local_ffmpeg = project_root / "ffmpeg.exe"
    if local_ffmpeg.is_file():
        return str(local_ffmpeg)

    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    logger.warning("ffmpeg executable not found in project or system PATH.")
    return "ffmpeg"
