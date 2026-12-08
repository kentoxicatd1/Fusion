# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

project = Path(SPECPATH)
native = project / "vendor" / "windows"
asset = project / "fusion" / "assets" / "fusion.ico"
required = ("libmpv-2.dll", "ffmpeg.exe", "ffprobe.exe")
for name in required:
    if not (native / name).is_file():
        raise SystemExit("Prepare the native runtime with python -m scripts.prepare_windows")

analysis = Analysis(
    [str(project / "fusion" / "__main__.py")],
    pathex=[str(project)],
    binaries=[(str(native / "libmpv-2.dll"), "native")],
    datas=[
        (str(asset), "fusion/assets"),
        (str(native / "ffmpeg.exe"), "native"),
        (str(native / "ffprobe.exe"), "native"),
        (str(native / "LICENSE.LGPL"), "licenses/mpv"),
        (str(native / "FFmpeg-LICENSE.txt"), "licenses/ffmpeg"),
        (str(native / "FFmpeg-README.txt"), "licenses/ffmpeg"),
        (str(project / "THIRD_PARTY.md"), "licenses"),
        (str(project / "LICENSE"), "licenses"),
        (str(project / "THIRD_PARTY_LICENSES"), "licenses/third-party"),
    ],
)
python_archive = PYZ(analysis.pure)
executable = EXE(
    python_archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="Fusion",
    console=False,
    icon=str(asset),
    version=str(project / "scripts" / "windows_version.txt"),
    upx=False,
)
app = COLLECT(executable, analysis.binaries, analysis.datas, name="Fusion", upx=False)
