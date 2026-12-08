"""Media tags, cached album covers and video thumbnails."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import Picture

from .database import MediaKind
from .runtime import media_tool

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MediaMetadata:
    title: str
    artist: str = ""
    album: str = ""
    duration: float = 0
    artwork: str | None = None


def disk_path(path: str) -> str:
    if os.name == "nt" and len(path) >= 248 and not path.startswith("\\\\?\\"):
        return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path
    return path


def _value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (tuple, list)):
        return _value(value[0]) if value else ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip("\0 \t\r\n")
    return str(value).strip("\0 \t\r\n")


def _tag(tags: Any, *names: str) -> str:
    if tags is None:
        return ""
    for name in names:
        if value := _value(tags.get(name)):
            return value
    return ""


def _duration(value: Any) -> float:
    try:
        seconds = float(value)
    except (ValueError, TypeError, OverflowError):
        return 0.0
    return max(0.0, seconds) if math.isfinite(seconds) else 0.0


def _cover(media: Any) -> bytes:
    pictures = list(getattr(media, "pictures", []))
    tags = media.tags
    if tags is not None:
        getall = getattr(tags, "getall", None)
        if getall is not None:
            pictures.extend(getall("APIC"))
        for encoded in tags.get("metadata_block_picture", []):
            try:
                pictures.append(Picture(base64.b64decode(encoded)))
            except (ValueError, TypeError, mutagen.MutagenError):
                continue
    if pictures:
        picture = next((picture for picture in pictures if picture.type == 3), pictures[0])
        return bytes(picture.data)
    if tags is not None and (mp4_pictures := tags.get("covr")):
        return bytes(mp4_pictures[0])
    return b""


def _cache_cover(data: bytes, cache: Path) -> str | None:
    if not data or len(data) > 16 * 1024 * 1024:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        suffix = ".jpg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        suffix = ".png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        suffix = ".webp"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        suffix = ".gif"
    elif data.startswith(b"BM"):
        suffix = ".bmp"
    else:
        return None
    destination = cache / f"{hashlib.sha256(data).hexdigest()}{suffix}"
    if not destination.exists():
        cache.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=cache, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(data)
            temporary.replace(destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return str(destination)


def _audio_metadata(path: str, title: str, cache: Path) -> MediaMetadata:
    media = mutagen.File(disk_path(path))
    if media is None:
        return MediaMetadata(title)
    tags = media.tags
    try:
        cover = _cache_cover(_cover(media), cache)
    except (OSError, ValueError, TypeError, mutagen.MutagenError):
        log.debug("Unable to cache cover for %s", path, exc_info=True)
        cover = None
    return MediaMetadata(
        _tag(tags, "title", "TIT2", "\u00a9nam", "Title") or title,
        _tag(tags, "artist", "TPE1", "\u00a9ART", "Author", "albumartist", "TPE2", "aART"),
        _tag(tags, "album", "TALB", "\u00a9alb", "WM/AlbumTitle"),
        _duration(getattr(media.info, "length", 0)),
        cover,
    )


def _run(arguments: list[str], cancelled: Callable[[], bool], timeout: float) -> bytes | None:
    if cancelled():
        return None
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        arguments,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        while not cancelled() and deadline > time.monotonic():
            try:
                stdout, stderr = process.communicate(timeout=0.2)
            except subprocess.TimeoutExpired:
                continue
            if process.returncode:
                log.debug("%s: %s", Path(arguments[0]).name, stderr.decode(errors="replace"))
                return None
            return stdout
        process.kill()
        process.communicate()
        return None


def _video_thumbnail(
    path: str, cache: Path, duration: float, cancelled: Callable[[], bool]
) -> str | None:
    ffmpeg = media_tool("ffmpeg")
    if not ffmpeg or cancelled():
        return None
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache, suffix=".jpg", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        _run(
            [
                ffmpeg,
                "-nostdin",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                str(min(duration * 0.1, 30)),
                "-threads",
                "1",
                "-i",
                disk_path(path),
                "-map",
                "0:V:0",
                "-frames:v",
                "1",
                "-vf",
                "scale=480:270:force_original_aspect_ratio=decrease",
                "-threads",
                "1",
                "-q:v",
                "3",
                str(temporary),
            ],
            cancelled,
            15,
        )
        if temporary.stat().st_size:
            digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
            destination = cache / f"{digest}.jpg"
            if not destination.is_file():
                temporary.replace(destination)
            return str(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return None


def _video_metadata(
    path: str, title: str, cache: Path, cancelled: Callable[[], bool]
) -> MediaMetadata:
    ffprobe = media_tool("ffprobe")
    if not ffprobe:
        return MediaMetadata(title)
    result = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:format_tags=title,artist,album",
            "-of",
            "json",
            disk_path(path),
        ],
        cancelled,
        12,
    )
    if not result:
        return MediaMetadata(title)
    metadata = json.loads(result).get("format", {})
    duration = _duration(metadata.get("duration"))
    tags = {key.casefold(): value for key, value in metadata.get("tags", {}).items()}
    try:
        artwork = _video_thumbnail(path, cache, duration, cancelled)
    except OSError:
        log.debug("Unable to cache video thumbnail for %s", path, exc_info=True)
        artwork = None
    return MediaMetadata(
        _tag(tags, "title") or title,
        _tag(tags, "artist"),
        _tag(tags, "album"),
        duration,
        artwork,
    )


def _keep_scanning() -> bool:
    return False


def read_metadata(
    path: str, kind: MediaKind, cache: Path, cancelled: Callable[[], bool] = _keep_scanning
) -> MediaMetadata:
    title = Path(path).stem or Path(path).name
    try:
        if os.stat(disk_path(path)).st_size:
            if kind == "music":
                return _audio_metadata(path, title, cache)
            return _video_metadata(path, title, cache, cancelled)
    except (OSError, ValueError, EOFError, TypeError, mutagen.MutagenError):
        log.debug("Unable to read metadata for %s", path, exc_info=True)
    return MediaMetadata(title)
