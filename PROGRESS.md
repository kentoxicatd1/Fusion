# Fusion implementation checklist

## Milestones

- [x] 1. Python and Qt setup, real audio and video playback proof, fixture generation, quality checks
- [x] 2. User settings, SQLite library, incremental scanning, folder management, live watching, and tests
- [x] 3. Music views, transport, search and sort, queue, playlists, and tests
- [x] 4. Live ten-band EQ, preamp and headroom, presets, response curve, and tests
- [x] 5. Video browser and playback, resume, viewed state, fullscreen, mini player, and tests
- [x] 6. Embedded and external subtitles, audio tracks, language preferences, styling, timing, and tests
- [x] 7. Dark and light themes, responsive layout, shortcuts, transitions, and Windows media controls
- [x] 8. Stress and performance checks, 80% core coverage, and Windows end-to-end bug bash
- [x] 9. Self-contained Windows x64 build and portable launch verification
- [x] 10. README and exact run and build instructions

## Verification

- [x] PySide6 and libmpv installed, libmpv 0.42.0 loaded on Windows 11
- [x] Generated audio, art, tagged and Unicode fixtures, corrupt files, 5,000-file library, and subtitle fixtures
- [x] Played generated audio and video against the actual Qt and libmpv runtime
- [x] Rendered embedded PGS and VobSub bitmaps and inspected captured frames
- [x] Scanner, database, settings, metadata, and watcher tests passed, including a 5,000-file scan
- [x] Scanned 20,000 generated songs while tracking Qt event loop responsiveness
- [x] Verified text subtitle tracks and exact dialogue after selection and seeking. Configured libmpv to preserve authored ASS/SSA styling
- [x] Verified library import, search, queue reordering, EQ, theme switching, and playback through the Fusion window
- [x] Verified persistence after a full restart
- [x] Verified fullscreen auto-hide, mini-player window state, keyboard navigation, and text-entry safeguards
- [x] Inspected dark and light layouts at 900×600 and rendered the layout offscreen at 3840×2160
- [x] Repeated 100 rapid track switches, adjusted EQ for 10 seconds, switched between audio and video, and removed a file during playback
- [x] Opened the Windows 11 package with a system-only PATH and verified bundled video metadata and thumbnail generation
- [x] Ruff, formatting, mypy, and full pytest suite clean with 40 tests and 91% core coverage

The release was verified on Windows 11 x64. Windows 10 and the source paths for macOS and Linux remain unverified on this host. EQ tests verify the live filter response and playback continuity. Physical-device output latency varies with the device and audio backend.
