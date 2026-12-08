"""Background library jobs and debounced filesystem notifications for Qt."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Sequence
from pathlib import Path
from threading import Event, Lock, Thread

from PySide6.QtCore import QObject, Qt, QTimer, Signal, SignalInstance, Slot
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver, ObservedWatch

from .database import LibraryDatabase, path_key
from .metadata import disk_path
from .scanner import MEDIA_EXTENSIONS, LibraryScanner
from .settings import cache_dir as default_cache_dir

log = logging.getLogger(__name__)

ScanFolders = tuple[tuple[str, ...], tuple[str, ...]]


class _WatchHandler(FileSystemEventHandler):
    def __init__(self, changed: SignalInstance, closed: Event) -> None:
        self.changed = changed
        self.closed = closed
        self.last_notification = 0.0

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.event_type not in {"created", "deleted", "moved", "modified"}:
            return
        if event.event_type == "deleted":
            # ReadDirectoryChangesW can report directories as files after removal.
            relevant = True
        elif event.is_directory:
            relevant = event.event_type != "modified"
        else:
            relevant = any(
                os.path.splitext(os.fsdecode(path))[1].lower() in MEDIA_EXTENSIONS
                for path in (event.src_path, event.dest_path)
            )
        now = time.monotonic()
        if relevant and now - self.last_notification >= 0.075 and not self.closed.is_set():
            self.last_notification = now
            self.changed.emit()


def _folders(paths: Sequence[str]) -> tuple[str, ...]:
    unique: dict[str, str] = {}
    for folder in paths:
        absolute = os.path.abspath(os.path.expanduser(folder))
        unique.setdefault(path_key(absolute), absolute)
    return tuple(unique.values())


class LibraryService(QObject):
    progress = Signal(int, str)
    finished = Signal()
    failed = Signal(str)
    _progress = Signal(int, str)
    _changed = Signal()
    _completed = Signal(str)

    def __init__(
        self,
        database: LibraryDatabase,
        cache_dir: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._scanner = LibraryScanner(database, cache_dir or default_cache_dir())
        self._configured: ScanFolders = ((), ())
        self._closed = Event()
        self._cancel = Event()
        self._thread: Thread | None = None
        self._rescan = False
        self._observer: BaseObserver | None = None
        self._observer_lock = Lock()
        self._watches: dict[str, ObservedWatch] = {}
        self._watch_handler = _WatchHandler(self._changed, self._closed)
        self._unavailable_watches = False
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(500)
        self._debounce.timeout.connect(self._watch_rescan)
        self._retry = QTimer(self)
        self._retry.setInterval(30_000)
        self._retry.timeout.connect(self._retry_watches)
        self._retry.start()
        self._progress.connect(self._forward_progress, Qt.ConnectionType.QueuedConnection)
        self._changed.connect(self._watch_notice, Qt.ConnectionType.QueuedConnection)
        self._completed.connect(self._job_complete, Qt.ConnectionType.QueuedConnection)

    @property
    def active(self) -> bool:
        return self._thread is not None

    def scan(self, music_folders: Sequence[str], video_folders: Sequence[str]) -> None:
        if self._closed.is_set():
            return
        configured = (_folders(music_folders), _folders(video_folders))
        changed = configured != self._configured
        self._configured = configured
        if self.active:
            self._rescan = True
            if changed:
                self._cancel.set()
            return
        self._start()

    def cancel(self) -> None:
        self._rescan = False
        self._debounce.stop()
        self._cancel.set()

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        self.cancel()
        self._retry.stop()
        Thread(target=self._stop_observer, name="Fusion watcher cleanup", daemon=True).start()

    def _start(self) -> None:
        self._debounce.stop()
        self._cancel = Event()
        self._thread = Thread(
            target=self._scan,
            args=(self._configured, self._cancel),
            name="Fusion scan",
            daemon=True,
        )
        self._thread.start()

    def _scan(self, folders: ScanFolders, cancel: Event) -> None:
        error = ""
        try:
            self._sync_watches(_folders(folders[0] + folders[1]))
        except (OSError, RuntimeError):
            self._unavailable_watches = True
            log.warning("Unable to start folder watching", exc_info=True)
        try:
            self._scanner.scan(*folders, cancel=cancel, progress=self._report_progress)
        except Exception:
            log.exception("Library scan failed")
            error = "Fusion could not scan your folders. Check the folder locations and try again."
        if not self._closed.is_set():
            self._completed.emit(error)

    def _report_progress(self, percent: int, status: str) -> None:
        if not self._closed.is_set():
            self._progress.emit(percent, status)

    @Slot(int, str)
    def _forward_progress(self, percent: int, status: str) -> None:
        if not self._closed.is_set():
            self.progress.emit(percent, status)

    @Slot(str)
    def _job_complete(self, error: str) -> None:
        self._thread = None
        if self._closed.is_set():
            return
        if error:
            self.failed.emit(error)
        if self._rescan:
            self._rescan = False
            self._start()
        else:
            self.finished.emit()

    @Slot()
    def _watch_notice(self) -> None:
        if not self._closed.is_set():
            self._debounce.start()

    @Slot()
    def _watch_rescan(self) -> None:
        if self.active:
            self._rescan = True
        elif any(self._configured):
            self._start()

    @Slot()
    def _retry_watches(self) -> None:
        if self.active or not any(self._configured):
            return
        observer = self._observer
        if (
            self._unavailable_watches
            or observer is None
            or any(not emitter.is_alive() for emitter in observer.emitters)
        ):
            self._start()

    def _sync_watches(self, folders: tuple[str, ...]) -> None:
        with self._observer_lock:
            if self._closed.is_set():
                return
            if self._observer is None:
                if not folders:
                    return
                self._observer = Observer()
                self._observer.start()
            observer = self._observer
            desired = {disk_path(folder) for folder in folders}
            healthy = {emitter.watch for emitter in observer.emitters if emitter.is_alive()}
            for folder, watch in tuple(self._watches.items()):
                if folder not in desired or watch not in healthy:
                    observer.unschedule(watch)
                    del self._watches[folder]
            self._unavailable_watches = False
            for folder in desired - self._watches.keys():
                try:
                    self._watches[folder] = observer.schedule(
                        self._watch_handler, folder, recursive=True
                    )
                except OSError:
                    self._unavailable_watches = True
                    log.debug("Unable to watch %s", folder, exc_info=True)

    def _stop_observer(self) -> None:
        with self._observer_lock:
            if self._observer is not None:
                self._observer.stop()
                self._observer.join(timeout=3)
                self._observer = None
                self._watches.clear()
