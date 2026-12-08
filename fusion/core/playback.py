from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from time import monotonic
from typing import Any

from PySide6.QtCore import QLocale, QObject, Qt, QTimer, Signal, Slot

from .equalizer import FILTER_LABEL, FILTER_TARGETS, MPV_FILTER, EqState
from .runtime import configure_native_libraries

logger = logging.getLogger(__name__)
_MPV_ERRORS = (OSError, RuntimeError, SystemError, ValueError)


def _language(code: str) -> QLocale.Language | str:
    base = code.replace("_", "-").split("-", 1)[0].lower()
    language = QLocale.codeToLanguage(base)
    return language if language != QLocale.Language.AnyLanguage else base


@dataclass(frozen=True)
class Track:
    id: int
    kind: str
    language: str
    title: str
    selected: bool
    external: bool
    codec: str = ""

    @property
    def label(self) -> str:
        language = _language(self.language)
        name = (
            QLocale.languageToString(language)
            if isinstance(language, QLocale.Language)
            else language.upper()
            if language != "und"
            else ""
        )
        return (
            " — ".join(dict.fromkeys(part for part in (name, self.title) if part))
            or f"Track {self.id}"
        )

    @classmethod
    def from_mpv(cls, values: dict[str, Any]) -> Track:
        return cls(
            id=int(values["id"]),
            kind=str(values["type"]),
            language=str(values.get("lang", "")),
            title=str(values.get("title", "")),
            selected=bool(values.get("selected")),
            external=bool(values.get("external")),
            codec=str(values.get("codec", "")),
        )


class Playback(QObject):
    position_changed = Signal(float)
    duration_changed = Signal(float)
    paused_changed = Signal(bool)
    track_list_changed = Signal(list)
    loaded = Signal()
    ended = Signal()
    stopped = Signal()
    failed = Signal(str)
    next_requested = Signal()
    previous_requested = Signal()

    _property_event = Signal(str, object)
    _mpv_event = Signal(str, int, str)
    _stop_requested = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        headless: bool = False,
        options: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(parent)
        configure_native_libraries()
        import mpv

        self.path: str | None = None
        self.position = 0.0
        self.duration = 0.0
        self.paused = True
        self.speed = 1.0
        self.volume = 100.0
        self.muted = False
        self.tracks: list[Track] = []
        self._video = False
        self._headless = headless
        self._closed = False
        self._entry = 0
        self._active_entry = 0
        self._loaded_entry = 0
        self._ready_for_eq = False
        self._preloaded: tuple[str, int] | None = None
        self._predecessor: tuple[str, int] | None = None
        self._native_navigation: int | None = None
        self._eq = EqState()
        self._subtitle_language = "en"
        self._foreign_subtitles_only = False
        self._manual_subtitle = False
        self._applied_levels: tuple[float, ...] | None = self._eq.levels_for(video=False)
        self._eq_timer = QTimer(self, interval=16, singleShot=True)
        self._eq_timer.timeout.connect(self._apply_eq)
        self._track_change_time = 0.0
        self._deferred_seek: tuple[float, bool] | None = None
        self._seek_timer = QTimer(self, singleShot=True)
        self._seek_timer.timeout.connect(self._flush_seek)
        self._property_event.connect(self._on_property, Qt.ConnectionType.QueuedConnection)
        self._mpv_event.connect(self._on_event, Qt.ConnectionType.QueuedConnection)
        self._stop_requested.connect(self.stop, Qt.ConnectionType.QueuedConnection)

        native_options: dict[str, Any] = {
            "config": False,
            "idle": True,
            "pause": True,
            "terminal": False,
            "input_default_bindings": False,
            "input_vo_keyboard": False,
            "osc": False,
            "osd_level": 0,
            "gapless_audio": "weak",
            "audio_buffer": 0.04,
            "af": MPV_FILTER,
            "slang": "en",
            "subs_match_os_language": False,
            "subs_fallback": "no",
            "subs_fallback_forced": "no",
            "sub_auto": "exact",
            "sub_ass_override": "no",
            "sub_fix_timing": False,
        }
        if headless:
            native_options.update(ao="null", vo="null", ao_null_buffer=0.025)
        elif sys.platform == "win32":
            native_options["media_controls"] = True
        if options:
            native_options.update(options)
        self._mpv = mpv.MPV(log_handler=self._log, loglevel="warn", **native_options)
        for name in ("time-pos", "duration", "pause", "track-list"):
            self._mpv.observe_property(name, self._queue_property)
        self._mpv.event_callback(
            "start-file", "end-file", "file-loaded", "audio-reconfig", "playback-restart"
        )(self._queue_event)
        if not headless and sys.platform == "win32":
            self._register_media_keys()

    def _register_media_keys(self) -> None:
        self._mpv.register_key_binding("NEXT", self._media_next)
        self._mpv.register_key_binding("PREV", self._media_previous)
        self._mpv.register_key_binding("STOP", self._media_stop)
        self._mpv.register_key_binding("PLAY", "set pause no")
        self._mpv.register_key_binding("PAUSE", "set pause yes")
        self._mpv.register_key_binding("PLAYPAUSE", "cycle pause")

    def _media_next(self, state: str, *_args: Any) -> None:
        if state.startswith(("d", "p")):
            self.next_requested.emit()

    def _media_previous(self, state: str, *_args: Any) -> None:
        if state.startswith(("d", "p")):
            self.previous_requested.emit()

    def _media_stop(self, state: str, *_args: Any) -> None:
        if state.startswith(("d", "p")):
            self._stop_requested.emit()

    @staticmethod
    def _log(level: str, component: str, message: str) -> None:
        target = logging.ERROR if level in {"error", "fatal"} else logging.WARNING
        logger.log(target, "mpv %s: %s", component, message)

    def _queue_property(self, name: str, value: Any) -> None:
        self._property_event.emit(name, value)

    def _queue_event(self, event: Any) -> None:
        # Native event data expires at the next event. Copy it before leaving this thread.
        values = event.as_dict()
        name = values["event"].decode("ascii")
        reason = values.get("reason", b"").decode("ascii")
        file_error = values.get("file_error")
        if file_error:
            logger.error("mpv could not open a media file: %r", file_error)
        self._mpv_event.emit(name, values.get("playlist_entry_id", 0), reason)

    @Slot(str, object)
    def _on_property(self, name: str, value: Any) -> None:
        if self._closed:
            return
        if not self._entry or self._loaded_entry != self._entry:
            return
        if name == "time-pos" and isinstance(value, (float, int)):
            self.position = max(0.0, float(value))
            self.position_changed.emit(self.position)
        elif name == "pause" and value is not None:
            self._update_paused(bool(value))
        elif name == "duration" and isinstance(value, (float, int)):
            self.duration = max(0.0, float(value))
            self.duration_changed.emit(self.duration)
        elif name == "track-list" and isinstance(value, list):
            self._update_tracks(value)

    @Slot(str, int, str)
    def _on_event(self, event: str, entry: int, reason: str) -> None:
        if self._closed:
            return
        if event == "start-file":
            self._active_entry = entry
            self._ready_for_eq = False
            if entry != self._entry:
                self._notify_native_navigation(entry)
        elif event == "file-loaded" and self._entry and self._active_entry == self._entry:
            self._loaded_entry = self._entry
            native_tracks = self.property("track-list")
            if isinstance(native_tracks, list):
                self._update_tracks(native_tracks)
            for name in ("time-pos", "duration", "pause"):
                self._on_property(name, self.property(name))
            self.loaded.emit()
        elif event == "playback-restart" and self._loaded_entry == self._entry and self._entry:
            self._ready_for_eq = True
            self._schedule_eq()
        elif event == "audio-reconfig":
            # A format/device reconfiguration can replace the live libavfilter instances.
            if self._applied_levels and any(self._applied_levels):
                self._applied_levels = None
                if self._ready_for_eq:
                    self._schedule_eq()
        elif event == "end-file" and entry == self._entry:
            self._loaded_entry = 0
            self._ready_for_eq = False
            if reason == "eof":
                self._update_paused(True)
                self.ended.emit()
            elif reason in {"error", "redirect"}:
                self._update_paused(True)
                self.failed.emit("Fusion couldn't play this file. It may have moved or be damaged.")
            elif reason == "stop":
                QTimer.singleShot(50, self, lambda: self._check_native_stop(entry))

    def _notify_native_navigation(self, entry: int) -> None:
        # Windows system transport controls can change mpv's playlist directly.
        self._native_navigation = entry
        if self._preloaded and self._preloaded[1] == entry:
            self.next_requested.emit()
        elif self._predecessor and self._predecessor[1] == entry:
            self.previous_requested.emit()
        self._native_navigation = None

    def _check_native_stop(self, entry: int) -> None:
        if self._entry == entry and self.property("idle-active"):
            self._clear_current()

    def _update_paused(self, paused: bool) -> None:
        if self.paused != paused:
            self.paused = paused
            self.paused_changed.emit(paused)

    def _update_tracks(self, native: list[dict[str, Any]]) -> None:
        tracks = [Track.from_mpv(track) for track in native if "id" in track and "type" in track]
        if tracks != self.tracks:
            previous_audio = next(
                (track.id for track in self.tracks if track.kind == "audio" and track.selected),
                None,
            )
            current_audio = next(
                (track.id for track in tracks if track.kind == "audio" and track.selected), None
            )
            self.tracks = tracks
            if previous_audio != current_audio:
                self._select_preferred_subtitle()
            self.track_list_changed.emit(tracks)

    def property(self, name: str) -> Any:
        if self._closed:
            return None
        try:
            return getattr(self._mpv.lazy, name)
        except _MPV_ERRORS:
            return None

    def _write_option(self, name: str, value: Any) -> bool:
        if self._closed:
            return False
        try:
            self._mpv._set_property(name, value)
        except _MPV_ERRORS:
            logger.exception("Could not set mpv property %s", name)
            return False
        return True

    def _command(self, command: str, *arguments: Any) -> bool:
        if self._closed:
            return False
        try:
            self._mpv.command(command, *arguments)
        except _MPV_ERRORS:
            if command == "af-command":
                logger.debug("Audio filter is not ready for %s", arguments[-1], exc_info=True)
            else:
                logger.exception("mpv command failed: %s", command)
            return False
        return True

    def set_video_target(self, wid: int) -> None:
        if self._headless or sys.platform == "darwin":
            return
        target = wid & 0xFFFFFFFF if sys.platform == "win32" else wid
        self._write_option("wid", target if target else -1)

    def _load_entry(self, path: str, action: str, index: int, options: str) -> int:
        try:
            result = self._mpv.command("loadfile", path, action, index, options)
        except _MPV_ERRORS:
            logger.exception("Could not add a file to mpv's playlist")
            return 0
        if isinstance(result, dict) and isinstance(entry := result.get("playlist_entry_id"), int):
            return entry
        position = int(self.property("playlist-count") or 0) - 1 if action == "append" else 0
        return int(self.property(f"playlist/{position}/id") or 0)

    def open(self, path: str | Path, *, start: float = 0.0, video: bool = False) -> None:
        if self._closed:
            return
        self._seek_timer.stop()
        self._deferred_seek = None
        self._track_change_time = 0.0
        name = str(Path(path).absolute())
        entry = self._activate_preloaded(name) if not video and start <= 0 else 0
        self._preloaded = None
        self._predecessor = None
        if entry:
            self._prune_playlist(entry)
        else:
            track_options = (
                f"vid={'auto' if video else 'no'},aid=auto,sid=auto,start={max(0.0, start):.6f}"
            )
            entry = self._load_entry(name, "replace", -1, track_options)
            if not entry:
                self.failed.emit("Fusion couldn't open this media file.")
                return
        self._entry = entry
        self._loaded_entry = 0
        self._ready_for_eq = False
        self._video = video
        self._manual_subtitle = False
        self.path = name
        self.position = max(0.0, start)
        self.duration = 0.0
        self._update_tracks([])
        self.position_changed.emit(self.position)
        self.duration_changed.emit(self.duration)
        self.set_paused(False)

    def _activate_preloaded(self, name: str) -> int:
        candidates = {
            item[1] for item in (self._preloaded, self._predecessor) if item and item[0] == name
        }
        if not candidates:
            return 0
        if self._native_navigation is not None and self._native_navigation in candidates:
            return self._native_navigation
        current = self.property("playlist-pos")
        if isinstance(current, int) and current >= 0:
            entry = self.property(f"playlist/{current}/id")
            if entry in candidates:
                return entry
        for index in range(int(self.property("playlist-count") or 0)):
            entry = self.property(f"playlist/{index}/id")
            if entry in candidates and self._command("playlist-play-index", index):
                return entry
        return 0

    def prepare_next(self, path: str | Path | None, *, previous: str | Path | None = None) -> None:
        """Keep adjacent audio tracks available for gapless and system transport controls."""
        if not self._entry or self._video or self._closed:
            return
        name = str(Path(path).absolute()) if path is not None else None
        previous_name = str(Path(previous).absolute()) if previous is not None else None
        current_next = self._preloaded[0] if self._preloaded else None
        current_previous = self._predecessor[0] if self._predecessor else None
        if (name, previous_name) == (current_next, current_previous):
            return
        self._prune_playlist(self._entry)
        self._preloaded = None
        self._predecessor = None
        audio_options = "vid=no,aid=auto,sid=auto,start=0"
        if name is not None and (next_entry := self._load_entry(name, "append", -1, audio_options)):
            self._preloaded = (name, next_entry)
        if previous_name is not None and (
            previous_entry := self._load_entry(previous_name, "insert-at", 0, audio_options)
        ):
            self._predecessor = (previous_name, previous_entry)

    def _prune_playlist(self, entry: int) -> None:
        for index in range(int(self.property("playlist-count") or 0) - 1, -1, -1):
            if self.property(f"playlist/{index}/id") != entry:
                self._command("playlist-remove", index)

    @Slot()
    def stop(self) -> None:
        self._command("stop")
        self._clear_current()

    def _clear_current(self) -> None:
        self._entry = 0
        self._loaded_entry = 0
        self._ready_for_eq = False
        self._preloaded = None
        self._predecessor = None
        self._seek_timer.stop()
        self._deferred_seek = None
        self.path = None
        self.position = 0.0
        self.duration = 0.0
        self._update_tracks([])
        self._update_paused(True)
        self.position_changed.emit(0.0)
        self.duration_changed.emit(0.0)
        self.stopped.emit()

    def set_paused(self, paused: bool) -> None:
        if self._write_option("pause", paused):
            self._update_paused(paused)

    def seek(self, seconds: float, relative: bool = False) -> None:
        if not self._entry or self._loaded_entry != self._entry:
            return
        # Track selection can trigger an internal mpv refresh seek. Let it complete before
        # dispatching a simultaneous user seek so the refresh cannot replace the target.
        delay = ceil((self._track_change_time + 0.075 - monotonic()) * 1000)
        if delay > 0:
            self._deferred_seek = (seconds, relative)
            self._seek_timer.start(delay)
            return
        target = seconds if relative else max(0.0, seconds)
        self._command("seek", f"{target:.6f}", "relative" if relative else "absolute", "exact")

    @Slot()
    def _flush_seek(self) -> None:
        pending = self._deferred_seek
        self._deferred_seek = None
        if pending is not None:
            self.seek(*pending)

    def set_volume(self, volume: float) -> None:
        volume = min(100.0, max(0.0, volume))
        if self._write_option("volume", volume):
            self.volume = volume

    def set_muted(self, muted: bool) -> None:
        if self._write_option("mute", muted):
            self.muted = muted

    def set_speed(self, speed: float) -> None:
        speed = min(2.0, max(0.25, speed))
        if self._write_option("speed", speed):
            self.speed = speed

    def select_subtitle(self, track_id: int | None) -> None:
        if self._set_subtitle_id(track_id):
            self._manual_subtitle = True

    def _set_subtitle_id(self, track_id: int | None) -> bool:
        if self._entry and self._write_option("sid", track_id if track_id is not None else "no"):
            self._track_change_time = monotonic()
            return True
        return False

    def select_audio(self, track_id: int) -> None:
        if self._entry and self._write_option("aid", track_id):
            self._track_change_time = monotonic()

    def add_subtitle(self, path: str | Path) -> None:
        if self._entry:
            if self._command("sub-add", str(Path(path).absolute()), "select"):
                self._manual_subtitle = True
                self._track_change_time = monotonic()
            else:
                self.failed.emit("Fusion couldn't load this subtitle file.")

    def set_subtitle_preferences(self, language: str = "en", foreign_only: bool = False) -> None:
        self._subtitle_language = language.strip().lower() or "en"
        self._foreign_subtitles_only = foreign_only
        self._manual_subtitle = False
        self._write_option("slang", [self._subtitle_language])
        self._write_option("subs-with-matching-audio", "no" if foreign_only else "yes")
        self._select_preferred_subtitle()

    def _select_preferred_subtitle(self) -> None:
        if not self._video or self._manual_subtitle or self._loaded_entry != self._entry:
            return
        preferred = _language(self._subtitle_language)
        audio = next(
            (track for track in self.tracks if track.kind == "audio" and track.selected), None
        )
        main_language = _language(audio.language) if audio is not None else ""
        subtitles = [track for track in self.tracks if track.kind == "sub"]
        candidate: Track | None = None
        if not self._foreign_subtitles_only or main_language != preferred:
            candidate = next(
                (track for track in subtitles if _language(track.language) == preferred), None
            )
            if candidate is None:
                candidate = next(
                    (track for track in subtitles if track.external and not track.language), None
                )
        selected = next((track for track in subtitles if track.selected), None)
        if candidate != selected:
            self._set_subtitle_id(candidate.id if candidate else None)

    def set_subtitle_style(
        self,
        *,
        size: float,
        color: str,
        outline: float,
        background: str,
        position: float,
    ) -> None:
        border = "outline-and-shadow" if background.lower() == "#00000000" else "background-box"
        for option, value in (
            ("sub-font-size", size),
            ("sub-color", color),
            ("sub-outline-size", outline),
            ("sub-border-style", border),
            ("sub-back-color", background),
            ("sub-pos", position),
        ):
            self._write_option(option, value)

    def set_subtitle_delay(self, seconds: float) -> None:
        self._write_option("sub-delay", round(seconds, 1))

    def set_eq(self, state: EqState) -> None:
        self._eq = state
        self._schedule_eq()

    def _schedule_eq(self) -> None:
        if not self._closed and not self._eq_timer.isActive():
            self._eq_timer.start()

    def _apply_eq(self) -> None:
        if not self._ready_for_eq or not self.property("current-ao"):
            return
        levels = self._eq.levels_for(self._video)
        previous = self._applied_levels
        if previous == levels:
            return
        targets = (*FILTER_TARGETS, "volume@preamp")
        succeeded = True
        for index, (target, level) in enumerate(zip(targets, levels, strict=True)):
            if previous is not None and previous[index] == level:
                continue
            name, value = (
                ("volume", f"{level:g}dB")
                if target.startswith("volume")
                else ("gain", f"{level:g}")
            )
            succeeded = self._command("af-command", FILTER_LABEL, name, value, target) and succeeded
        if succeeded:
            self._applied_levels = levels

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._eq_timer.stop()
        self._seek_timer.stop()
        self._mpv.terminate()
