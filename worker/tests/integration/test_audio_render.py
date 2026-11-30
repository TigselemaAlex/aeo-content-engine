"""Normalize a clip's audio with the real FFmpeg and check it with the meters verify-clip uses.

Guards what the unit tests cannot see: that the filters exist in this FFmpeg build
(`loudnorm`, `volume`, `aresample`, `alimiter`, `asetpts`, `ebur128`), that the compose
reaches -14 +/- 1 LUFS without passing -1 dBTP after the AAC encode, that the audio
does not move or grow longer, and that the added-sound and shift checks catch a sound
mixed into the clip (a 0.3 s tone in the pause, a music bed), audio delayed by 5 ms and
audio 100 ms late only in its timestamps.
The mezzanine's audio is synthetic (`speech_like_audio`): two "phrases" of tone with a
pause of room noise between them, and short clicks with peaks between samples that the
gain would push over 0 dBTP, so the limiter has to work.

Checked on 30 nov 2026 by removing each part of `audio_filter`: without `latency=true`
the audio moves 5 ms and the shift check fails; with `level=true` the loudness check
fails; limiting at 48 kHz instead of 192 kHz, the true peak check fails (+0.9 dBTP).
Without `asetpts` these tests still pass: on the test recording the limiter left a
240-sample gap in the timestamps at 0.7 s and the file declared 5 ms more audio
(33481 ms instead of 33476.5), but no synthetic mezzanine tried reproduced the gap;
`test_loudness.py` checks that the filter ends with it. Also checked by removing
`aresample=async=1:first_pts=0` from `_mono_samples`: the audio 100 ms late in its
timestamps then measures 21.33 ms instead of 100 and its test fails. Skipped when
`ffmpeg` or `ffprobe` is not on the PATH, except in CI, as `test_compose_render.py`.
"""

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from content_engine.adapters.media.clip_probe import compare_audio, probe_loudness, probe_video
from content_engine.adapters.media.ffmpeg import compose_clip
from content_engine.piece_types.clip.domain.audio_checks import check_audio
from content_engine.piece_types.clip.domain.camera_path import CropKeyframe

FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None

pytestmark = pytest.mark.skipif(
    FFMPEG_MISSING and not os.environ.get("CI"),
    reason="needs ffmpeg and ffprobe on the PATH (required in CI)",
)

RATE = 48_000
SECONDS = 3
FRAMES = SECONDS * 30
KEYFRAMES = [
    CropKeyframe(t_ms=round(f * 1000 / 30), x=656, y=0, w=608, h=1080) for f in range(FRAMES)
]


def speech_like_audio() -> np.ndarray:
    # 0-0.8 s and 1.4-3 s: a 300 Hz tone that swells like syllables (peak 0.05, -26 dBFS);
    # 0.8-1.4 s: room noise at about -60 dBFS; every 0.4 s, a 1 ms click at 0.15.
    # The clicks are 12 kHz, a quarter of 48 kHz, shifted 45 degrees: every sample falls
    # at 0.707 of the wave's top, so their true peak is 3 dB over their samples. Measured
    # (30 nov 2026): -31.2 LUFS and -13.8 dBTP, so the +17.2 dB gain would take them to
    # +3.3 dBTP. With the limiter at 4 x 48 kHz the clip lands at -14.5 LUFS and
    # -2.0 dBTP, cutting at most 3.5 dB per 100 ms window, close to the test recording
    # (-14.5 LUFS, 4.1 dB); limiting at 48 kHz, it only saw the samples and the clip
    # reached +0.9 dBTP. As in speech, the clicks are brief peaks that carry little of
    # the loudness: with 5 ms clicks at 0.5 (2 kHz) they carried 3.4 times the tone's
    # power, the limiter took the loudness down with them and the clip landed at
    # -17.7 LUFS.
    t = np.arange(RATE * SECONDS) / RATE
    syllables = 0.5 + 0.5 * np.sin(2 * np.pi * 4 * t)
    tone = 0.05 * syllables * np.sin(2 * np.pi * 300 * t)
    pause = (t >= 0.8) & (t < 1.4)
    noise = np.random.default_rng(0).standard_normal(len(t)) * 0.001
    audio = np.where(pause, noise, tone)
    for start in np.arange(0.2, SECONDS, 0.4):
        if not 0.8 <= start < 1.4:
            click = (t >= start) & (t < start + 0.001)
            audio[click] += 0.15 * np.sin(2 * np.pi * 12000 * t[click] + np.pi / 4)
    return np.stack([audio, audio], axis=1).astype(np.float32)


def synthetic_mezzanine(path: Path, work: Path) -> None:
    # Like the real mezzanine (docs/03 §5.2): 1920x1080 at 30 fps, AAC at 48 kHz and 192 kbps.
    raw = work / "audio.f32"
    raw.write_bytes(speech_like_audio().tobytes())
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=1920x1080:rate=30:duration={SECONDS}",
            "-f",
            "f32le",
            "-ar",
            str(RATE),
            "-ac",
            "2",
            "-i",
            str(raw),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            str(RATE),
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


def remix(clip: Path, output: Path, graph: str, extra_inputs: list[str] | None = None) -> None:
    # Copies the clip's video and re-encodes its audio through `graph` ([0:a] -> [a]).
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(clip),
            *(extra_inputs or []),
            "-filter_complex",
            graph,
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            str(output),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    work = tmp_path_factory.mktemp("audio")
    mezzanine = work / "mezzanine.mp4"
    clip = work / "clip.mp4"
    synthetic_mezzanine(mezzanine, work)
    compose_clip(mezzanine_path=mezzanine, keyframes=KEYFRAMES, output_path=clip)
    return mezzanine, clip


def test_compose_reaches_minus_14_lufs_under_the_peak_limit(rendered: tuple[Path, Path]) -> None:
    mezzanine, clip = rendered
    before = probe_loudness(mezzanine)

    after = probe_loudness(clip)
    checks = check_audio(after, compare_audio(mezzanine, clip))

    assert before.true_peak_dbtp + (-14 - before.integrated_lufs) > 0  # the limiter must work
    assert [(check.name, check.ok) for check in checks] == [
        ("loudness", True),
        ("true peak", True),
        ("audio shift", True),
        ("no added sound", True),
    ]


def test_compose_keeps_the_audio_length(rendered: tuple[Path, Path]) -> None:
    # Without asetpts the limiter's lookahead made the file declare 5 ms more audio.
    mezzanine, clip = rendered

    mezzanine_ms = probe_video(mezzanine).audio_duration_ms
    clip_ms = probe_video(clip).audio_duration_ms

    assert mezzanine_ms is not None and clip_ms is not None
    assert abs(clip_ms - mezzanine_ms) <= 1


def test_a_whoosh_in_the_pause_is_caught(rendered: tuple[Path, Path], tmp_path: Path) -> None:
    mezzanine, clip = rendered
    tampered = tmp_path / "whoosh.mp4"
    # A 0.3 s tone at 1/8 of full scale, from 0.95 s: inside the pause.
    remix(
        clip,
        tampered,
        "[1:a]adelay=delays=950:all=1[fx];[0:a][fx]amix=inputs=2:normalize=0:duration=first[a]",
        ["-f", "lavfi", "-i", f"sine=frequency=1000:duration=0.3:sample_rate={RATE}"],
    )

    checks = check_audio(probe_loudness(tampered), compare_audio(mezzanine, tampered))

    assert not checks[3].ok


def test_a_music_bed_is_caught(rendered: tuple[Path, Path], tmp_path: Path) -> None:
    mezzanine, clip = rendered
    tampered = tmp_path / "music.mp4"
    remix(
        clip,
        tampered,
        "[1:a]volume=-12dB[fx];[0:a][fx]amix=inputs=2:normalize=0:duration=first[a]",
        ["-f", "lavfi", "-i", f"sine=frequency=220:duration={SECONDS}:sample_rate={RATE}"],
    )

    checks = check_audio(probe_loudness(tampered), compare_audio(mezzanine, tampered))

    assert not checks[3].ok


def test_audio_delayed_by_5_ms_is_caught(rendered: tuple[Path, Path], tmp_path: Path) -> None:
    # What a limiter without latency compensation does: same sound, 5 ms late.
    mezzanine, clip = rendered
    delayed = tmp_path / "delayed.mp4"
    remix(clip, delayed, "[0:a]adelay=delays=5:all=1[a]")

    comparison = compare_audio(mezzanine, delayed)

    assert comparison.shift_ms == pytest.approx(5.0, abs=0.1)
    assert not check_audio(probe_loudness(delayed), comparison)[2].ok


def test_audio_late_only_in_its_timestamps_is_caught(
    rendered: tuple[Path, Path], tmp_path: Path
) -> None:
    # The same samples, stamped 100 ms later: what `asetpts` can do. Raw samples drop the
    # timestamps, so `compare_audio` must place each sample at its time to see it.
    mezzanine, clip = rendered
    late = tmp_path / "late.mp4"
    remix(clip, late, "[0:a]asetpts=PTS+0.1/TB[a]")

    comparison = compare_audio(mezzanine, late)

    assert comparison.shift_ms == pytest.approx(100.0, abs=0.5)
    assert not check_audio(probe_loudness(late), comparison)[2].ok
