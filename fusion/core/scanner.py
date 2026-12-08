"""Recursive, cancellable reconciliation of media folders with the library."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from stat import IO_REPARSE_TAG_MOUNT_POINT
from threading import Event

from .database import FileRecord, LibraryDatabase, MediaItem, MediaKind, path_key
from .metadata import disk_path, read_metadata

log = logging.getLogger(__name__)

AUDIO_EXTENSIONS = frozenset(
    {".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".alac", ".aiff"}
)
VIDEO_EXTENSIONS = frozenset(
    {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".m4v", ".ts", ".flv"}
)
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS


@dataclass(frozen=True, slots=True)
class ScanResult:
    discovered: int
    updated: int
    removed: int
    cancelled: bool
    unavailable: tuple[str, ...]


def _ignore_progress(percent: int, message: str) -> None:
    return None


def _contains(root: str, path: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _kind(name: str) -> MediaKind | None:
    extension = os.path.splitext(name)[1].lower()
    if extension in AUDIO_EXTENSIONS:
        return "music"
    if extension in VIDEO_EXTENSIONS:
        return "video"
    return None


def _junction(entry: os.DirEntry[str]) -> bool:
    return os.name == "nt" and (
        getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
        == IO_REPARSE_TAG_MOUNT_POINT
    )


class LibraryScanner:
    def __init__(self, database: LibraryDatabase, cache_dir: Path) -> None:
        self.database = database
        self.cache_dir = cache_dir

    def scan(
        self,
        music_folders: Sequence[str],
        video_folders: Sequence[str],
        cancel: Event | None = None,
        progress: Callable[[int, str], None] = _ignore_progress,
    ) -> ScanResult:
        cancel = cancel if cancel is not None else Event()
        existing = self.database.file_index()
        roots: dict[str, tuple[str, set[MediaKind]]] = {}
        for kind, folders in (("music", music_folders), ("video", video_folders)):
            for folder in folders:
                absolute = os.path.abspath(os.path.expanduser(folder))
                _, kinds = roots.setdefault(path_key(absolute), (absolute, set()))
                if kind == "music":
                    kinds.add("music")
                else:
                    kinds.add("video")

        found: set[str] = set()
        changed: list[FileRecord] = []
        unavailable: dict[str, str] = {}
        progress(0, "Looking for media…")
        for root, kinds in roots.values():
            self._discover(root, kinds, existing, found, changed, unavailable, cancel)
            if cancel.is_set():
                return ScanResult(len(found), 0, 0, True, tuple(unavailable.values()))

        updated = self._read_changes(changed, cancel, progress)
        if cancel.is_set():
            return ScanResult(len(found), updated, 0, True, tuple(unavailable.values()))

        for key, (root, _) in roots.items():
            if not os.path.isdir(disk_path(root)):
                unavailable[key] = root
        removed = [
            key
            for key, record in existing.items()
            if key not in found
            and (
                not any(
                    record.kind in kinds and _contains(root, key)
                    for root, (_, kinds) in roots.items()
                )
                or not any(_contains(folder, key) for folder in unavailable)
            )
        ]
        self.database.remove_keys(removed)
        summary = f"{len(found):,} media {'file' if len(found) == 1 else 'files'} found"
        if unavailable:
            summary += " · Some folders are unavailable"
        progress(100, summary)
        return ScanResult(len(found), updated, len(removed), False, tuple(unavailable.values()))

    @staticmethod
    def _discover(
        root: str,
        kinds: set[MediaKind],
        existing: dict[str, FileRecord],
        found: set[str],
        changed: list[FileRecord],
        unavailable: dict[str, str],
        cancel: Event,
    ) -> None:
        directories = [root]
        while directories and not cancel.is_set():
            directory = directories.pop()
            try:
                with os.scandir(disk_path(directory)) as entries:
                    for entry in entries:
                        if cancel.is_set():
                            return
                        path = os.path.join(directory, entry.name)
                        try:
                            entry.name.encode("utf-8")
                        except UnicodeEncodeError:
                            log.debug("Skipping a file with an unsupported name: %r", path)
                            continue
                        key = path_key(path)
                        try:
                            if entry.is_dir(follow_symlinks=False) and not _junction(entry):
                                directories.append(path)
                                continue
                            kind = _kind(entry.name)
                            if (
                                kind is not None
                                and kind in kinds
                                and key not in found
                                and entry.is_file()
                            ):
                                found.add(key)
                                info = entry.stat()
                                record = FileRecord(path, kind, info.st_size, info.st_mtime_ns)
                                if existing.get(key) != record:
                                    changed.append(record)
                        except OSError:
                            unavailable[key] = path
                            log.debug("Unable to inspect %s", path, exc_info=True)
            except OSError:
                unavailable[path_key(directory)] = directory
                log.debug("Unable to scan %s", directory, exc_info=True)

    def _read_changes(
        self, changed: list[FileRecord], cancel: Event, progress: Callable[[int, str], None]
    ) -> int:
        batch: list[MediaItem] = []
        updated = 0
        last_report = 0.0
        total = len(changed)
        for index, record in enumerate(changed):
            if cancel.is_set():
                break
            now = time.monotonic()
            if now - last_report >= 0.15:
                progress(index * 100 // total, f"Reading media {index + 1:,} of {total:,}…")
                last_report = now
            metadata = read_metadata(record.path, record.kind, self.cache_dir, cancel.is_set)
            if cancel.is_set():
                break
            if not os.path.isfile(disk_path(record.path)):
                continue
            batch.append(
                MediaItem(
                    record.path,
                    record.kind,
                    metadata.title,
                    metadata.artist,
                    metadata.album,
                    metadata.duration,
                    artwork=metadata.artwork,
                    size=record.size,
                    mtime_ns=record.mtime_ns,
                )
            )
            if len(batch) == 128:
                self.database.upsert_items(batch)
                updated += len(batch)
                batch.clear()
        if batch:
            self.database.upsert_items(batch)
            updated += len(batch)
        return updated
