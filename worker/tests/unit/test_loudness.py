import math

import pytest

from content_engine.piece_types.clip.domain.loudness import (
    Loudness,
    audio_filter,
    normalization_gain_db,
    parse_ebur128_summary,
    parse_loudnorm_json,
)

# What FFmpeg 9.0.2 prints for `loudnorm=print_format=json` on the test stretch's mezzanine
# (words 29 to 108), after its own log lines.
LOUDNORM_LOG = """\
[out#0/null @ 000001c58aef0f00] video:0KiB audio:6277KiB subtitle:0KiB
[Parsed_loudnorm_0 @ 000001c58aef0f00]
{
\t"input_i" : "-28.44",
\t"input_tp" : "-10.16",
\t"input_lra" : "5.40",
\t"input_thresh" : "-38.60",
\t"output_i" : "-14.78",
\t"output_tp" : "-1.00",
\t"output_lra" : "5.40",
\t"output_thresh" : "-24.92",
\t"normalization_type" : "dynamic",
\t"target_offset" : "0.78"
}
"""

SILENT_LOUDNORM_LOG = """\
{
\t"input_i" : "-inf",
\t"input_tp" : "-inf",
\t"input_lra" : "0.00",
\t"input_thresh" : "-70.00",
\t"output_i" : "-inf",
\t"output_tp" : "-inf",
\t"output_lra" : "0.00",
\t"output_thresh" : "-70.00",
\t"normalization_type" : "dynamic",
\t"target_offset" : "inf"
}
"""

# What `ebur128=peak=true:framelog=quiet` prints at the end, on the same mezzanine.
EBUR128_LOG = """\
[Parsed_ebur128_0 @ 000002665c9c7940] Summary:

  Integrated loudness:
    I:         -28.4 LUFS
    Threshold: -38.5 LUFS

  Loudness range:
    LRA:         5.8 LU
    Threshold: -48.7 LUFS
    LRA low:   -32.0 LUFS
    LRA high:  -26.1 LUFS

  True peak:
    Peak:      -10.2 dBFS
[out#0/null @ 000002665c9c7940] video:0KiB audio:6277KiB subtitle:0KiB
"""

SILENT_EBUR128_LOG = """\
[Parsed_ebur128_0 @ 0000016ff5dd8ac0] Summary:

  Integrated loudness:
    I:         -70.0 LUFS
    Threshold:   0.0 LUFS

  Loudness range:
    LRA:         0.0 LU
    Threshold:   0.0 LUFS
    LRA low:     0.0 LUFS
    LRA high:    0.0 LUFS

  True peak:
    Peak:       -inf dBFS
"""


def test_loudnorm_first_pass_reads_the_input_measurements() -> None:
    assert parse_loudnorm_json(LOUDNORM_LOG) == Loudness(
        integrated_lufs=-28.44, true_peak_dbtp=-10.16, range_lu=5.40
    )


def test_loudnorm_first_pass_reads_silence_as_minus_infinity() -> None:
    measured = parse_loudnorm_json(SILENT_LOUDNORM_LOG)

    assert measured.integrated_lufs == -math.inf
    assert measured.true_peak_dbtp == -math.inf


@pytest.mark.parametrize(
    "log",
    [
        "Error opening input file",
        '{"input_i" : "-28.44"}',
        '{"input_i" : "loud", "input_tp" : "-1", "input_lra" : "5"}',
    ],
)
def test_loudnorm_first_pass_without_its_json_is_an_error(log: str) -> None:
    with pytest.raises(ValueError, match="loudnorm JSON"):
        parse_loudnorm_json(log)


def test_ebur128_summary_reads_loudness_range_and_true_peak() -> None:
    assert parse_ebur128_summary(EBUR128_LOG) == Loudness(
        integrated_lufs=-28.4, true_peak_dbtp=-10.2, range_lu=5.8
    )


def test_ebur128_summary_of_silence() -> None:
    measured = parse_ebur128_summary(SILENT_EBUR128_LOG)

    assert measured.integrated_lufs == -70.0
    assert measured.true_peak_dbtp == -math.inf


def test_ebur128_summary_needs_the_true_peak() -> None:
    # Without `peak=true` the meter prints no "True peak" section: the check would
    # have nothing to compare, so reading it is an error.
    without_peak = EBUR128_LOG.split("  True peak:")[0]

    with pytest.raises(ValueError, match="true peak"):
        parse_ebur128_summary(without_peak)


def test_ebur128_summary_reads_the_true_peak_not_the_sample_peak() -> None:
    # What `peak=sample+true` prints on the test stretch's clip: the sample peak comes
    # first (-2.0) and must be skipped for the true peak (-1.9).
    both_peaks = EBUR128_LOG.replace(
        "  True peak:\n    Peak:      -10.2 dBFS",
        "  Sample peak:\n    Peak:       -2.0 dBFS\n\n  True peak:\n    Peak:       -1.9 dBFS",
    )
    sample_only = EBUR128_LOG.replace("  True peak:", "  Sample peak:")

    assert parse_ebur128_summary(both_peaks).true_peak_dbtp == -1.9
    with pytest.raises(ValueError, match="true peak"):
        parse_ebur128_summary(sample_only)


def test_ebur128_summary_ignores_the_per_frame_lines() -> None:
    # With framelog on, every 100 ms line also has "I:" and "LRA:"; only the summary counts.
    frame_line = (
        "[Parsed_ebur128_0] t: 9.6  TARGET:-23 LUFS  M: -33.5 S: -32.1  "
        "I: -20.0 LUFS  LRA:   9.9 LU\n"
    )

    assert parse_ebur128_summary(frame_line + EBUR128_LOG).integrated_lufs == -28.4


def test_gain_takes_the_measured_loudness_to_the_target() -> None:
    measured = Loudness(integrated_lufs=-28.44, true_peak_dbtp=-10.16, range_lu=5.40)

    assert normalization_gain_db(measured) == pytest.approx(14.44)
    assert normalization_gain_db(measured, target_lufs=-16) == pytest.approx(12.44)


def test_gain_can_lower_a_loud_recording() -> None:
    measured = Loudness(integrated_lufs=-9.5, true_peak_dbtp=0.3, range_lu=4.0)

    assert normalization_gain_db(measured) == pytest.approx(-4.5)


@pytest.mark.parametrize("integrated", [-math.inf, -70.0, math.nan])
def test_silent_audio_has_no_gain(integrated: float) -> None:
    measured = Loudness(integrated_lufs=integrated, true_peak_dbtp=-math.inf, range_lu=0.0)

    with pytest.raises(ValueError, match="silent"):
        normalization_gain_db(measured)


def test_audio_filter_limits_at_four_times_the_rate_and_keeps_the_length() -> None:
    assert audio_filter(14.44) == (
        "[0:a]volume=14.44dB,aresample=192000,"
        "alimiter=limit=0.794328:attack=5:release=50:level=false:latency=true,"
        "aresample=48000,asetpts=N/SR/TB[a]"
    )


def test_audio_filter_with_a_negative_gain_and_another_ceiling() -> None:
    graph = audio_filter(-4.5, ceiling_dbtp=-1.0)

    assert graph.startswith("[0:a]volume=-4.50dB,")
    assert "alimiter=limit=0.891251:" in graph
