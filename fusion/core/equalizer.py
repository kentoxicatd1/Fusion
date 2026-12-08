from __future__ import annotations

import math
from dataclasses import dataclass

FREQUENCIES = (31, 62, 125, 250, 500, 1_000, 2_000, 4_000, 8_000, 16_000)
FLAT = (0.0,) * len(FREQUENCIES)
PRESETS: dict[str, tuple[float, ...]] = {
    "Flat": FLAT,
    "Bass Boost": (7, 6, 4, 2, 0, 0, 0, 0, 0, 0),
    "Treble Boost": (0, 0, 0, 0, 0, 0, 2, 4, 6, 7),
    "Rock": (5, 4, 2, -2, -3, 0, 2, 4, 4, 4),
    "Pop": (-1, 1, 3, 4, 2, 0, -1, -1, 1, 2),
    "Jazz": (3, 2, 1, 2, -1, -1, 0, 1, 2, 3),
    "Classical": (4, 3, 2, 1, -1, -1, 0, 2, 3, 4),
    "Electronic": (5, 4, 1, -2, -1, 1, 0, 2, 4, 5),
    "Vocal": (-3, -2, -1, 0, 2, 4, 5, 3, 0, -1),
    "Acoustic": (3, 2, 2, 1, 0, 1, 2, 3, 2, 1),
    "Loudness": (6, 5, 3, 0, -1, -1, 0, 2, 4, 5),
}
SAMPLE_RATE = 48_000
FILTER_Q = math.sqrt(2)
_ANGULAR_FREQUENCIES = tuple(2 * math.pi * center / SAMPLE_RATE for center in FREQUENCIES)
_COSINES = tuple(math.cos(center) for center in _ANGULAR_FREQUENCIES)
_ALPHAS = tuple(math.sin(center) / (2 * FILTER_Q) for center in _ANGULAR_FREQUENCIES)


def _level(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("An equalizer level must be finite.")
    return round(min(12.0, max(-12.0, value)) * 2) / 2


@dataclass(frozen=True)
class EqState:
    enabled: bool = True
    bands: tuple[float, ...] = FLAT
    preamp: float = 0.0
    music_only: bool = False

    def __post_init__(self) -> None:
        if len(self.bands) != len(FREQUENCIES):
            raise ValueError("The equalizer has ten bands.")
        object.__setattr__(self, "bands", tuple(_level(gain) for gain in self.bands))
        object.__setattr__(self, "preamp", _level(self.preamp))

    def levels_for(self, video: bool) -> tuple[float, ...]:
        if not self.enabled or (video and self.music_only):
            return (*FLAT, 0.0)
        return (*self.bands, self.preamp)


def response_db(state: EqState, frequency: float) -> float:
    if not state.enabled:
        return 0.0
    angle = 2 * math.pi * min(SAMPLE_RATE / 2, max(0.0, frequency)) / SAMPLE_RATE
    sine, cosine = math.sin(angle), math.cos(angle)
    response = state.preamp
    for gain, center, alpha in zip(state.bands, _COSINES, _ALPHAS, strict=True):
        if gain == 0:
            continue
        amplitude_squared = 10 ** (gain / 20)
        distance = (cosine - center) ** 2
        slope = (sine * alpha) ** 2
        response += 10 * math.log10(
            (distance + slope * amplitude_squared) / (distance + slope / amplitude_squared)
        )
    return response


FILTER_LABEL = "fusion_eq"
FILTER_TARGETS = tuple(f"equalizer@band{index}" for index in range(len(FREQUENCIES)))
_PEAKING_FILTERS = [
    f"{target}=f={frequency}:t=q:w={FILTER_Q:.8f}:g=0:r=f64"
    for target, frequency in zip(FILTER_TARGETS, FREQUENCIES, strict=True)
]
# Float samples preserve headroom through all ten bands. The limiter compensates for the
# lookahead delay and only reduces peaks that would otherwise clip after the preamp.
FILTER_GRAPH = ",".join(
    [
        f"aresample={SAMPLE_RATE}",
        "volume@preamp=0dB:precision=double",
        *_PEAKING_FILTERS,
        "alimiter=limit=1:level=0:attack=2:latency=1",
    ]
)
MPV_FILTER = f"@{FILTER_LABEL}:lavfi=[{FILTER_GRAPH}]"
