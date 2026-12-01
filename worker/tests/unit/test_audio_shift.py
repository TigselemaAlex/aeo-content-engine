import numpy as np
import pytest

from content_engine.adapters.media.clip_probe import audio_shift_ms

RATE = 48_000


def speech_like(seconds: float = 2.0) -> np.ndarray:
    # Noise shaped by a slow, uneven envelope: it never repeats, so the correlation has
    # a single clear peak (a pure tone matches itself every period).
    rng = np.random.default_rng(1)
    t = np.arange(int(RATE * seconds)) / RATE
    envelope = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) * np.sin(2 * np.pi * 0.7 * t)
    return (0.1 * envelope * rng.standard_normal(len(t))).astype(np.float32)


@pytest.mark.parametrize("samples", [240, -240, 0])
def test_shift_is_positive_when_the_other_track_is_late(samples: int) -> None:
    # 240 samples at 48 kHz are 5 ms, what a limiter without latency compensation shifts.
    reference = speech_like()
    other = np.roll(reference, samples)

    assert audio_shift_ms(reference, other) == pytest.approx(samples * 1000 / RATE)


def test_shift_is_looked_for_only_within_its_reach() -> None:
    # A 1.5 s delay is outside the 1 s reach: some other lag is reported, never 1500 ms.
    reference = speech_like(4.0)
    other = np.roll(reference, int(1.5 * RATE))

    shift = audio_shift_ms(reference, other, max_shift_ms=1000)

    assert shift is not None and abs(shift) <= 1000


@pytest.mark.parametrize(
    ("reference", "other"),
    [
        (np.zeros(0, dtype=np.float32), speech_like()),  # nothing decoded
        (speech_like(), np.zeros(0, dtype=np.float32)),
        (np.zeros(RATE, dtype=np.float32), speech_like()),  # digital silence
        (speech_like(), np.zeros(RATE, dtype=np.float32)),
    ],
)
def test_no_shift_without_audio_to_align(reference: np.ndarray, other: np.ndarray) -> None:
    assert audio_shift_ms(reference, other) is None


def test_one_sample_tracks_have_no_room_to_shift() -> None:
    one = np.array([0.5], dtype=np.float32)

    assert audio_shift_ms(one, one) == 0.0
