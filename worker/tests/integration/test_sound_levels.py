"""Measure where a real audio file has sound, with FFmpeg decoding it.

Guards what the unit tests of `sound.py` cannot see: that FFmpeg decodes the audio as
the adapter expects (mono 16-bit samples, 10 ms per block) and that the levels it
returns put a tone where it was mixed in. Skipped when `ffmpeg` is not on the PATH,
except in CI, as `test_compose_render.py`.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from content_engine.adapters.media.sound_levels import measure_sound_levels
from content_engine.piece_types.clip.domain.sound import sound_map

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None and not os.environ.get("CI"),
    reason="needs ffmpeg on the PATH (required in CI)",
)


def test_a_tone_over_room_noise_is_found_where_it_was_mixed(tmp_path: Path) -> None:
    audio = tmp_path / "tone.wav"
    # 2.5 s of quiet noise, and a tone from 1.0 s to 1.5 s.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-filter_complex",
            "anoisesrc=d=2.5:a=0.002:r=48000[noise];"
            "sine=frequency=440:duration=0.5:sample_rate=48000,volume=0.5,adelay=1000[tone];"
            "[noise][tone]amix=inputs=2:normalize=0:duration=first",
            str(audio),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )

    levels = measure_sound_levels(audio)
    spans = sound_map(levels).spans

    assert len(levels) == 250
    assert len(spans) == 1
    assert abs(spans[0].start_ms - 1000) <= 20
    assert abs(spans[0].end_ms - 1500) <= 20
