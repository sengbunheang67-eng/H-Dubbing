"""
Configuration and settings management for H Dubbing
Supports:
- Nisay Store AI Gateway (https://api.nisay.store/v1)
- Direct Google Gemini API
- Local Whisper & Demucs
- Edge-TTS Khmer Voices
"""
import os
import json
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"

# Load environment variables
if ENV_FILE.exists():
    load_dotenv(dotenv_path=ENV_FILE, override=True)
else:
    load_dotenv()

# Paths
WORKSPACE_DIR = BASE_DIR / "workspace"
TEMP_DIR = WORKSPACE_DIR / "temp"
OUTPUT_DIR = WORKSPACE_DIR / "output"
LOCAL_FFMPEG = BASE_DIR / "ffmpeg.exe"
ASSETS_DIR = BASE_DIR / "assets"
APP_ICON_ICO = ASSETS_DIR / "icon.ico"
APP_ICON_PNG = ASSETS_DIR / "icon.png"

def get_app_icon():
    """Returns QIcon for the application window & dialogs"""
    try:
        from PyQt6.QtGui import QIcon
        if APP_ICON_ICO.exists():
            return QIcon(str(APP_ICON_ICO))
        elif APP_ICON_PNG.exists():
            return QIcon(str(APP_ICON_PNG))
    except Exception:
        pass
    return None

# Ensure runtime directories exist
TEMP_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Nisay Store API Gateway
NISAY_API_BASE = os.getenv("NISAY_API_BASE", "https://api.nisay.store/v1")
# Keys come only from .env / the API Key dialog — never ship a real key in source code
NISAY_API_KEY = os.getenv("NISAY_API_KEY", "")

# Translation models offered by Nisay (GET /v1/models). Order = fallback order.
NISAY_TRANSLATION_MODELS = (
    "gpt-5.6-luna",
    "claude-haiku-5-5",
    "muse-spark",
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gemini-4-hydrogen-translate",
    "gemini-4-hydrogen-low",
)
NISAY_DEFAULT_MODEL = NISAY_TRANSLATION_MODELS[0]

# STT engine id (saved in presets) -> Nisay transcription model
NISAY_STT_MODELS = {
    "nisay_cloud": "nisay-transcribe",
    "nisay_cloud_n3": "nisay-n3-transcriber",
    "nisay_cloud_gemini": "gemini-4-hydrogen-stt",
}


def resolve_nisay_model(name: str) -> str:
    """Removed or non-Nisay model names (old presets / .env) fall back to the default."""
    return name if name in NISAY_TRANSLATION_MODELS else NISAY_DEFAULT_MODEL


# Google Gemini API
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Available Khmer TTS Voices
KHMER_VOICES = {
    "🎭 Auto Multi-Voice (ប្រុស/ស្រី ស្វ័យប្រវត្តិ)": "auto_detect",
    "Piseth (ប្រុស - Male)": "km-KH-PisethNeural",
    "Sreymom (ស្រី - Female)": "km-KH-SreymomNeural",
}

DEFAULT_VOICE = os.getenv("DEFAULT_TTS_VOICE", "auto_detect")
DEFAULT_TARGET_LANG = os.getenv("DEFAULT_TARGET_LANG", "km")
DEFAULT_MODEL = os.getenv("DEFAULT_TRANSLATION_MODEL", NISAY_DEFAULT_MODEL)

def get_nisay_api_key() -> str:
    return os.getenv("NISAY_API_KEY", "")

def get_nisay_api_base() -> str:
    return os.getenv("NISAY_API_BASE", "https://api.nisay.store/v1")

def get_gemini_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")

def save_api_credentials(nisay_key: str = None, nisay_base: str = None, gemini_key: str = None):
    """
    Saves and persists API keys and endpoints into .env file
    and updates active runtime environment variables.
    """
    global NISAY_API_KEY, NISAY_API_BASE, GEMINI_API_KEY

    current = {}
    if ENV_FILE.exists():
        with open(ENV_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.strip().split("=", 1)
                    current[k] = v.strip('"').strip("'")

    if nisay_key is not None:
        NISAY_API_KEY = nisay_key.strip()
        os.environ["NISAY_API_KEY"] = NISAY_API_KEY
        current["NISAY_API_KEY"] = NISAY_API_KEY

    if nisay_base is not None:
        NISAY_API_BASE = nisay_base.strip()
        os.environ["NISAY_API_BASE"] = NISAY_API_BASE
        current["NISAY_API_BASE"] = NISAY_API_BASE

    if gemini_key is not None:
        GEMINI_API_KEY = gemini_key.strip()
        os.environ["GEMINI_API_KEY"] = GEMINI_API_KEY
        current["GEMINI_API_KEY"] = GEMINI_API_KEY

    lines = []
    lines.append("# API Credentials for H Dubbing\n")
    for k, v in current.items():
        lines.append(f'{k}="{v}"\n')

    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.writelines(lines)

    return True

# Backward compatibility alias
set_gemini_api_key = lambda k: save_api_credentials(nisay_key=k, gemini_key=k)

# =============================================================
# Persistent User Presets & Configuration (Auto-Save & Reset)
# =============================================================
USER_PRESETS_FILE = BASE_DIR / "config" / "user_presets.json"

DEFAULT_USER_PRESETS = {
    "preset_profile": "Original",       # "TikTok" | "YouTube" | "Original" | "Custom"
    "aspect_ratio": "Original",         # "Original" | "9:16_blur_bg" | "9:16_crop" | "16:9" | "1:1"
    "blur_mask": False,
    "blur_height": 0.18,
    "watermark_text": "@HDubbing",
    "watermark_pos": "top_right",
    "watermark_size": 24,
    "watermark_font": "",
    "watermark_style": "glass_box",
    "watermark_color": "white",
    "burn_subtitles": True,
    "subtitle_color": "&H00FFFFFF",
    "bgm_volume": 0.30,
    "vocal_volume": 1.50,
    "echo_level": 0.15,
    "generate_thumbnail": True,
    "thumbnail_title": "",
    "thumbnail_tag": "🔥 រឿងពេញ HD",
    "multi_logos": [],
    "effect_flip": False,
    "flip_keep_sub": 14,   # % of height at the bottom left un-mirrored, so burned-in subtitles stay readable
    "effect_zoom": False,
    "effect_color": False,
    "effect_vignette": False,
    "split_pipeline": True,
    "ai_concurrency": 3,
    "render_concurrency": 1,
    "auto_merge": True,
    "merge_all_episodes": False,
    "use_demucs": True,
    "stt_engine": "whisper_local",
    "translator_model": NISAY_DEFAULT_MODEL,
    "tts_voice": DEFAULT_VOICE,
    "recap_mode": False,
}

ONE_CLICK_PRESETS = {
    "TikTok": {
        "preset_profile": "TikTok",
        "aspect_ratio": "9:16_blur_bg",
        "blur_mask": True,
        "burn_subtitles": True,
        "thumbnail_tag": "📱 TIKTOK RECAP",
    },
    "YouTube": {
        "preset_profile": "YouTube",
        "aspect_ratio": "16:9",
        "blur_mask": False,
        "burn_subtitles": True,
        "thumbnail_tag": "🔥 រឿងពេញ HD",
    },
    "Original": {
        "preset_profile": "Original",
        "aspect_ratio": "Original",
        "blur_mask": False,
        "burn_subtitles": True,
        "thumbnail_tag": "🔥 រឿងពេញ HD",
    },
}


def get_default_user_presets() -> dict:
    """Returns a fresh copy of factory default user presets"""
    return dict(DEFAULT_USER_PRESETS)


def load_user_presets() -> dict:
    """Loads saved user presets from JSON file, falling back to defaults"""
    presets = get_default_user_presets()
    if USER_PRESETS_FILE.exists():
        try:
            with open(USER_PRESETS_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                presets.update(saved)
        except Exception:
            pass
    return presets


def save_user_presets(presets: dict) -> bool:
    """Persists user presets dictionary to JSON file"""
    try:
        USER_PRESETS_FILE.parent.mkdir(parents=True, exist_ok=True)
        merged = get_default_user_presets()
        merged.update(presets or {})
        with open(USER_PRESETS_FILE, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False


def reset_user_presets() -> dict:
    """Resets user presets back to defaults and writes to disk"""
    defaults = get_default_user_presets()
    save_user_presets(defaults)
    return defaults


# =============================================================
# Watermark Fonts, Styles & Colors Registry
# =============================================================
WATERMARK_STYLES = {
    "glass_box": "🪟 ប្រអប់ស្រអាប់ (Glass Box)",
    "outline_shadow": "🖋️ ស៊ុមខ្មៅ + ស្រមោល (Bold Outline)",
    "neon_glow": "✨ Neon Glow (ភ្លឺរស្មី)",
    "cinema_gold": "👑 មាសភាពយន្ត (Cinema Gold)",
    "red_badge": "🔴 ស្លាកក្រហម (YouTube Badge)",
    "clean_shadow": "☁️ អក្សរស្អាតគ្មានស៊ុម (Minimal)",
}

WATERMARK_COLORS = [
    ("⚪ ស សុទ្ធ (White)", "white"),
    ("🟡 មាស / លឿង (Gold)", "#fde047"),
    ("🔵 ខៀវទឹកសមុទ្រ (Cyan)", "#38bdf8"),
    ("🩷 ផ្កាឈូក (Neon Pink)", "#f472b6"),
    ("🟢 បៃតង (Mint Green)", "#4ade80"),
    ("🔴 ក្រហម (Crimson Red)", "#f87171"),
]

_FONT_CANDIDATES = [
    ("Khmer Moul (មូល - ក្បាលរឿង)", "Moul.ttf"),
    ("Khmer Battambang Bold (បាត់ដំបង ដិត)", "Battambang-Bold.ttf"),
    ("Noto Sans Khmer Bold", "NotoSansKhmer-Bold.ttf"),
    ("Khmer Bokor (បូកគោ)", "Bokor.ttf"),
    ("Khmer Siemreap (សៀមរាប)", "Siemreap.ttf"),
    ("Khmer OS Muol Light", "KhmerOSmuollight.ttf"),
    ("Khmer OS Freehand (សរសេរដៃ)", "KhmerOSFreehand.ttf"),
    ("English: Impact Bold", "impact.ttf"),
    ("English: Arial Bold", "arialbd.ttf"),
    ("English: Segoe UI Bold", "segoeuib.ttf"),
    ("English: Georgia Italic Bold", "georgiaz.ttf"),
    ("English: Comic Sans Bold", "comicbd.ttf"),
]


def get_available_watermark_fonts() -> list:
    """Returns list of (display_name, font_path_or_empty) for installed fonts"""
    windir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    available = [("🔤 លំនាំដើមស្វ័យប្រវត្តិ (Auto Font)", "")]
    for label, filename in _FONT_CANDIDATES:
        fpath = windir / filename
        if fpath.exists():
            available.append((label, str(fpath)))
    return available
