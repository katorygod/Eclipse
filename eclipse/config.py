import json
import os
from pathlib import Path


def _app_dir():
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Eclipse"


APP_DIR = _app_dir()
PATH = APP_DIR / "config.json"

DEFAULTS = {
    "capture_hotkey": "alt+shift+s",
    "window_hotkey": "alt+shift+e",
    "repeat_hotkey": "ctrl+shift+printscreen",
    "delay_hotkey": "ctrl+shift+d",
    "quick_copy_hotkey": "ctrl+alt+c",
    "quick_save_hotkey": "ctrl+alt+s",
    "save_dir": str(Path.home() / "Pictures" / "Screenshots"),
    "save_format": "PNG",
    "wrap_default": False,
    "wrap_padding": 36,
    "wrap_radius": 16,
    "grain_strength": 9,
    "accent_color": "#0A84FF",
}


def load():
    try:
        data = json.loads(PATH.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **data}


def save(cfg):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), "utf-8")
