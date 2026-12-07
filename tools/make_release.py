"""
Builds the update package for a GitHub Release.

    python tools/make_release.py                 # code only (users already have ffmpeg.exe)
    python tools/make_release.py --with-ffmpeg   # also ship ffmpeg.exe (+100 MB)

Creates dist/H-Dubbing-v<version>.zip and a matching .sha256 file (the app verifies it).
User data (.env with API keys, presets, workspace, logs) is never packaged.
"""
import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config.version import APP_VERSION, UPDATE_REPO  # noqa: E402

EXCLUDE_DIRS = {"workspace", "__pycache__", ".git", "venv", ".venv", "dist", "build", "scratch", "tests",
                "tmp_verify_echo", "test_verify_out", ".claude", ".vscode", ".idea"}
EXCLUDE_FILES = {".env", "config/user_presets.json", "config/update_state.json", "ui/styles/current_theme.txt", "config/ui_background.json"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".part"}


def wanted(rel: str, with_ffmpeg: bool) -> bool:
    parts = rel.split("/")
    if any(p in EXCLUDE_DIRS for p in parts[:-1]):
        return False
    if rel in EXCLUDE_FILES or Path(rel).suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    if rel == "ffmpeg.exe" and not with_ffmpeg:
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-ffmpeg", action="store_true")
    a = ap.parse_args()

    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    out = dist / f"H-Dubbing-v{APP_VERSION}.zip"
    files = sorted(p for p in ROOT.rglob("*") if p.is_file())
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in files:
            rel = p.relative_to(ROOT).as_posix()
            if wanted(rel, a.with_ffmpeg):
                z.write(p, f"H-Dubbing/{rel}")
                count += 1
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    sha_file = out.with_name(out.name + ".sha256")
    sha_file.write_text(f"{digest}  {out.name}\n", encoding="utf-8")

    print(f"✅ {out}  ({count} files, {out.stat().st_size / 1048576:.1f} MB)")
    print(f"✅ {sha_file}")
    repo = UPDATE_REPO or "<owner/repo>"
    print("\nបង្ហោះ Release (ជ្រើសមួយ):")
    print(f"  • GitHub website: github.com/{repo}/releases/new → Tag: v{APP_VERSION} → ភ្ជាប់ឯកសារទាំង ២ ខាងលើ")
    print(f'  • gh CLI: gh release create v{APP_VERSION} "{out}" "{sha_file}" -R {repo} '
          f'--title "H Dubbing v{APP_VERSION}" --notes "អ្វីដែលថ្មី..."')


if __name__ == "__main__":
    main()
