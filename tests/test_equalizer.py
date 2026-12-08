import math

import pytest

from fusion.core.equalizer import FLAT, FREQUENCIES, PRESETS, EqState, response_db


def test_presets_have_ten_valid_levels_and_round_to_half_decibels() -> None:
    assert len(PRESETS) == 11
    for preset in PRESETS.values():
        assert len(preset) == len(FREQUENCIES)
        assert all(-12 <= value <= 12 and value * 2 == round(value * 2) for value in preset)
    state = EqState(bands=(-15, -2.2, 1.74, 15, *FLAT[4:]), preamp=11.8)
    assert state.bands[:4] == (-12, -2, 1.5, 12)
    assert state.preamp == 12
    with pytest.raises(ValueError, match="ten bands"):
        EqState(bands=(2.0,))
    with pytest.raises(ValueError, match="finite"):
        EqState(preamp=math.nan)


@pytest.mark.parametrize("index", range(len(FREQUENCIES)))
def test_frequency_response_peaks_at_each_band_center(index: int) -> None:
    center = FREQUENCIES[index]
    bands = tuple(6.5 if band == index else 0.0 for band in range(len(FREQUENCIES)))
    state = EqState(bands=bands, preamp=-2.0)
    assert response_db(state, center) == pytest.approx(4.5)
    assert response_db(state, center / 2) < 4.5
    assert response_db(state, 0) == pytest.approx(-2)


def test_frequency_response_and_effective_levels_respect_bypass() -> None:
    state = EqState(bands=PRESETS["Rock"], preamp=-1, music_only=True)
    assert state.levels_for(video=False) == (*PRESETS["Rock"], -1.0)
    assert state.levels_for(video=True) == (*FLAT, 0.0)
    disabled = EqState(enabled=False, bands=state.bands, preamp=state.preamp)
    assert disabled.levels_for(video=False) == (*FLAT, 0.0)
    assert response_db(disabled, 31) == 0.0
