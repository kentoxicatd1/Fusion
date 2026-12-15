from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from time import monotonic, perf_counter
from wave import open as wave_open

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QFileDialog, QPushButton, QSlider, QToolButton
from pytestqt.qtbot import QtBot

from fusion.core.database import LibraryDatabase, MediaItem
from fusion.core.library import LibraryService
from fusion.core.playback import Playback
from fusion.core.settings import Settings
from fusion.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Iterator[MainWindow]:
    database = LibraryDatabase(tmp_path / "library.sqlite3")
    settings = Settings(tmp_path / "settings.json")
    engine = Playback(headless=True)
    library = LibraryService(database, tmp_path / "cache")
    player = MainWindow(database, settings, engine, library)
    qtbot.addWidget(player)
    with qtbot.waitSignal(library.finished):
        player.show()
    try:
        yield player
    finally:
        player.close()
        library.close()
        engine.close()


def test_fresh_window_adds_folder_and_filters_song_search(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert window.windowTitle() == "Fusion"
    assert window.minimumSize().width() == 900
    assert window.minimumSize().height() == 600
    add = window.findChild(QPushButton, "emptyAddFolder")
    assert add is not None and add.isVisible()
    folder = media_fixtures / "music"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(folder))
    qtbot.mouseClick(add, Qt.MouseButton.LeftButton)
    model = window.browser.table_model
    qtbot.waitUntil(
        lambda: any(item.title == "Northern Lights" for item in model.items), timeout=12000
    )
    assert window.settings.get("music_folders") == [str(folder)]
    window.search.setFocus()
    qtbot.keyClicks(window.search, "blue current northern")
    qtbot.waitUntil(lambda: [item.title for item in model.items] == ["Northern Lights"])
    window.search.setText("星の海")
    qtbot.waitUntil(lambda: [item.title for item in model.items] == ["星の海"])


def test_music_eq_and_video_subtitle_controls(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path
) -> None:
    song = MediaItem(str(media_fixtures / "music" / "tagged.mp3"), "music", "Northern Lights")
    video = MediaItem(str(media_fixtures / "videos" / "multitrack.mkv"), "video", "Valley")
    window.database.upsert_items([song, video])
    window.play_from(song, [song])
    qtbot.waitUntil(lambda: window.engine.position > 0.15, timeout=5000)
    window.show_page("eq")
    slider = window.findChild(QSlider, "eqBand31")
    assert slider is not None and slider.isVisible()
    slider.setValue(11)
    qtbot.waitUntil(lambda: (window.engine._applied_levels or (0.0,))[0] == 5.5)
    assert window.eq_page.state.bands[0] == 5.5
    assert window.engine.position > 0.15
    window.play_from(video, [video])
    menu = window.video_page.subtitles.menu()
    assert menu is not None
    qtbot.waitUntil(lambda: any("Signs & Songs" in action.text() for action in menu.actions()))
    labels = [action.text() for action in menu.actions()]
    assert any("English" in label and "SDH" in label for label in labels)
    assert any("Japanese" in label and "Signs & Songs" in label for label in labels)
    action = next(action for action in menu.actions() if "Signs & Songs" in action.text())
    action.trigger()
    window.engine.set_paused(True)
    window.engine.seek(2)
    qtbot.waitUntil(lambda: window.engine.property("sub-text") == "Star over the sea")


def test_ten_second_buttons_only_appear_in_the_video_player(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path
) -> None:
    song = MediaItem(str(media_fixtures / "music" / "tagged.mp3"), "music", "Northern Lights")
    video = MediaItem(str(media_fixtures / "videos" / "no-subtitles.mp4"), "video", "Valley")
    bar = window.now_bar
    assert bar.rewind.isHidden() and bar.skip.isHidden()
    window.play_from(song, [song])
    assert bar.rewind.isHidden() and bar.skip.isHidden()
    assert bar.previous.isVisible() and bar.play.isVisible() and bar.next.isVisible()
    window.play_from(video, [video, song])
    assert bar.rewind.isVisible() and bar.skip.isVisible()
    window.show_page("music")
    assert bar.rewind.isHidden() and bar.skip.isHidden()
    qtbot.mouseClick(bar.expand, Qt.MouseButton.LeftButton)
    assert bar.rewind.isVisible() and bar.skip.isVisible()
    engine = window.engine
    qtbot.waitUntil(lambda: engine.path == video.path and engine.position > 0.1)
    engine.set_paused(True)
    engine.seek(1)
    qtbot.waitUntil(lambda: abs(engine.position - 1) < 0.15)
    qtbot.mouseClick(bar.skip, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: abs(engine.position - 11) < 0.15)
    qtbot.mouseClick(bar.rewind, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: abs(engine.position - 1) < 0.15)
    assert engine.paused and window.current_item == video
    window.play_next()
    assert window.current_item == song
    assert bar.rewind.isHidden() and bar.skip.isHidden()


def test_search_icons_stay_centered(window: MainWindow, qtbot: QtBot) -> None:
    for theme in ("light", "dark"):
        window._change_theme(theme)
        window.search.setText("Fusion")
        buttons = window.search.findChildren(QToolButton)
        qtbot.waitUntil(lambda: all(button.isVisible() for button in buttons))
        assert len(buttons) == 2
        for button in buttons:
            assert abs(button.geometry().center().y() - window.search.rect().center().y()) <= 1


@pytest.mark.parametrize("use_button, exit_key", [(True, Qt.Key.Key_Escape), (False, Qt.Key.Key_F)])
def test_fullscreen_floats_controls_on_mouse_movement(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path, use_button: bool, exit_key: Qt.Key
) -> None:
    video = MediaItem(str(media_fixtures / "videos" / "no-subtitles.mp4"), "video", "Valley")
    window.play_from(video, [video])
    page = window.video_page
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    assert page.controls.isVisible() and window.now_bar.isVisible()

    if use_button:
        qtbot.mouseClick(page.fullscreen, Qt.MouseButton.LeftButton)
    else:
        qtbot.keyClick(window, Qt.Key.Key_F)
    assert window.isFullScreen()
    assert not page.controls.isVisible() and not window.now_bar.isVisible()
    qtbot.waitUntil(lambda: page.surface.size() == window.size())

    assert not page.overlay.isVisible()
    assert page.surface.cursor().shape() == Qt.CursorShape.BlankCursor
    bar = window.now_bar
    page.overlay._idle.setInterval(350)
    original = QCursor.pos()
    target = page.surface.mapToGlobal(page.surface.rect().center())
    if target == original:
        target += QPoint(10, 0)
    try:
        QCursor.setPos(target)
        qtbot.waitUntil(page.overlay.isVisible)
        assert page.surface.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert page.surface.size() == window.size()
        assert bar.seek.isVisible() and bar.play.isVisible() and bar.volume.isVisible()
        assert bar.rewind.isVisible() and bar.skip.isVisible()
        assert bar.rewind.x() < bar.play.x() < bar.skip.x()
        assert page.audio.isVisible() and page.subtitles.isVisible() and page.speed.isVisible()
        muted = bar.mute.isChecked()
        qtbot.mouseClick(bar.mute, Qt.MouseButton.LeftButton)
        assert bar.mute.isChecked() != muted
        window.subtitle_menu.popup(target)
        qtbot.waitUntil(window.subtitle_menu.isVisible)
        qtbot.wait(450)
        assert page.overlay.isVisible()
        window.subtitle_menu.close()
        qtbot.waitUntil(page.overlay.isHidden)
        assert page.surface.cursor().shape() == Qt.CursorShape.BlankCursor
        assert page.surface.size() == window.size()
    finally:
        QCursor.setPos(original)
    assert not page.controls.isVisible() and not window.now_bar.isVisible()
    muted = window.now_bar.mute.isChecked()
    qtbot.keyClick(window, Qt.Key.Key_M)
    assert window.now_bar.mute.isChecked() != muted
    assert not page.controls.isVisible() and not window.now_bar.isVisible()

    qtbot.keyClick(window, exit_key)
    assert not window.isFullScreen()
    assert page.controls.isVisible() and window.now_bar.isVisible()
    assert bar.isAncestorOf(bar.play) and page.controls.isAncestorOf(page.fullscreen)
    assert bar.isAncestorOf(bar.rewind) and bar.isAncestorOf(bar.skip)
    assert not page.overlay.isVisible()
    assert page.surface.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_video_position_and_preferences_survive_window_restart(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path, tmp_path: Path
) -> None:
    settings = window.settings
    database = window.database
    video = MediaItem(str(media_fixtures / "videos" / "no-subtitles.mp4"), "video", "Valley")
    settings.set("video_folders", [str(Path(video.path).parent)])
    database.upsert_items([video])
    window.play_from(video, [video])
    qtbot.waitUntil(lambda: window.engine.position > 0.2, timeout=5000)
    window.engine.seek(6)
    window.engine.set_paused(True)
    qtbot.waitUntil(lambda: abs(window.engine.position - 6) < 0.15)
    window.preferences.theme_picker.setCurrentIndex(1)
    window.resize(945, 635)
    window.close()

    reloaded = Settings(settings.path)
    assert reloaded.get("theme") == "light"
    seconds, watched = database.resume(video.path)
    assert abs(seconds - 6) < 0.15 and not watched
    fresh_engine = Playback(headless=True)
    service = LibraryService(database, tmp_path / "cache")
    fresh = MainWindow(database, reloaded, fresh_engine, service)
    qtbot.addWidget(fresh)
    fresh.show()
    try:
        assert fresh.size().width() == 945
        assert fresh.size().height() == 635
        assert fresh.preferences.theme_picker.currentData() == "light"
        assert fresh.settings.get("last_played") == video.path
    finally:
        fresh.close()
        service.close()
        fresh_engine.close()


@pytest.mark.stress
def test_continuous_eq_edits_and_one_hundred_skips(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path
) -> None:
    paths = [media_fixtures / "music" / name for name in ("tagged.mp3", "無題.flac", "cover.m4a")]
    songs = [MediaItem(str(path), "music", path.stem) for path in paths]
    window.database.upsert_items(songs)
    window.play_from(songs[0], songs)
    window.queue.repeat = "all"
    qtbot.waitUntil(lambda: window.engine.position > 0.15, timeout=5000)
    window.show_page("eq")
    changes = 0
    end = monotonic() + 10
    slider = window.eq_page.sliders[1]
    slider.setSliderDown(True)
    while monotonic() < end:
        slider.setSliderPosition(changes % 49 - 24)
        changes += 1
        qtbot.wait(15)
    slider.setSliderDown(False)
    assert changes > 250
    assert window.engine.path == songs[0].path and window.engine.position > 9

    checkpoint = perf_counter()
    for index in range(100):
        window.play_next()
        if index % 5 == 0:
            qtbot.wait(3)
    assert perf_counter() - checkpoint < 10
    assert window.current_item == songs[1]
    qtbot.waitUntil(
        lambda: window.engine.path == songs[1].path and window.engine.position > 0.1, timeout=6000
    )
    assert len(window.engine.property("playlist")) <= 3

    video = MediaItem(str(media_fixtures / "videos" / "multitrack.mp4"), "video", "Valley")
    window.play_from(video, [video])
    qtbot.waitUntil(
        lambda: window.engine.path == video.path and window.engine.position > 0.1, timeout=6000
    )
    window.play_from(songs[2], songs)
    qtbot.waitUntil(
        lambda: window.engine.path == songs[2].path and window.engine.position > 0.1, timeout=6000
    )


@pytest.mark.stress
def test_large_scan_keeps_qt_event_loop_running(
    window: MainWindow, qtbot: QtBot, tmp_path: Path
) -> None:
    folder = tmp_path / "Large library"
    folder.mkdir()
    content = BytesIO()
    with wave_open(content, "wb") as sample:
        sample.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        sample.writeframes(b"\0\0" * 160)
    for index in range(5000):
        (folder / f"Song {index:04d}.wav").write_bytes(content.getbuffer())
    heartbeats = []
    heartbeat = QTimer(interval=20)
    heartbeat.timeout.connect(lambda: heartbeats.append(monotonic()))
    heartbeat.start()
    try:
        with qtbot.waitSignal(window.library.finished, timeout=45_000):
            window.preferences.add_folder("music", str(folder))
        assert len(window.database.items("music")) == 5000
        assert len(heartbeats) >= 5
        assert max(b - a for a, b in zip(heartbeats, heartbeats[1:])) < 0.5
    finally:
        heartbeat.stop()


@pytest.mark.stress
def test_deleting_a_playing_file_keeps_fusion_usable(
    window: MainWindow, qtbot: QtBot, media_fixtures: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "Watched music"
    folder.mkdir()
    playing_file = folder / "playing.wav"
    remaining_file = folder / "remaining.wav"
    source = media_fixtures / "music" / "untagged.wav"
    copyfile(source, playing_file)
    copyfile(source, remaining_file)
    with qtbot.waitSignal(window.library.finished, timeout=12000):
        window.preferences.add_folder("music", str(folder))
    playing = window.database.item(str(playing_file))
    remaining = window.database.item(str(remaining_file))
    assert playing is not None and remaining is not None
    window.play_from(playing, [playing, remaining])
    qtbot.waitUntil(lambda: window.engine.position > 0.2, timeout=5000)
    playing_file.unlink()
    qtbot.waitUntil(lambda: window.database.item(str(playing_file)) is None, timeout=12000)
    window.play_next()
    qtbot.waitUntil(
        lambda: window.engine.path == remaining.path and window.engine.position > 0.2,
        timeout=5000,
    )
