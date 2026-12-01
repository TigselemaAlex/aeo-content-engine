"""Measure the level of a video's audio in 10 ms blocks, to find where it has sound.

Only running FFmpeg and averaging samples live here; which blocks count as sound is
decided by the pure clip domain (`sound.py`). The `ffmpeg` program must be on the PATH.
"""

import subprocess
from pathlib import Path

import numpy as np

from content_engine.piece_types.clip.domain.sound import BLOCK_MS, SoundMap, sound_map

SAMPLE_RATE = 16_000
"""Samples per second of the decoded audio: enough for the level of a voice."""


def measure_sound(media_path: Path) -> SoundMap:
    """Find where a video's audio has sound, from the level of every 10 ms block.

    FFmpeg decodes the audio as mono 16 kHz 16-bit samples; each `BLOCK_MS` block gets
    the dB of its RMS, and `sound_map` turns the levels into stretches. The whole track
    is held in memory: 115 MB for one hour.

    Args:
        media_path: The original video, or its extracted audio.

    Returns:
        The stretches with sound, in milliseconds of the file.

    Raises:
        RuntimeError: If FFmpeg exits with an error; the message carries its output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 300 s.
    """
    args = [
        "ffmpeg", "-v", "error", "-i", str(media_path),
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-",
    ]  # fmt: skip
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode(errors='replace')}") from error
    samples = np.frombuffer(result.stdout, dtype=np.int16).astype(np.float32) / 32768
    block = SAMPLE_RATE * BLOCK_MS // 1000
    blocks = samples[: len(samples) // block * block].reshape(-1, block)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    levels = 20 * np.log10(np.maximum(rms, 1e-6))
    return sound_map([float(level) for level in levels])
