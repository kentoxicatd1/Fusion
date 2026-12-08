"""Locate native media libraries and the companion command-line tools."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_DLL_DIRECTORIES: dict[Path, object] = {}


def runtime_dirs() -> tuple[Path, ...]:
    project = Path(__file__).resolve().parents[2]
    bundled = Path(getattr(sys, "_MEIPASS", project))
    override = os.environ.get("FUSION_MEDIA_RUNTIME")
    candidates = [bundled / "native", project / "vendor" / "windows"]
    if override:
        candidates.insert(0, Path(override).expanduser())
    return tuple(path.resolve() for path in candidates if path.is_dir())


def configure_native_libraries() -> None:
    if sys.platform != "win32":
        return
    for directory in reversed(runtime_dirs()):
        if directory in _DLL_DIRECTORIES:
            continue
        _DLL_DIRECTORIES[directory] = os.add_dll_directory(str(directory))
        # python-mpv uses PATH to discover the DLL before loading it with ctypes.
        os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")


def media_tool(name: str) -> str | None:
    executable = f"{name}.exe" if sys.platform == "win32" else name
    for directory in runtime_dirs():
        candidate = directory / executable
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name)
