import math

import pytest

from content_engine.piece_types.clip.domain.audio_checks import (
    AudioComparison,
    added_sound,
    check_audio,
)
from content_engine.piece_types.clip.domain.loudness import Loudness

# The finished clip of the test stretch: -14.5 LUFS, -1.6 dBTP, 5.0 LU (measured with
# ebur128 on the AAC at 256 kbps with the limiter at -2 dBTP).
GOOD_LOUDNESS = Loudness(integrated_lufs=-14.5, true_peak_dbtp=-1.6, range_lu=5.0)

# A pause (room noise at -53 dBFS), speech, and a loud word the limiter lowered 4 dB.
MEZZANINE_DB = [-53.0, -52.0, -30.0, -28.0, -26.0, -31.0, -10.0, -29.0]
GAIN = 14.4
CLIP_DB = [level + GAIN for level in MEZZANINE_DB]
CLIP_DB[6] -= 4.0


def comparison(clip_db: list[float], shift_ms: float | None = 0.0) -> AudioComparison:
    return AudioComparison(
        window_ms=100, mezzanine_db=MEZZANINE_DB, clip_db=clip_db, shift_ms=shift_ms
    )


def test_clean_clip_passes_the_four_audio_checks() -> None:
    checks = check_audio(GOOD_LOUDNESS, comparison(CLIP_DB))

    assert [check.name for check in checks] == [
        "loudness",
        "true peak",
        "audio shift",
        "no added sound",
    ]
    assert all(check.ok for check in checks)
    assert checks[0].value == "-14.5 LUFS (range 5.0 LU)"
    assert checks[0].limit == "-15 to -13 LUFS"


@pytest.mark.parametrize(
    ("integrated", "ok"), [(-15.0, True), (-13.0, True), (-15.1, False), (-12.9, False)]
)
def test_loudness_must_be_within_one_lu_of_minus_14(integrated: float, ok: bool) -> None:
    loudness = Loudness(integrated_lufs=integrated, true_peak_dbtp=-1.6, range_lu=5.0)

    assert check_audio(loudness, comparison(CLIP_DB))[0].ok is ok


def test_loudness_range_is_only_reported() -> None:
    # A range far from speech (20 LU) shows in the report but fails nothing.
    loudness = Loudness(integrated_lufs=-14.0, true_peak_dbtp=-1.6, range_lu=20.0)

    checks = check_audio(loudness, comparison(CLIP_DB))

    assert "range 20.0 LU" in checks[0].value
    assert all(check.ok for check in checks)


@pytest.mark.parametrize(("peak", "ok"), [(-1.0, True), (-0.9, False), (0.5, False)])
def test_true_peak_must_stay_at_minus_one_dbtp_or_below(peak: float, ok: bool) -> None:
    loudness = Loudness(integrated_lufs=-14.0, true_peak_dbtp=peak, range_lu=5.0)

    assert check_audio(loudness, comparison(CLIP_DB))[1].ok is ok


@pytest.mark.parametrize(("shift", "ok"), [(0.0, True), (-1.0, True), (5.0, False), (-5.0, False)])
def test_audio_must_not_move_more_than_one_ms(shift: float, ok: bool) -> None:
    # 5 ms is what a limiter without latency compensation shifts the audio.
    check = check_audio(GOOD_LOUDNESS, comparison(CLIP_DB, shift_ms=shift))[2]

    assert check.ok is ok
    assert check.value == f"{abs(shift):.2f} ms"


def test_sound_added_in_a_pause_fails() -> None:
    # A whoosh in the pause: that window is 10 dB louder than mezzanine x gain.
    clip_db = CLIP_DB.copy()
    clip_db[1] += 10.0

    check = check_audio(GOOD_LOUDNESS, comparison(clip_db))[3]

    assert not check.ok
    assert check.value.startswith("+10.00 dB at 0.1 s")


def test_sound_added_over_digital_silence_fails() -> None:
    # The mezzanine is digital silence (-200 dBFS) there: the clip should stay at the
    # -70 floor, so a sound at -40 dBFS is -40 - (-70) = 30 dB over what it should be.
    mezzanine_db = [*MEZZANINE_DB, -200.0]
    clip_db = [*CLIP_DB, -40.0]

    added = added_sound(
        AudioComparison(window_ms=100, mezzanine_db=mezzanine_db, clip_db=clip_db, shift_ms=0.0)
    )

    assert added.worst_window == 8
    assert added.worst_excess_db == pytest.approx(30.0)


def test_codec_noise_over_digital_silence_is_not_a_sound() -> None:
    # Both silent, the clip with noise far below hearing (-110 dBFS): both are at the floor.
    mezzanine_db = [*MEZZANINE_DB, -200.0]
    clip_db = [*CLIP_DB, -110.0]

    added = added_sound(
        AudioComparison(window_ms=100, mezzanine_db=mezzanine_db, clip_db=clip_db, shift_ms=0.0)
    )

    assert added.worst_excess_db < 1.0


def test_limiter_cuts_are_not_added_sound_and_do_not_move_the_gain() -> None:
    added = added_sound(comparison(CLIP_DB))

    assert added.gain_db == pytest.approx(GAIN)
    assert added.deepest_cut_db == pytest.approx(-4.0)
    assert added.worst_excess_db == pytest.approx(0.0)


def test_gain_that_moves_over_time_shows_as_added_sound() -> None:
    # A dynamic normalizer raises the quiet phrases: those windows are over mezzanine x
    # the median gain, so the check also tells that the gain was not fixed.
    clip_db = CLIP_DB.copy()
    clip_db[5] += 2.5

    assert not check_audio(GOOD_LOUDNESS, comparison(clip_db))[3].ok


def test_silence_in_a_lowered_recording_is_not_a_sound() -> None:
    # A loud recording lowered 4.5 dB, with digital silence in both tracks: the silent
    # window should stay at the floor whatever the gain, so its excess is 0, not +4.5.
    mezzanine_db = [-20.0, -18.0, -200.0, -22.0]
    clip_db = [-24.5, -22.5, -200.0, -26.5]

    added = added_sound(
        AudioComparison(window_ms=100, mezzanine_db=mezzanine_db, clip_db=clip_db, shift_ms=0.0)
    )

    assert added.gain_db == pytest.approx(-4.5)
    assert added.worst_excess_db == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("mezzanine_db", "clip_db"),
    [
        ([-200.0] * 4, [-200.0] * 4),  # both silent
        ([-200.0] * 4, [-30.0] * 4),  # only the clip has sound: added, but no gain to use
        ([-30.0] * 4, [-200.0] * 4),  # the clip lost its sound
        ([], []),  # nothing decoded
    ],
)
def test_added_sound_without_sound_in_both_tracks_fails_with_its_reason(
    mezzanine_db: list[float], clip_db: list[float]
) -> None:
    silent = AudioComparison(
        window_ms=100, mezzanine_db=mezzanine_db, clip_db=clip_db, shift_ms=None
    )

    check = check_audio(GOOD_LOUDNESS, silent)[3]

    assert not check.ok
    assert check.value == "no audible audio to compare"


def test_clip_windows_past_the_mezzanine_are_compared_with_silence() -> None:
    # Past the mezzanine's end the clip should be silent: a sound there is added, and
    # silence or noise under the floor is not.
    loud_tail = added_sound(
        AudioComparison(
            window_ms=100, mezzanine_db=MEZZANINE_DB, clip_db=[*CLIP_DB, -5.0], shift_ms=0.0
        )
    )
    quiet_tail = added_sound(
        AudioComparison(
            window_ms=100, mezzanine_db=MEZZANINE_DB, clip_db=[*CLIP_DB, -90.0], shift_ms=0.0
        )
    )

    assert loud_tail.worst_window == len(MEZZANINE_DB)
    assert loud_tail.worst_excess_db == pytest.approx(65.0)
    assert quiet_tail.worst_excess_db == pytest.approx(0.0)


def test_mezzanine_windows_past_the_clip_are_left_to_the_sync_check() -> None:
    added = added_sound(
        AudioComparison(
            window_ms=100, mezzanine_db=[*MEZZANINE_DB, -20.0], clip_db=CLIP_DB, shift_ms=0.0
        )
    )

    assert added.worst_excess_db == pytest.approx(0.0)


def test_shift_without_audible_audio_fails_with_its_reason() -> None:
    check = check_audio(GOOD_LOUDNESS, comparison(CLIP_DB, shift_ms=None))[2]

    assert not check.ok
    assert check.value == "no audible audio to align"


def test_silent_clip_fails_loudness_and_true_peak_with_its_reason() -> None:
    # ebur128 reads digital silence as -70.0 LUFS and a -inf true peak: -inf is under
    # -1 dBTP, but there is nothing to measure, so the peak must not pass.
    silent = Loudness(integrated_lufs=-70.0, true_peak_dbtp=-math.inf, range_lu=0.0)

    checks = check_audio(silent, comparison(CLIP_DB))

    assert [(check.name, check.value, check.ok) for check in checks[:2]] == [
        ("loudness", "silent audio", False),
        ("true peak", "silent audio", False),
    ]


def test_clip_without_an_audio_track_fails_the_four_checks() -> None:
    checks = check_audio(loudness=None, comparison=None)

    assert [check.name for check in checks] == [
        "loudness",
        "true peak",
        "audio shift",
        "no added sound",
    ]
    assert [(check.value, check.ok, check.blocking) for check in checks] == [
        ("no audio", False, True)
    ] * 4
