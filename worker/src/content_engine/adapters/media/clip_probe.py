"""Measure a composed vertical clip for `verify-clip`: ffprobe data, frame matches and audio.

Only the reading lives here (ffprobe, OpenCV and FFmpeg); the limits are applied by the
pure clip domain (`verify.py` and `audio_checks.py`). Window positions and sizes are
mezzanine pixels, as in `CropKeyframe`, and frames are counted from 0 at 30 fps. The
audio is measured with FFmpeg's `ebur128` meter (loudness in LUFS, true peak in dBTP)
and decoded as mono 48 kHz samples, each placed at its time, to compare it with the
mezzanine's: window levels in dBFS and the shift in ms (docs/03 §5.7). The `ffprobe`
and `ffmpeg` programs must be on the PATH.
"""

import json
import math
import subprocess
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from content_engine.piece_types.clip.domain.audio_checks import (
    AUDIO_WINDOW_MS,
    MAX_SHIFT_SEARCH_MS,
    AudioComparison,
)
from content_engine.piece_types.clip.domain.camera_path import CropKeyframe
from content_engine.piece_types.clip.domain.caption_checks import window_cover
from content_engine.piece_types.clip.domain.captions_ass import Box
from content_engine.piece_types.clip.domain.loudness import (
    AUDIO_RATE,
    Loudness,
    parse_ebur128_summary,
)
from content_engine.piece_types.clip.domain.verify import (
    FrameMatch,
    VideoInfo,
    windows_to_compare,
)


def probe_video(path: Path) -> VideoInfo:
    """Read the size, frame rate, frame count and durations of a video with ffprobe.

    Runs ffprobe with `-count_frames`, which decodes the whole video stream to count
    its frames instead of trusting the header. The size, frame rate and frame count
    come from the first video stream; the audio duration from the first audio stream,
    if there is one. ffprobe's output is captured, not printed, and ffprobe is stopped
    after 300 s.

    Args:
        path: Video to read, for example the vertical clip from `compose_clip`.

    Returns:
        The video's measurements, durations in milliseconds.

    Raises:
        RuntimeError: If ffprobe exits with an error (the message carries its error
            output), if the file has no video stream, or if ffprobe's data is
            incomplete: a missing field, a value that is not a number, or a frame
            rate of "0/0".
        subprocess.TimeoutExpired: If ffprobe runs for more than 300 s.

    Example:
        The vertical clip of the test stretch (words 29 to 108) gives 1080x1920 at
        30 fps, 1004 frames, 33466.667 ms of video (1004 x 1000 / 30) and 33476.5 ms of
        audio: 1606872 samples at 48 kHz. Before T2.5 the clip copied the mezzanine's
        audio, which declares 33476.0 ms (docs/03 §5.7).
    """
    args = [
        "ffprobe",
        "-v",
        "error",
        "-count_frames",
        "-show_entries",
        "stream=codec_type,width,height,r_frame_rate,nb_read_frames,duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"ffprobe failed: {error.stderr.decode()}") from error

    try:
        streams = json.loads(result.stdout)["streams"]
        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    except (KeyError, ValueError) as error:
        raise RuntimeError(f"ffprobe gave unreadable output for {path}: {error!r}") from error
    if video is None:
        raise RuntimeError(f"{path} has no video stream")
    try:
        num, den = (int(part) for part in video["r_frame_rate"].split("/"))
        return VideoInfo(
            width=int(video["width"]),
            height=int(video["height"]),
            fps=num / den,
            frames=int(video["nb_read_frames"]),
            video_duration_ms=float(video["duration"]) * 1000,
            audio_duration_ms=float(audio["duration"]) * 1000 if audio else None,
        )
    except (KeyError, ValueError, ZeroDivisionError) as error:
        raise RuntimeError(f"ffprobe gave incomplete data for {path}: {error!r}") from error


def _gray_frames(path: Path) -> Iterator[np.ndarray]:
    """Yield the frames of a video one by one, in order, converted to gray with OpenCV."""
    capture = cv2.VideoCapture(str(path))
    try:
        while True:
            ok, image = capture.read()
            if not ok:
                return
            yield cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    finally:
        capture.release()


def _match_db(
    output: np.ndarray, source: np.ndarray, window: CropKeyframe, covers: list[Box] | None = None
) -> float:
    """Return how well an output frame matches one window of a mezzanine frame, in dB.

    Crops `source` (a gray mezzanine frame) at `window`, shrinks `output` (a gray
    1080x1920 frame) back to the window size by averaging pixels (`INTER_AREA`) and
    compares the two with PSNR: the higher, the closer. With `covers` (the boxes of the
    captions and the hook burned on that frame, in output pixels), the pixels under
    them (`window_cover`) are left out, because the mezzanine has neither: the mean of
    the squared differences is taken over the other pixels only, and PSNR =
    10 x log10(255² / mean) dB. Overlapping covers count their pixels once. The mean
    has a floor of 1e-10, so two identical crops give a finite value instead of a
    division by zero. On the test stretch the cover of a full line is 296 x 67 px, 3 %
    of the 608x1080 window; without it the worst frame fell to 20.1 dB, with it
    43.8 dB (docs/03 §5.7).
    """
    reference = source[window.y : window.y + window.h, window.x : window.x + window.w]
    shrunk = cv2.resize(output, (window.w, window.h), interpolation=cv2.INTER_AREA)
    if not covers:
        return float(cv2.PSNR(shrunk, reference))
    kept = np.ones(shrunk.shape, dtype=bool)
    for cover in covers:
        x1, y1, x2, y2 = window_cover(cover, window)
        kept[y1:y2, x1:x2] = False
    difference = shrunk.astype(np.float32) - reference.astype(np.float32)
    squared = difference * difference
    kept_pixels = int(kept.sum())
    mse = max(float(squared[kept].sum()) / max(kept_pixels, 1), 1e-10)
    return 10 * math.log10(255**2 / mse)


def match_frames(
    mezzanine_path: Path,
    clip_path: Path,
    keyframes: list[CropKeyframe],
    covers: list[list[Box]] | None = None,
) -> list[FrameMatch]:
    """Compare every frame of the clip with its own crop window and its neighbours'.

    Reads the mezzanine and the clip frame by frame, side by side. Each clip frame is
    matched (`_match_db`) against the mezzanine frame cropped at its own keyframe, and
    at the neighbour windows that `windows_to_compare` picks (previous and next frame,
    only when their window differs from its own); the best neighbour is kept. A frame
    that shows its window one frame early or late then matches a neighbour better than
    its own, which `FrameMatch.neighbour_wins` detects. It stops at the shortest of the two videos
    and the keyframes, so a clip with missing frames gives fewer matches.

    Args:
        mezzanine_path: Mezzanine the clip was made from.
        clip_path: Vertical clip from `compose_clip`.
        keyframes: The camera path the clip was made with, one keyframe per frame.
        covers: For a clip with burned captions or hook, the boxes drawn on each frame
            (from `probe_captions`, one per file), left out of the comparison of that
            frame with every window. None compares whole frames, and so does a frame
            whose list is empty or missing.

    Returns:
        One match per compared frame, in frame order.

    Example:
        On the test stretch (words 29 to 108) it gives 1004 matches; the worst own
        match is 43.9 dB. On the cut frame 96 the frame matches its own 552x982
        bridge window at 49.4 dB and the 608x1080 window of frame 95 at 16.3 dB.
        355 frames have no neighbour with a different window (`neighbour_db` None).
        With burned captions and their covers, the worst own match is 43.8 dB and the
        9 cut bridges land on their cut; comparing whole frames, 20.1 dB and 0 of 9
        (docs/03 §5.7).
    """
    matches: list[FrameMatch] = []
    pairs = zip(_gray_frames(mezzanine_path), _gray_frames(clip_path), keyframes, strict=False)
    for frame, (source, output, window) in enumerate(pairs):
        cover = covers[frame] if covers is not None and frame < len(covers) else []
        own = _match_db(output, source, window, cover)
        neighbours = [
            _match_db(output, source, other, cover)
            for other in windows_to_compare(keyframes, frame)
        ]
        matches.append(
            FrameMatch(frame=frame, own_db=own, neighbour_db=max(neighbours, default=None))
        )
    return matches


def probe_loudness(path: Path) -> Loudness:
    """Measure the loudness of a file's audio with FFmpeg's `ebur128` meter.

    Runs the `ebur128` filter over the audio only (`-vn`) with `peak=true`, so it
    measures the true peak, and `framelog=quiet`, so it prints only its final summary,
    which `parse_ebur128_summary` reads. It is a different meter from the `loudnorm` of
    the compose's first pass; on the test stretch's mezzanine both give -28.4 LUFS and
    -10.2 dBTP, and only their ranges differ (docs/03 §5.7).
    FFmpeg's output is captured, not printed, and FFmpeg is stopped after 300 s, the
    same cap as `probe_video`.

    Args:
        path: Video to measure, for example the vertical clip from `compose_clip`.

    Returns:
        The integrated loudness, true peak and loudness range of its audio.

    Raises:
        RuntimeError: If FFmpeg exits with an error. The message carries FFmpeg's error
            output.
        ValueError: If FFmpeg's output has no `ebur128` summary with a true peak.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 300 s.

    Example:
        The test stretch's clip gave -14.5 LUFS, -1.9 dBTP and a range of 4.9 LU in T2.5
        (ceiling -2 dBTP; with -2.5 the 3 test clips of T2.7 peak at -2.2 dBTP), in about
        0.2 s; its mezzanine, -28.4 LUFS, -10.2 dBTP and 5.8 LU (docs/03 §5.7).
    """
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-vn",
        "-af",
        "ebur128=peak=true:framelog=quiet",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error
    return parse_ebur128_summary(result.stderr.decode(errors="replace"))


def _mono_samples(path: Path) -> np.ndarray:
    """Decode a file's audio as mono 32-bit float samples at `AUDIO_RATE` (48 kHz).

    FFmpeg mixes the channels down to one (`-ac 1`) and writes raw little-endian floats
    (`f32le`) to its standard output; it is stopped after 300 s. On the test stretch
    both the mezzanine and the clip give 1606872 samples: 1606872 / 48 = 33476.5 ms.
    `aresample=async=1:first_pts=0` puts every sample at its time from 0, filling with
    silence where the track starts late: raw samples alone drop the timestamps, and an
    audio track moved only in its timestamps (as `asetpts` can do) would line up with
    the mezzanine. Measured on the test stretch's clip with its audio 100 ms late in
    its timestamps only: 21.33 ms without it (noise of the AAC encode, not the delay)
    and 100.00 ms with it (docs/03 §5.7).

    Raises:
        RuntimeError: If FFmpeg exits with an error, with its error output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 300 s.
    """
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(path),
        "-vn",
        "-af",
        "aresample=async=1:first_pts=0",
        "-ac",
        "1",
        "-ar",
        str(AUDIO_RATE),
        "-f",
        "f32le",
        "-",
    ]
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error
    return np.frombuffer(result.stdout, dtype=np.float32)


def _window_levels_db(samples: np.ndarray, window: int) -> list[float]:
    """Return the RMS level of each whole window of samples, in dBFS.

    `window` is a count of samples: 48000 x 100 / 1000 = 4800 for 100 ms at 48 kHz.
    The samples after the last whole window are dropped: on the test stretch,
    1606872 // 4800 = 334 windows, and the last 3672 samples (76.5 ms) are left out.
    The level is 20 x log10(RMS), with the RMS floored at 1e-10, so digital silence
    gives 20 x log10(1e-10) = -200 dBFS instead of minus infinity.
    """
    count = len(samples) // window
    blocks = samples[: count * window].astype(np.float64).reshape(count, window)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    return [float(level) for level in 20 * np.log10(np.maximum(rms, 1e-10))]


def audio_shift_ms(
    reference: np.ndarray, other: np.ndarray, max_shift_ms: int = MAX_SHIFT_SEARCH_MS
) -> float | None:
    """Return how late `other` plays against `reference`, by cross-correlation, in ms.

    Both tracks are cut to the shorter one. The cross-correlation is computed with the
    FFT, zero-padded to a power of two of at least 2 x count samples so the end of one
    track does not wrap onto its start (on the test stretch, 1606872 samples pad to
    2^22 = 4194304). The best lag is looked for within +/- `max_shift_ms`,
    max_shift_ms x 48000 / 1000 samples (48000 for 1000 ms), or the track length if
    shorter, and turned into time with lag x 1000 / 48000 -> ms, in steps of one
    sample, 0.0208 ms. Positive means `other` is late. A shift beyond the reach is
    reported as some smaller one (docs/03 §5.7). `compare_audio` uses it on the whole
    mezzanine and clip.

    Args:
        reference: Mono samples at 48 kHz of the track taken as on time, such as the
            mezzanine's from `_mono_samples`.
        other: Mono samples at 48 kHz of the track to place against it, such as the
            clip's.
        max_shift_ms: Largest shift looked for, early or late, in ms.
            `MAX_SHIFT_SEARCH_MS` (1000) by default.

    Returns:
        The shift in ms, or None when a track is empty or digital silence (all zeros):
        the correlation is then flat and any lag would be a guess. A one-sample track
        has no room to shift and gives 0.0.

    Example:
        A copy delayed 240 samples gives +5.0 ms (240 x 1000 / 48000), one 240 samples
        early -5.0 ms. Test stretch: 0.00 ms between the mezzanine and the clip, and
        100.00 ms with the clip's audio 100 ms late in its timestamps only.
    """
    count = min(len(reference), len(other))
    if count == 0 or not np.any(reference[:count]) or not np.any(other[:count]):
        return None
    a = reference[:count].astype(np.float64)
    b = other[:count].astype(np.float64)
    size = 1 << (2 * count - 1).bit_length()
    correlation = np.fft.irfft(np.fft.rfft(b, size) * np.conj(np.fft.rfft(a, size)), size)
    reach = min(count - 1, max_shift_ms * AUDIO_RATE // 1000)
    lags = (
        np.concatenate([correlation[-reach:], correlation[: reach + 1]])
        if reach
        else correlation[:1]
    )
    return (int(np.argmax(lags)) - reach) * 1000 / AUDIO_RATE


def compare_audio(
    mezzanine_path: Path,
    clip_path: Path,
    window_ms: int = AUDIO_WINDOW_MS,
    max_shift_ms: int = MAX_SHIFT_SEARCH_MS,
) -> AudioComparison:
    """Measure the clip's audio next to the mezzanine's: window levels and shift.

    Decodes both files as mono at 48 kHz, each sample placed at its time
    (`_mono_samples`), cuts each into whole windows of `window_ms`,
    48000 x window_ms / 1000 samples, and takes the RMS level of each
    (`_window_levels_db`). The shift comes from the cross-correlation of the two whole
    tracks (`audio_shift_ms`): the duration check of `verify_clip` cannot see a track
    that is shifted but lasts the same (docs/03 §5.7). `added_sound` and `check_audio`
    apply the limits. `verify-clip` calls it only when the clip has an audio track.

    Args:
        mezzanine_path: Mezzanine the clip was made from.
        clip_path: Vertical clip from `compose_clip`.
        window_ms: Length of each window, in ms. `AUDIO_WINDOW_MS` (100) by default.
        max_shift_ms: Largest shift looked for, either way, in ms.
            `MAX_SHIFT_SEARCH_MS` (1000) by default.

    Returns:
        The level of each window of both tracks and the shift of the clip's audio,
        positive when it plays late; None when a track is empty or digital silence.

    Raises:
        RuntimeError: If FFmpeg exits with an error while decoding a file. The message
            carries FFmpeg's error output.
        subprocess.TimeoutExpired: If decoding a file takes more than 300 s.

    Example:
        On the test stretch both tracks have 1606872 samples, 334 windows of 4800
        samples each, and the shift is 0.00 ms. With the `ebur128` pass, the audio
        checks add 0.8 s to `verify-clip`, 0.6 s of them this comparison (docs/03 §5.7).
    """
    mezzanine = _mono_samples(mezzanine_path)
    clip = _mono_samples(clip_path)
    window = AUDIO_RATE * window_ms // 1000
    return AudioComparison(
        window_ms=window_ms,
        mezzanine_db=_window_levels_db(mezzanine, window),
        clip_db=_window_levels_db(clip, window),
        shift_ms=audio_shift_ms(mezzanine, clip, max_shift_ms),
    )
