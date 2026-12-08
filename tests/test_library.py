from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from threading import Event

import pytest
from pytestqt.qtbot import QtBot

from fusion.core import metadata as metadata_module
from fusion.core import scanner as scanner_module
from fusion.core.database import LibraryDatabase, MediaItem, MediaKind, path_key
from fusion.core.library import LibraryService
from fusion.core.metadata import MediaMetadata, disk_path, read_metadata
from fusion.core.scanner import LibraryScanner
from fusion.core.settings import Settings, cache_dir, config_dir, data_dir


def test_settings_persist_and_recover(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FUSION_HOME", str(tmp_path))
    assert data_dir() == tmp_path / "data"
    assert cache_dir() == tmp_path / "cache"
    settings = Settings()
    assert settings.path.parent == config_dir()
    assert settings.get("theme") == "dark"
    folders = settings.get("music_folders")
    folders.append("discarded")
    assert settings.get("music_folders") == []
    assert settings.get("future_key", True) is True
    settings.update({"music_folders": ["星の海"], "theme": "light", "volume": 61})
    assert Settings().get("music_folders") == ["星の海"]
    assert Settings().get("theme") == "light"
    assert Settings().get("volume") == 61
    assert "星の海" in settings.path.read_text(encoding="utf-8")
    settings.set("volume", 61)
    settings.path.write_text("[accidental truncation", encoding="utf-8")
    assert Settings().get("theme") == "dark"
    settings.path.write_text(json.dumps(["incorrect structure"]), encoding="utf-8")
    assert Settings().get("theme") == "dark"
    monkeypatch.delenv("FUSION_HOME")
    assert config_dir().is_absolute() and data_dir().is_absolute() and cache_dir().is_absolute()


def test_settings_retry_a_failed_write(tmp_path: Path) -> None:
    directory = tmp_path / "storage"
    directory.touch()
    path = directory / "settings.json"
    settings = Settings(path)
    settings.set("theme", "light")
    assert settings.get("theme") == "light"
    directory.unlink()
    settings.set("theme", "light")
    assert Settings(path).get("theme") == "light"


def test_database_search_sort_playlists_and_resume(tmp_path: Path) -> None:
    database = LibraryDatabase(tmp_path / "library.sqlite3")
    first = MediaItem(str(tmp_path / "first.mp3"), "music", "Straße", "Jörg", "Blue", 10, 100)
    sound = MediaItem(str(tmp_path / "sound.mp3"), "music", "Rain", "青い波", "夜", 5, 200)
    video = MediaItem(str(tmp_path / "view.mkv"), "video", "View", duration=60)
    database.upsert_items([first, sound, video])
    assert database.items("music", "STRASSE jÖRG") == [first]
    assert database.items("music", "青い波") == [sound]
    assert database.items("music", "夜") == [sound]
    assert database.items("music", sort="duration") == [sound, first]
    assert database.items("music", sort="date_added") == [sound, first]
    assert database.items("music", sort="title") == [sound, first]
    assert database.item(str(tmp_path / "missing.mp3")) is None

    playlist = database.create_playlist("  Travel ")
    with pytest.raises(ValueError, match="already exists"):
        database.create_playlist("TRAVEL")
    with pytest.raises(ValueError, match="cannot be empty"):
        database.create_playlist("   ")
    another = database.create_playlist("Rainy Day")
    with pytest.raises(ValueError, match="already exists"):
        database.rename_playlist(another, "Travel")
    database.rename_playlist(playlist, "Trip")
    assert database.playlists() == [(another, "Rainy Day"), (playlist, "Trip")]
    database.add_to_playlist(playlist, first.path)
    database.add_to_playlist(playlist, sound.path)
    database.add_to_playlist(playlist, video.path)
    database.add_to_playlist(playlist, first.path)
    assert database.playlist_items(playlist) == [first, sound]
    database.reorder_playlist(playlist, [sound.path, "missing", sound.path])
    assert database.playlist_items(playlist) == [sound, first]
    database.remove_from_playlist(playlist, first.path)
    assert database.playlist_items(playlist) == [sound]
    database.delete_playlist(playlist)
    assert database.playlist_items(playlist) == []

    assert database.resume(video.path) == (0, False)
    database.save_resume(video.path, -1)
    assert database.resume(video.path) == (0, False)
    database.save_resume(video.path, 14.5)
    assert LibraryDatabase(database.path).resume(video.path) == (14.5, False)
    database.save_resume(video.path, 0, watched=True)
    assert database.resume(video.path) == (0, True)
    saved_video = database.item(video.path)
    assert saved_video is not None and saved_video.watched
    database.remove_keys([path_key(video.path)])
    assert database.items("video") == []
    assert database.resume(video.path) == (0, False)


def test_real_audio_tags_art_and_video_thumbnail(tmp_path: Path, media_fixtures: Path) -> None:
    music = media_fixtures / "music"
    tagged = read_metadata(str(music / "tagged.mp3"), "music", tmp_path)
    assert (tagged.title, tagged.artist, tagged.album) == (
        "Northern Lights",
        "Blue Current",
        "Night Map",
    )
    assert tagged.duration == pytest.approx(12, abs=0.1)
    unicode_song = read_metadata(str(music / "無題.flac"), "music", tmp_path)
    assert (unicode_song.title, unicode_song.artist, unicode_song.album) == (
        "星の海",
        "青い波",
        "夜の地図",
    )
    no_tags = read_metadata(str(music / "untagged.wav"), "music", tmp_path)
    assert no_tags.title == "untagged"
    assert no_tags.duration == pytest.approx(12, abs=0.1)
    for file in ("corrupt.mp3", "zero-byte.flac"):
        assert read_metadata(str(music / file), "music", tmp_path) == MediaMetadata(Path(file).stem)
    cover_song = str(music / "cover.m4a")
    cover = read_metadata(cover_song, "music", tmp_path)
    assert cover.title == "Sea Glass"
    assert cover.artwork and Path(cover.artwork).read_bytes().startswith(b"\x89PNG")
    assert read_metadata(cover_song, "music", tmp_path).artwork == cover.artwork
    movie = read_metadata(str(media_fixtures / "videos" / "no-subtitles.mp4"), "video", tmp_path)
    assert movie.title == "The Valley"
    assert movie.duration == pytest.approx(12, abs=0.1)
    assert movie.artwork and Path(movie.artwork).read_bytes().startswith(b"\xff\xd8\xff")


def test_video_metadata_handles_cancel_corruption_and_missing_ffprobe(
    tmp_path: Path, media_fixtures: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = str(media_fixtures / "videos" / "no-subtitles.mp4")
    assert read_metadata(video, "video", tmp_path, lambda: True) == MediaMetadata("no-subtitles")
    corrupt = tmp_path / "corrupt.mkv"
    corrupt.write_bytes(b"not Matroska")
    assert read_metadata(str(corrupt), "video", tmp_path) == MediaMetadata("corrupt")
    monkeypatch.setattr(metadata_module, "media_tool", lambda name: None)
    assert read_metadata(video, "video", tmp_path) == MediaMetadata("no-subtitles")


def test_incremental_scanning_handles_overlapping_and_offline_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "Music"
    nested = root / "nested"
    nested.mkdir(parents=True)
    first = nested / "無題.FLAC"
    second = root / "same title.wav"
    video = root / "A video.MKV"
    unrelated = root / "README.txt"
    for file in (first, second, video, unrelated):
        file.write_bytes(b"")
    database = LibraryDatabase(tmp_path / "library.sqlite3")
    scanner = LibraryScanner(database, tmp_path / "cache")
    reads: list[str] = []

    def read(
        path: str, kind: MediaKind, cache: Path, cancelled: Callable[[], bool]
    ) -> MediaMetadata:
        reads.append(path)
        return MediaMetadata(Path(path).stem)

    monkeypatch.setattr(scanner_module, "read_metadata", read)
    result = scanner.scan([str(root), str(nested)], [str(root)])
    assert (result.discovered, result.updated, result.removed) == (3, 3, 0)
    assert set(reads) == {str(first), str(second), str(video)}
    initial = database.item(str(first))
    assert initial is not None

    reads.clear()
    assert scanner.scan([str(root)], [str(root)]).updated == 0
    assert not reads
    first.write_bytes(b"changed")
    assert scanner.scan([str(root)], [str(root)]).updated == 1
    assert reads == [str(first)]
    refreshed = database.item(str(first))
    assert refreshed is not None and refreshed.date_added == initial.date_added

    second.unlink()
    first.rename(nested / "renamed.flac")
    result = scanner.scan([str(root)], [str(root)])
    assert (result.discovered, result.updated, result.removed) == (2, 1, 2)
    assert scanner.scan([str(root)], []).removed == 1
    root.rename(tmp_path / "disconnected")
    offline = scanner.scan([str(root)], [])
    assert offline.unavailable == (str(root),)
    assert len(database.items("music")) == 1
    assert scanner.scan([], []).removed == 1


def test_scan_cancel_and_permissions_preserve_unseen_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "music"
    folder = root / "no access"
    folder.mkdir(parents=True)
    track = folder / "Hidden.mp3"
    track.touch()
    database = LibraryDatabase(tmp_path / "db.sqlite3")
    scanner = LibraryScanner(database, tmp_path / "cache")
    scanner.scan([str(root)], [])
    real_scandir = os.scandir

    def inaccessible(path: str) -> AbstractContextManager[Iterator[os.DirEntry[str]]]:
        if path == str(folder):
            raise PermissionError(path)
        return real_scandir(path)

    monkeypatch.setattr(scanner_module.os, "scandir", inaccessible)
    result = scanner.scan([str(root)], [])
    assert result.unavailable == (str(folder),)
    assert database.item(str(track)) is not None
    monkeypatch.setattr(scanner_module.os, "scandir", real_scandir)
    track.unlink()
    cancelled = Event()

    def stop_on_progress(percent: int, message: str) -> None:
        cancelled.set()

    result = scanner.scan([str(root)], [], cancel=cancelled, progress=stop_on_progress)
    assert result.cancelled and not result.removed
    assert database.item(str(track)) is not None
    assert scanner.scan([str(root)], []).removed == 1


def test_scan_survives_folder_disappearing_during_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "music"
    root.mkdir()
    track = root / "prior.mp3"
    track.touch()
    database = LibraryDatabase(tmp_path / "db.sqlite3")
    scanner = LibraryScanner(database, tmp_path / "cache")
    scanner.scan([str(root)], [])
    new_track = root / "new.mp3"
    new_track.touch()

    def unplug(
        path: str, kind: MediaKind, cache: Path, cancelled: Callable[[], bool]
    ) -> MediaMetadata:
        root.rename(tmp_path / "disconnected")
        return MediaMetadata(Path(path).stem)

    monkeypatch.setattr(scanner_module, "read_metadata", unplug)
    result = scanner.scan([str(root)], [])
    assert result.unavailable == (str(root),)
    assert result.updated == 0
    assert database.item(str(track)) is not None
    assert database.item(str(new_track)) is None


def test_long_path_scan(tmp_path: Path) -> None:
    root = tmp_path / "music"
    folder = root / ("a" * 150) / ("b" * 150)
    os.makedirs(disk_path(str(folder)))
    path = folder / "很長.wav"
    with open(disk_path(str(path)), "wb") as stream:
        stream.write(b"")
    database = LibraryDatabase(tmp_path / "long.sqlite3")
    scanner = LibraryScanner(database, tmp_path / "cache")
    assert scanner.scan([str(root)], []).updated == 1
    result = database.item(str(path))
    assert result is not None and result.title == "很長"


def test_watchdog_tracks_created_renamed_and_deleted_media(qtbot: QtBot, tmp_path: Path) -> None:
    root = tmp_path / "watched"
    root.mkdir()
    database = LibraryDatabase(tmp_path / "watched.sqlite3")
    service = LibraryService(database, tmp_path / "cache")
    try:
        with qtbot.waitSignal(service.finished, timeout=5_000):
            service.scan([str(root)], [])
            assert service.active
        assert not service.active
        initial = root / "new.flac"
        with qtbot.waitSignal(service.finished, timeout=8_000):
            initial.touch()
        assert database.item(str(initial)) is not None
        renamed = root / "새로운.flac"
        with qtbot.waitSignal(service.finished, timeout=8_000):
            initial.rename(renamed)
        assert database.item(str(initial)) is None
        assert database.item(str(renamed)) is not None
        with qtbot.waitSignal(service.finished, timeout=8_000):
            renamed.unlink()
        assert database.items("music") == []
        nested = root / "nested.album"
        nested_track = nested / "track.mp3"
        with qtbot.waitSignal(service.finished, timeout=8_000):
            nested.mkdir()
            nested_track.touch()
        assert database.item(str(nested_track)) is not None
        with qtbot.waitSignal(service.finished, timeout=8_000):
            nested.rename(tmp_path / "moved outside library")
        assert database.item(str(nested_track)) is None
    finally:
        service.close()


def test_library_reports_friendly_worker_error(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = LibraryService(LibraryDatabase(tmp_path / "db.sqlite3"), tmp_path / "cache")

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("scan IO failure")

    monkeypatch.setattr(LibraryScanner, "scan", fail)
    try:
        with qtbot.waitSignal(service.failed, timeout=5_000) as failure:
            service.scan([], [])
        assert failure.args == [
            "Fusion could not scan your folders. Check the folder locations and try again."
        ]
    finally:
        service.close()
