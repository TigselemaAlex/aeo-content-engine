"""Check the audio of a composed clip for `verify-clip`: loudness, true peak, shift and added sound.

Pure code: the media adapter (`clip_probe.py`) measures the clip with FFmpeg's `ebur128`
meter, decodes the clip's and the mezzanine's audio and compares them window by window;
this module only applies the limits and holds the values they use, `MAX_SHIFT_SEARCH_MS`
included (docs/03 §5.7). `verify-clip` adds these four checks after the ten of
`verify_clip`: 14 in total, 19 with captions and 23 with the hook. Loudness is in LUFS,
true peaks in dBTP, window levels in dBFS (0 is full scale) and shifts in ms.
"""

import statistics

from pydantic import BaseModel, ConfigDict

from content_engine.piece_types.clip.domain.loudness import (
    LOUDNESS_TOLERANCE_LU,
    MAX_TRUE_PEAK_DBTP,
    SILENCE_LUFS,
    TARGET_LUFS,
    Loudness,
)
from content_engine.piece_types.clip.domain.verify import Check

AUDIO_WINDOW_MS = 100
"""Length of the windows the clip's audio is compared with the mezzanine's in, in ms.

One of four values the developer picked without testing which one catches a problem
best (docs/03 §5.7). Window lengths were only compared on clean audio, where what
matters is raising no false alarm: the worst window rose over the expected level by
+0.21 dB with 50 ms windows and +0.14 dB with 400 ms; with 100 ms, by +0.05 dB in the
audio-only test and +0.03 dB on the test stretch's clip. At 48 kHz a window holds
48000 x 100 / 1000 = 4800 samples.
"""

LEVEL_FLOOR_DB = -70.0
"""Level below which a window counts as silence, in dBFS: lower levels count as -70.

The absolute gate of EBU R128, the same -70 as `SILENCE_LUFS` (docs/03 §5.7).
`added_sound` takes the gain only from windows above it in both tracks, and raises both
the expected level and the clip's level to it before comparing them. Digital silence
reads -200 dBFS (`_window_levels_db`): without the floor, with a +14.4 dB gain, codec
noise at -110 dBFS over it would rise -110 - (-200 + 14.4) = 75.6 dB over the expected
level. With it, a window silent in both tracks gives 0 with any gain, positive or
negative, while a sound at -40 dBFS over digital silence still rises -40 - (-70) =
30 dB.
"""

MAX_ADDED_DB = 1.0
"""How much louder than expected (mezzanine + gain) any window of the clip may be, in dB.

One of four values the developer picked without testing which one catches a problem
best (docs/03 §5.7). The limiter only lowers the level, so clean audio stays close to
0: +0.03 dB on the test stretch's clip and +0.05 dB in the audio-only test. A 220 Hz
tone added from start to end, like a music bed, gives +8.9 dB at a mean (RMS) level of
-30 dBFS on the test stretch's audio-only file, and +6.43 dB at a peak of -30 dBFS on
the clip.
"""

MAX_AUDIO_SHIFT_MS = 1.0
"""Largest shift of the clip's audio against the mezzanine's, early or late, in ms.

One of four values the developer picked without testing which one catches a problem
best (docs/03 §5.7): it catches the 5 ms a limiter delays the audio when it does not
make up for its lookahead (`latency=true` in `audio_filter`). The test stretch's clip
is shifted 0.00 ms. The duration check of `verify_clip` cannot see a shift: a shifted
track can last the same.
"""

MAX_SHIFT_SEARCH_MS = 1000
"""Largest shift `compare_audio` looks for between the two tracks, early or late, in ms.

+/- 1 s, one of four values the developer picked without testing which one catches a
problem best (docs/03 §5.7). A larger shift is reported as some smaller one, which
still fails `MAX_AUDIO_SHIFT_MS`. At 48 kHz it is 1000 x 48000 / 1000 = 48000 samples
each way (`audio_shift_ms`).
"""


class AudioComparison(BaseModel):
    """The clip's audio next to the mezzanine's, as `compare_audio` measured it.

    Both tracks are decoded as mono at 48 kHz, each sample placed at its time, and cut
    into whole windows of `window_ms`, in time order; the samples left after the last
    whole window are dropped. Digital silence reads -200 dBFS.

    Attributes:
        window_ms: Length of each window, in ms. `AUDIO_WINDOW_MS` (100) in `verify-clip`.
        mezzanine_db: RMS level of each window of the mezzanine's audio, in dBFS. Test
            stretch: 334 windows.
        clip_db: RMS level of each window of the clip's audio, in dBFS. It may have more
            or fewer windows than `mezzanine_db`: `added_sound` expects silence in the
            clip's windows past the end of the mezzanine and ignores the mezzanine's
            windows past the end of the clip.
        shift_ms: How late the clip's audio plays against the mezzanine's, in ms:
            positive is late, negative early. Within +/- `MAX_SHIFT_SEARCH_MS`. None
            when one track is empty or digital silence: there is nothing to align.
            Test stretch: 0.00 ms.
    """

    window_ms: int
    mezzanine_db: list[float]
    clip_db: list[float]
    shift_ms: float | None

    model_config = ConfigDict(frozen=True)


class AddedSound(BaseModel):
    """How the clip's audio compares with the mezzanine's plus a fixed gain.

    The excess of a window is clip - (mezzanine + gain), in dB, both sides raised to
    `LEVEL_FLOOR_DB` first (`added_sound`).

    Attributes:
        gain_db: Gain of the clip over the mezzanine, in dB, estimated from the audio.
            None when no window is above the floor in both tracks. Test stretch:
            +14.42 dB (the compose used +14.44).
        worst_excess_db: Largest excess of any window, in dB: how much louder than
            expected the clip gets. 0 when `gain_db` is None. Test stretch: +0.03 dB.
        worst_window: Index of that window, from 0; window k starts at
            k x window_ms / 1000 s of the clip. 0 when `gain_db` is None. Test stretch:
            217, at 21.7 s.
        deepest_cut_db: Smallest excess of any window, in dB, 0 or less: on a clean
            clip, the deepest cut of the limiter in the mean (RMS) level of a window.
            0 when `gain_db` is None. Test stretch: -4.1 dB over 100 ms, while the peak
            of a 10 ms window goes down 6.3 dB at most (docs/03 §5.6).
    """

    gain_db: float | None
    worst_excess_db: float
    worst_window: int
    deepest_cut_db: float

    model_config = ConfigDict(frozen=True)


def added_sound(comparison: AudioComparison) -> AddedSound:
    """Compare each window of the clip with the mezzanine's window plus the clip's gain.

    Four steps (docs/03 §5.7):

    1. The gain is the median of clip - mezzanine over the windows where both tracks
       are above `LEVEL_FLOOR_DB` (-70 dBFS). It is estimated from the audio, not taken
       from the compose: `verify-clip` only gets the two files. The median ignores the
       few windows the limiter lowered and the few where something was added, as long
       as they are fewer than half of the windows with sound.
    2. What each window of the clip should be is mezzanine + gain; past the end of the
       mezzanine, silence. The mezzanine's windows past the end of the clip are
       ignored. Both the expected level and the clip's are raised to the floor: below
       it, a window is silence, so a window silent in both tracks gives 0 with any
       gain, positive or negative.
    3. The excess of each window is clip - expected, in dB. The limiter only lowers
       the level, so on a clean clip no excess is much above 0; a sound mixed into the
       clip gives a positive excess, and so does a gain that moves over time, as with
       a dynamic normalizer, on the windows it raises more than the median.
    4. It keeps the largest excess with its window, and the smallest one.

    Args:
        comparison: Window levels of both tracks, from `compare_audio`.

    Returns:
        The estimated gain and the largest and smallest excess. Without a window where
        both tracks have sound, `gain_db` is None and the rest are 0.

    Example:
        Test stretch, 334 windows of 100 ms: gain +14.42 dB (the compose used +14.44),
        largest excess +0.03 dB in window 217 (21.7 s), deepest cut -4.1 dB.

        Below, a pause with room noise, speech, a loud word the limiter lowered 4 dB,
        and digital silence (-200 dBFS) where the clip has a sound at -40 dBFS. The gain
        is the median of 14.4, 14.4 and 10.4; the silent window should stay at the
        -70 floor, so the sound is -40 - (-70) = 30 dB over what the clip should have:

        >>> comparison = AudioComparison(
        ...     window_ms=100,
        ...     mezzanine_db=[-53.0, -30.0, -10.0, -200.0],
        ...     clip_db=[-38.6, -15.6, 0.4, -40.0],
        ...     shift_ms=0.0,
        ... )
        >>> added = added_sound(comparison)
        >>> round(added.gain_db, 1), round(added.worst_excess_db, 1), added.worst_window
        (14.4, 30.0, 3)
        >>> round(added.deepest_cut_db, 1)
        -4.0

        A loud recording lowered 4.5 dB, with digital silence in both tracks: the
        silent window is expected at -200 - 4.5 = -204.5, raised to -70, and the clip's
        -200 too, so it gives 0:

        >>> lowered = AudioComparison(
        ...     window_ms=100,
        ...     mezzanine_db=[-20.0, -15.0, -12.0, -200.0],
        ...     clip_db=[-24.5, -19.5, -16.5, -200.0],
        ...     shift_ms=0.0,
        ... )
        >>> added_sound(lowered).gain_db, added_sound(lowered).worst_excess_db
        (-4.5, 0.0)
    """
    mezzanine, clip = comparison.mezzanine_db, comparison.clip_db
    audible = [
        c - m
        for m, c in zip(mezzanine, clip, strict=False)
        if m > LEVEL_FLOOR_DB and c > LEVEL_FLOOR_DB
    ]
    if not audible:
        return AddedSound(gain_db=None, worst_excess_db=0.0, worst_window=0, deepest_cut_db=0.0)
    gain = statistics.median(audible)
    expected = [m + gain for m in mezzanine[: len(clip)]]
    expected += [LEVEL_FLOOR_DB] * (len(clip) - len(expected))
    excess = [
        max(c, LEVEL_FLOOR_DB) - max(e, LEVEL_FLOOR_DB) for c, e in zip(clip, expected, strict=True)
    ]
    worst = max(range(len(excess)), key=lambda k: excess[k])
    return AddedSound(
        gain_db=gain,
        worst_excess_db=excess[worst],
        worst_window=worst,
        deepest_cut_db=min(excess),
    )


def check_audio(loudness: Loudness | None, comparison: AudioComparison | None) -> list[Check]:
    """Check the clip's audio against the limits of `verify-clip`: four checks, in order.

    Limits approved by Alex on 30 nov 2026 (docs/03 §5.7):

    1. `loudness`: the integrated loudness is within `TARGET_LUFS` +/-
       `LOUDNESS_TOLERANCE_LU`, -15 to -13 LUFS (`loudness_lufs`). The loudness range is
       written next to it, only reported: neither the agency nor Guidepost asks for one.
    2. `true peak`: at most `MAX_TRUE_PEAK_DBTP`, -1 dBTP, on the final, encoded file
       (`true_peak_db`).
    3. `audio shift`: the clip's audio plays at most `MAX_AUDIO_SHIFT_MS`, 1 ms, early
       or late against the mezzanine's.
    4. `no added sound`: no window of `added_sound` has an excess over `MAX_ADDED_DB`,
       +1 dB. It reports the worst window's start, window x window_ms / 1000 -> s, the
       gain and the deepest cut. It is the `auto` check of the `never_do` rule "Efectos
       de sonido" (docs/03 §2.2 and §7).

    All four are blocking: a failed one makes `verify-clip` exit with code 1. A check
    with nothing to measure fails with the reason, never passes (docs/03 §5.7):

    - all four with "no audio" for a clip without an audio track;
    - `loudness` and `true peak` with "silent audio" when the integrated loudness is
      at or below `SILENCE_LUFS` (-70 LUFS), as with digital silence: `ebur128` then
      reads -70.0 LUFS and a -inf peak, which would otherwise pass the -1 dBTP limit;
    - `audio shift` with "no audible audio to align" when one track is empty or
      digital silence;
    - `no added sound` with "no audible audio to compare" when no window has sound in
      both tracks.

    Args:
        loudness: The clip's loudness, from `probe_loudness` (the `ebur128` meter).
            None when the clip has no audio track.
        comparison: The clip's audio next to the mezzanine's, from `compare_audio`.
            None when the clip has no audio track.

    Returns:
        The four checks, in the order above.

    Example:
        Test stretch (T2.5, ceiling -2 dBTP): -14.5 LUFS with a range of 4.9 LU, -1.9 dBTP,
        a shift of 0.00 ms, and +0.03 dB at 21.7 s with a gain of +14.4 dB and the limiter down to
        -4.1 dB. All four pass. Below, the same loudness and shift over four windows,
        the last one 0.5 dB over mezzanine x gain:

        >>> loudness = Loudness(integrated_lufs=-14.5, true_peak_dbtp=-1.9, range_lu=4.9)
        >>> comparison = AudioComparison(
        ...     window_ms=100,
        ...     mezzanine_db=[-53.0, -30.0, -10.0, -28.0],
        ...     clip_db=[-38.6, -15.6, 0.4, -13.1],
        ...     shift_ms=0.0,
        ... )
        >>> checks = check_audio(loudness, comparison)
        >>> for check in checks:
        ...     print(f"{check.name}: {check.value}")
        loudness: -14.5 LUFS (range 4.9 LU)
        true peak: -1.9 dBTP
        audio shift: 0.00 ms
        no added sound: +0.50 dB at 0.3 s (gain +14.4 dB, limiter -4.0 dB)
        >>> [check.ok for check in checks]
        [True, True, True, True]

        A clip without an audio track fails all four:

        >>> no_audio = check_audio(None, None)
        >>> [check.value for check in no_audio], any(check.ok for check in no_audio)
        (['no audio', 'no audio', 'no audio', 'no audio'], False)

        A clip in digital silence fails loudness and true peak, though its -inf peak
        is below -1 dBTP:

        >>> silent = Loudness(integrated_lufs=-70.0, true_peak_dbtp=float("-inf"), range_lu=0.0)
        >>> [(check.value, check.ok) for check in check_audio(silent, comparison)[:2]]
        [('silent audio', False), ('silent audio', False)]
    """
    low, high = TARGET_LUFS - LOUDNESS_TOLERANCE_LU, TARGET_LUFS + LOUDNESS_TOLERANCE_LU
    loudness_limit = f"{low:g} to {high:g} LUFS"
    peak_limit = f"<= {MAX_TRUE_PEAK_DBTP:g} dBTP"
    shift_limit = f"<= {MAX_AUDIO_SHIFT_MS:g} ms"
    added_limit = f"<= +{MAX_ADDED_DB:g} dB per {AUDIO_WINDOW_MS} ms window"
    if loudness is None or not loudness.integrated_lufs > SILENCE_LUFS:
        reason = "no audio" if loudness is None else "silent audio"
        level_checks = [
            Check(name="loudness", value=reason, limit=loudness_limit, ok=False),
            Check(name="true peak", value=reason, limit=peak_limit, ok=False),
        ]
    else:
        level_checks = [
            Check(
                name="loudness",
                value=f"{loudness.integrated_lufs:.1f} LUFS (range {loudness.range_lu:.1f} LU)",
                limit=loudness_limit,
                ok=low <= loudness.integrated_lufs <= high,
            ),
            Check(
                name="true peak",
                value=f"{loudness.true_peak_dbtp:.1f} dBTP",
                limit=peak_limit,
                ok=loudness.true_peak_dbtp <= MAX_TRUE_PEAK_DBTP,
            ),
        ]
    if comparison is None:
        return [
            *level_checks,
            Check(name="audio shift", value="no audio", limit=shift_limit, ok=False),
            Check(name="no added sound", value="no audio", limit=added_limit, ok=False),
        ]
    shift = comparison.shift_ms
    shift_check = Check(
        name="audio shift",
        value="no audible audio to align" if shift is None else f"{abs(shift):.2f} ms",
        limit=shift_limit,
        ok=shift is not None and abs(shift) <= MAX_AUDIO_SHIFT_MS,
    )
    added = added_sound(comparison)
    added_limit = f"<= +{MAX_ADDED_DB:g} dB per {comparison.window_ms} ms window"
    if added.gain_db is None:
        added_check = Check(
            name="no added sound",
            value="no audible audio to compare",
            limit=added_limit,
            ok=False,
        )
    else:
        at_s = added.worst_window * comparison.window_ms / 1000
        added_check = Check(
            name="no added sound",
            value=(
                f"{added.worst_excess_db:+.2f} dB at {at_s:.1f} s "
                f"(gain {added.gain_db:+.1f} dB, limiter {added.deepest_cut_db:+.1f} dB)"
            ),
            limit=added_limit,
            ok=added.worst_excess_db <= MAX_ADDED_DB,
        )
    return [*level_checks, shift_check, added_check]
