import subprocess
import sys
from pathlib import Path
from time import monotonic

from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from fusion.core.runtime import configure_native_libraries


def test_audio_and_bitmap_subtitles_render_in_native_widget(
    media_fixtures: Path, tmp_path: Path
) -> None:
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(media_fixtures), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def render_bitmap_tracks(media_fixtures: Path, tmp_path: Path) -> None:
    configure_native_libraries()
    import mpv

    app = QApplication([])
    window = QWidget()
    window.resize(640, 360)
    window.show()
    app.processEvents()
    backend = {"gpu_context": "d3d11"} if sys.platform == "win32" else {}
    player = mpv.MPV(wid=int(window.winId()), ao="null", terminal=False, sub_auto="no", **backend)

    def wait_until(predicate) -> None:
        expires = monotonic() + 5
        while not predicate():
            assert monotonic() < expires, "Playback did not reach the expected state."
            QTest.qWait(20)

    try:
        player.play(str(media_fixtures / "music" / "tagged.mp3"))
        wait_until(lambda: (player.time_pos or 0) > 0.2)
        assert player.duration > 11
        assert player.metadata["title"] == "Northern Lights"

        player.play(str(media_fixtures / "videos" / "bitmap-tracks.mkv"))
        wait_until(lambda: player.filename == "bitmap-tracks.mkv" and (player.time_pos or 0) > 0.25)
        player.pause = True
        images = []
        for track_id in ("no", 1, 2):
            player.sid = track_id
            player.seek(2, "absolute+exact")
            wait_until(lambda: abs((player.time_pos or 0) - 2) < 0.05 and not player.seeking)
            QTest.qWait(120)
            screenshot = tmp_path / f"subtitle-{track_id}.png"
            player.command("screenshot-to-file", str(screenshot), "subtitles")
            image = QImage(str(screenshot))
            assert not image.isNull()
            images.append(image)

        baseline, pgs, vobsub = images
        assert baseline.pixelColor(160, 141).red() < 32
        assert pgs.pixelColor(160, 141).red() > 224
        assert pgs.pixelColor(160, 141).blue() < 120
        assert pgs.pixelColor(160, 146).red() < 32
        assert vobsub.pixelColor(160, 146).red() > 224
        assert vobsub.pixelColor(160, 146).blue() > 224
    finally:
        player.terminate()


if __name__ == "__main__":
    render_bitmap_tracks(Path(sys.argv[1]), Path(sys.argv[2]))
