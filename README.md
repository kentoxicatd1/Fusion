# Fusion

Fusion plays local music and video on Windows and Android. The desktop player uses Qt for the interface, libmpv for playback, and a local SQLite library. Dark is the default theme. Light is available under **Settings → Appearance**.

## Run on Android

1. Download the [Fusion 1.1.0 APK](https://github.com/kentoxicatd1/Fusion/releases/download/android-v1.1.0/Fusion-Android-1.1.0.apk) on a phone running Android 8.0 or later.
2. Open the APK and select **Install** or **Update**.
3. Tap **Add folder** to choose your music and videos. Open **Settings → Equalizer** to adjust the ten bands, preamp, and presets.

See the [Android guide and source](mobile/) for playback controls, build instructions, and differences from the desktop player. The [Android release](https://github.com/kentoxicatd1/Fusion/releases/tag/android-v1.1.0) includes the SHA-256 checksum.

## Run on Windows

1. Download the [Fusion Windows x64 ZIP](https://github.com/kentoxicatd1/Fusion/releases/latest/download/Fusion-Windows-x64.zip).
2. Right-click the ZIP in File Explorer and choose **Extract All**.
3. Open the extracted **Fusion** folder and double-click **Fusion.exe**. Keep the `_internal` folder beside it.

The portable build includes Python, Qt, libmpv, FFmpeg, and ffprobe. Release notes and the SHA-256 checksum are available on the [releases page](https://github.com/kentoxicatd1/Fusion/releases).

In Fusion, open **Settings** and add your music and video folders under **Library folders**. You can also use **Add folder** on an empty library page. Fusion indexes subfolders, scans changed files, and watches the selected folders for changes. The scan indicator includes a cancel button.

The portable build targets Windows 10 x64 (1809 or later) and Windows 11 x64. [Qt platform requirements](https://doc.qt.io/qt-6.12/windows.html)

## Playback and library

- Browse songs, albums, artists, folders, playlists, and video thumbnails. Search by title, artist, or album, and sort by title, artist, album, duration, or date added.
- Activate a song or video to play it. In the video player, use **−10s** and **+10s** beside Play to jump back or forward ten seconds. The bottom bar shows artwork and playback progress and opens the queue or expanded player. Drag queue and playlist rows to reorder them. Right-click a song to add it to a playlist.
- Open **Equalizer** for ten bands from 31 Hz through 16 kHz, a preamp, and a live response graph. Choose a built-in preset, save your own, or turn on **Music only**. Changes go to the active libmpv filters during playback. A limiter controls peaks after the EQ and preamp.
- On a video, use the playback controls for speed, audio tracks, subtitles, fullscreen, and an always-on-top mini player. In fullscreen, move the mouse to reveal the cursor and floating controls. Both hide after three seconds of inactivity. Click the exit fullscreen button or press **Esc** or **F** to return to the window. Fusion remembers each video’s position and offers to resume it. You can mark videos as watched from the library.
- The subtitle menu switches among embedded SubRip, ASS/SSA, MP4 timed text, PGS, and VobSub. Fusion also finds matching subtitle sidecars and opens manually selected subtitle files. Set the preferred language, style, vertical position, and timing under **Settings → Subtitles**. ASS/SSA tracks keep their authored styling.

Music extensions include MP3, FLAC, WAV, M4A, AAC, OGG, Opus, WMA, ALAC, and AIFF. Video extensions include MP4, MKV, AVI, MOV, WebM, WMV, M4V, TS, and FLV. Playback depends on the codec and the integrity of the file.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| Space | Play or pause |
| Left / Right | Seek backward or forward |
| Up / Down | Raise or lower volume |
| F / Esc | Toggle or exit video fullscreen |
| M | Mute or unmute |
| N / P | Next or previous item |
| S | Cycle subtitle tracks and Off |
| Ctrl+F | Focus library search |
| `[` / `]` | Shift subtitle timing by −0.1 / +0.1 seconds |
| Media play, pause, next, previous | Control playback from a supported keyboard |

Playback shortcuts stay out of text entry fields. Windows also exposes playback through its system media controls.

## Run from source or rebuild

From the workspace root on Windows x64, use Python 3.11 and [uv](https://docs.astral.sh/uv/):

```powershell
uv sync --locked
uv run python -m scripts.prepare_windows
uv run python -m fusion
```

The native preparation command downloads and verifies the pinned Windows media archives. To produce a fresh standalone folder:

```powershell
uv run pyinstaller --noconfirm --distpath dist/Windows-x64 Fusion.spec
```

The resulting `dist/Windows-x64/Fusion` folder is portable as a unit. From source on Linux, install libmpv, FFmpeg and ffprobe through your distribution and run `uv sync --locked` then `uv run python -m fusion`. Fusion uses X11 window embedding for video on Linux. The source can also use the system libmpv and FFmpeg on macOS, where libmpv displays video in a separate native window. The release was verified on Windows 11 x64. The system media overlay is implemented for Windows.

## Verification

```powershell
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest --cov
uv run python -m scripts.generate_fixtures
```

The fixture generator creates its media under `artifacts/test-media` by default. Tests generate their own small fixtures in temporary folders, and the stress tests exercise a 5,000-item collection. See [PROGRESS.md](PROGRESS.md) for milestone status and [DEVLOG.md](DEVLOG.md) for verification details.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Portable Fusion fails to start | Extract the complete build. Confirm `Fusion.exe` and `_internal` are in the same folder. For a source launch, run the native preparation command. |
| New files are missing | Check the appropriate Music or Video folder list. Reconnect any offline drive and use **Rescan library**. |
| A file opens with no picture or sound | Check the file’s audio or subtitle selection and try a known-good file in the same library. Corrupt files may still have a library entry based on their filename. |
| A matching subtitle appears out of sync | Use `[` or `]` during playback, or set the offset under **Settings → Subtitles**. |

On Windows, settings live in `%APPDATA%\Fusion\settings.json`. The library and rotating `fusion.log` live in `%LOCALAPPDATA%\Fusion`. `FUSION_HOME` directs Fusion to use `config`, `data`, and `cache` directories under a separate profile root. `FUSION_MEDIA_RUNTIME` can point a source run to a directory containing compatible media binaries.

## License

Fusion is licensed under the GNU General Public License, version 3. Third-party components retain their respective licenses. [Fusion license](LICENSE) · [Third-party components and source](THIRD_PARTY.md)
