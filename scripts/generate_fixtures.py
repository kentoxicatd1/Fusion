"""Create small, reproducible Fusion test files without using personal media."""

from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
from pathlib import Path

from fusion.core.runtime import media_tool

SRT_EN = "1\n00:00:01,000 --> 00:00:04,000\nA light in the valley\n"
SRT_JA = "1\n00:00:01,000 --> 00:00:04,000\nStar over the sea\n"
SRT_EXTERNAL = "1\n00:00:01,000 --> 00:00:04,000\nA subtitle from the sidecar\n"
ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 320
PlayResY: 180

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H0006E9FF,&H000000FF,&H00000000,&H66000000,1,0,0,0,100,100,0,0,1,1,0,2,10,10,12,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,Star over the sea
"""


def ffmpeg(*args: str | Path) -> None:
    executable = media_tool("ffmpeg")
    if executable is None:
        raise RuntimeError("FFmpeg is required to generate the Fusion test media.")
    subprocess.run(
        [executable, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
        check=True,
    )


def _element(tag: int, payload: bytes) -> bytes:
    size_width = max(1, (len(payload).bit_length() + 7) // 7)
    size = len(payload) | (1 << (7 * size_width))
    return (
        tag.to_bytes((tag.bit_length() + 7) // 8, "big")
        + size.to_bytes(size_width, "big")
        + payload
    )


def _pgs() -> bytes:
    def segment(kind: int, data: bytes) -> bytes:
        return struct.pack(">BH", kind, len(data)) + data

    # A centered yellow bitmap made up of two bars. Each line uses one RLE run.
    width, height = 96, 16
    composition = struct.pack(">HHBHBBBBHBBHH", 320, 180, 0x10, 0, 0x80, 0, 0, 1, 0, 0, 0, 112, 140)
    window = struct.pack(">BBHHHH", 1, 0, 112, 140, width, height)
    palette = bytes([0, 0, 0, 16, 128, 128, 0, 1, 220, 144, 30, 255])
    rows = (
        bytes([0, 0xC0, width, 1, 0, 0]) * 6
        + bytes([0, 0x40, width, 0, 0]) * 4
        + bytes([0, 0xC0, width, 1, 0, 0]) * 6
    )
    bitmap = b"\0\0\0\xc0" + (len(rows) + 4).to_bytes(3, "big")
    bitmap += struct.pack(">HH", width, height) + rows
    return b"".join(
        (
            segment(0x16, composition),
            segment(0x17, window),
            segment(0x14, palette),
            segment(0x15, bitmap),
            segment(0x80, b""),
        )
    )


def _dvdsub() -> bytes:
    # The two interlaced fields share one eight-line run of palette index 1.
    field = b"\x00\x01" * 8
    control_offset = 4 + len(field)
    first = bytes.fromhex("01 03 32 10 04 00 F0 05 07 00 CF 08 C0 9B 06 00 04 00 04 FF")
    stop = control_offset + 4 + len(first)
    control = struct.pack(">HH", 0, stop) + first + struct.pack(">HHBB", 264, stop, 2, 255)
    return struct.pack(">HH", control_offset + len(control), control_offset) + field + control


def _bitmap_subtitles(path: Path) -> None:
    """Wrap deterministic PGS and VobSub packets so FFmpeg can mux them alongside video."""
    element = _element
    header = element(
        0x1A45DFA3,
        bytes.fromhex("4286810142F7810142F2810442F38108")
        + element(0x4282, b"matroska")
        + bytes.fromhex("4287810442858102"),
    )
    info = element(
        0x1549A966,
        element(0x2AD7B1, b"\x0f\x42\x40")
        + element(0x4D80, b"Fusion")
        + element(0x5741, b"Fusion"),
    )

    def track(number: int, codec: bytes, private: bytes = b"") -> bytes:
        data = element(0xD7, bytes([number])) + element(0x73C5, bytes([number]))
        data += element(0x83, b"\x11") + element(0x86, codec)
        if private:
            data += element(0x63A2, private)
        return element(0xAE, data)

    palette = b"000000, ffffff, " + b", ".join([b"000000"] * 14)
    private = b"# VobSub index file, v7\nsize: 320x180\npalette: " + palette + b"\n"
    tracks = element(0x1654AE6B, track(1, b"S_HDMV/PGS") + track(2, b"S_VOBSUB", private))
    start = element(
        0x1F43B675,
        element(0xE7, b"\x03\xe8")
        + element(0xA3, b"\x81\0\0\x80" + _pgs())
        + element(0xA3, b"\x82\0\0\x80" + _dvdsub()),
    )
    clearing = bytes.fromhex("16 000B 0140 00B4 10 0001 00 00 00 00 80 0000")
    end = element(
        0x1F43B675, element(0xE7, b"\x0f\xa0") + element(0xA3, b"\x81\0\0\x80" + clearing)
    )
    path.write_bytes(header + element(0x18538067, info + tracks + start + end))


def generate(destination: Path, *, large_count: int = 0) -> Path:
    music = destination / "music"
    video = destination / "videos"
    work = destination / "sources"
    for directory in (music, video, work):
        directory.mkdir(parents=True, exist_ok=True)

    tone = "sine=frequency=440:sample_rate=48000:duration=12"
    ffmpeg("-f", "lavfi", "-i", tone, "-c:a", "pcm_s16le", music / "untagged.wav")
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        tone,
        "-metadata",
        "title=Northern Lights",
        "-metadata",
        "artist=Blue Current",
        "-metadata",
        "album=Night Map",
        "-c:a",
        "libmp3lame",
        music / "tagged.mp3",
    )
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        tone,
        "-metadata",
        "title=星の海",
        "-metadata",
        "artist=青い波",
        "-metadata",
        "album=夜の地図",
        "-c:a",
        "flac",
        music / "無題.flac",
    )
    cover = work / "cover.png"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=0x26365d:s=192x192",
        "-vf",
        "drawbox=x=25:y=25:w=142:h=142:color=0x63ecd0:t=5",
        "-frames:v",
        "1",
        "-threads",
        "1",
        cover,
    )
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        tone,
        "-i",
        cover,
        "-map",
        "0:a",
        "-map",
        "1:v",
        "-c:a",
        "aac",
        "-c:v",
        "copy",
        "-disposition:v",
        "attached_pic",
        "-metadata",
        "title=Sea Glass",
        "-metadata",
        "artist=Blue Current",
        "-metadata",
        "album=Night Map",
        music / "cover.m4a",
    )
    (music / "corrupt.mp3").write_bytes(b"Fusion deliberately invalid MP3\x00")
    (music / "zero-byte.flac").write_bytes(b"")

    english, japanese, styled = (work / filename for filename in ("en.srt", "ja.srt", "ja.ass"))
    for path, content in ((english, SRT_EN), (japanese, SRT_JA), (styled, ASS)):
        path.write_text(content, encoding="utf-8")
    base = video / "no-subtitles.mp4"
    ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=24:duration=12",
        "-f",
        "lavfi",
        "-i",
        tone,
        "-f",
        "lavfi",
        "-i",
        tone.replace("440", "660"),
        "-map",
        "0:v",
        "-map",
        "1:a",
        "-map",
        "2:a",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-threads",
        "2",
        "-c:a",
        "aac",
        "-metadata",
        "title=The Valley",
        "-metadata:s:a:0",
        "language=eng",
        "-metadata:s:a:1",
        "language=jpn",
        base,
    )
    ffmpeg(
        "-i",
        base,
        "-i",
        english,
        "-i",
        styled,
        "-map",
        "0",
        "-map",
        "1",
        "-map",
        "2",
        "-c",
        "copy",
        "-metadata:s:s:0",
        "language=eng",
        "-metadata:s:s:0",
        "title=SDH",
        "-metadata:s:s:1",
        "language=jpn",
        "-metadata:s:s:1",
        "title=Signs & Songs",
        video / "multitrack.mkv",
    )
    ffmpeg(
        "-i",
        base,
        "-i",
        english,
        "-i",
        japanese,
        "-map",
        "0",
        "-map",
        "1",
        "-map",
        "2",
        "-c",
        "copy",
        "-c:s",
        "mov_text",
        "-metadata:s:s:0",
        "language=eng",
        "-metadata:s:s:1",
        "language=jpn",
        video / "multitrack.mp4",
    )
    shutil.copyfile(base, video / "external.mp4")
    (video / "external.srt").write_text(SRT_EXTERNAL, encoding="utf-8")
    bitmap = work / "bitmap-subs.mkv"
    _bitmap_subtitles(bitmap)
    ffmpeg(
        "-i",
        base,
        "-i",
        bitmap,
        "-map",
        "0",
        "-map",
        "1",
        "-c",
        "copy",
        "-metadata:s:s:0",
        "language=eng",
        "-metadata:s:s:0",
        "title=PGS demo",
        "-metadata:s:s:1",
        "language=jpn",
        "-metadata:s:s:1",
        "title=VobSub demo",
        video / "bitmap-tracks.mkv",
    )

    if large_count:
        large = destination / "large"
        large.mkdir(exist_ok=True)
        small = work / "small.wav"
        ffmpeg("-f", "lavfi", "-i", "sine=sample_rate=8000:duration=0.03", small)
        sample = small.read_bytes()
        for index in range(large_count):
            (large / f"Track {index:05d}.wav").write_bytes(sample)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", nargs="?", type=Path, default=Path("artifacts/test-media"))
    parser.add_argument("--large-count", type=int, default=5000)
    args = parser.parse_args()
    print(generate(args.destination, large_count=args.large_count).resolve())


if __name__ == "__main__":
    main()
