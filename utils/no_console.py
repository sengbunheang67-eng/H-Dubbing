"""
Hide console windows of child processes on Windows.

The installed app runs under pythonw.exe (no console). Then every console program it starts
(ffmpeg, Demucs, Whisper's own ffmpeg call, nvidia-smi, the voice-print process, ...) gets a NEW
console window: black terminal windows popping up, sometimes full screen, during every render.

Importing this module once, before anything else starts processes, makes every subprocess.Popen
(and so subprocess.run / check_output, also inside libraries) use CREATE_NO_WINDOW, unless the
caller explicitly asked for its own console or a detached process (the updater does).
"""
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000
_KEEP = 0x00000008 | 0x00000010  # DETACHED_PROCESS | CREATE_NEW_CONSOLE: caller wants its own console
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
_PRIORITY_MASK = 0x20 | 0x40 | 0x80 | 0x100 | 0x4000 | 0x8000  # any explicit priority class

if sys.platform == "win32" and not getattr(subprocess.Popen, "_h_no_console", False):
    _orig_init = subprocess.Popen.__init__

    def _init(self, *args, **kwargs):
        flags = kwargs.get("creationflags", 0) or 0
        if not flags & _KEEP:
            flags |= CREATE_NO_WINDOW
        if not flags & _PRIORITY_MASK:
            # ffmpeg / Demucs / voice-prints yield to what the user is doing: the PC stays responsive
            flags |= BELOW_NORMAL_PRIORITY_CLASS
        kwargs["creationflags"] = flags
        # Text mode used the Windows code page (cp1252 on many PCs). FFmpeg prints UTF-8 file names and
        # titles, so reading failed in a background thread and result.stderr became None
        # ("'NoneType' object has no attribute 'splitlines'"). Always read UTF-8 and never fail on a byte.
        if (kwargs.get("text") or kwargs.get("universal_newlines")) and not kwargs.get("encoding"):
            kwargs["encoding"] = "utf-8"
            kwargs.setdefault("errors", "replace")
        _orig_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _init
    subprocess.Popen._h_no_console = True


def console_python() -> str:
    """python.exe (not pythonw.exe) for child Python processes: with CREATE_NO_WINDOW it gets a hidden
    console that its own children (ffmpeg ...) share, so they cannot pop up windows either."""
    exe = sys.executable or "python"
    if exe.lower().endswith("pythonw.exe"):
        cand = exe[:-len("pythonw.exe")] + "python.exe"
        try:
            import os
            if os.path.exists(cand):
                return cand
        except Exception:
            pass
    return exe
