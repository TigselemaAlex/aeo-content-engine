"""Command line of the worker, built with Typer.

Holds the development commands of the prototype: each one runs one step of the clip
pipeline on local files. Run them from `worker/` with
`uv run python -m content_engine <command>`; `<command> --help` shows the help of each one.
"""

import json
import time
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter, ValidationError

from content_engine.adapters.llm.anthropic import AnthropicJsonLlm
from content_engine.adapters.media.clip_probe import (
    compare_audio,
    match_frames,
    probe_loudness,
    probe_video,
)
from content_engine.adapters.media.face_preview import save_face_preview
from content_engine.adapters.media.ffmpeg import compose_clip, extract_audio, extract_clip
from content_engine.adapters.media.libass import probe_captions
from content_engine.adapters.media.mediapipe_faces import detect_faces
from content_engine.adapters.media.sound_levels import measure_sound_levels
from content_engine.adapters.transcription.assemblyai import transcribe
from content_engine.config import Settings, get_settings
from content_engine.piece_types.clip.domain.audio_checks import check_audio
from content_engine.piece_types.clip.domain.camera_path import (
    CameraPath,
    camera_path,
    cut_at_frames,
    cut_frame_starts_ms,
)
from content_engine.piece_types.clip.domain.caption_checks import (
    check_captions,
    check_hook,
    highlight_plane,
)
from content_engine.piece_types.clip.domain.captions_ass import (
    Box,
    CaptionStyle,
    captions_ass,
    plan_captions,
    read_ass_style,
    words_in_clip,
)
from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.decision_rules import (
    check_decision,
    decision_timeline,
    decision_words,
    emphasis_words,
    segment_words,
    voiced_decision,
)
from content_engine.piece_types.clip.domain.faces import FaceBox, pick_main_face
from content_engine.piece_types.clip.domain.ffmpeg_args import OUTPUT_H, OUTPUT_W
from content_engine.piece_types.clip.domain.hook_ass import HookStyle, hook_ass, hook_end_frame
from content_engine.piece_types.clip.domain.loudness import TARGET_LUFS
from content_engine.piece_types.clip.domain.path_checks import check_path
from content_engine.piece_types.clip.domain.sound import sound_map
from content_engine.piece_types.clip.domain.timeline import (
    Segment,
    Timeline,
    build_timeline,
    words_to_clip_ms,
)
from content_engine.piece_types.clip.domain.verify import Check, VideoInfo, verify_clip
from content_engine.piece_types.clip.steps.decide import DecideResult, decide_clip
from content_engine.shared.errors import PermanentError, RetryableError
from content_engine.shared.prompt import PromptTemplate
from content_engine.shared.transcript import Transcript, Word

app = typer.Typer()
"""The Typer app with every command; `python -m content_engine` and `content-engine` run it."""

PROMPTS_DIR = Path("prompts")
"""Folder with the prompt files, relative to `worker/` (docs/05 §6)."""

FONTS_DIR = Path("assets/fonts")
"""Default folder with the caption fonts, relative to `worker/`.

Holds the Phase 0 caption font, `Figtree-Bold.ttf` v2.0.3 from erikdkennedy/figtree,
with its `OFL.txt` license (docs/03 §5.4, row "Fuentes"). The commands that take
`--fonts-dir` must run from `worker/` for this default to be found.
"""


@app.callback()
def main() -> None:
    """Content Engine worker.

    Development commands that run one step of the clip pipeline on local
    files: extract the audio, transcribe it, cut the mezzanine, find the
    face, build the camera path, write the captions, compose the vertical
    clip and verify it.
    """


def load_settings() -> Settings:
    """Load the worker settings, or stop the command with a readable message.

    Reads the settings from the environment and the `.env` files (`get_settings`). If
    some are missing or empty, prints `Missing or empty setting: <NAME>` to stderr for
    each one, with the name of its environment variable, and exits with code 1 instead
    of showing Pydantic's traceback.

    Returns:
        The settings. `get_settings` caches them after the first call.

    Raises:
        typer.Exit: With code 1 if a setting is missing or empty.

    Example:
        With `ANTHROPIC_API_KEY` set to an empty string, it prints
        `Missing or empty setting: ANTHROPIC_API_KEY` and the command exits with code 1.
    """
    try:
        return get_settings()
    except ValidationError as error:
        for item in error.errors():
            typer.echo(f"Missing or empty setting: {str(item['loc'][0]).upper()}", err=True)
        raise typer.Exit(code=1) from None


@app.command()
def hello() -> None:
    """Print the Claude model that generates pieces, to check the settings.

    Reads the settings from the environment and the .env files and prints
    CLAUDE_MODEL_GENERATE. If ANTHROPIC_API_KEY or ASSEMBLYAI_API_KEY is
    missing or empty, it says which one and exits with code 1.
    """
    settings = load_settings()
    print(settings.claude_model_generate)


@app.command("extract-audio")
def extract_audio_command(
    video: Annotated[Path, typer.Argument(help="Video to take the audio from")],
    output: Annotated[Path, typer.Argument(help="Audio file to write (.m4a)")],
) -> None:
    """Extract the audio track of a video, for transcription.

    Writes the audio of VIDEO to OUTPUT as mono 16 kHz AAC, a light file
    to send to AssemblyAI (the container follows the extension of OUTPUT).
    Prints the size of the file in MB (1 MB = 1,000,000 bytes).
    """
    extract_audio(video_path=video, audio_path=output)
    size_mb = output.stat().st_size / 1_000_000
    print(f"Audio saved to {output} ({size_mb:.1f} MB)")


@app.command("transcribe")
def transcribe_audio_command(
    audio: Annotated[Path, typer.Argument(help="Audio file from extract-audio")],
    output: Annotated[Path, typer.Argument(help="Transcript JSON to write")],
) -> None:
    """Transcribe an audio file with AssemblyAI and save the transcript as JSON.

    Sends AUDIO with fillers kept ("um", "uh"), speaker labels and the
    glossary AEO, ChatGPT, and writes to OUTPUT every word with its index,
    text, times in milliseconds, speaker, confidence and whether it is a
    filler. Prints the number of words, the length in seconds and the
    number of fillers. Needs ASSEMBLYAI_API_KEY, and also ANTHROPIC_API_KEY
    because every command that loads the settings checks both.
    """
    settings = load_settings()
    transcript = transcribe(
        audio_path=audio,
        api_key=settings.assemblyai_api_key.get_secret_value(),
        glossary=["AEO", "ChatGPT"],
    )
    transcript_to_json = transcript.model_dump_json(indent=2)
    output.write_text(transcript_to_json, encoding="utf-8")
    fillers_count = sum(1 for w in transcript.words if w.is_disfluency)
    print(
        f"Transcript saved to {output} "
        f"({len(transcript.words)} words - "
        f"{transcript.duration_ms / 1000:.1f}s - {fillers_count} fillers)"
    )


@app.command("cut")
def cut_command(
    video: Annotated[Path, typer.Argument(help="Original video")],
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON from transcribe")],
    from_word: Annotated[int, typer.Option("--from", help="First word index")],
    to_word: Annotated[int, typer.Option("--to", help="Last word index")],
    output: Annotated[Path, typer.Option(help="Output video")] = Path("mezzanine.mp4"),
) -> None:
    """Cut a word range out of the video, without fillers or long pauses.

    Keeps the words of the transcript from --from to --to (both included),
    drops the fillers, splits at pauses longer than 500 ms, adds J cuts and
    writes the mezzanine: the source resolution at 30 fps, H.264 with AAC
    audio. Prints the number of cuts and the length of the clip in
    milliseconds.
    """
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    timeline = build_timeline(
        words=transcript.words, segment=Segment(from_word=from_word, to_word=to_word)
    )

    extract_clip(video_path=video, timeline=timeline, output_path=output)

    print(
        f"Clip saved to {output} with {len(timeline.cuts)} cuts and {timeline.duration_ms:.1f}ms "
    )


def ask_claude(words: list[Word], moment: Segment, spec: ClipDecideSpec) -> DecideResult:
    """Ask Claude for the edit decisions of one moment, or stop the command if it fails.

    Loads the settings, the clip_decide prompt and the shared system prompt, and runs
    `decide_clip` with the Anthropic adapter. Run it from `worker/`, where `PROMPTS_DIR`
    is.

    Args:
        words: The transcript words, indexed by position.
        moment: First and last word of the moment.
        spec: The clip rules.

    Returns:
        The checked decision, with the prompt version, the attempts and the tokens.

    Raises:
        typer.Exit: With code 1 if a setting is missing, the answer still breaks a rule
            after the repair, or Claude cannot be reached.
    """
    settings = load_settings()
    template = PromptTemplate.parse((PROMPTS_DIR / "clip_decide.md.j2").read_text(encoding="utf8"))
    system = (PROMPTS_DIR / "_shared" / "system.md").read_text(encoding="utf8")
    llm = AnthropicJsonLlm(
        api_key=settings.anthropic_api_key.get_secret_value(),
        model_generate=settings.claude_model_generate,
        model_validate=settings.claude_model_validate,
    )
    try:
        return decide_clip(llm, template, system, words, moment, spec)
    except (PermanentError, RetryableError) as error:
        typer.echo(f"clip.decide failed: {error}", err=True)
        raise typer.Exit(code=1) from None


@app.command("decide-clip")
def decide_clip_command(
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON from transcribe")],
    from_word: Annotated[int, typer.Option("--from", help="First word of the moment")],
    to_word: Annotated[int, typer.Option("--to", help="Last word of the moment")],
    spec_path: Annotated[Path, typer.Option("--spec", help="Clip rules JSON")] = Path(
        "evals/specs/guidepost-clip.json"
    ),
    output: Annotated[Path, typer.Option(help="Output decision JSON")] = Path("decision.json"),
) -> None:
    """Ask Claude for the edit decisions of one moment and save them as JSON.

    Sends the moment's words and the clip rules with the clip_decide
    prompt, checks the answer (schema, 30-60 s, hook within 3 s, no
    invented figures) and, if a rule breaks, asks once more with the
    errors. Saves the decision with the prompt version, the attempts and
    the tokens, and prints a summary. Exits with code 1 if the answer
    still breaks a rule or Claude cannot be reached.
    """
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    spec = ClipDecideSpec.model_validate_json(spec_path.read_text(encoding="utf8"))
    result = ask_claude(transcript.words, Segment(from_word=from_word, to_word=to_word), spec)
    output.write_text(result.model_dump_json(indent=2), encoding="utf8")

    decision = result.decision
    timeline = decision_timeline(decision, transcript.words, spec)
    hook_ms = timeline.to_clip_ms(transcript.words[decision.story.hook_word].start_ms)
    tokens_in = sum(usage.input_tokens for usage in result.usage)
    tokens_out = sum(usage.output_tokens for usage in result.usage)
    print(f"Decision saved to {output} ({result.prompt_ref}, {result.attempts} attempt(s))")
    if result.first_errors:
        print("First answer broke: " + " | ".join(result.first_errors))
    print(
        f"Clip {timeline.duration_ms / 1000:.1f} s in {len(timeline.cuts)} cuts; "
        f"hook word {decision.story.hook_word} at {(hook_ms or 0) / 1000:.1f} s; "
        f"hook {decision.hook.text!r}"
    )
    print(f"Tokens: {tokens_in} in, {tokens_out} out ({result.usage[-1].model})")


@app.command("detect-faces")
def detect_faces_command(
    video: Annotated[Path, typer.Argument(help="Mezzanine from cut")],
    output: Annotated[Path, typer.Option(help="Output JSON")] = Path("faces.json"),
    previews: Annotated[Path, typer.Option(help="Folder for preview images")] = Path(
        "face-previews"
    ),
    model: Annotated[Path, typer.Option(help="Face detection model")] = Path(
        "models/blaze_face_short_range.tflite"
    ),
) -> None:
    """Find the main face over time; save it as JSON plus preview images.

    Detects faces in VIDEO 10 times per second, keeps the biggest and most
    persistent face, and saves its boxes in pixels of the video, with times
    in milliseconds from its start. Also draws 5 of the boxes on their
    frames as JPG images, to check them by eye. Run it from worker/ so the
    default --model path is found. Prints how many boxes the main face kept
    out of all the boxes found.
    """
    boxes = detect_faces(video_path=video, model_path=model)
    main_face = pick_main_face(boxes=boxes)

    data = [box.model_dump() for box in main_face]

    output.write_text(json.dumps(data, indent=2), encoding="utf8")

    images = save_face_preview(video_path=video, boxes=main_face, output_dir=previews)

    print(
        f"Main face saved to {output} "
        f"({len(main_face)} of {len(boxes)} boxes - {len(images)} previews in {previews})"
    )


@app.command("camera-path")
def camera_path_command(
    faces_path: Annotated[Path, typer.Argument(help="Faces JSON from detect-faces")],
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON used with cut")],
    from_word: Annotated[int, typer.Option("--from", help="First word index")],
    to_word: Annotated[int, typer.Option("--to", help="Last word index")],
    frame_width: Annotated[int, typer.Option(help="Mezzanine width in pixels")],
    frame_height: Annotated[int, typer.Option(help="Mezzanine height in pixels")],
    zoom_words: Annotated[
        list[int] | None, typer.Option("--zoom-word", help="Word index to zoom on (repeatable)")
    ] = None,
    output: Annotated[Path, typer.Option(help="Output JSON")] = Path("camera-path.json"),
) -> None:
    """Build the crop keyframes that follow the face, with zooms and cut bridges.

    Rebuilds the cuts from the transcript, --from and --to, which must be
    the same ones given to cut so the cut points match the mezzanine.
    Writes one 9:16 crop window per frame at 30 fps (time in milliseconds,
    then x, y, width and height in mezzanine pixels) and the stretches
    without a face. Prints the number of keyframes, cut bridges, zooms and
    stretches without a face.
    """
    faces = TypeAdapter(list[FaceBox]).validate_json(faces_path.read_text(encoding="utf8"))
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    timeline = build_timeline(
        words=transcript.words, segment=Segment(from_word=from_word, to_word=to_word)
    )
    zoom_at_ms = words_to_clip_ms(
        word_indices=zoom_words or [], words=transcript.words, timeline=timeline
    )

    path = camera_path(
        faces=faces,
        frame_w=frame_width,
        frame_h=frame_height,
        duration_ms=timeline.duration_ms,
        zoom_at_ms=zoom_at_ms,
        cut_at_ms=timeline.video_cut_points_ms,
    )

    output.write_text(path.model_dump_json(indent=2), encoding="utf8")
    print(
        f"Camera path saved to {output} "
        f"({len(path.keyframes)} keyframes - {len(timeline.video_cut_points_ms)} cut bridges - "
        f"{len(zoom_at_ms)} zooms - {len(path.no_face)} stretches without a face)"
    )


@app.command("captions")
def captions_command(
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON used with cut")],
    faces_path: Annotated[Path, typer.Argument(help="Faces JSON from detect-faces")],
    camera_path_file: Annotated[Path, typer.Argument(help="Camera path JSON from camera-path")],
    from_word: Annotated[int, typer.Option("--from", help="First word index")],
    to_word: Annotated[int, typer.Option("--to", help="Last word index")],
    highlight: Annotated[
        str, typer.Option(help="Words to highlight: word, keywords or none")
    ] = "word",
    keyword_words: Annotated[
        list[int] | None,
        typer.Option("--keyword-word", help="Word index to highlight with keywords (repeatable)"),
    ] = None,
    output: Annotated[Path, typer.Option(help="Output ASS file")] = Path("captions.ass"),
) -> None:
    """Write the word-by-word captions of the clip as an ASS subtitle file.

    Rebuilds the cuts from the transcript, --from and --to, which must be
    the same ones given to cut and camera-path. Keeps the words the clip
    plays (no fillers), groups them in lines of up to 4 words and 22
    characters, and places each line 20 px below the lowest chin of its
    frames, in Figtree Bold 72 on a black box. Each word turns white on
    the frame nearest its start; with --highlight keywords only the words
    given with --keyword-word do. Prints the number of lines, of words and
    of words shorter than a frame (shown, but never highlighted).
    """
    try:
        style = CaptionStyle.model_validate({"highlight_mode": highlight})
    except ValidationError:
        raise typer.BadParameter(
            "must be word, keywords or none", param_hint="--highlight"
        ) from None
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    faces = TypeAdapter(list[FaceBox]).validate_json(faces_path.read_text(encoding="utf8"))
    path = CameraPath.model_validate_json(camera_path_file.read_text(encoding="utf8"))
    timeline = build_timeline(
        words=transcript.words, segment=Segment(from_word=from_word, to_word=to_word)
    )
    cut_ms = cut_frame_starts_ms(cut_at_frames(timeline.video_cut_points_ms, timeline.duration_ms))
    words = words_in_clip(transcript.words[from_word : to_word + 1], timeline)
    plan = plan_captions(words, path.keyframes, faces, cut_ms, style)
    keywords = frozenset(keyword_words or [])
    output.write_text(captions_ass(plan, style, keywords), encoding="utf8")
    print(
        f"Captions saved to {output} ({len(plan.lines)} lines - {len(words)} words - "
        f"{len(plan.skipped)} shorter than a frame)"
    )


@app.command("compose")
def compose_command(
    mezzanine: Annotated[Path, typer.Argument(help="Mezzanine from cut")],
    camera_path_file: Annotated[Path, typer.Argument(help="Camera path JSON from camera-path")],
    output: Annotated[Path, typer.Option(help="Output vertical video")] = Path("clip.mp4"),
    captions: Annotated[
        Path | None, typer.Option(help="ASS file from captions, burned into the clip")
    ] = None,
    fonts_dir: Annotated[Path, typer.Option(help="Folder with the caption fonts")] = FONTS_DIR,
) -> None:
    """Crop the mezzanine along the camera path into a 1080x1920 clip.

    Moves a crop window over MEZZANINE frame by frame, as CAMERA_PATH_FILE
    says, scales each window to 1080x1920 and writes the vertical clip to
    --output: H.264 at 30 fps. First measures the loudness of the
    mezzanine's audio and stops if it is silent; then applies the fixed
    gain that takes it to -14 LUFS, with a peak limiter at -2.5 dBTP, and
    encodes it as AAC at 256 kbps. With --captions it also burns the
    captions, with the fonts of --fonts-dir, and stops before rendering if
    libass would use another font or weight. Run it from worker/ so the
    default --fonts-dir is found. Prints the number of frames, the
    mezzanine's loudness and true peak, and the gain it applied.
    """
    path = CameraPath.model_validate_json(camera_path_file.read_text(encoding="utf8"))
    audio = compose_clip(
        mezzanine_path=mezzanine,
        keyframes=path.keyframes,
        output_path=output,
        captions_path=captions,
        fonts_dir=fonts_dir if captions is not None else None,
    )
    print(
        f"Vertical clip saved to {output} ({len(path.keyframes)} frames at {OUTPUT_W}x{OUTPUT_H}"
        f"{', with captions' if captions is not None else ''}; audio "
        f"{audio.measured.integrated_lufs:.1f} LUFS, peak {audio.measured.true_peak_dbtp:.1f} "
        f"dBTP, gain {audio.gain_db:+.1f} dB to {TARGET_LUFS:g} LUFS)"
    )


@app.command("verify-clip")
def verify_clip_command(
    clip: Annotated[Path, typer.Argument(help="Vertical clip from compose")],
    mezzanine: Annotated[Path, typer.Argument(help="Mezzanine the clip was made from")],
    camera_path_file: Annotated[Path, typer.Argument(help="Camera path JSON used with compose")],
    faces_path: Annotated[Path, typer.Argument(help="Faces JSON from detect-faces")],
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON used with cut")],
    from_word: Annotated[int, typer.Option("--from", help="First word index")],
    to_word: Annotated[int, typer.Option("--to", help="Last word index")],
    captions: Annotated[
        Path | None, typer.Option(help="ASS file burned into the clip, to check it too")
    ] = None,
    fonts_dir: Annotated[Path, typer.Option(help="Folder with the caption fonts")] = FONTS_DIR,
) -> None:
    """Check that a vertical clip follows its camera path and has the right audio.

    Give it the same files and --from and --to used to make the clip.
    Checks the size (1080x1920), 30 fps, one frame per keyframe and audio
    within 1 frame of the video; that every frame shows its own crop
    window and each cut bridge lands on its cut; that the face is not cut
    more than 5 % per side (or evenly, when it does not fit); and that the
    window has no jumps over 20 px per frame (unless the face moved as much)
    and no wobbles (the peak of a smooth turn is not one). Checks the
    audio too: -14 +/- 1 LUFS (with its loudness range, only reported), a
    true peak of -1 dBTP or less, no shift over 1 ms against the
    mezzanine's audio, and no 100 ms window more than 1 dB louder than the
    mezzanine's plus the clip's gain (nothing added). An audio check with
    nothing to measure fails with its reason; a clip without audio fails
    all four. With --captions it draws the captions alone with libass and
    also checks the font, the words, that each word turns white within
    half a frame of its start, that the captions never overlap the face,
    and warns when they leave the platform safe zone. The caption style is
    read from the ASS file. Prints one line per check (14, or 19 with
    --captions) and exits with code 1 if any fails; a warning does not.
    """
    path = CameraPath.model_validate_json(camera_path_file.read_text(encoding="utf8"))
    faces = TypeAdapter(list[FaceBox]).validate_json(faces_path.read_text(encoding="utf8"))
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    timeline = build_timeline(
        words=transcript.words, segment=Segment(from_word=from_word, to_word=to_word)
    )
    checks = run_checks(
        clip=clip,
        mezzanine=mezzanine,
        path=path,
        faces=faces,
        words=transcript.words[from_word : to_word + 1],
        timeline=timeline,
        fonts_dir=fonts_dir,
        captions=captions,
    )
    if print_checks(checks):
        raise typer.Exit(code=1)


def run_checks(
    clip: Path,
    mezzanine: Path,
    path: CameraPath,
    faces: list[FaceBox],
    words: list[Word],
    timeline: Timeline,
    fonts_dir: Path,
    captions: Path | None = None,
    hook: Path | None = None,
    hook_end: int = 0,
    source: VideoInfo | None = None,
) -> list[Check]:
    """Run every check of `verify-clip` on a clip: picture, camera, audio, captions, hook.

    The captions and the hook are each drawn alone with libass (`probe_captions`); the
    boxes of both are left out when each frame is compared with its crop window.

    Args:
        clip: Vertical clip from `compose`.
        mezzanine: Mezzanine the clip was made from.
        path: The camera path the clip was made with.
        faces: Boxes of the main face, in mezzanine pixels.
        words: The clip's words in play order, for the caption checks.
        timeline: The clip's cuts.
        fonts_dir: Folder with the caption fonts.
        captions: ASS file burned into the clip, or None.
        hook: ASS file of the hook burned into the clip, or None.
        hook_end: First frame without the hook, from `hook_end_frame`.
        source: The mezzanine's `probe_video`, if already read; None reads it here
            (it decodes the whole mezzanine: 9 to 16 s on the 3 test clips,
            docs/03 §9).

    Returns:
        14 checks, 19 with captions and 23 with the hook (4 more). Each is a
        `Check`; `print_checks` prints them.
    """
    frame_count = len(path.keyframes)
    cut_frames = cut_at_frames(timeline.video_cut_points_ms, timeline.duration_ms)
    if source is None:
        source = probe_video(mezzanine)
    ass_text = captions.read_text(encoding="utf8") if captions is not None else ""
    frames, fonts = (
        probe_captions(
            captions,
            fonts_dir,
            frames=frame_count,
            highlight=highlight_plane(read_ass_style(ass_text)),
        )
        if captions is not None
        else ([], [])
    )
    hook_text = hook.read_text(encoding="utf8") if hook is not None else ""
    hook_frames, hook_fonts = (
        probe_captions(hook, fonts_dir, frames=frame_count) if hook is not None else ([], [])
    )
    covers: list[list[Box]] | None = None
    if captions is not None or hook is not None:
        covers = [[] for _ in range(frame_count)]
        for frame in [*frames, *hook_frames]:
            if frame.caption is not None and frame.frame < frame_count:
                covers[frame.frame].append(frame.caption)

    info = probe_video(clip)
    checks = verify_clip(
        info=info,
        matches=match_frames(mezzanine, clip, path.keyframes, covers=covers),
        path=check_path(
            path.keyframes, faces, cut_frames, frame_w=source.width, frame_h=source.height
        ),
        cut_frames=cut_frames,
    )
    if info.audio_duration_ms is None:
        checks += check_audio(loudness=None, comparison=None)
    else:
        checks += check_audio(
            loudness=probe_loudness(clip), comparison=compare_audio(mezzanine, clip)
        )
    if captions is not None:
        checks += check_captions(
            ass_text=ass_text,
            words=words,
            timeline=timeline,
            frames=frames,
            fonts=fonts,
            keyframes=path.keyframes,
            faces=faces,
            cut_frames=cut_frames,
        )
    if hook is not None:
        checks += check_hook(
            ass_text=hook_text,
            frames=hook_frames,
            fonts=hook_fonts,
            keyframes=path.keyframes,
            faces=faces,
            cut_frames=cut_frames,
            end_frame=hook_end,
        )
    return checks


def print_checks(checks: list[Check]) -> int:
    """Print one line per check and a summary; return how many blocking checks failed.

    Args:
        checks: The checks, from `run_checks`.

    Returns:
        The number of blocking checks that failed. A warning does not count.
    """
    for check in checks:
        mark = "OK  " if check.ok else ("FAIL" if check.blocking else "WARN")
        print(f"{mark} {check.name:<24} {check.value}  (limit {check.limit})")
    failed = sum(1 for check in checks if not check.ok and check.blocking)
    warned = sum(1 for check in checks if not check.ok and not check.blocking)
    print(
        f"{len(checks) - failed - warned} of {len(checks)} checks passed"
        f"{f', {warned} warning' + ('s' if warned > 1 else '') if warned else ''}"
    )
    return failed


@app.command("prototype")
def prototype_command(
    video: Annotated[Path, typer.Argument(help="Original video")],
    transcript_path: Annotated[Path, typer.Argument(help="Transcript JSON from transcribe")],
    from_word: Annotated[int, typer.Option("--from", help="First word of the moment")],
    to_word: Annotated[int, typer.Option("--to", help="Last word of the moment")],
    decision_path: Annotated[
        Path | None,
        typer.Option("--decision", help="Saved decision JSON from decide-clip; skips Claude"),
    ] = None,
    spec_path: Annotated[Path, typer.Option("--spec", help="Clip rules JSON")] = Path(
        "evals/specs/guidepost-clip.json"
    ),
    out_dir: Annotated[Path, typer.Option("--out", help="Folder for every file made")] = Path(
        "prototype"
    ),
    highlight: Annotated[
        str, typer.Option(help="Words to highlight: word, keywords or none")
    ] = "word",
    fonts_dir: Annotated[Path, typer.Option(help="Folder with the caption fonts")] = FONTS_DIR,
    model: Annotated[Path, typer.Option(help="Face detection model")] = Path(
        "models/blaze_face_short_range.tflite"
    ),
) -> None:
    """Make a finished clip from the video in one go, and time each part.

    With --decision it uses a decision saved by decide-clip for the moment
    given by --from and --to; without it, Claude decides that moment (it
    needs ANTHROPIC_API_KEY and costs a few cents: at most about 0.38 USD
    per moment, docs/03 section 9). Then it measures where the original's
    audio has sound, keeps a repeated word at a cut edge on its voiced
    copy, and checks the final decision again against the transcript and
    the clip rules, timed with the sound (it stops if a rule breaks).

    It builds the timeline from the decision (Claude's segments, extra cuts
    and kept pauses), with each cut edge moved to the real start and end of
    the voice and 600 ms kept in long pauses after a sentence. It cuts the
    mezzanine, finds the face, builds the camera path with Claude's zooms,
    writes the captions (with Claude's caption keywords when --highlight is
    keywords) and the hook (the first 3 s, above the face), composes the
    1080x1920 clip at -14 LUFS and runs the 23 checks: those of verify-clip
    plus 4 on the hook.

    Every file lands in --out: decision.json (only when Claude decided),
    mezzanine.mp4, faces.json, camera-path.json, captions.ass, hook.ass,
    clip.mp4 and timings.json. Run it from worker/. Prints the checks and
    the seconds of each part, and exits with code 1 if a check fails. With
    a saved decision it took 90 to 130 s on the 3 test clips, most of it in
    verify (docs/03 section 9).
    """
    try:
        style = CaptionStyle.model_validate({"highlight_mode": highlight})
    except ValidationError:
        raise typer.BadParameter(
            "must be word, keywords or none", param_hint="--highlight"
        ) from None
    transcript = Transcript.model_validate_json(transcript_path.read_text(encoding="utf8"))
    moment = Segment(from_word=from_word, to_word=to_word)
    spec = ClipDecideSpec.model_validate_json(spec_path.read_text(encoding="utf8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    seconds: dict[str, float] = {}
    clock = time.perf_counter()

    def lap(part: str) -> None:
        nonlocal clock
        now = time.perf_counter()
        seconds[part] = round(now - clock, 1)
        clock = now

    if decision_path is not None:
        result = DecideResult.model_validate_json(decision_path.read_text(encoding="utf8"))
    else:
        result = ask_claude(transcript.words, moment, spec)
        (out_dir / "decision.json").write_text(result.model_dump_json(indent=2), encoding="utf8")
    lap("decide" if decision_path is None else "decide (saved)")

    sound = sound_map(measure_sound_levels(video))
    decision = voiced_decision(result.decision, transcript.words, sound)
    errors = check_decision(decision, transcript.words, moment, spec, sound=sound)
    if errors:
        for error in errors:
            typer.echo(f"decision breaks a rule: {error}", err=True)
        raise typer.Exit(code=1)
    timeline = decision_timeline(decision, transcript.words, spec, sound=sound)
    lap("sound and timeline")

    mezzanine = out_dir / "mezzanine.mp4"
    extract_clip(video_path=video, timeline=timeline, output_path=mezzanine)
    lap("cut")

    faces = pick_main_face(boxes=detect_faces(video_path=mezzanine, model_path=model))
    (out_dir / "faces.json").write_text(
        json.dumps([box.model_dump() for box in faces], indent=2), encoding="utf8"
    )
    lap("faces")

    source = probe_video(mezzanine)
    lap("probe mezzanine")

    path = camera_path(
        faces=faces,
        frame_w=source.width,
        frame_h=source.height,
        duration_ms=timeline.duration_ms,
        zoom_at_ms=words_to_clip_ms(
            word_indices=emphasis_words(decision, "zoom"), words=transcript.words, timeline=timeline
        ),
        cut_at_ms=timeline.video_cut_points_ms,
    )
    (out_dir / "camera-path.json").write_text(path.model_dump_json(indent=2), encoding="utf8")
    lap("camera path")

    cut_ms = cut_frame_starts_ms(cut_at_frames(timeline.video_cut_points_ms, timeline.duration_ms))
    plan = plan_captions(
        words_in_clip(segment_words(decision, transcript.words), timeline),
        path.keyframes,
        faces,
        cut_ms,
        style,
    )
    keywords = frozenset(emphasis_words(decision, "caption_keyword"))
    captions = out_dir / "captions.ass"
    captions.write_text(captions_ass(plan, style, keywords), encoding="utf8")
    hook_end = hook_end_frame(spec.hook_max_seconds, len(path.keyframes))
    hook = out_dir / "hook.ass"
    hook.write_text(
        hook_ass(decision.hook.text, decision.hook.keywords, HookStyle(), hook_end),
        encoding="utf8",
    )
    lap("captions and hook")

    clip = out_dir / "clip.mp4"
    compose_clip(
        mezzanine_path=mezzanine,
        keyframes=path.keyframes,
        output_path=clip,
        captions_path=captions,
        fonts_dir=fonts_dir,
        hook_path=hook,
    )
    lap("compose")

    checks = run_checks(
        clip=clip,
        mezzanine=mezzanine,
        path=path,
        faces=faces,
        words=decision_words(decision, transcript.words),
        timeline=timeline,
        fonts_dir=fonts_dir,
        captions=captions,
        hook=hook,
        hook_end=hook_end,
        source=source,
    )
    lap("verify")
    (out_dir / "timings.json").write_text(json.dumps(seconds, indent=2), encoding="utf8")

    failed = print_checks(checks)
    print(
        f"Clip saved to {clip}: {timeline.duration_ms / 1000:.1f} s, {len(timeline.cuts)} cuts, "
        f"{len(plan.lines)} caption lines, hook {decision.hook.text!r}"
    )
    for part, spent in seconds.items():
        print(f"  {part:<18} {spent:6.1f} s")
    print(f"  {'total':<18} {sum(seconds.values()):6.1f} s")
    if failed:
        raise typer.Exit(code=1)
