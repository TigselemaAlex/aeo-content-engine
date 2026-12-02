"""Read loudness measurements and build the audio filter that brings the clip to -14 LUFS.

The compose works in two passes (docs/03 §5.6): it measures the mezzanine's audio
(`parse_loudnorm_json`), turns the measure into one fixed gain (`normalization_gain_db`)
and applies that gain with a peak limiter (`audio_filter`). `verify-clip` measures the
finished clip with another meter (`parse_ebur128_summary`, docs/03 §5.7).
Pure code: the media adapters run FFmpeg and pass its text here. Loudness is in LUFS,
loudness ranges in LU, true peaks in dBTP, gains in dB and sample rates in Hz.
"""

import json
import re

from pydantic import BaseModel, ConfigDict

TARGET_LUFS = -14.0
"""Integrated loudness the clip's audio is brought to, in LUFS.

The `loudness_lufs` of the base rules (docs/03 §2.3), and the -14 LUFS the agency asks
for (decision "Audio del clip", docs/00).
"""

LOUDNESS_TOLERANCE_LU = 1.0
"""How far the clip's integrated loudness may land from `TARGET_LUFS`, in LU.

`verify-clip` accepts -14 +/- 1 LUFS, approved by Alex on 30 nov 2026 (docs/03 §5.7).
The test stretch's clip landed at -14.5 LUFS in T2.5 (ceiling -2 dBTP): the limiter takes
0.5 LU off the gain (docs/03 §5.6). In T2.7, with -2.5 dBTP, 7 clips landed between -14.5
and -14.9 LUFS.
"""

MAX_TRUE_PEAK_DBTP = -1.0
"""Highest true peak of the finished clip, already encoded, in dBTP.

The default `true_peak_db` (docs/03 §2.3 and §5.7). Unlike -14 LUFS, it does not come
from the agency, which only asks for -14 LUFS: docs/03 §2.3 added it as a standard
(decision "Audio del clip", docs/00). The test stretch's clip peaked at -1.9 dBTP in T2.5
(ceiling -2 dBTP); with the -2.5 ceiling of T2.7 the 3 test clips peak at -2.2 dBTP.
"""

LIMITER_CEILING_DBTP = -2.5
"""Ceiling of the peak limiter, in dBTP: 1.5 dB below `MAX_TRUE_PEAK_DBTP`.

The margin is for the AAC encode, which comes after the limiter and raises the peak
when it compresses. T2.5 chose -2 (Alex, 30 nov 2026) from the test stretch, where AAC
at 256 kbps added 0.1 to 0.4 dB. In T2.7 (1 dec 2026), on 7 clips of the test
recording, -2 let AAC add up to 1.3 dB and 2 clips peaked at -0.7 and -0.9 dBTP; with
-2.5 all 7 passed (worst peak -1.6 dBTP, loudness -14.5 to -14.9 LUFS), and -3 left
2 clips under -15 LUFS. The rise does not grow evenly with the ceiling (clip C: +0.1 dB
at -2, +0.9 at -2.5), so the margin is measured, not guaranteed. Chosen by Alex
(docs/03 §5.6).
"""

LIMITER_RATE = 192_000
"""Sample rate the limiter runs at, in Hz: 4 x 48 kHz, so it sees the peaks between samples.

At 48 kHz the limiter sees only the samples, and the true peak can fall between them:
limiting at 48 kHz, the test stretch's clip peaked at +0.4, +0.1 and -0.8 dBTP with
ceilings of -1, -1.5 and -2 dBTP (-0.5 in another run with -2): always over the -1 dBTP
limit (docs/03 §5.6).
"""

AUDIO_RATE = 48_000
"""Sample rate of the clip's audio, in Hz: the mezzanine's (docs/03 §5.2) and the clip's (§5.6)."""

SILENCE_LUFS = -70.0
"""Integrated loudness at or below which the audio counts as silent, in LUFS.

The absolute gate of EBU R128 (docs/03 §5.6): a silent mezzanine has no loudness to
bring to the target, so `normalization_gain_db` refuses it and the compose stops. On
silence, `loudnorm` reports -inf and `ebur128` -70.0.
"""


class Loudness(BaseModel):
    """Loudness of an audio track, as an FFmpeg meter reports it.

    `parse_loudnorm_json` fills it from the compose's first pass and
    `parse_ebur128_summary` from the meter of `verify-clip`. On the test stretch's
    mezzanine both meters give -28.4 LUFS and -10.2 dBTP, but each computes the range its
    own way: 5.4 LU with `loudnorm`, 5.8 with `ebur128` (docs/03 §5.7).

    Attributes:
        integrated_lufs: Integrated loudness of the whole track, in LUFS. -inf
            (`loudnorm`) or -70.0 (`ebur128`) for silence. Test stretch: -28.44 LUFS on
            the mezzanine, -14.5 on the clip (T2.5, ceiling -2 dBTP).
        true_peak_dbtp: True peak, in dBTP: the highest point of the sound wave,
            including between samples. -inf for silence. Test stretch: -10.16 dBTP on
            the mezzanine, -1.9 on the clip (T2.5, ceiling -2 dBTP).
        range_lu: Loudness range (LRA), in LU. `verify-clip` only reports it, with no
            limit (docs/03 §5.7). Test stretch: 5.4 LU on the mezzanine with
            `loudnorm`, 4.9 on the clip with `ebur128`.
    """

    integrated_lufs: float
    true_peak_dbtp: float
    range_lu: float

    model_config = ConfigDict(frozen=True)


class AudioGain(BaseModel):
    """What the compose measured on the mezzanine and the gain it applied to the clip.

    Attributes:
        measured: The mezzanine's loudness, from the first pass (`measure_loudness`).
            Test stretch: -28.44 LUFS, -10.16 dBTP and a range of 5.4 LU.
        gain_db: The fixed gain the compose applied, in dB, from
            `normalization_gain_db`. Test stretch: +14.44 dB.
    """

    measured: Loudness
    gain_db: float

    model_config = ConfigDict(frozen=True)


def parse_loudnorm_json(log: str) -> Loudness:
    """Read the input measurements of a `loudnorm` first pass from FFmpeg's log.

    With `print_format=json`, `loudnorm` prints a JSON object at the end of FFmpeg's
    error output, after FFmpeg's own log lines. This takes the text from the last `{` to
    the last `}` and reads `input_i`, `input_tp` and `input_lra`, what the filter measured
    on its input. The `output_*` fields, what `loudnorm` itself would produce, are not
    used: the compose applies its own gain and limiter (`audio_filter`). Silence reads
    as -inf, without an error.

    Args:
        log: FFmpeg's error output (stderr) of the pass, as text.

    Returns:
        The integrated loudness, true peak and loudness range of the input.

    Raises:
        ValueError: If the log has no `{...}` block, or if the block is not valid JSON,
            lacks one of the three fields or holds a value that is not a number.

    Example:
        The test stretch's mezzanine; FFmpeg 9.0.2 writes the numbers as text:

        >>> parse_loudnorm_json(
        ...     '{"input_i" : "-28.44", "input_tp" : "-10.16", "input_lra" : "5.40"}'
        ... )
        Loudness(integrated_lufs=-28.44, true_peak_dbtp=-10.16, range_lu=5.4)
    """
    start, end = log.rfind("{"), log.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no loudnorm JSON in the FFmpeg output")
    try:
        data = json.loads(log[start : end + 1])
        return Loudness(
            integrated_lufs=float(data["input_i"]),
            true_peak_dbtp=float(data["input_tp"]),
            range_lu=float(data["input_lra"]),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"unreadable loudnorm JSON: {error!r}") from error


_EBUR128_SUMMARY = re.compile(
    r"I:\s+(?P<i>-?(?:inf|[\d.]+)) LUFS.*?"
    r"LRA:\s+(?P<lra>-?(?:inf|[\d.]+)) LU.*?"
    r"True peak:\s+Peak:\s+(?P<tp>-?(?:inf|[\d.]+)) dBFS",
    re.DOTALL,
)


def parse_ebur128_summary(log: str) -> Loudness:
    """Read the summary that the `ebur128` filter prints at the end, with its true peak.

    Searches from the last `Summary:` of the log, so the lines the meter prints while it
    runs, which also hold `I:` and `LRA:`, are skipped. Reads the integrated loudness
    (`I:`), the loudness range (`LRA:`) and the `Peak:` of the `True peak:` section. The
    meter writes that peak in dBFS, but it is the true peak, in dBTP. With
    `peak=sample+true` it also prints a `Sample peak:` section first, which is skipped:
    on the test stretch's clip (T2.5, ceiling -2 dBTP) the sample peak is -2.0 and the
    true peak -1.9. Silence reads as -70.0 LUFS and a -inf peak.

    Args:
        log: FFmpeg's error output (stderr) of an `ebur128` run, as text.

    Returns:
        The integrated loudness, true peak and loudness range of the track.

    Raises:
        ValueError: If the log has no `Summary:`, or if its summary has no
            `True peak:` section, as when the meter runs without `peak=true`.

    Example:
        The test stretch's clip, measured with `peak=sample+true`. FFmpeg prints more
        lines (thresholds, LRA low and high), which are skipped, and so is the sample
        peak:

        >>> log = '''[Parsed_ebur128_0 @ 000001e8ae29bd40] Summary:
        ...   Integrated loudness:
        ...     I:         -14.5 LUFS
        ...   Loudness range:
        ...     LRA:         4.9 LU
        ...   Sample peak:
        ...     Peak:       -2.0 dBFS
        ...   True peak:
        ...     Peak:       -1.9 dBFS
        ... '''
        >>> parse_ebur128_summary(log)
        Loudness(integrated_lufs=-14.5, true_peak_dbtp=-1.9, range_lu=4.9)
    """
    summary_at = log.rfind("Summary:")
    match = _EBUR128_SUMMARY.search(log, summary_at) if summary_at != -1 else None
    if match is None:
        raise ValueError("no ebur128 summary with a true peak in the FFmpeg output")
    return Loudness(
        integrated_lufs=float(match["i"]),
        true_peak_dbtp=float(match["tp"]),
        range_lu=float(match["lra"]),
    )


def normalization_gain_db(measured: Loudness, target_lufs: float = TARGET_LUFS) -> float:
    """Return the fixed gain that takes the measured audio to the target loudness, in dB.

    The gain is target - measured integrated loudness, one value for the whole clip, so
    the voice keeps its rises and falls; `audio_filter` applies it with a peak limiter
    (docs/03 §5.6). It is negative for a recording louder than the target. There is no
    cap: a very quiet recording gets a large gain, which also raises its background
    noise (docs/03 §5.6 and §11).

    Args:
        measured: The mezzanine's loudness, from `measure_loudness`.
        target_lufs: Loudness to reach, in LUFS. `TARGET_LUFS` (-14) by default.

    Returns:
        The gain, in dB: positive raises the audio, negative lowers it.

    Raises:
        ValueError: If the audio is silent: an integrated loudness at or below
            `SILENCE_LUFS` (-70 LUFS), -inf included, or NaN. The compose then stops.

    Example:
        The test stretch's mezzanine measures -28.44 LUFS: -14 - (-28.44) = +14.44 dB.
        With that gain alone its true peak would reach -10.16 + 14.44 = +4.28 dBTP and
        be cut off, which is why the limiter follows (docs/03 §5.6). A recording at
        -9.5 LUFS gets -14 - (-9.5) = -4.5 dB.

        >>> mezzanine = Loudness(integrated_lufs=-28.44, true_peak_dbtp=-10.16, range_lu=5.4)
        >>> round(normalization_gain_db(mezzanine), 2)
        14.44
        >>> normalization_gain_db(Loudness(integrated_lufs=-9.5, true_peak_dbtp=0.3, range_lu=4.0))
        -4.5
    """
    if not measured.integrated_lufs > SILENCE_LUFS:
        raise ValueError(
            f"the audio is silent ({measured.integrated_lufs} LUFS): nothing to normalize"
        )
    return target_lufs - measured.integrated_lufs


def audio_filter(gain_db: float, ceiling_dbtp: float = LIMITER_CEILING_DBTP) -> str:
    """Build the filter chain that applies the gain and limits the true peak.

    The chain reads the mezzanine's audio, `[0:a]`, and ends in `[a]`;
    `build_compose_args` puts it in the same `-filter_complex` as the video. Five
    filters, in order (docs/03 §5.6):

    1. `volume`: the fixed gain of `normalization_gain_db`, written with 2 decimals.
    2. `aresample=192000` (`LIMITER_RATE`, 4 x 48 kHz), so the limiter sees the peaks
       between samples.
    3. `alimiter`, whose `limit` is the ceiling as a linear amplitude (from 0.0625 to 1,
       says `ffmpeg -h filter=alimiter`): 10 ^ (ceiling_dbtp / 20), written with 6
       decimals. `attack=5` and `release=50` are in ms: the limiter brings a peak down
       within 5 ms and lets go over 50 ms. They are FFmpeg's defaults, not compared
       with other values. `level=false` turns off the filter's automatic level, which would
       otherwise raise the output up to the ceiling. `latency=true` makes up for the
       limiter's lookahead: without it the audio comes out 5 ms late.
    4. `aresample=48000` (`AUDIO_RATE`), back to the clip's rate.
    5. `asetpts=N/SR/TB` numbers the timestamps again by counting samples. Without it,
       on the test stretch, the limiter left a 240-sample gap at 0.7 s and the file
       declared 33481 ms of audio instead of 33476.5, with the same samples.

    On the test stretch, measured with the peak of each 10 ms window, the limiter
    lowers the audio by more than 0.5 dB in 5.1 % of the windows, by more than 3 dB in
    0.9 %, and by 6.3 dB at most: only consonants and knocks. With the mean (RMS) level
    of each window instead, 5.1 %, 0.8 % and 5.7 dB. These numbers and the clip's
    -14.5 LUFS and -1.9 dBTP are from T2.5, with a ceiling of -2 dBTP; the ceiling is now
    -2.5 (`LIMITER_CEILING_DBTP`).

    Args:
        gain_db: Fixed gain, in dB, from `normalization_gain_db`. Negative lowers the
            audio.
        ceiling_dbtp: Ceiling of the limiter, in dBTP. `LIMITER_CEILING_DBTP` (-2.5) by
            default.

    Returns:
        The audio part of the compose's `-filter_complex` graph, from `[0:a]` to `[a]`.

    Example:
        The test stretch's gain is +14.44 dB and the ceiling -2.5 dBTP, so the limit is
        10 ^ (-2.5 / 20) = 0.749894.

        >>> for part in audio_filter(14.44).split(","):
        ...     print(part)
        [0:a]volume=14.44dB
        aresample=192000
        alimiter=limit=0.749894:attack=5:release=50:level=false:latency=true
        aresample=48000
        asetpts=N/SR/TB[a]
    """
    limit = 10 ** (ceiling_dbtp / 20)
    return (
        f"[0:a]volume={gain_db:.2f}dB,"
        f"aresample={LIMITER_RATE},"
        f"alimiter=limit={limit:.6f}:attack=5:release=50:level=false:latency=true,"
        f"aresample={AUDIO_RATE},"
        "asetpts=N/SR/TB[a]"
    )
