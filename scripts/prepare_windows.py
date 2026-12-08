"""Fetch the verified Windows x64 media runtime used by the portable build."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "vendor" / "windows"
MPV_URL = (
    "https://github.com/mpv-player/mpv/releases/download/v0.42.0/"
    "libmpv-v0.42.0-x86_64-w64-mingw32-lgpl.zip"
)
MPV_SHA256 = "8e5f77430efc53ef175804ba6618527e3af0448a0dcabf04d3cc72659d1a6fce"
FFMPEG_URL = (
    "https://github.com/GyanD/codexffmpeg/releases/download/8.1.1/ffmpeg-8.1.1-essentials_build.7z"
)
FFMPEG_SHA256 = "23ad8969fbe701d44e6e7e2b97c5fae4a71224fc33a2560a9034e5110d029d15"
FFMPEG_FOLDER = "ffmpeg-8.1.1-essentials_build"


def download(url: str, target: Path, expected: str) -> None:
    with urlopen(url, timeout=90) as source, target.open("wb") as destination:
        shutil.copyfileobj(source, destination)
    with target.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise RuntimeError(f"The media archive failed its SHA-256 check: {target.name}")


def prepare() -> None:
    if sys.platform != "win32":
        raise RuntimeError("This runtime is for Windows x64.")
    NATIVE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fusion-native-") as temp:
        work = Path(temp)
        if not all((NATIVE / name).exists() for name in ("libmpv-2.dll", "LICENSE.LGPL")):
            zip_path = work / "mpv.zip"
            download(MPV_URL, zip_path, MPV_SHA256)
            with ZipFile(zip_path) as archive:
                for name in ("libmpv-2.dll", "LICENSE.LGPL"):
                    with archive.open(name) as source, (NATIVE / name).open("wb") as target:
                        shutil.copyfileobj(source, target)
        ffmpeg_paths = {
            "bin/ffmpeg.exe": "ffmpeg.exe",
            "bin/ffprobe.exe": "ffprobe.exe",
            "LICENSE": "FFmpeg-LICENSE.txt",
            "README.txt": "FFmpeg-README.txt",
        }
        if not all((NATIVE / name).exists() for name in ffmpeg_paths.values()):
            seven_zip_path = work / "ffmpeg.7z"
            download(FFMPEG_URL, seven_zip_path, FFMPEG_SHA256)
            subprocess.run(
                [
                    "tar.exe",
                    "-xf",
                    str(seven_zip_path),
                    "-C",
                    str(work),
                    *(f"{FFMPEG_FOLDER}/{path}" for path in ffmpeg_paths),
                ],
                check=True,
            )
            for path, name in ffmpeg_paths.items():
                shutil.move(work / FFMPEG_FOLDER / path, NATIVE / name)
    print(NATIVE)


if __name__ == "__main__":
    prepare()
