"""
Standalone installer, run from a temp copy AFTER the app has quit (see core/updater.launch_installer).

1. waits for the app process to exit
2. backs up every file the update will overwrite into workspace/update_backups/<old version>/
3. extracts the release zip over the app folder (user data is never touched)
4. if requirements.txt changed, runs `pip install -r requirements.txt`
5. on any error restores the backup; always records the result and restarts the app

Imports only the standard library, so it works even if the update changes the app's own modules.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

# Never overwritten by an update (user settings, keys, working files)
PROTECTED_FILES = {".env", "config/user_presets.json", "config/update_state.json", "ui/styles/current_theme.txt", "config/ui_background.json"}
PROTECTED_DIRS = ("workspace/", ".git/", "venv/", ".venv/", "__pycache__/")


def log(app_dir: Path, msg: str):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    try:
        d = app_dir / "workspace" / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "update.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def wait_for_exit(pid: int, timeout: float = 60.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if os.name == "nt":
                out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                                     creationflags=0x08000000).stdout
                if str(pid) not in out:
                    return
            else:
                os.kill(pid, 0)
        except (OSError, Exception):
            return
        time.sleep(0.5)


def zip_members(z: zipfile.ZipFile):
    """Yields (zip_name, relative_path). Strips a single top folder (GitHub zipballs / release folders)."""
    names = [n for n in z.namelist() if not n.endswith("/")]
    tops = {n.split("/", 1)[0] for n in names}
    strip = len(tops) == 1 and all("/" in n for n in names)
    for n in names:
        rel = n.split("/", 1)[1] if strip else n
        rel = rel.replace("\\", "/")
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            continue  # unsafe path
        yield n, rel


def is_protected(rel: str) -> bool:
    return rel in PROTECTED_FILES or rel.startswith(PROTECTED_DIRS) or "/__pycache__/" in rel


def save_result(app_dir: Path, result: dict):
    f = app_dir / "config" / "update_state.json"
    try:
        st = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        st = {}
    st["last_install"] = result
    try:
        f.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _requirements_file(app_dir: Path) -> Path:
    """Installed (Setup) copies use the pinned lock file; a source checkout uses requirements.txt.
    The unpinned requirements.txt could upgrade libraries the app was never tested with."""
    lock = app_dir / "installer" / "requirements-lock.txt"
    return lock if lock.exists() else app_dir / "requirements.txt"


def _console_python(python: str) -> str:
    """pip needs python.exe; the app itself runs under pythonw.exe."""
    if python.lower().endswith("pythonw.exe"):
        cand = python[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(cand):
            return cand
    return python


def install(app_dir: Path, zip_path: Path, python: str, old_v: str, new_v: str) -> dict:
    backup_dir = app_dir / "workspace" / "update_backups" / f"v{old_v}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    written, created = [], []
    req_file = _requirements_file(app_dir)
    old_req = req_file.read_bytes() if req_file.exists() else b""
    try:
        with zipfile.ZipFile(zip_path) as z:
            for name, rel in zip_members(z):
                if is_protected(rel):
                    continue
                target = app_dir / rel
                if target.exists():
                    b = backup_dir / rel
                    b.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, b)
                    written.append(rel)
                else:
                    created.append(rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name + ".hdub_new")
                with z.open(name) as src, open(tmp, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                for attempt in range(10):  # file may still be locked for a moment on Windows
                    try:
                        os.replace(tmp, target)
                        break
                    except PermissionError:
                        time.sleep(0.5)
                else:
                    raise PermissionError(f"Locked: {rel}")
        log(app_dir, f"Installed v{new_v}: {len(written)} files replaced, {len(created)} new")

        req_file = _requirements_file(app_dir)
        new_req = req_file.read_bytes() if req_file.exists() else b""
        if new_req and new_req != old_req:
            log(app_dir, f"{req_file.name} changed -> pip install -r {req_file.name}")
            r = subprocess.run([_console_python(python), "-m", "pip", "install", "--no-warn-script-location",
                                "-r", str(req_file)],
                               capture_output=True, text=True, cwd=str(app_dir), creationflags=_NO_WINDOW)
            log(app_dir, f"pip exit={r.returncode} {r.stdout[-1500:]} {r.stderr[-1500:]}")
            if r.returncode != 0:
                raise RuntimeError("pip install បរាជ័យ (មើល workspace/logs/update.log)")
        return {"ok": True, "version": new_v, "from": old_v}
    except Exception as e:
        log(app_dir, f"Install failed: {e!r} -> rolling back")
        for rel in written:
            try:
                shutil.copy2(backup_dir / rel, app_dir / rel)
            except Exception as re_err:
                log(app_dir, f"rollback copy failed {rel}: {re_err}")
        for rel in created:
            try:
                (app_dir / rel).unlink(missing_ok=True)
            except Exception:
                pass
        return {"ok": False, "version": new_v, "from": old_v, "error": str(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app-dir", required=True)
    ap.add_argument("--zip", required=True)
    ap.add_argument("--pid", type=int, required=True)
    ap.add_argument("--python", required=True)
    ap.add_argument("--old-version", default="?")
    ap.add_argument("--new-version", default="?")
    ap.add_argument("--no-restart", action="store_true")
    a = ap.parse_args()
    app_dir = Path(a.app_dir)
    log(app_dir, f"Updater started: v{a.old_version} -> v{a.new_version}, waiting for PID {a.pid}")
    wait_for_exit(a.pid)
    time.sleep(0.8)
    result = install(app_dir, Path(a.zip), a.python, a.old_version, a.new_version)
    save_result(app_dir, result)
    if result.get("ok"):
        try:
            Path(a.zip).unlink(missing_ok=True)
        except Exception:
            pass
    if not a.no_restart:
        flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        pyw = Path(a.python).with_name("pythonw.exe")
        exe = str(pyw) if os.name == "nt" and pyw.exists() else a.python
        subprocess.Popen([exe, str(app_dir / "main.py")], cwd=str(app_dir), creationflags=flags, close_fds=True)
    log(app_dir, f"Updater finished: {result}")


if __name__ == "__main__":
    main()
