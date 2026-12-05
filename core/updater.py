"""
Update checker / downloader for GitHub Releases (no Qt here, so it is easy to test).

- check_for_update(): asks the GitHub API for the latest release of UPDATE_REPO
- download(): fetches the release zip with progress + cancel, verifies it (and its .sha256 if published)
- launch_installer(): copies core/update_apply.py to a temp folder and starts it detached; it waits
  for this app to exit, installs the zip (with backup + automatic rollback) and restarts the app.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from config.version import APP_VERSION, UPDATE_REPO

APP_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = APP_DIR / "config" / "update_state.json"
USER_AGENT = "H-Dubbing-Updater"
API_TIMEOUT = 8


def parse_version(v: str) -> tuple:
    nums = re.findall(r"\d+", str(v or "").split("-")[0].split("+")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    a, b = list(parse_version(remote)), list(parse_version(local))
    n = max(len(a), len(b))
    return a + [0] * (n - len(a)) > b + [0] * (n - len(b))


@dataclass
class UpdateInfo:
    version: str
    notes: str
    zip_url: str
    zip_name: str
    size: int = 0
    sha256_url: str = ""
    html_url: str = ""
    published: str = ""
    extra: dict = field(default_factory=dict)


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=API_TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def check_for_update(repo: str = None) -> UpdateInfo | None:
    """Returns UpdateInfo when a newer release exists, None when up to date. Raises on network/API errors."""
    repo = (repo or UPDATE_REPO or "").strip().strip("/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("UPDATE_REPO មិនទាន់កំណត់ (ត្រូវជា owner/repo)")
    data = _get_json(f"https://api.github.com/repos/{repo}/releases/latest")
    tag = str(data.get("tag_name") or "").strip()
    if not tag or not is_newer(tag):
        return None
    assets = data.get("assets") or []
    zips = [a for a in assets if str(a.get("name", "")).lower().endswith(".zip")]
    zip_asset = zips[0] if zips else None
    sha_asset = next((a for a in assets if str(a.get("name", "")).lower().endswith(".sha256")), None)
    return UpdateInfo(
        version=tag.lstrip("vV"),
        notes=str(data.get("body") or "").strip(),
        zip_url=(zip_asset or {}).get("browser_download_url") or data.get("zipball_url") or "",
        zip_name=(zip_asset or {}).get("name") or f"H-Dubbing-{tag}.zip",
        size=int((zip_asset or {}).get("size") or 0),
        sha256_url=(sha_asset or {}).get("browser_download_url") or "",
        html_url=data.get("html_url") or "",
        published=str(data.get("published_at") or "")[:10],
    )


def download(info: UpdateInfo, progress_cb=None, is_cancelled=None) -> Path:
    """Downloads + verifies the release zip into workspace/updates. Returns the zip path."""
    dest_dir = APP_DIR / "workspace" / "updates"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / re.sub(r"[^\w.\-]", "_", info.zip_name)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(info.zip_url, headers={"User-Agent": USER_AGENT})
    sha = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        total = int(r.headers.get("Content-Length") or info.size or 0)
        done = 0
        while True:
            if is_cancelled and is_cancelled():
                f.close()
                part.unlink(missing_ok=True)
                raise InterruptedError("cancelled")
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            sha.update(chunk)
            done += len(chunk)
            if progress_cb:
                progress_cb(done, total)

    if info.sha256_url:
        req = urllib.request.Request(info.sha256_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=API_TIMEOUT) as r:
            expected = r.read().decode("utf-8", "ignore").strip().split()[0].lower()
        if expected and expected != sha.hexdigest().lower():
            part.unlink(missing_ok=True)
            raise ValueError("ឯកសារ Update មិនត្រឹមត្រូវ (SHA-256 មិនដូចគ្នា) — សូមព្យាយាមម្ដងទៀត")

    with zipfile.ZipFile(part) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f"ឯកសារ Update ខូច ({bad})")
        names = z.namelist()
        if not any(n.endswith("main.py") for n in names):
            raise ValueError("ឯកសារ Update មិនមែនជាកម្មវិធី H Dubbing (រកមិនឃើញ main.py)")
    if dest.exists():
        dest.unlink()
    part.rename(dest)
    return dest


def launch_installer(zip_path: Path, new_version: str):
    """Starts the detached installer; the caller must quit the app right after."""
    tmp = Path(tempfile.mkdtemp(prefix="hdub_update_"))
    script = tmp / "update_apply.py"
    shutil.copy2(APP_DIR / "core" / "update_apply.py", script)
    args = [sys.executable, "-I", str(script),
            "--app-dir", str(APP_DIR), "--zip", str(zip_path), "--pid", str(os.getpid()),
            "--python", sys.executable, "--old-version", APP_VERSION, "--new-version", new_version]
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(args, cwd=str(tmp), creationflags=flags, close_fds=True)


# ---------------------------------------------------------------- persisted state
def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(**changes):
    st = load_state()
    st.update(changes)
    try:
        STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def pop_install_result() -> dict:
    """Result written by update_apply.py on the last run (shown once after restart)."""
    st = load_state()
    res = st.pop("last_install", None)
    if res is not None:
        try:
            STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
    return res or {}
