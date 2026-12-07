"""
Theme Manager for H Dubbing Studio
Provides 5 modern studio themes with dynamic real-time switching:
0. h_red      - 🔴 H Red (Default / Black & Neon Red)
1. obsidian   - 🌌 Obsidian Dark (Deep Slate & Indigo)
2. cyberpunk  - 💜 Cyberpunk Neon (OLED Violet, Neon Pink & Cyan)
3. midnight   - 🌊 Midnight Ocean (Deep Marine & Ice Aqua)
4. emerald    - 🌲 Emerald Matrix (Deep Obsidian Pine & Neon Mint)
5. light      - ☀️ Studio Clean Light (Crisp Titanium & Royal Blue)
"""
import os
from pathlib import Path
from utils.logger import setup_logger

logger = setup_logger("ThemeManager")

THEMES = {
    "h_red": {
        "name": "🔴 H Red (Default)",
        "bg_win": "#0b0709",
        "bg_panel": "#140c10",
        "bg_topbar": "#100a0d",
        "bg_card": "#1c1116",
        "bg_card_hover": "#2a161d",
        "bg_input": "#1a1014",
        "bg_input_focus": "#24141a",
        "border": "#2c1a21",
        "border_light": "#4a2530",
        "border_focus": "#ff2d46",
        "text_primary": "#fbf4f5",
        "text_secondary": "#d6b8bd",
        "text_muted": "#a8868c",
        "accent": "#e11d48",
        "accent_hover": "#be123c",
        "accent_light": "#ff4d63",
        "accent_grad_start": "#be123c",
        "accent_grad_end": "#ff2d46",
        "badge_bg": "#2b1219",
        "badge_border": "#7f1d2d",
        "badge_text": "#ff8a98",
        "start_btn_start": "#c8102e",
        "start_btn_end": "#ff3b52",
        "start_btn_border": "#ff6b7d",
        "status_bg": "#080506",
        "status_border": "#24131a",
        "scroll_handle": "#5a2230",
    },
    "obsidian": {
        "name": "🌌 Obsidian Dark",
        "bg_win": "#0f1117",
        "bg_panel": "#171923",
        "bg_topbar": "#141620",
        "bg_card": "#1c1f2e",
        "bg_card_hover": "#24283c",
        "bg_input": "#1b1e2c",
        "bg_input_focus": "#202435",
        "border": "#232736",
        "border_light": "#333952",
        "border_focus": "#6366f1",
        "text_primary": "#f8fafc",
        "text_secondary": "#94a3b8",
        "text_muted": "#828a9e",
        "accent": "#6366f1",
        "accent_hover": "#4f46e5",
        "accent_light": "#818cf8",
        "accent_grad_start": "#4f46e5",
        "accent_grad_end": "#6366f1",
        "badge_bg": "#22273d",
        "badge_border": "#373e68",
        "badge_text": "#818cf8",
        "start_btn_start": "#059669",
        "start_btn_end": "#10b981",
        "start_btn_border": "#34d399",
        "status_bg": "#0d0f15",
        "status_border": "#1f2331",
        "scroll_handle": "#2d3348",
    },
    "cyberpunk": {
        "name": "💜 Cyberpunk Neon",
        "bg_win": "#0c071a",
        "bg_panel": "#150d2e",
        "bg_topbar": "#120a26",
        "bg_card": "#1e133d",
        "bg_card_hover": "#2d1b59",
        "bg_input": "#190f33",
        "bg_input_focus": "#24164a",
        "border": "#2c1a52",
        "border_light": "#422879",
        "border_focus": "#d946ef",
        "text_primary": "#fae8ff",
        "text_secondary": "#d8b4fe",
        "text_muted": "#a855f7",
        "accent": "#a855f7",
        "accent_hover": "#9333ea",
        "accent_light": "#d946ef",
        "accent_grad_start": "#9333ea",
        "accent_grad_end": "#d946ef",
        "badge_bg": "#2a154d",
        "badge_border": "#581c87",
        "badge_text": "#f0abfc",
        "start_btn_start": "#c026d3",
        "start_btn_end": "#ec4899",
        "start_btn_border": "#f472b6",
        "status_bg": "#080412",
        "status_border": "#200e3d",
        "scroll_handle": "#4c1d95",
    },
    "midnight": {
        "name": "🌊 Midnight Ocean",
        "bg_win": "#060e1a",
        "bg_panel": "#0c1a2e",
        "bg_topbar": "#091526",
        "bg_card": "#13253f",
        "bg_card_hover": "#1c3559",
        "bg_input": "#102038",
        "bg_input_focus": "#162c4d",
        "border": "#1b3354",
        "border_light": "#274874",
        "border_focus": "#0284c7",
        "text_primary": "#f0f9ff",
        "text_secondary": "#bae6fd",
        "text_muted": "#7dd3fc",
        "accent": "#0ea5e9",
        "accent_hover": "#0284c7",
        "accent_light": "#38bdf8",
        "accent_grad_start": "#0284c7",
        "accent_grad_end": "#0ea5e9",
        "badge_bg": "#0f2d4a",
        "badge_border": "#1e4d77",
        "badge_text": "#7dd3fc",
        "start_btn_start": "#0284c7",
        "start_btn_end": "#06b6d4",
        "start_btn_border": "#22d3ee",
        "status_bg": "#040912",
        "status_border": "#112238",
        "scroll_handle": "#1e3a5f",
    },
    "emerald": {
        "name": "🌲 Emerald Matrix",
        "bg_win": "#06130e",
        "bg_panel": "#0d231a",
        "bg_topbar": "#0a1d15",
        "bg_card": "#133125",
        "bg_card_hover": "#1a4232",
        "bg_input": "#102b20",
        "bg_input_focus": "#183e2e",
        "border": "#1e4635",
        "border_light": "#2d634c",
        "border_focus": "#10b981",
        "text_primary": "#ecfdf5",
        "text_secondary": "#a7f3d0",
        "text_muted": "#6ee7b7",
        "accent": "#10b981",
        "accent_hover": "#059669",
        "accent_light": "#34d399",
        "accent_grad_start": "#059669",
        "accent_grad_end": "#10b981",
        "badge_bg": "#123b2c",
        "badge_border": "#1d5b44",
        "badge_text": "#6ee7b7",
        "start_btn_start": "#047857",
        "start_btn_end": "#10b981",
        "start_btn_border": "#6ee7b7",
        "status_bg": "#040c09",
        "status_border": "#122a20",
        "scroll_handle": "#1e4c39",
    },
    "light": {
        "name": "☀️ Studio Clean Light",
        "bg_win": "#f1f5f9",
        "bg_panel": "#ffffff",
        "bg_topbar": "#ffffff",
        "bg_card": "#f8fafc",
        "bg_card_hover": "#e2e8f0",
        "bg_input": "#ffffff",
        "bg_input_focus": "#f8fafc",
        "border": "#cbd5e1",
        "border_light": "#94a3b8",
        "border_focus": "#4f46e5",
        "text_primary": "#0f172a",
        "text_secondary": "#334155",
        "text_muted": "#64748b",
        "accent": "#4f46e5",
        "accent_hover": "#4338ca",
        "accent_light": "#6366f1",
        "accent_grad_start": "#4338ca",
        "accent_grad_end": "#4f46e5",
        "badge_bg": "#e0e7ff",
        "badge_border": "#c7d2fe",
        "badge_text": "#3730a3",
        "start_btn_start": "#059669",
        "start_btn_end": "#10b981",
        "start_btn_border": "#34d399",
        "status_bg": "#e2e8f0",
        "status_border": "#cbd5e1",
        "scroll_handle": "#cbd5e1",
    }
}

QSS_TEMPLATE = """
* {{
    font-family: 'Kantumruy Pro', 'Hanuman', 'Noto Sans Khmer', 'Segoe UI', sans-serif;
    outline: none;
}}

QMainWindow, QDialog {{
    background-color: {bg_win};
    color: {text_primary};
}}

QWidget {{
    background-color: transparent;
    color: {text_primary};
    font-size: 13px;
}}

QFrame#PanelContainer {{
    background-color: {bg_panel};
    border: 1px solid {border};
    border-radius: 12px;
}}

QFrame#TopBarFrame {{
    background-color: {bg_topbar};
    border-bottom: 1px solid {border};
    padding: 8px 16px;
}}

QFrame#DropZone {{
    background-color: {bg_card};
    border: 2px dashed {border_light};
    border-radius: 10px;
    padding: 16px;
}}

QFrame#DropZone:hover {{
    background-color: {bg_card_hover};
    border-color: {border_focus};
}}

QLabel {{
    color: {text_primary};
}}

QLabel#SectionTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {text_primary};
}}

QLabel#MutedText {{
    color: {text_muted};
    font-size: 12px;
}}

QLabel#AccentBadge {{
    background-color: {badge_bg};
    color: {badge_text};
    border: 1px solid {badge_border};
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QPushButton {{
    background-color: {bg_card};
    color: {text_primary};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
    font-size: 13px;
}}

QPushButton:hover {{
    background-color: {bg_card_hover};
    border-color: {border_light};
    color: {text_primary};
}}

QPushButton:pressed {{
    background-color: {bg_panel};
    border-color: {border_focus};
}}

QPushButton#PrimaryBtn {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent_grad_start}, stop:1 {accent_grad_end});
    color: #ffffff;
    border: 1px solid {accent_light};
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 700;
}}

QPushButton#PrimaryBtn:hover {{
    background-color: {accent_hover};
    border-color: {accent_light};
}}

QPushButton#ApiKeyBtn {{
    background-color: {bg_card};
    color: #fbbf24;
    border: 1px solid {border_light};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 700;
}}

QPushButton#ApiKeyBtn:hover {{
    background-color: {bg_card_hover};
    border-color: #f59e0b;
    color: #fef08a;
}}

QPushButton#BigStartBtn {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {start_btn_start}, stop:1 {start_btn_end});
    color: #ffffff;
    border: 1px solid {start_btn_border};
    border-radius: 12px;
    padding: 14px 24px;
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 0.5px;
}}

QPushButton#BigStartBtn:hover {{
    background-color: {start_btn_start};
    border-color: #a7f3d0;
}}

QPushButton#BigStartBtn:disabled {{
    background-color: {bg_card};
    color: {text_muted};
    border: 1px dashed {border_light};
}}

QTabWidget#SettingsTabs::pane {{
    border: 1px solid {border};
    border-radius: 8px;
    top: -1px;
    background-color: {bg_panel};
}}

QTabWidget#SettingsTabs QTabBar::tab {{
    background-color: {bg_card};
    color: {text_secondary};
    border: 1px solid {border};
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 6px 10px;
    margin-right: 2px;
    font-weight: 700;
    font-size: 11px;
}}

QTabWidget#SettingsTabs QTabBar::tab:hover {{
    color: {text_primary};
    background-color: {bg_card_hover};
}}

QTabWidget#SettingsTabs QTabBar::tab:selected {{
    background-color: {badge_bg};
    color: {badge_text};
    border: 1px solid {border_focus};
    border-bottom: none;
}}

QLabel#TabSectionTitle {{
    color: {badge_text};
    font-size: 12px;
    font-weight: 800;
    padding-top: 4px;
    border: none;
    background: transparent;
}}

QMenu {{
    background-color: {bg_card};
    color: {text_primary};
    border: 1px solid {border_light};
    border-radius: 8px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 22px 6px 12px;
    border-radius: 5px;
}}

QMenu::item:selected {{
    background-color: {badge_bg};
    color: {badge_text};
}}

QMenu::separator {{
    height: 1px;
    background: {border};
    margin: 4px 6px;
}}

QPushButton#ModeBtn {{
    background-color: {bg_card};
    color: {text_muted};
    border: 1px solid {border};
    border-radius: 7px;
    padding: 6px 14px;
    font-weight: 600;
}}

QPushButton#ModeBtn:hover {{
    color: {text_primary};
    background-color: {bg_card_hover};
}}

QPushButton#ModeBtn:checked {{
    background-color: {badge_bg};
    color: {badge_text};
    border: 1px solid {border_focus};
}}

QPushButton#GridCardBtn {{
    background-color: {bg_card};
    color: {text_primary};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 12px 8px;
    text-align: center;
    font-weight: 600;
    font-size: 12px;
}}

QPushButton#GridCardBtn:hover {{
    background-color: {bg_card_hover};
    border: 1px solid {border_focus};
    color: {text_primary};
}}

QPushButton#GridCardBtn:checked {{
    background-color: {badge_bg};
    border: 1px solid {border_focus};
    color: {badge_text};
}}

QPushButton#MediaControlBtn {{
    background-color: {bg_card};
    border: 1px solid {border_light};
    border-radius: 20px;
    min-width: 40px;
    max-width: 40px;
    min-height: 40px;
    max-height: 40px;
}}

QPushButton#MediaControlBtn:hover {{
    background-color: {bg_card_hover};
    border-color: {border_focus};
}}

QPushButton#PlayPauseBtn {{
    background-color: {accent};
    border: 1px solid {accent_light};
    border-radius: 24px;
    min-width: 48px;
    max-width: 48px;
    min-height: 48px;
    max-height: 48px;
}}

QPushButton#PlayPauseBtn:hover {{
    background-color: {accent_hover};
}}

QComboBox, QLineEdit, QSpinBox {{
    background-color: {bg_input};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 6px 12px;
    color: {text_primary};
    font-size: 13px;
}}

QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{
    border-color: {border_light};
}}

QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{
    border: 1px solid {border_focus};
    background-color: {bg_input_focus};
}}

QComboBox::drop-down {{
    border: none;
    width: 26px;
}}

QComboBox QAbstractItemView {{
    background-color: {bg_panel};
    border: 1px solid {border};
    border-radius: 8px;
    selection-background-color: {badge_bg};
    selection-color: {text_primary};
    padding: 4px;
    color: {text_primary};
}}

QListWidget {{
    background-color: {bg_panel};
    border: 1px solid {border};
    border-radius: 10px;
    padding: 6px;
    color: {text_primary};
}}

QListWidget::item {{
    background-color: {bg_card};
    border: 1px solid {border};
    border-radius: 8px;
    padding: 10px;
    margin-bottom: 6px;
}}

QListWidget::item:hover {{
    background-color: {bg_card_hover};
    border-color: {border_light};
}}

QListWidget::item:selected {{
    background-color: {badge_bg};
    border: 1px solid {border_focus};
    color: {text_primary};
}}

QCheckBox {{
    spacing: 10px;
    font-weight: 600;
    color: {text_primary};
}}

QCheckBox::indicator {{
    width: 20px;
    height: 20px;
    border-radius: 5px;
    border: 1px solid {border_light};
    background-color: {bg_input};
}}

QCheckBox::indicator:hover {{
    border-color: {border_focus};
}}

QCheckBox::indicator:checked {{
    background-color: {accent};
    border-color: {accent_light};
}}

QProgressBar {{
    background-color: {bg_panel};
    border: 1px solid {border};
    border-radius: 6px;
    text-align: center;
    color: {text_secondary};
    font-size: 11px;
    font-weight: 600;
}}

QProgressBar::chunk {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {start_btn_end});
    border-radius: 5px;
}}

QSlider::groove:horizontal {{
    border: none;
    height: 6px;
    background: {border};
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: {accent};
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: #ffffff;
    border: 2px solid {accent};
    width: 14px;
    margin-top: -4px;
    margin-bottom: -4px;
    border-radius: 7px;
}}

QStatusBar {{
    background-color: {status_bg};
    border-top: 1px solid {status_border};
    color: {text_secondary};
    min-height: 32px;
}}

QScrollBar:vertical {{
    background-color: {bg_win};
    width: 8px;
    margin: 0px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical {{
    background-color: {scroll_handle};
    min-height: 24px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {border_light};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
"""

CURRENT_THEME_FILE = Path(__file__).resolve().parent / "current_theme.txt"

# With a background image, these surfaces become see-through (alpha) so the image shows behind them
_TRANSLUCENT = {"bg_panel": 0.50, "bg_topbar": 0.58, "bg_card": 0.62, "bg_card_hover": 0.78,
                "bg_input": 0.72, "bg_input_focus": 0.86, "status_bg": 0.62, "badge_bg": 0.75}


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    return f"rgba({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}, {int(alpha * 255)})"


def get_theme_stylesheet(theme_key: str = "obsidian", translucent: bool = False) -> str:
    """Generates and returns QSS stylesheet string for the requested theme"""
    theme_data = dict(THEMES.get(theme_key, THEMES["h_red"]))
    if translucent:
        for k, a in _TRANSLUCENT.items():
            if k in theme_data:
                theme_data[k] = _rgba(theme_data[k], a)
    return QSS_TEMPLATE.format(**theme_data)

def get_available_themes() -> dict:
    """Returns dictionary of theme_key: theme_display_name"""
    return {k: v["name"] for k, v in THEMES.items()}

def load_saved_theme() -> str:
    """Loads saved theme preference or defaults to obsidian"""
    if CURRENT_THEME_FILE.exists():
        try:
            with open(CURRENT_THEME_FILE, "r", encoding="utf-8") as f:
                saved = f.read().strip()
                if saved in THEMES:
                    return saved
        except Exception:
            pass
    return os.getenv("APP_THEME", "h_red")

def save_theme_preference(theme_key: str):
    """Persists user theme choice to file"""
    if theme_key in THEMES:
        try:
            with open(CURRENT_THEME_FILE, "w", encoding="utf-8") as f:
                f.write(theme_key)
        except Exception as e:
            logger.warning(f"Could not persist theme preference: {e}")
