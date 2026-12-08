"""Application storage locations and an atomic JSON settings store."""

from __future__ import annotations

import copy
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from threading import RLock
from typing import Any

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "music_folders": [],
    "video_folders": [],
    "theme": "dark",
    "volume": 80,
    "muted": False,
    "subtitle_language": "en",
    "subtitles_foreign_only": False,
    "subtitle_font_size": 42,
    "subtitle_color": "#ffffff",
    "subtitle_outline": 3,
    "subtitle_background": "#00000000",
    "subtitle_position": 100,
    "subtitle_delay": 0.0,
}


def config_dir() -> Path:
    if home := os.environ.get("FUSION_HOME"):
        return Path(home) / "config"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Fusion"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Fusion"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "fusion"


def data_dir() -> Path:
    if home := os.environ.get("FUSION_HOME"):
        return Path(home) / "data"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Fusion"
    if sys.platform == "darwin":
        return config_dir()
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "fusion"


def cache_dir() -> Path:
    if home := os.environ.get("FUSION_HOME"):
        return Path(home) / "cache"
    if sys.platform == "win32":
        return data_dir() / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Fusion"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "fusion"


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path if path is not None else config_dir() / "settings.json"
        self._values: dict[str, Any] = {}
        self._lock = RLock()
        self._dirty = False
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._values = loaded
            else:
                log.warning("Ignoring settings file with unexpected structure: %s", self.path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, UnicodeError):
            log.warning("Unable to read settings: %s", self.path, exc_info=True)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return copy.deepcopy(self._values.get(key, DEFAULTS.get(key, default)))

    def set(self, key: str, value: Any) -> None:
        self.update({key: value})

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            updated = self._values | copy.deepcopy(values)
            if updated == self._values and not self._dirty:
                return
            temporary: Path | None = None
            self._dirty = True
            try:
                payload = json.dumps(updated, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent, delete=False
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(payload)
                temporary.replace(self.path)
                self._dirty = False
            except (OSError, ValueError, TypeError):
                log.error("Unable to save settings: %s", self.path, exc_info=True)
            finally:
                if temporary is not None:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        log.debug("Unable to remove temporary settings file", exc_info=True)
            self._values = updated
