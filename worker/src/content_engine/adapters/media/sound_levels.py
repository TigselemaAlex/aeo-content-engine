"""Measure the level of a video's audio in 10 ms blocks, to find where it has sound.

Only running FFmpeg and averaging samples live here; which blocks count as sound is
decided by the pure clip domain (`sound_map`). The `ffmpeg` program must be on the PATH.
"""

import subprocess
from pathlib import Path

import numpy as np

from content_engine.piece_types.clip.domain.sound import BLOCK_MS

SAMPLE_RATE = 16_000
"""Samples per second of the decoded audio: enough for the level of a voice."""


def measure_sound_levels(media_path: Path) -> list[float]:
    """Return the level of every 10 ms block of a video's audio, in dB.

    FFmpeg decodes the audio as mono 16 kHz 16-bit samples, and each `BLOCK_MS` block
    gets the dB of its RMS (0 dB = full scale; a silent block, -120 dB). The whole
    track is held in memory.

    The block is 16000 Hz x 10 ms / 1000 = 160 samples (a change of units). Each sample
    is divided by 32768 to get -1 to 1, the RMS is the square root of the mean of the
    squares of the block, and the level is 20 x log10(RMS), with the RMS kept at 1e-6 or
    more: 20 x log10(1e-6) = -120 dB, so digital silence does not become -infinity. A
    final piece shorter than one block is dropped. On the 198 s test recording this makes
    19,800 levels; the peak memory measured with `tracemalloc` was 19.8 MB, about 360 MB
    for an hour of audio (docs/fase-0-informe.md). `sound_map` turns the levels into
    stretches with sound, treating anything at or under `DIGITAL_SILENCE_DB` as silence.

    Args:
        media_path: The original video, or its extracted audio.

    Returns:
        One level per block, in time order; the input of `sound_map`.

    Raises:
        RuntimeError: If FFmpeg exits with an error; the message carries its output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 300 s, the limit set in
            the code (an hour of audio takes far less; docs/03 §5.1 measured under 0.5 s
            for the 198 s recording).
    """
    args = [
        "ffmpeg", "-v", "error", "-i", str(media_path),
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-",
    ]  # fmt: skip
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode(errors='replace')}") from error
    samples = np.frombuffer(result.stdout, dtype=np.int16)
    block = SAMPLE_RATE * BLOCK_MS // 1000
    blocks = samples[: len(samples) // block * block].reshape(-1, block).astype(np.float32)
    blocks /= 32768
    np.square(blocks, out=blocks)
    rms = np.sqrt(blocks.mean(axis=1))
    levels = 20 * np.log10(np.maximum(rms, 1e-6))
    return [float(level) for level in levels]
