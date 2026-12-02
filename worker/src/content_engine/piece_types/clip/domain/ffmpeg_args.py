"""Build the FFmpeg arguments that cut the mezzanine and compose the vertical clip.

Two commands: one cuts a timeline into the mezzanine (docs/03 §5.2), the other crops
the mezzanine along the camera path and scales it to the 1080x1920 clip (docs/03 §5.6),
optionally burning an ASS captions file drawn in output pixels (docs/03 §5.4). The
compose also brings the mezzanine's audio to -14 LUFS with the fixed gain and peak
limiter of `audio_filter` (`loudness.py`) and encodes it once, as AAC (docs/03 §5.6).
Pure code: it only builds lists of strings; the media adapter runs FFmpeg. Cut times
are milliseconds of the original video and FFmpeg receives them in seconds. Frame
counts are frames of the mezzanine, which runs at a constant 30 fps, and crop windows
are mezzanine pixels.

It also reads the FFmpeg version from the text of `ffmpeg -version`, which the adapter
runs, so the compose can refuse an FFmpeg older than 9, which breaks the variable crop
(docs/03 §5.6).
"""

import re

from content_engine.piece_types.clip.domain.camera_path import CropKeyframe
from content_engine.piece_types.clip.domain.loudness import AUDIO_RATE, audio_filter
from content_engine.piece_types.clip.domain.sendcmd import CROP_FILTER
from content_engine.piece_types.clip.domain.timeline import Cut, Timeline

VIDEO_READ_EXTRA_MS = 100
"""Extra milliseconds read for each image cut, beyond its length (docs/03 §5.2).

They make sure there are always frames to trim. With the rounding on the running total
(`frame_counts`) a cut may need up to 1 frame more than its own length, 1000 / 30 =
33.3 ms, and with a 24 fps original the read may fall short by a whole source frame,
1000 / 24 = 41.7 ms. The worst case is 33.3 + 41.7 = 75 ms, which 100 ms covers with
room to spare. Checked on the test recording: a 1035 ms cut that must get 32 frames
comes out with 31 without the extra read, and with 32 with 100 ms (decision
"Extracción del intermedio", docs/00).

`concat_filter` then trims every image cut to its exact frame count, so the extra
frames are dropped and never reach the mezzanine.
"""


def seconds(ms: int) -> str:
    """Format milliseconds as the seconds string FFmpeg takes in `-ss` and `-t`.

    The count is ms / 1000 -> s, written with 3 decimals so no millisecond is lost.

    Args:
        ms: A time or a duration in milliseconds.

    Returns:
        The seconds as text, such as `"2.940"`.

    Example:
        2940 / 1000 = 2.940 s.

        >>> seconds(2940)
        '2.940'
        >>> seconds(61234)
        '61.234'
    """
    return f"{ms / 1000:.3f}"


def input_args(source: str, cut: Cut, extra_ms: int = 0) -> list[str]:
    """Build the FFmpeg input that reads one cut of the source video.

    `-ss` before `-i` seeks straight to the cut's start, so FFmpeg does not decode
    the video from the beginning, and `-t` reads only the cut's length (docs/03 §5.2).

    Args:
        source: Path or URL of the original video.
        cut: The range to read, in milliseconds of the original video.
        extra_ms: Milliseconds to read past the cut's end. 0 or more;
            `build_extract_args` passes `VIDEO_READ_EXTRA_MS` for image cuts.

    Returns:
        The six arguments `-ss <start> -t <duration> -i <source>`, times in seconds.

    Example:
        The cut 2940-5620 ms starts at 2.940 s and lasts 5620 - 2940 = 2680 ms, or
        2.780 s with 100 ms extra.

        >>> input_args("video.mp4", Cut(start_ms=2940, end_ms=5620))
        ['-ss', '2.940', '-t', '2.680', '-i', 'video.mp4']
        >>> input_args("video.mp4", Cut(start_ms=2940, end_ms=5620), extra_ms=100)[3]
        '2.780'
    """
    duration_ms = cut.end_ms - cut.start_ms + extra_ms
    return ["-ss", seconds(cut.start_ms), "-t", seconds(duration_ms), "-i", source]


def frame_counts(cuts: list[Cut], fps: int = 30) -> list[int]:
    """Return the frames each cut gets in the clip, rounded on the running total.

    Rounding where each cut ends in the clip, instead of each cut on its own,
    keeps every cut within half a frame of its place: the errors never add up.
    Cut k ends at frame round(end of cut k in the clip in ms x fps / 1000), and gets
    that frame minus where the previous cut ended (docs/03 §5.2). The camera path
    uses the same count to place its frames (docs/03 §5.3).

    Args:
        cuts: Cuts in play order. Only their lengths matter, not where they start.
        fps: Frames per second of the mezzanine. 30 by default (docs/03 §5.2).

    Returns:
        One frame count per cut, each 1 or more. They add up to the clip's length in
        frames. Empty if `cuts` is empty.

    Raises:
        ValueError: If a cut gets no frame after rounding. Only a cut shorter than one
            frame (1000 / 30 = 33.3 ms at 30 fps) can.

    Example:
        Image cuts of 3206, 2350 and 1131 ms from the test recording end at 3206, 5556
        and 6687 ms in the clip. In frames, ms x 30 / 1000 gives 96.18, 166.68 and
        200.61, rounded to 96, 167 and 201, so the cuts get 96, 167 - 96 = 71 and
        201 - 167 = 34 frames.

        >>> frame_counts([
        ...     Cut(start_ms=0, end_ms=3206),
        ...     Cut(start_ms=0, end_ms=2350),
        ...     Cut(start_ms=0, end_ms=1131),
        ... ])
        [96, 71, 34]
    """
    counts: list[int] = []
    elapsed_ms = 0
    first_frame = 0
    for k, cut in enumerate(cuts):
        elapsed_ms += cut.end_ms - cut.start_ms
        last_frame = round(elapsed_ms * fps / 1000)
        if last_frame == first_frame:
            raise ValueError(f"cut {k} lasts {cut.end_ms - cut.start_ms} ms, less than one frame")
        counts.append(last_frame - first_frame)
        first_frame = last_frame
    return counts


JOIN_FADE_MS = 10
"""Fade at both ends of each audio cut, in milliseconds, so a join never clicks.

Decided by Alex in T2.7 (1 dec 2026): the cuts were joined dry, and once they follow
the real end of the voice (`sound.py`) a join can land on sound; on test clip B the
join before "Why?" made the biggest sample jump of the clip, 1.3 times its 99.9th
percentile (docs/03 §5.2). 10 ms is too short to hear as a fade and does not change
any length.
"""


def concat_filter(frame_counts: list[int], fps: int = 30, audio_ms: list[int] | None = None) -> str:
    """Join the video cuts and the audio cuts as two separate tracks.

    Inputs come in pairs: 2k is the video of cut k and 2k + 1 its audio.
    Each video cut is set to fps and trimmed to its exact frame count. Video
    and audio are joined on their own, so J cuts keep their offset and no
    silence or frozen frames are added (docs/03 §5.2).

    Each video cut resets its timestamps to 0 (`setpts=PTS-STARTPTS`), is converted
    to `fps`, keeps only its first frames (`trim=end_frame`) and resets its timestamps
    again before the join.

    With `audio_ms`, each audio cut fades in and out over `JOIN_FADE_MS` at its ends
    (`afade`, docs/03 §5.2): the fade-in starts at 0 and the fade-out at
    (length - `JOIN_FADE_MS`) / 1000 s, both lasting 10 / 1000 = 0.010 s. The length
    of an audio cut is its duration in `Timeline.cuts`, so no length changes.

    Args:
        frame_counts: Frames of each cut, in play order, as returned by the function
            `frame_counts`.
        fps: Frames per second of the mezzanine. 30 by default (docs/03 §5.2).
        audio_ms: Length of each audio cut, in milliseconds, to place its fade out.
            None joins the audio dry.

    Returns:
        A `-filter_complex` graph whose outputs are `[v]` (video) and `[a]` (audio).

    Example:
        Two cuts of 53 and 76 frames: inputs 0 and 2 are their images, 1 and 3 their
        audio.

        >>> for part in concat_filter([53, 76]).split(";"):
        ...     print(part)
        [0:v]setpts=PTS-STARTPTS,fps=30,trim=end_frame=53,setpts=PTS-STARTPTS[v0]
        [2:v]setpts=PTS-STARTPTS,fps=30,trim=end_frame=76,setpts=PTS-STARTPTS[v1]
        [v0][v1]concat=n=2:v=1:a=0[v]
        [1:a][3:a]concat=n=2:v=0:a=1[a]

        With audio cuts of 1767 and 2533 ms, each audio gets its two fades; the
        fade-outs start at (1767 - 10) / 1000 = 1.757 s and (2533 - 10) / 1000 = 2.523 s:

        >>> for part in concat_filter([53, 76], audio_ms=[1767, 2533]).split(";")[2:4]:
        ...     print(part)
        [1:a]asetpts=PTS-STARTPTS,afade=t=in:d=0.010,afade=t=out:st=1.757:d=0.010[a0]
        [3:a]asetpts=PTS-STARTPTS,afade=t=in:d=0.010,afade=t=out:st=2.523:d=0.010[a1]
    """
    cut_count = len(frame_counts)
    video_parts = [
        f"[{2 * k}:v]setpts=PTS-STARTPTS,fps={fps},trim=end_frame={count},setpts=PTS-STARTPTS[v{k}]"
        for k, count in enumerate(frame_counts)
    ]
    video_labels = "".join(f"[v{k}]" for k in range(cut_count))
    fade = seconds(JOIN_FADE_MS)
    audio_parts = (
        [
            f"[{2 * k + 1}:a]asetpts=PTS-STARTPTS,afade=t=in:d={fade},"
            f"afade=t=out:st={seconds(length - JOIN_FADE_MS)}:d={fade}[a{k}]"
            for k, length in enumerate(audio_ms)
        ]
        if audio_ms is not None
        else []
    )
    audio_labels = "".join(
        f"[a{k}]" if audio_ms is not None else f"[{2 * k + 1}:a]" for k in range(cut_count)
    )
    return ";".join(
        [
            *video_parts,
            *audio_parts,
            f"{video_labels}concat=n={cut_count}:v=1:a=0[v]",
            f"{audio_labels}concat=n={cut_count}:v=0:a=1[a]",
        ]
    )


def build_extract_args(source: str, timeline: Timeline, output: str, fps: int = 30) -> list[str]:
    """Build the FFmpeg arguments that cut a timeline into the mezzanine.

    Each cut becomes two inputs, its image (`timeline.video_cuts`, read
    `VIDEO_READ_EXTRA_MS` longer) and its audio (`timeline.cuts`). `concat_filter`
    trims each image to its frame count and joins images and audio separately. The
    output follows docs/03 §5.2: H.264 (`libx264`) with CRF 16, preset `veryfast`
    and `yuv420p`, plus AAC audio at 192 kbps and 48 kHz. `veryfast` because the
    mezzanine is temporary and speed matters more than size (decision "Extracción del
    intermedio", docs/00). `-y` overwrites `output` if it exists.

    Args:
        source: Path or URL of the original video.
        timeline: The clip's audio and image cuts.
        output: Path of the mezzanine to write.
        fps: Frame rate of the mezzanine. 30 by default (docs/03 §5.2).

    Returns:
        The arguments to pass after the `ffmpeg` program name.

    Raises:
        ValueError: From `frame_counts`, if an image cut is shorter than one frame.

    Example:
        Image cuts of 1753 and 2547 ms are read as 1753 + 100 = 1853 ms and
        2547 + 100 = 2647 ms. They are trimmed to 1753 x 30 / 1000 = 52.59 -> 53 frames
        and 4300 x 30 / 1000 = 129 -> 129 - 53 = 76 frames.

        >>> timeline = Timeline(
        ...     cuts=[Cut(start_ms=0, end_ms=1620), Cut(start_ms=2940, end_ms=5620)],
        ...     video_cuts=[Cut(start_ms=0, end_ms=1753), Cut(start_ms=3073, end_ms=5620)],
        ... )
        >>> args = build_extract_args("video.mp4", timeline, "mezzanine.mp4")
        >>> args[1:7]
        ['-ss', '0.000', '-t', '1.853', '-i', 'video.mp4']
        >>> args[13:19]
        ['-ss', '3.073', '-t', '2.647', '-i', 'video.mp4']
        >>> "trim=end_frame=53" in args[26] and "trim=end_frame=76" in args[26]
        True
    """
    args = ["-y"]

    for video_cut, audio_cut in zip(timeline.video_cuts, timeline.cuts, strict=True):
        args.extend(input_args(source=source, cut=video_cut, extra_ms=VIDEO_READ_EXTRA_MS))
        args.extend(input_args(source=source, cut=audio_cut))

    args.extend(
        [
            "-filter_complex",
            concat_filter(
                frame_counts=frame_counts(cuts=timeline.video_cuts, fps=fps),
                fps=fps,
                audio_ms=[cut.end_ms - cut.start_ms for cut in timeline.cuts],
            ),
            "-map",
            "[v]",
            "-map",
            "[a]",
        ]
    )

    args.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            output,
        ]
    )

    return args


OUTPUT_W, OUTPUT_H = 1080, 1920
"""Width and height of the vertical clip, in pixels: 9:16 (docs/03 §5.3 and §5.6)."""

MIN_FFMPEG_MAJOR = 9
"""Oldest FFmpeg major version the compose accepts, because of the variable crop (docs/03 §5.6).

The crop window changes size during the clip, with the zooms and cut bridges. Measured in
the CI on 26 nov 2026: with Ubuntu 24.04's FFmpeg 6.1.1, `crop` crashes (segmentation
fault) or hangs when it changes size mid-video; moving the window without resizing it
works. With FFmpeg 9.0.2 the test stretch comes out with 0 of 1004 frames on the wrong
window (decision "Recorte variable y verificación del clip", docs/00). Versions 7 and 8
were not tried, so 9 is the oldest version seen working, not a proven limit (docs/03
§5.6). Chosen by Alex on 26 nov 2026.
"""


def ffmpeg_major_version(version_output: str) -> int | None:
    """Return the major version number written in the output of `ffmpeg -version`.

    Looks for `ffmpeg version`, an optional `n` and the digits before the first dot.
    FFmpeg prints that on the first line. Release builds of FFmpeg-Builds (BtbN), such
    as the 9.0.2 the CI downloads (`.github/workflows/ci.yml`), write the version with
    the `n` in front. Builds of FFmpeg's development branch (git master) write `N-`
    instead of a version number and get `None`, as does text that does not come from
    FFmpeg.

    Args:
        version_output: What `ffmpeg -version` prints, all of it or just its first line.

    Returns:
        The major version, such as 9 for 9.0.2, or `None` if the text has no
        `ffmpeg version <number>.`.

    Example:
        The gyan.dev Windows build on the developer's machine, the FFmpeg-Builds build
        of the CI, Ubuntu 24.04's package and a development-branch build:

        >>> ffmpeg_major_version("ffmpeg version 9.0.2-full_build-www.gyan.dev")
        9
        >>> ffmpeg_major_version("ffmpeg version n9.0.2-963-g4d831360c9-20251125")
        9
        >>> ffmpeg_major_version("ffmpeg version 6.1.1-3ubuntu5")
        6
        >>> print(ffmpeg_major_version("ffmpeg version N-121234-gabcdef0123"))
        None
    """
    match = re.search(r"ffmpeg version n?(\d+)\.", version_output)
    return int(match.group(1)) if match else None


def ffmpeg_supports_variable_crop(version_output: str) -> bool:
    """Return whether this FFmpeg can crop with a window that changes size.

    True when the major version from `ffmpeg_major_version` is `MIN_FFMPEG_MAJOR` (9)
    or later. An unknown version, such as a development-branch build, is let through
    because its text cannot tell how old it is; if it breaks the crop, the render
    integration test (`worker/tests/integration/test_compose_render.py`) fails
    (docs/04 §2). `compose_clip` asks this before running the compose.

    Args:
        version_output: What `ffmpeg -version` prints.

    Returns:
        `True` for FFmpeg 9 or later or an unknown version, `False` for 8 or older.

    Example:
        >>> ffmpeg_supports_variable_crop("ffmpeg version 6.1.1-3ubuntu5")
        False
        >>> ffmpeg_supports_variable_crop("ffmpeg version 9.0.2-full_build-www.gyan.dev")
        True
        >>> ffmpeg_supports_variable_crop("ffmpeg version N-121234-gabcdef0123")
        True
    """
    major = ffmpeg_major_version(version_output)
    return major is None or major >= MIN_FFMPEG_MAJOR


COMPOSE_CRF = 20
"""H.264 quality of the vertical clip (`-crf`): the lower, the better and the larger.

Chosen by Alex in T2.7 (1 dec 2026) with `COMPOSE_PRESET`, from 20 renders of test
clip C (48.3 s) compared by VMAF with a CRF 1 render: `faster` with CRF 20 gives VMAF
98.0 (worst frame 92.6), 37.8 MB and 23.1 s of compose, against 97.6, 43.3 MB and
19.1 s for the provisional `veryfast` with CRF 18 (docs/03 §5.6). The mezzanine uses
CRF 16 (docs/03 §5.2).
"""

COMPOSE_PRESET = "faster"
"""x264 speed preset of the vertical clip (`-preset`): faster ones encode quicker, larger.

Chosen by Alex in T2.7 with `COMPOSE_CRF` (see there). `medium` and `slow` gain about
0.1 VMAF over `faster` at CRF 20 (98.15 against 98.03) and take 9 to 20 s more on
clip C (32.1 and 42.7 s against 23.1 s, docs/03 §5.6). The
mezzanine keeps `veryfast` (docs/03 §5.2).
"""

COMPOSE_AUDIO_BITRATE = "256k"
"""AAC bitrate of the clip's audio (`-b:a`): 256 kbps.

The AAC encode raises the true peak the limiter left: by 0.1 to 0.4 dB at 256 kbps and
by 0.3 to 1.5 dB at 192 kbps, the mezzanine's bitrate (two runs on the test stretch with
limiter ceilings from -1 to -3 dBTP: 7 on an audio-only file, 5 on the clip). With the
-2 dBTP ceiling of T2.5 the clip's peak went from -2.00 to -1.91 dBTP at 256 kbps,
under the -1 limit, and would reach -0.64 at 192 kbps; the ceiling is now -2.5
(`LIMITER_CEILING_DBTP`). It costs
(256 - 192) kbit/s x 60 s / 8 = 480 KB more per minute than 192 kbps. Chosen by Alex on
30 nov 2026 (docs/03 §5.6).
"""

SCALE_FLAGS = "bicubic"
"""Scaler FFmpeg uses to enlarge each crop window to 1080x1920.

Chosen by Alex on 26 nov 2026 from a comparison on the test stretch (33.5 s): encode
time, and detail kept, measured by shrinking the output back and comparing it with the
source crop. bilinear 6.0 s and 43.8 dB, bicubic 6.7 s and 45.4 dB, lanczos 8.1 s and
44.5 dB, spline 17.3 s and 44.4 dB. bicubic and lanczos look the same on the face, and
bicubic keeps the most detail for less time.
"""


CAPTIONS_FILE = "captions.ass"
"""Name the captions file gets in the temporary folder FFmpeg runs from.

A bare relative name, because a Windows path such as `C:/...` breaks a filter option on
its `:` (docs/03 §5.6); `stage_captions` copies the file there.
"""

HOOK_FILE = "hook.ass"
"""Name the hook file gets in the temporary folder FFmpeg runs from (see `CAPTIONS_FILE`)."""

CAPTION_FONTS_DIR = "fonts"
"""Name the caption fonts folder gets in the temporary folder FFmpeg runs from.

A bare relative name for the same reason as `CAPTIONS_FILE`; `stage_captions` copies
the font files there.
"""


def captions_filter(captions_file: str = CAPTIONS_FILE, fonts_dir: str = CAPTION_FONTS_DIR) -> str:
    """Build the `ass` filter that burns a captions file with the fonts of one folder.

    Both paths must be bare relative names: a Windows path such as `C:/...` breaks the
    filter on its `:`, so the adapter runs FFmpeg from a temporary folder (docs/03 §5.6).
    `fontsdir` adds the fonts of that folder to the ones libass can pick. The compose
    and `probe_captions` both use this filter, so the checks see what the clip gets.

    Args:
        captions_file: The ASS file, as a bare file name. `CAPTIONS_FILE` by default.
        fonts_dir: The fonts folder, as a bare folder name. `CAPTION_FONTS_DIR` by
            default.

    Returns:
        The filter, without a leading or trailing comma.

    Example:
        >>> captions_filter("captions.ass", "fonts")
        'ass=filename=captions.ass:fontsdir=fonts'
    """
    return f"ass=filename={captions_file}:fontsdir={fonts_dir}"


def compose_filter(
    first: CropKeyframe,
    commands_file: str,
    captions_file: str | None = None,
    fonts_dir: str = CAPTION_FONTS_DIR,
    hook_file: str | None = None,
) -> str:
    """Build the `-filter_complex` graph that crops along the camera path and scales to 9:16.

    Four filters on the mezzanine video, in order, and a fifth with captions:

    1. `sendcmd` reads the script of `crop_commands` and moves the crop window on
       every frame where it changes.
    2. `crop@camera` (`CROP_FILTER`) starts with the window of the first frame. It
       needs `exact=1`: without it, crop rounds odd x and y down to even on yuv420p
       video (its color is stored at half resolution), so the camera moved in 2 px
       steps. Measured on the test stretch (1004 frames): without `exact=1`, 53
       frames matched a neighbour's window better than their own; with it, 0.
    3. `scale` enlarges each window to `OUTPUT_W` x `OUTPUT_H` with `SCALE_FLAGS`.
       The crop size changes during the clip with the zooms and cut bridges (92
       sizes and 208 size changes on the test stretch); scale adapts to each new
       input size, so the output always stays 1080x1920. `setsar=1` keeps pixels
       square: a 552x982 window is not exactly 9:16, and scale would otherwise mark
       the output with a non-square pixel shape to keep the window's proportions.
    4. `format=yuv420p`, the pixel format of the clip (docs/03 §5.6).
    5. Only with `captions_file`: the `ass` filter of `captions_filter`, at the end of
       the chain, so the captions are drawn at 1080x1920 and are never cropped or
       scaled (docs/03 §5.6).
    6. Only with `hook_file`: a second `ass` filter with the hook, after the captions.

    Args:
        first: Crop window of frame 0, from `camera_path`.
        commands_file: Path of the `sendcmd` script, as FFmpeg reads it. `compose_clip`
            passes a bare file name, because a Windows path such as `C:/...` breaks
            the filter on its `:`.
        captions_file: ASS file to burn after the scale (`captions_filter`), as a bare
            file name. None adds no captions.
        fonts_dir: Folder with the caption fonts, as a bare folder name.
            `CAPTION_FONTS_DIR` by default; unused without `captions_file` or `hook_file`.
        hook_file: ASS file of the hook (`hook_ass`), as a bare file name. None adds
            no hook.

    Returns:
        The graph, with the mezzanine as input `[0:v]` and the clip video as `[v]`.

    Example:
        The test stretch starts with the 608x1080 window at x 820:

        >>> first = CropKeyframe(t_ms=0, x=820, y=0, w=608, h=1080)
        >>> for part in compose_filter(first, "crop.cmd").split(","):
        ...     print(part)
        [0:v]sendcmd=f=crop.cmd
        crop@camera=608:1080:820:0:exact=1
        scale=1080:1920:flags=bicubic
        setsar=1
        format=yuv420p[v]

        With captions, the `ass` filter goes after `format=yuv420p`:

        >>> compose_filter(first, "crop.cmd", "captions.ass").split(",")[-2:]
        ['format=yuv420p', 'ass=filename=captions.ass:fontsdir=fonts[v]']

        With the hook as well, a second `ass` filter follows the captions' one, so the
        hook is drawn on top of them:

        >>> compose_filter(first, "crop.cmd", "captions.ass", hook_file="hook.ass").split(",")[-2:]
        ['ass=filename=captions.ass:fontsdir=fonts', 'ass=filename=hook.ass:fontsdir=fonts[v]']
    """
    overlays = "".join(
        f",{captions_filter(name, fonts_dir)}" for name in (captions_file, hook_file) if name
    )
    return (
        f"[0:v]sendcmd=f={commands_file},"
        f"{CROP_FILTER}={first.w}:{first.h}:{first.x}:{first.y}:exact=1,"
        f"scale={OUTPUT_W}:{OUTPUT_H}:flags={SCALE_FLAGS},setsar=1,format=yuv420p{overlays}[v]"
    )


def build_compose_args(
    mezzanine: str,
    first: CropKeyframe,
    commands_file: str,
    output: str,
    gain_db: float,
    fps: int = 30,
    captions_file: str | None = None,
    fonts_dir: str = CAPTION_FONTS_DIR,
    hook_file: str | None = None,
) -> list[str]:
    """Build the FFmpeg arguments that turn the mezzanine into the vertical clip.

    The video goes through `compose_filter` and is encoded as H.264 High in yuv420p at
    `fps`, with `+faststart` so it can start playing before it is fully downloaded
    (docs/03 §5.6), with `COMPOSE_PRESET` and `COMPOSE_CRF`. The audio is the
    mezzanine's, the only input, so nothing else can be mixed in (docs/03 §5.6). It goes
    through `audio_filter` (fixed gain and peak limiter at -2.5 dBTP), in the same
    `-filter_complex` as the video after a `;`, and is encoded once, as AAC at
    `COMPOSE_AUDIO_BITRATE` (256 kbps) and `AUDIO_RATE` (48 kHz). The channels are the
    mezzanine's: nothing forces stereo, so a mono mezzanine gives a mono clip (docs/03
    §5.6); the test stretch's is stereo. `-y` overwrites `output` if it exists.

    Args:
        mezzanine: Path of the mezzanine, from `extract_clip`.
        first: Crop window of frame 0, from `camera_path`.
        commands_file: Path of the `sendcmd` script, as FFmpeg reads it (see
            `compose_filter`).
        output: Path of the clip to write.
        gain_db: Fixed gain for the audio, in dB, from `normalization_gain_db`. +14.44
            on the test stretch.
        fps: Frame rate of the clip. 30 by default (docs/03 §5.6).
        captions_file: ASS file to burn, as a bare file name (see `compose_filter`).
            None adds no captions.
        fonts_dir: Folder with the caption fonts, as a bare folder name.
            `CAPTION_FONTS_DIR` by default; unused without `captions_file` or `hook_file`.
        hook_file: ASS file of the hook, as a bare file name (see `compose_filter`).
            None adds no hook.

    Returns:
        The arguments to pass after the `ffmpeg` program name. Captions and hook only
        change the `-filter_complex` graph.

    Example:
        The test stretch, with its first window and its gain of +14.44 dB:

        >>> first = CropKeyframe(t_ms=0, x=820, y=0, w=608, h=1080)
        >>> args = build_compose_args("mezzanine.mp4", first, "crop.cmd", "clip.mp4", 14.44)
        >>> args[4].split(";")[1].startswith("[0:a]volume=14.44dB,aresample=192000,")
        True
        >>> args[:3], args[5:9]
        (['-y', '-i', 'mezzanine.mp4'], ['-map', '[v]', '-map', '[a]'])
        >>> args[9:17]
        ['-c:v', 'libx264', '-profile:v', 'high', '-preset', 'faster', '-crf', '20']
        >>> args[17:25]
        ['-r', '30', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000']
        >>> args[25:]
        ['-movflags', '+faststart', 'clip.mp4']
    """
    video = compose_filter(
        first=first,
        commands_file=commands_file,
        captions_file=captions_file,
        fonts_dir=fonts_dir,
        hook_file=hook_file,
    )
    return [
        "-y",
        "-i",
        mezzanine,
        "-filter_complex",
        f"{video};{audio_filter(gain_db)}",
        "-map",
        "[v]",
        "-map",
        "[a]",
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        COMPOSE_PRESET,
        "-crf",
        str(COMPOSE_CRF),
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        COMPOSE_AUDIO_BITRATE,
        "-ar",
        str(AUDIO_RATE),
        "-movflags",
        "+faststart",
        output,
    ]
