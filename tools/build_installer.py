"""
Builds the H Dubbing Setup.exe with Inno Setup.

    python tools/build_installer.py

1. Stages the app (same file rules as make_release.py, but WITH ffmpeg.exe) into build/installer_stage
2. Adds an embedded Python 3.11 (python.org "embeddable package") + get-pip.py (cached in build/cache)
3. Runs ISCC on installer/H_Dubbing.iss  ->  dist/H-Dubbing-Setup-v<version>.exe

User data (.env with API keys, presets, workspace, logs) is never packaged.
"""
import hashlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from config.version import APP_VERSION  # noqa: E402
from make_release import wanted  # noqa: E402

PY_VERSION = "3.11.9"
PY_EMBED_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"

import os
import tempfile
# Stage OUTSIDE the project: the project lives in OneDrive, which locks freshly written folders
# and made deleting the previous stage fail ("Access is denied").
BUILD = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "H-Dubbing-build"
STAGE = BUILD / "installer_stage"
CACHE = BUILD / "cache"
DIST = ROOT / "dist"
ISS = ROOT / "installer" / "H_Dubbing.iss"

ISCC_CANDIDATES = [
    Path.home() / "AppData/Local/Programs/Inno Setup 6/ISCC.exe",
    Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe"),
    Path("C:/Program Files/Inno Setup 6/ISCC.exe"),
]


def download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(dest)
    return dest


def stage_app():
    if STAGE.exists():
        shutil.rmtree(STAGE, ignore_errors=True)
        if STAGE.exists():
            raise SystemExit(f"Could not clear {STAGE} - close any window using it and retry")
    STAGE.mkdir(parents=True)
    count = 0
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(("build/", "installer/H_Dubbing.iss")) or not wanted(rel, with_ffmpeg=True):
            continue
        dst = STAGE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
        count += 1
    if not (STAGE / "ffmpeg.exe").exists():
        raise SystemExit("ffmpeg.exe is missing in the project folder")
    print(f"  {count} app files staged")


def stage_python():
    z = download(PY_EMBED_URL, CACHE / f"python-{PY_VERSION}-embed-amd64.zip")
    with zipfile.ZipFile(z) as zf:
        zf.extractall(STAGE / "python")
    gp = download(GET_PIP_URL, CACHE / "get-pip.py")
    shutil.copy2(gp, STAGE / "installer" / "get-pip.py")
    print(f"  embedded Python {PY_VERSION} + get-pip.py staged")


def main():
    iscc = next((p for p in ISCC_CANDIDATES if p.exists()), None)
    if not iscc:
        raise SystemExit("Inno Setup 6 not found. Install it: winget install JRSoftware.InnoSetup")
    print(f"H Dubbing v{APP_VERSION} - building Setup")
    stage_app()
    stage_python()
    DIST.mkdir(exist_ok=True)
    cmd = [str(iscc), f"/DMyAppVersion={APP_VERSION}", f"/DStageDir={STAGE}", f"/DOutputDir={DIST}", str(ISS)]
    print("  compiling with Inno Setup ...")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-2000:])
        raise SystemExit("ISCC failed")
    out = DIST / f"H-Dubbing-Setup-v{APP_VERSION}.exe"
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"\n✅ {out}  ({out.stat().st_size / 1048576:.1f} MB)")
    print(f"   SHA-256: {digest}")


if __name__ == "__main__":
    main()
