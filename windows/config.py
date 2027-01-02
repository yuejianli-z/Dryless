"""Dryless configuration and local settings persistence."""

import json
import os
import shutil
from version import PREVIEW

# A separate profile lets the original and redesign coexist. Explicit test
# profiles never import personal history. Seed the normal redesign only once.
_PROFILE = ".dryless-preview" if PREVIEW else ".dryless-redesign"
DATA_DIR = os.environ.get("DRYLESS_DATA_DIR") or os.path.join(os.path.expanduser("~"), _PROFILE)
if not PREVIEW and not os.environ.get("DRYLESS_DATA_DIR"):
    marker = os.path.join(DATA_DIR, ".legacy-imported")
    if not os.path.exists(marker):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            legacy = os.path.join(os.path.expanduser("~"), ".blink_reminder")
            for name in ("config.json", "blink_data.json"):
                source = os.path.join(legacy, name)
                destination = os.path.join(DATA_DIR, name)
                if os.path.isfile(source) and not os.path.exists(destination):
                    pending = destination + ".importing"
                    shutil.copy2(source, pending)
                    os.replace(pending, destination)
            with open(marker, "w", encoding="utf-8") as f:
                f.write("Existing preferences and history copied; original files preserved.\n")
        except OSError as error:
            print(f"[config] Could not finish importing legacy profile; will retry: {error}")
_CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

CAMERA_INDEX = 0
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480
PROCESS_EVERY_N_FRAMES = 2

BLINK_RATIO_THRESHOLD = 0.60
MIN_CLOSED_MS = 0
MIN_CLOSED_FRAMES = 0
# New profiles start in warm gray. Saved preferences take precedence.
THEME_MODE = "dark"

NO_BLINK_ALERT_SEC = 8
ALERT_INTERVAL_SEC = 5
ALERT_LEVELS = [0, 1, 2]

SOUND_ENABLED = True
SOUND_THEME = "blip"
SHOW_PREVIEW_ON_START = True
CAMERA_ENABLED_ON_START = False
START_MINIMIZED = True
CLOSE_TO_TRAY = True
PAUSE_ON_LOCK = True
RESUME_ON_UNLOCK = True
AUTOSTART_ASKED = False
REMEMBER_CAMERA = True
SAVE_HISTORY = True
HISTORY_RETENTION_DAYS = 0
OFFLINE_MODE = False
PREVIEW_WINDOW_NAME = "Dryless - Press Q to hide"

LANGUAGE = "en"

_PERSIST_KEYS = {
    "NO_BLINK_ALERT_SEC": int,
    "ALERT_INTERVAL_SEC": int,
    "BLINK_RATIO_THRESHOLD": float,
    "MIN_CLOSED_MS": int,
    "MIN_CLOSED_FRAMES": int,
    "THEME_MODE": str,
    "PROCESS_EVERY_N_FRAMES": int,
    "CAMERA_INDEX": int,
    "CAMERA_WIDTH": int,
    "CAMERA_HEIGHT": int,
    "LANGUAGE": str,
    "SOUND_ENABLED": bool,
    "SOUND_THEME": str,
    "SHOW_PREVIEW_ON_START": bool,
    "CAMERA_ENABLED_ON_START": bool,
    "START_MINIMIZED": bool,
    "CLOSE_TO_TRAY": bool,
    "PAUSE_ON_LOCK": bool,
    "RESUME_ON_UNLOCK": bool,
    "AUTOSTART_ASKED": bool,
    "REMEMBER_CAMERA": bool,
    "SAVE_HISTORY": bool,
    "HISTORY_RETENTION_DAYS": int,
    "OFFLINE_MODE": bool,
}


def load_config():
    """Load user settings from the local config file."""
    import sys

    if not os.path.exists(_CONFIG_FILE):
        return
    try:
        with open(_CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Start the warm trial once, then honor the user's appearance across restarts.
        # This migration only applies to the shared trial profile, never production.
        if PREVIEW and "THEME_MODE" in data and not data.get("WARM_APPEARANCE_READY"):
            data["THEME_MODE"] = "dark"
        module = sys.modules[__name__]
        for key, cast in _PERSIST_KEYS.items():
            if key not in data:
                continue
            value = data[key]
            # A damaged value must never turn on the camera or authorize deletion.
            if cast is bool and type(value) is not bool:
                continue
            if key == "HISTORY_RETENTION_DAYS" and (type(value) is not int or value not in (0, 30, 90)):
                continue
            try:
                setattr(module, key, cast(value))
            except (ValueError, TypeError, OverflowError):
                continue
    except Exception as e:
        print(f"[config] Failed to load config, using defaults: {e}")


def save_config():
    """Save current runtime settings to the local config file."""
    import sys

    try:
        os.makedirs(os.path.dirname(_CONFIG_FILE), exist_ok=True)
        module = sys.modules[__name__]
        data = {key: getattr(module, key) for key in _PERSIST_KEYS}
        if PREVIEW:
            data["WARM_APPEARANCE_READY"] = True
        pending = _CONFIG_FILE + f".{os.getpid()}.tmp"
        with open(pending, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(pending, _CONFIG_FILE)
        return True
    except Exception as e:
        print(f"[config] Failed to save config: {e}")
        return False


load_config()
MIN_CLOSED_FRAMES = max(0, min(10, MIN_CLOSED_FRAMES))
MIN_CLOSED_MS = 0 if MIN_CLOSED_FRAMES else max(0, min(300, MIN_CLOSED_MS))
PROCESS_EVERY_N_FRAMES = max(1, min(5, PROCESS_EVERY_N_FRAMES))
if THEME_MODE not in ("system", "light", "dark"):
    THEME_MODE = "light"
if SOUND_THEME not in ("polite", "sharp", "original", "blip"):
    SOUND_THEME = "blip"
