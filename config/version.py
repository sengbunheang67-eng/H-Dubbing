"""
Single source of truth for the app version and the update channel.

Release flow: bump APP_VERSION here -> run `python tools/make_release.py` -> upload the zip it
creates to a new GitHub Release tagged v<APP_VERSION> on UPDATE_REPO.
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

APP_NAME = "H Dubbing"
APP_VERSION = "1.0.2"
APP_AUTHOR = "សេង ប៊ុនហៀង"           # creator of the app
APP_AUTHOR_LATIN = "Seng Bunheang"

# GitHub repository that hosts the releases, as "owner/repo" (must be public so users can download).
# Can also be set without editing code via the UPDATE_REPO entry in .env.
UPDATE_REPO = os.getenv("UPDATE_REPO", "sengbunheang67-eng/H-Dubbing").strip()
