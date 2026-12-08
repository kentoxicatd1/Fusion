# Fusion development log

## Project decisions

- **Project layout**. Fusion’s Python and Qt application lives under `fusion/` and builds to `dist/Windows-x64/Fusion/`.
- **Media runtime**. The Windows portable build uses x64 libmpv 0.42.0 and the FFmpeg 8.1.1 Essentials tools. The build preparation script pins and checks both archive digests. The package uses a directory layout so it can start directly and the native libraries can be replaced.
- **Fixtures**. Tests generate their own media. Distinct text lines exercise switching and timing. Synthetic PGS and VobSub packets render simple, distinct bitmaps so subtitle decoders can be validated without using material from a commercial disc.

## Bugs found and corrected

| Bug | Root cause | Fix |
| --- | --- | --- |
| Pytest failed to import the fixture generator | The console entry point resolved the installed Fusion package without the workspace build scripts on its Python import path | Added the workspace root to pytest's configured import path |
| The first native smoke probe waited until playback finished | The python-mpv `wait_for_playback` helper waits for the active item to finish | Checked the actual filename and advancing `time-pos` instead |
| Bitmap verification reported a mismatch on a transparent pixel | GPU dithering changes the least-significant bits of repeated screenshots | Asserted color ranges at opaque and transparent pixels that distinguish the expected PGS and VobSub shapes. Ran the graphics smoke test in an isolated process so pytest's Windows exception reporting does not mislabel handled native renderer exceptions as crashes |
| Removed directories could stay in the library | Windows Watchdog can report removed directories as file events | Debounced reconciliation also handles delete notifications whose paths have no recognized extension |
| A disconnected or inaccessible folder could look empty | Media discovery could not distinguish a scan failure from deletion | An incomplete directory protects existing records. Scanning resumes when the drive is available again |
| Some long Windows paths exceeded legacy file limits | Media probing and file access did not always use the extended path namespace | Normalize disk access for long paths while retaining friendly library paths |
| A failed settings write could suppress a retry | In-memory state had already advanced while the last-saved file had not changed | Keep pending changes eligible for another atomic save |
| A disappearing volume could add a stale library item | A file discovered earlier could be removed during metadata reading | Check for continued file availability before committing new records |
| Windows pytest printed native fault diagnostics during working playback and could fault while writing the trace | CPython's Windows `faulthandler` intercepts first-chance structured exceptions from the MinGW libmpv build, including handled exceptions | Disable that diagnostic handler for the Windows test session. A real process crash still fails the run. The native render test independently checks the child exit code and output |
| Changing subtitle timing could switch away from a manually chosen track | Timing changes and language changes both reapplied the automatic selection rules | Reapply the language rules when the language or foreign-audio preference changes |
| A subtitle or audio change could take precedence over an immediate user seek | mpv performs an internal refresh seek when switching tracks | Defer the user seek until the refresh has settled |
| EQ commands could arrive before the audio graph was ready after a load | mpv can publish a loaded event before the initialized output starts processing | Apply the saved gains after the playback restart event and update the live filters thereafter |
| Windows media transport buttons could bypass Fusion's visible queue | The system overlay invokes mpv's playlist commands directly | Associate preloaded native entries with their Fusion queue neighbors and synchronize when a system button starts one |
| The native pause test occasionally compared an in-progress seek against its settled timestamp | mpv first reports the requested clock, then resolves the next decoded timestamp | Wait until the seek is settled and Fusion has received the native position. Keep the original pause stability assertion |
| Mini mode could lose keyboard focus | Changing the always-on-top flag temporarily hides and reopens the Qt window | Reactivate Fusion after showing it in mini mode |
| A playback shortcut could intercept typing | A key event can target a text widget before the global focus widget changes | Check both the target and the focus widget before consuming playback keys |
| Starting a drag on queue and playlist rows could fail | The item model did not advertise drag-capable rows | Mark valid rows as draggable |
| The EQ toolbar could crowd controls beside the queue at minimum window size | The preset and toggle controls were laid out on a single row | Wrap the toolbar into two rows when the EQ pane is narrower than 515 pixels |

## Windows verification

- Full suite on Windows 11 x64 with Python 3.11 and libmpv 0.42.0. **40 tests passed in 41.32 seconds.** Ruff lint, Ruff formatting, and mypy passed.
- Core coverage was **91%** overall, including database 99%, EQ 100%, library watcher 87%, metadata 82%, playback 90%, queue 96%, runtime 90%, scanner 92%, and settings 86%.
- The 5,000-song database opened in **0.96–2.15 seconds** across three packaged launches. Indexing 5,000 generated WAV files took **4.47 seconds** in a separate scan. Indexing the same unchanged collection took **0.064 seconds** in the scanner benchmark.
- A separate full scan indexed **20,000** generated tracks in **28.0 seconds**. The longest interval observed by a 20 ms Qt timer during that scan was **47 ms**.
- In a separate native playback stress probe, 100 rapid source changes took **1.50 seconds**. Private process memory grew from **43.87 to 44.97 MiB** and the last item continued to play. The automated UI stress test also exercised the visible queue, a 10-second EQ edit, and a music-to-video-to-music transition.
- The PCM response test captures real libmpv output and checks the expected gain change while a track plays. Output buffering and audible response time depend on the device.
- The final package indexed six generated audio entries and five generated video entries with development tools excluded from PATH. All five videos received thumbnails. The portable ZIP passed CRC verification and contains the same executable and media runtime as the verified folder build.
- Restore testing exposed an open SQLite handle during backup cleanup on Windows. Closing the connection released the file, and the restored database passed `quick_check`.
