"""Run FFmpeg to extract the audio of a video, cut the clip mezzanine and compose the clip.

Only running FFmpeg lives here: the arguments of the clip cut and of the compose, the
crop commands and the audio filter are built by the pure clip domain (`ffmpeg_args.py`,
`sendcmd.py` and `loudness.py`, docs/06 §5.2). The compose can also burn an ASS captions
file and an ASS hook file; `libass.py` checks their fonts and stages them. Before the
compose, `measure_loudness` measures the mezzanine's audio, the first of the two
loudness passes (docs/03 §5.6).
Cut times are milliseconds of the source video; crop windows are pixels and frames of
the mezzanine; loudness is in LUFS and true peaks in dBTP. The `ffmpeg` program must be
on the PATH.
"""

import functools
import subprocess
import tempfile
from pathlib import Path

from content_engine.adapters.media.libass import check_caption_fonts, stage_captions
from content_engine.piece_types.clip.domain.camera_path import CropKeyframe
from content_engine.piece_types.clip.domain.ffmpeg_args import (
    CAPTIONS_FILE,
    HOOK_FILE,
    MIN_FFMPEG_MAJOR,
    build_compose_args,
    build_extract_args,
    ffmpeg_supports_variable_crop,
)
from content_engine.piece_types.clip.domain.hook_ass import HOOK_STYLE_NAME
from content_engine.piece_types.clip.domain.loudness import (
    AudioGain,
    Loudness,
    normalization_gain_db,
    parse_loudnorm_json,
)
from content_engine.piece_types.clip.domain.sendcmd import crop_commands
from content_engine.piece_types.clip.domain.timeline import Timeline


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """Extract the audio track of a video as a mono 16 kHz AAC file, for transcription.

    Runs FFmpeg without the image (`-vn`), mixed down to one channel at 16,000 samples
    per second and encoded as AAC at 64 kbps: a light file to send to AssemblyAI (mono
    16 kHz: docs/01 §4.2 step 3 and docs/04 §4.1 `extract_audio`). 64 kbps was picked by
    the developer for acceptable quality in a light file that uploads fast; it did not
    come from a comparison test (decision "Audio para transcribir", docs/00). The
    container follows the extension of `audio_path`; the pipeline uses `.m4a`
    (docs/01 §4.2). An existing file at `audio_path` is overwritten (`-y`). FFmpeg's
    output is captured, not printed, and FFmpeg is stopped after 600 s, on purpose the
    same 10 min limit the step catalog gives `extract_audio` (docs/04 §4.1).

    Args:
        video_path: Video to read the audio from, for example the original upload.
        audio_path: Where to write the audio file. Its folder must already exist.

    Raises:
        RuntimeError: If FFmpeg exits with an error. The message carries FFmpeg's error
            output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 600 s.

    Example:
        The 3 min 18 s test recording (1920x1080 at 24 fps, stereo AAC at 48 kHz, 490 MB)
        gives a 1.6 MB `.m4a`: AAC, 1 channel, 16000 Hz, about 64 kbps.
    """
    args = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        str(audio_path),
    ]
    try:
        subprocess.run(args, check=True, capture_output=True, timeout=600)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error


def extract_clip(video_path: Path, timeline: Timeline, output_path: Path, fps: int = 30) -> None:
    """Cut the timeline's ranges out of a video and join them into the clip mezzanine.

    The FFmpeg arguments come from `build_extract_args`, a pure function of the clip
    domain; this adapter only runs FFmpeg (docs/03 §5.2). Each range is read straight
    from its place in the source (input seeking). The video ranges (`Timeline.video_cuts`)
    and the audio ranges (`Timeline.cuts`) are joined as two separate tracks, so the
    J cuts keep their offset. The result is H.264 (CRF 16, preset `veryfast`, `yuv420p`)
    at a constant `fps`, with AAC audio at 48 kHz and 192 kbps (docs/03 §5.2). An
    existing file at `output_path` is overwritten. FFmpeg's output is captured, not
    printed, and FFmpeg is stopped after 600 s, the same 10 min the step catalog gives
    `clip.extract` (docs/04 §4.1).

    Args:
        video_path: Source video, usually the original upload. The timeline's times are
            milliseconds of this video.
        timeline: Audio and video ranges to keep, from `build_timeline`.
        output_path: Where to write the mezzanine, for example `mezzanine.mp4`. Its folder
            must already exist.
        fps: Frame rate of the mezzanine. 30 by default: the constant rate that every
            later step counts frames with (docs/03 §5.2).

    Raises:
        ValueError: If a video range is too short to get a whole frame at `fps`. Raised
            by `build_extract_args`, before FFmpeg runs.
        RuntimeError: If FFmpeg exits with an error. The message carries FFmpeg's error
            output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 600 s.

    Example:
        On the test recording (1920x1080 at 24 fps), words 29 to 108 give a timeline of
        10 cuts and 33476 ms. The mezzanine comes out 1920x1080 at 30 fps, with
        round(33476 x 30 / 1000) = round(1004.28) = 1004 frames.
    """
    args = [
        "ffmpeg",
        *build_extract_args(
            source=str(video_path), timeline=timeline, output=str(output_path), fps=fps
        ),
    ]

    try:
        subprocess.run(args, check=True, capture_output=True, timeout=600)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error


@functools.cache
def _ffmpeg_version() -> str:
    """Return what `ffmpeg -version` prints, run once per process and cached.

    The 30 s limit is only a safety cap, picked by the developer without measuring: the
    command answers at once.

    Raises:
        RuntimeError: If `ffmpeg -version` exits with an error. The message carries its
            error output.
        subprocess.TimeoutExpired: If it takes more than 30 s.
    """
    try:
        result = subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, timeout=30)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"ffmpeg -version failed: {error.stderr.decode()}") from error
    return result.stdout.decode(errors="replace")


def measure_loudness(media_path: Path) -> Loudness:
    """Measure the loudness of a file's audio with a `loudnorm` first pass.

    Runs FFmpeg's `loudnorm` filter in measuring mode (`print_format=json`) over the
    audio only (`-vn`) and throws the output away (`-f null`); the filter prints its
    measurements as JSON at the end of FFmpeg's error output, which
    `parse_loudnorm_json` reads. `compose_clip` runs it on the mezzanine, the same audio
    the clip carries (docs/03 §5.6). A silent file does not fail here: it reads as -inf
    LUFS, and `normalization_gain_db` refuses it. FFmpeg's output is captured, not
    printed, and FFmpeg is stopped after 300 s, a safety cap picked by the developer
    without measuring, as for `probe_video`: the pass takes 1.0 s on the test stretch.

    Args:
        media_path: Video or audio file to measure, such as the mezzanine.

    Returns:
        The integrated loudness, true peak and loudness range of its audio.

    Raises:
        RuntimeError: If FFmpeg exits with an error. The message carries FFmpeg's error
            output.
        ValueError: If FFmpeg's output has no readable `loudnorm` JSON
            (`parse_loudnorm_json`).
        subprocess.TimeoutExpired: If FFmpeg runs for more than 300 s.

    Example:
        The test stretch's mezzanine (words 29 to 108, 33.5 s) gives -28.44 LUFS,
        -10.16 dBTP and a range of 5.4 LU, in 1.0 s (docs/03 §5.6).
    """
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        "loudnorm=print_format=json",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(args, check=True, capture_output=True, timeout=300)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error
    return parse_loudnorm_json(result.stderr.decode(errors="replace"))


def compose_clip(
    mezzanine_path: Path,
    keyframes: list[CropKeyframe],
    output_path: Path,
    captions_path: Path | None = None,
    fonts_dir: Path | None = None,
    hook_path: Path | None = None,
) -> AudioGain:
    """Crop the mezzanine along the camera path and scale it to the 1080x1920 vertical clip.

    Before the compose it checks the FFmpeg on the PATH with
    `ffmpeg_supports_variable_crop`: an FFmpeg older than `MIN_FFMPEG_MAJOR` (9) crashes
    or hangs when the crop window changes size (docs/03 §5.6), so the compose stops with
    a clear error instead of hanging until its time limit. `ffmpeg -version` runs only
    once per process.

    With `captions_path`, it then draws the captions small with libass
    (`check_caption_fonts`) and stops if libass would use a font other than the
    style's, in its weight: libass falls back to a system font without failing
    (docs/03 §5.4). With `hook_path` it does the same for the hook file, with its own
    style (`HOOK_STYLE_NAME`).

    Then it measures the mezzanine's audio (`measure_loudness`, the first pass) and
    turns it into a fixed gain (`normalization_gain_db`), stopping if that audio is
    silent. The compose applies the gain with a peak limiter at -2.5 dBTP
    (`LIMITER_CEILING_DBTP`) and encodes the audio once, as AAC at 256 kbps
    (`audio_filter`, the second pass, docs/03 §5.6).

    Last, it writes the `crop_commands` script to `crop.cmd` in a temporary folder and
    runs FFmpeg with `build_compose_args` from that folder, so the filter receives the
    bare file name: a Windows path such as `C:/...` inside a filter argument breaks on
    the `:`. With captions or hook, it first copies each ASS file (as `captions.ass` and
    `hook.ass`) and the fonts into the same folder (`stage_captions`), and the compose
    burns them after the scale, at 1080x1920, the captions first and the hook on top
    (`compose_filter`). The clip is H.264 High in yuv420p at 30 fps with `+faststart`,
    CRF 20 and preset `faster` (`COMPOSE_CRF`, `COMPOSE_PRESET`; docs/03 §5.6).
    There is no frame rate argument: the command times of
    `crop_commands` follow the 30 fps of the mezzanine (docs/03 §5.2) and the clip's own
    rate is 30 fps by design (docs/03 §5.6), so both use their default of 30. The
    temporary folder is deleted at the end. An existing file at `output_path` is
    overwritten. FFmpeg's output is captured, not printed, and FFmpeg is stopped after
    900 s, the same 15 min the step catalog gives `clip.compose` (docs/04 §4.1).

    Args:
        mezzanine_path: Mezzanine from `extract_clip`.
        keyframes: One crop window per mezzanine frame, in frame order, from
            `camera_path`.
        output_path: Where to write the clip, for example `clip.mp4`. Its folder must
            already exist.
        captions_path: ASS file from the `captions` command, burned after the scale.
            None makes a clip without captions.
        fonts_dir: Folder with the font files of the captions, such as
            `assets/fonts`. Needed with `captions_path` or `hook_path`, unused without
            them.
        hook_path: ASS file of the hook (`hook_ass`), burned after the captions, with
            the same font check. None makes a clip without the hook.

    Returns:
        The loudness of the mezzanine's audio, measured by the first pass before the
        compose, and the gain applied to it. It is not the clip's loudness, which
        `probe_loudness` measures. The `compose` command prints both.

    Raises:
        ValueError: If `keyframes` is empty, or if `captions_path` or `hook_path` comes
            without `fonts_dir`, before FFmpeg runs. Also, before the compose runs, if
            the captions file has no `Style: Caption,...` line, or the hook file no
            `Style: Hook,...` line (`read_ass_style`), if the
            loudness pass gives no readable `loudnorm` JSON, or if the mezzanine's
            audio is silent, at or below -70 LUFS (`normalization_gain_db`).
        RuntimeError: If the FFmpeg on the PATH is older than 9, before the compose
            runs; the message carries the first line of `ffmpeg -version`. With
            captions or hook, also before the compose if `fonts_dir` has no font file or
            libass would pick another font (`check_caption_fonts`). Also if
            `ffmpeg -version`, the loudness pass or the compose exits with an error;
            the message then carries FFmpeg's error output.
        subprocess.TimeoutExpired: If FFmpeg runs for more than 900 s, the font check
            or the loudness pass for more than 300 s, or `ffmpeg -version` takes more
            than 30 s. The caps of the loudness pass and of `ffmpeg -version` are for
            safety, not measured.

    Example:
        On the test stretch (words 29 to 108) the 1004 keyframes give a 579-line
        `crop.cmd`, and the clip comes out 1080x1920 at 30 fps with 1004 frames. The
        mezzanine's audio measures -28.44 LUFS and -10.16 dBTP, so the gain is
        -14 - (-28.44) = +14.44 dB, and the clip's audio landed at -14.5 LUFS and
        -1.9 dBTP in T2.5 (ceiling -2 dBTP; -2.5 now). With captions, font check and
        loudness pass included, the compose took 13.7 s in T2.5; before it, copying the
        audio, 12.4 s with captions and 7.5 s without (docs/03 §5.6 and §9). In T2.7,
        with CRF 20 `faster`, the compose of the 48.3 s clip C took 23.1 s (docs/03
        §5.6).
        With Ubuntu 24.04's FFmpeg 6.1.1 it stops at once with
        `RuntimeError: compose needs FFmpeg 9 or later, found: ffmpeg version
        6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FFmpeg developers. Older versions
        crash or hang when the crop changes size (docs/03 section 5.6).`
    """
    if not keyframes:
        raise ValueError("the camera path has no keyframes")
    if (captions_path is not None or hook_path is not None) and fonts_dir is None:
        raise ValueError("captions and the hook need a fonts folder")
    version = _ffmpeg_version()
    if not ffmpeg_supports_variable_crop(version):
        raise RuntimeError(
            f"compose needs FFmpeg {MIN_FFMPEG_MAJOR} or later, found: {version.splitlines()[0]}. "
            "Older versions crash or hang when the crop changes size (docs/03 section 5.6)."
        )
    if captions_path is not None and fonts_dir is not None:
        check_caption_fonts(captions_path, fonts_dir, frames=len(keyframes))
    if hook_path is not None and fonts_dir is not None:
        check_caption_fonts(hook_path, fonts_dir, frames=len(keyframes), style_name=HOOK_STYLE_NAME)
    measured = measure_loudness(mezzanine_path)
    gain_db = normalization_gain_db(measured)
    with tempfile.TemporaryDirectory() as work_dir:
        commands_file = Path(work_dir) / "crop.cmd"
        commands_file.write_text(crop_commands(keyframes), encoding="utf8")
        if captions_path is not None and fonts_dir is not None:
            stage_captions(captions_path, fonts_dir, Path(work_dir))
        if hook_path is not None and fonts_dir is not None:
            stage_captions(hook_path, fonts_dir, Path(work_dir), name=HOOK_FILE)
        args = [
            "ffmpeg",
            *build_compose_args(
                mezzanine=str(mezzanine_path.resolve()),
                first=keyframes[0],
                commands_file=commands_file.name,
                output=str(output_path.resolve()),
                gain_db=gain_db,
                captions_file=CAPTIONS_FILE if captions_path is not None else None,
                hook_file=HOOK_FILE if hook_path is not None else None,
            ),
        ]
        try:
            subprocess.run(args, check=True, capture_output=True, timeout=900, cwd=work_dir)
        except subprocess.CalledProcessError as error:
            raise RuntimeError(f"FFmpeg failed: {error.stderr.decode()}") from error
    return AudioGain(measured=measured, gain_db=gain_db)
