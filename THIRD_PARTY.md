# Third-party components

The Windows portable build includes these unmodified media binaries and the upstream license texts. Fusion invokes FFmpeg and ffprobe as separate processes. The libmpv DLL is replaceable in the `native` directory under `_internal`.

- libmpv 0.42.0 is the upstream x86-64 LGPL build. Source and build scripts are available in the same tagged repository. [Release](https://github.com/mpv-player/mpv/releases/tag/v0.42.0), [source](https://github.com/mpv-player/mpv/tree/v0.42.0), [build workflow](https://github.com/mpv-player/mpv/tree/v0.42.0/.github/workflows)
- FFmpeg 8.1.1 and ffprobe are from Gyan’s Windows x86-64 Essentials build, licensed under GPLv3. The packaged FFmpeg README includes the build configuration and identifies the exact FFmpeg source revision. [Binary release](https://github.com/GyanD/codexffmpeg/releases/tag/8.1.1), [FFmpeg source at the build revision](https://github.com/FFmpeg/FFmpeg/commit/239f2c733d)
- Qt and PySide6 are available under the LGPLv3, GPL, or commercial licenses. The portable build uses the LGPL runtime distribution from PyPI. [Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html), [source](https://code.qt.io/cgit/pyside/pyside-setup.git/)
- Python wrapper and project dependencies are listed with exact versions in `uv.lock`. [python-mpv](https://github.com/jaseg/python-mpv), [Mutagen](https://github.com/quodlibet/mutagen), [Watchdog](https://github.com/gorakhargosh/watchdog), [Python](https://www.python.org/downloads/source/), [PyInstaller](https://pyinstaller.org/en/stable/license.html)

## Fusion 1.0.1 sources and build

The release tag contains Fusion’s GPLv3 source, the PyInstaller specification, the dependency lockfile, and the native runtime preparation script. The script identifies the exact libmpv and FFmpeg archives and verifies their SHA-256 hashes. [Fusion v1.0.1 source](https://github.com/kentoxicatd1/Fusion/tree/v1.0.1), [build instructions](https://github.com/kentoxicatd1/Fusion/blob/v1.0.1/README.md#run-from-source-or-rebuild)

Third-party notices are included under `_internal/licenses` in the Windows download. The Python 3.11.15 runtime, Qt 6.12.1, and Qt for Python 6.12.1 sources are available upstream. Python dependency source archive URLs and checksums, where provided by the package publisher, are recorded alongside the corresponding wheels in `uv.lock`. [CPython source](https://github.com/python/cpython/tree/v3.11.15), [Qt sources](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/), [Qt for Python source](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.1)
