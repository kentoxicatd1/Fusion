from __future__ import annotations

import math
from array import array
from collections.abc import Iterator
from pathlib import Path
from statistics import mean

import pytest
from pytestqt.qtbot import QtBot

from fusion.core.equalizer import FLAT, FREQUENCIES, MPV_FILTER, EqState, response_db
from fusion.core.playback import Playback, Track


@pytest.fixture
def player(qtbot: QtBot) -> Iterator[Playback]:
    playback = Playback(headless=True)
    try:
        yield playback
    finally:
        playback.close()


def _open(
    qtbot: QtBot, player: Playback, path: Path, video: bool = False, start: float = 0
) -> None:
    with qtbot.waitSignal(player.loaded, timeout=4500):
        player.open(path, start=start, video=video)


def _subtitle_tracks(player: Playback) -> list[Track]:
    return [track for track in player.tracks if track.kind == "sub"]


def _seek_settled_at(player: Playback, target: float, tolerance: float) -> bool:
    if player.property("seeking") is not False:
        return False
    position = player.property("time-pos")
    return (
        isinstance(position, (float, int))
        and abs(position - target) <= tolerance
        and abs(player.position - position) <= 0.005
    )


def test_audio_play_pause_seek_volume_speed_and_next(
    qtbot: QtBot, player: Playback, media_fixtures: Path
) -> None:
    first = media_fixtures / "music" / "tagged.mp3"
    second = media_fixtures / "music" / "無題.flac"
    _open(qtbot, player, first)
    qtbot.waitUntil(lambda: player.position > 0.25)
    player.set_paused(True)
    assert player.paused and player.property("pause") is True
    player.seek(3.0)
    qtbot.waitUntil(lambda: _seek_settled_at(player, 3, 0.1))
    stopped_at = player.position
    qtbot.wait(120)
    assert player.position == pytest.approx(stopped_at, abs=0.02)
    player.seek(-0.5, relative=True)
    qtbot.waitUntil(lambda: _seek_settled_at(player, 2.5, 0.15))
    player.set_speed(1.25)
    player.set_volume(37)
    player.set_muted(True)
    assert player.property("speed") == pytest.approx(1.25)
    assert player.property("volume") == pytest.approx(37)
    assert player.property("mute") is True
    player.prepare_next(second)
    entry = player.property("playlist")[-1]["id"]
    _open(qtbot, player, second)
    assert player.property("playlist")[0]["id"] == entry
    assert not player.paused
    qtbot.waitUntil(lambda: player.position > 0.25)
    with qtbot.waitSignal(player.stopped):
        player.stop()
    assert player.path is None and player.position == 0 and player.paused


def test_real_equalizer_updates_all_bands_without_rebuilding_or_restarting(
    qtbot: QtBot, player: Playback, media_fixtures: Path
) -> None:
    _open(qtbot, player, media_fixtures / "music" / "untagged.wav")
    qtbot.waitUntil(lambda: player.position > 0.25)
    graph = player.property("af")
    assert len(graph) == 1 and graph[0]["enabled"]
    assert all(f"f={frequency}:" in graph[0]["params"]["graph"] for frequency in FREQUENCIES)
    current = player.property("playlist")[0]["id"]
    position = player.position
    state = EqState(bands=(-8, 2, -3.5, 6, 0.5, -5, 3.5, 6, -12, 12), preamp=-4.5)
    with qtbot.assertNotEmitted(player.loaded):
        player.set_eq(state)
        qtbot.waitUntil(lambda: player._applied_levels == (*state.bands, state.preamp), timeout=500)
        qtbot.waitUntil(lambda: player.position > position + 0.25)
    assert player.property("af") == graph
    assert player.property("playlist")[0]["id"] == current
    assert player.position < position + 1.5

    player.set_eq(EqState(bands=state.bands, preamp=state.preamp, music_only=True))
    _open(qtbot, player, media_fixtures / "videos" / "no-subtitles.mp4", video=True)
    qtbot.waitUntil(lambda: player._applied_levels == (*FLAT, 0))


def test_live_equalizer_changes_the_actual_pcm_signal(
    qtbot: QtBot, media_fixtures: Path, tmp_path: Path
) -> None:
    capture = tmp_path / "filtered.pcm"
    # The normal PCM output runs as fast as decoding. Pace samples only for this capture
    # so the filter can be controlled while it produces audio, without an audio device.
    player = Playback(
        headless=True,
        options={
            "ao": "pcm",
            "ao_pcm_file": str(capture),
            "ao_pcm_waveheader": False,
            "audio_format": "s16",
            "audio_channels": "mono",
            "af": MPV_FILTER.replace("aresample=48000", "arealtime=limit=0.25,aresample=48000"),
        },
    )
    try:
        _open(qtbot, player, media_fixtures / "music" / "untagged.wav")
        qtbot.waitUntil(lambda: capture.exists() and capture.stat().st_size > 60_000, timeout=5000)
        state = EqState(bands=(*FLAT[:4], 8, *FLAT[5:]), preamp=-2)
        player.set_eq(state)
        qtbot.waitUntil(
            lambda: player._applied_levels == state.levels_for(video=False), timeout=4500
        )
        initial_size = capture.stat().st_size
        qtbot.waitUntil(lambda: capture.stat().st_size > initial_size + 120_000, timeout=6000)
    finally:
        player.close()
    samples = array("h")
    samples.frombytes(capture.read_bytes())
    initial = mean(sample * sample for sample in samples[4800:24_000])
    filtered = mean(sample * sample for sample in samples[-28_800:-4800])
    assert 10 * math.log10(filtered / initial) == pytest.approx(response_db(state, 440), abs=0.3)


def test_embedded_subtitle_labels_switching_and_foreign_only_preference(
    qtbot: QtBot, player: Playback, media_fixtures: Path
) -> None:
    clip = media_fixtures / "videos" / "multitrack.mkv"
    _open(qtbot, player, clip, video=True)
    subtitles = _subtitle_tracks(player)
    assert [(track.language, track.codec, track.label) for track in subtitles] == [
        ("eng", "subrip", "English — SDH"),
        ("jpn", "ass", "Japanese — Signs & Songs"),
    ]
    assert [track.language for track in player.tracks if track.kind == "audio"] == ["eng", "jpn"]
    assert player.property("sid") == subtitles[0].id
    player.seek(2.0)
    qtbot.waitUntil(lambda: player.property("sub-text") == "A light in the valley")
    player.select_subtitle(subtitles[1].id)
    player.seek(2.0)
    qtbot.waitUntil(lambda: player.property("sub-text") == "Star over the sea")
    assert player.position < 4
    player.select_subtitle(None)
    assert player.property("sid") is False

    player.set_subtitle_preferences(language="en", foreign_only=True)
    _open(qtbot, player, clip, video=True)
    assert player.property("sid") is False
    japanese_audio = next(
        track for track in player.tracks if track.kind == "audio" and track.language == "jpn"
    )
    player.select_audio(japanese_audio.id)
    qtbot.waitUntil(lambda: player.property("sid") == subtitles[0].id)


def test_mp4_bitmap_external_and_missing_subtitles(
    qtbot: QtBot, player: Playback, media_fixtures: Path, tmp_path: Path
) -> None:
    video = media_fixtures / "videos"
    _open(qtbot, player, video / "multitrack.mp4", video=True)
    subs = _subtitle_tracks(player)
    assert [(track.language, track.codec) for track in subs] == [
        ("eng", "mov_text"),
        ("jpn", "mov_text"),
    ]
    player.seek(2)
    qtbot.waitUntil(lambda: player.property("sub-text") == "A light in the valley")

    _open(qtbot, player, video / "bitmap-tracks.mkv", video=True)
    subs = _subtitle_tracks(player)
    assert [(track.language, track.codec) for track in subs] == [
        ("eng", "hdmv_pgs_subtitle"),
        ("jpn", "dvd_subtitle"),
    ]
    for track in subs:
        player.select_subtitle(track.id)
        assert player.property("sid") == track.id
        player.seek(2)

    _open(qtbot, player, video / "external.mp4", video=True)
    assert any(track.external for track in _subtitle_tracks(player))
    player.seek(2)
    qtbot.waitUntil(lambda: player.property("sub-text") == "A subtitle from the sidecar")

    _open(qtbot, player, video / "no-subtitles.mp4", video=True)
    assert not _subtitle_tracks(player)
    manual = tmp_path / "字幕.srt"
    manual.write_text("1\n00:00:01,000 --> 00:00:04,000\nManual subtitle\n", encoding="utf-8")
    player.add_subtitle(manual)
    qtbot.waitUntil(lambda: any(track.external for track in _subtitle_tracks(player)))
    player.seek(2)
    qtbot.waitUntil(lambda: player.property("sub-text") == "Manual subtitle")
    player.set_subtitle_style(
        size=36, color="#EEFFCC", outline=2, background="#80909090", position=72
    )
    player.set_subtitle_delay(0.29)
    assert player.property("sub-font-size") == pytest.approx(36)
    assert player.property("sub-outline-size") == pytest.approx(2)
    assert player.property("sub-border-style") == "background-box"
    assert player.property("sub-pos") == pytest.approx(72)
    assert player.property("sub-delay") == pytest.approx(0.3)


def test_gapless_auto_advance_and_native_transport(
    qtbot: QtBot, player: Playback, media_fixtures: Path
) -> None:
    first = media_fixtures / "music" / "tagged.mp3"
    second = media_fixtures / "music" / "untagged.wav"
    _open(qtbot, player, first, start=11)
    player.prepare_next(second)
    successor_id = player.property("playlist")[-1]["id"]
    player.ended.connect(lambda: player.open(second))
    with (
        qtbot.waitSignal(player.loaded, timeout=3500),
        qtbot.assertNotEmitted(player.next_requested),
    ):
        qtbot.waitUntil(lambda: player.path == str(second), timeout=3500)
    assert player.property("playlist")[0]["id"] == successor_id

    player.prepare_next(None, previous=first)
    prior_id = player.property("playlist")[0]["id"]
    player.previous_requested.connect(lambda: player.open(first))
    with qtbot.waitSignal(player.loaded, timeout=3500):
        player._mpv.command("playlist-prev")
    assert player.path == str(first)
    assert player.property("playlist")[0]["id"] == prior_id
    player.prepare_next(second)
    successor_id = player.property("playlist")[-1]["id"]
    player.next_requested.connect(lambda: player.open(second))
    with qtbot.waitSignal(player.loaded, timeout=3500), qtbot.assertNotEmitted(player.ended):
        player._mpv.command("playlist-next")
    assert player.path == str(second)
    assert player.property("playlist")[0]["id"] == successor_id
    with qtbot.waitSignal(player.stopped, timeout=2000):
        player._mpv.command("stop")
    assert player.path is None


def test_start_offset_restores_position_and_corrupt_media_reports_failure(
    qtbot: QtBot, player: Playback, media_fixtures: Path
) -> None:
    video = media_fixtures / "videos" / "no-subtitles.mp4"
    _open(qtbot, player, video, video=True, start=5.34)
    qtbot.waitUntil(lambda: 5.3 < player.position < 6.3)
    assert player.duration == pytest.approx(12, abs=0.1)
    with qtbot.waitSignal(player.failed, timeout=3500):
        player.open(media_fixtures / "music" / "corrupt.mp3")
    assert player.paused
