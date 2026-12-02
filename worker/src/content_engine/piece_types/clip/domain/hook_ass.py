"""The on-screen hook of a clip, written as its own ASS subtitle file (docs/03 §5.4).

Pure code: it splits Claude's `hook.text` into lines, colors its `hook.keywords` and
writes the ASS text; the media adapter burns it after the captions (`compose_clip`). It
is a separate file from the captions so `verify-clip` can measure each one alone with
libass: the hook sits above the face and the captions below it, and one box around both
would cover the face. Positions and sizes are pixels of the 1080x1920 output; frames are
frames of the clip at 30 fps.
"""

import itertools
import re

from pydantic import BaseModel, ConfigDict, Field

from content_engine.piece_types.clip.domain.captions_ass import (
    ORGANIC_SAFE_ZONE,
    HexColor,
    ass_color,
    ass_file_header,
    ass_override_color,
    ass_time,
    caption_text,
)
from content_engine.piece_types.clip.domain.decision_rules import bare_word, letter_words
from content_engine.piece_types.clip.domain.ffmpeg_args import OUTPUT_W

HOOK_STYLE_NAME = "Hook"
"""Name of the only ASS style of the hook file; `read_ass_style` finds its line by it."""

_TRAILING = re.compile(r"^(.*?)([,.;:!?…]*)$")
"""A token split into its text (group 1) and its closing punctuation (group 2)."""


class HookStyle(BaseModel):
    """How the hook looks: chosen by Alex on real frames of the 3 test clips (T2.7).

    White Figtree Bold 60 on a black box, keywords in Guidepost's orange: the captions'
    box with the colors swapped. Two lines fit between the top of the safe zone
    (y = 160) and the face of a close-up, which starts at y = 340-499 in the first 3 s
    of the test clips (the top of the face box in output pixels, frames 0-89 of clips
    A, B and C, measured on 1 dec 2026). Immutable.

    Attributes:
        font_name: Font family, the captions' one (Figtree).
        bold: Whether the bold face is used.
        size_px: Font size, in output pixels.
        text_color: Color of the words. #FFFFFF.
        keyword_color: Color of `hook.keywords`. #FF7B2A, Guidepost's orange.
        box_color: Color of the box behind each line. #000000.
        box_padding_px: Space between the text and the edge of the box, in output pixels.
        max_chars_per_line: Most characters on one line, spaces included. 26: with
            Figtree Bold 60 the longest test line, '10% of ChatGPT answers' (22),
            measures 608 px with its box (libass draws it at x = 236-843).
        top_px: Top edge of the box of the first line, in output pixels: the top of the
            organic safe zone (160).
    """

    font_name: str = "Figtree"
    bold: bool = True
    size_px: int = Field(default=60, gt=0)
    text_color: HexColor = "#FFFFFF"
    keyword_color: HexColor = "#FF7B2A"
    box_color: HexColor = "#000000"
    box_padding_px: int = Field(default=16, ge=0)
    max_chars_per_line: int = Field(default=26, ge=1)
    top_px: int = Field(default=ORGANIC_SAFE_ZONE.top, ge=0)

    model_config = ConfigDict(frozen=True)


def hook_lines(text: str, max_chars: int) -> list[str]:
    """Split a hook into the fewest lines of up to `max_chars`, as even as possible.

    Among the splits with the fewest lines, the one whose longest line is shortest
    wins, the rule of the captions (docs/03 §5.4, step 2). A word longer than
    `max_chars` goes on its own line.

    Args:
        text: The hook text.
        max_chars: Most characters on one line, spaces included.

    Returns:
        The lines, in order; empty for an empty text.

    Example:
        This hook has 43 characters, so it needs 2 lines. Of the splits in
        2 lines, "Great SEO, yet under" (20) and "10% of ChatGPT answers" (22) have the
        shortest longest line.

        >>> hook_lines("Great SEO, yet under 10% of ChatGPT answers", 26)
        ['Great SEO, yet under', '10% of ChatGPT answers']
    """
    words = text.split()
    for breaks in range(len(words)):
        best: list[str] | None = None
        for cut in itertools.combinations(range(1, len(words)), breaks):
            edges = [0, *cut, len(words)]
            lines = [" ".join(words[a:b]) for a, b in itertools.pairwise(edges)]
            if all(len(line) <= max_chars or " " not in line for line in lines) and (
                best is None or max(map(len, lines)) < max(map(len, best))
            ):
                best = lines
        if best is not None:
            return best
    return []


def _is_keyword(token: str, parts: set[str]) -> bool:
    """Whether a hook token is one of the keyword parts, as `check_decision` matches them."""
    return bare_word(token) in parts or not letter_words(token).isdisjoint(parts)


def hook_line_text(line: str, keywords: list[str], style: HookStyle) -> str:
    """Return one hook line as ASS text, with the keywords in `keyword_color`.

    A keyword of several words ("AI tools") colors each of its words. Closing
    punctuation stays in `text_color`. A token matches a keyword the way
    `check_decision` does: by its text without punctuation, or by its letter parts. For
    the line "Great SEO, yet" with the keyword "SEO", the result puts `SEO` in the
    keyword color and the comma back in the text color.

    Args:
        line: One line from `hook_lines`.
        keywords: Claude's `hook.keywords`.
        style: The hook style.

    Returns:
        The line, with `1c` color tags around each keyword.
    """
    parts = {bare_word(part) for keyword in keywords for part in keyword.split()}
    key, normal = ass_override_color(style.keyword_color), ass_override_color(style.text_color)
    tokens: list[str] = []
    for token in line.split():
        text = caption_text(token)
        if _is_keyword(token, parts):
            found = _TRAILING.match(text)
            word, tail = (found.group(1), found.group(2)) if found else (text, "")
            text = f"{{\\1c{key}}}{word}{{\\1c{normal}}}{tail}"
        tokens.append(text)
    return " ".join(tokens)


def hook_end_frame(max_seconds: float, total_frames: int, fps: int = 30) -> int:
    """Return the first frame without the hook: `hook.max_seconds` on the clip's clock.

    Args:
        max_seconds: How long the hook stays, `hook_max_seconds` of the spec (3.0).
        total_frames: Frames of the clip; the hook never goes past them.
        fps: Frame rate of the clip.

    Returns:
        round(max_seconds x fps), at most `total_frames`.

    Example:
        3.0 s x 30 fps = 90, so the hook shows on frames 0 to 89 (docs/03 §5.4). Test
        clip B has 1449 frames, far more than 90; a 50-frame clip would end it at 50.

        >>> hook_end_frame(3.0, 1449)
        90
        >>> hook_end_frame(3.0, 50)
        50
    """
    return min(round(max_seconds * fps), total_frames)


def hook_ass(
    text: str, keywords: list[str], style: HookStyle, end_frame: int, fps: int = 30
) -> str:
    """Write the hook as the text of an ASS file: one event from frame 0 to `end_frame`.

    The lines are centered on x = 540 with `an8`, so `pos` gives the top of the text;
    the box (`BorderStyle` 3) adds `box_padding_px` around it, and libass draws it 1 px
    higher than that, as with the captions (docs/03 §5.4, step 5), so `pos` adds 1 px
    and the first box starts at `top_px`: measured on test clip B, y 160-313. Each line
    gets its own box; with this padding they touch.

    Args:
        text: Claude's `hook.text`.
        keywords: Claude's `hook.keywords`.
        style: The hook style.
        end_frame: First frame without the hook, from `hook_end_frame`.
        fps: Frame rate of the clip.

    Returns:
        The file text, ending with a newline.

    Example:
        The `pos` is 160 + 16 + 1 = 177 (`top_px` + `box_padding_px` + 1 px). The event
        ends at half a frame before frame 90, (90 - 0.5) / 30 = 2.983 s, written in
        hundredths as 0:00:02.98 (the same half-frame rule as the captions, docs/03 §5.4).

        >>> text = hook_ass("Great SEO, yet", ["SEO"], HookStyle(), end_frame=90)
        >>> text.splitlines()[-1].split(",,")[0]
        'Dialogue: 0,0:00:00.00,0:00:02.98,Hook,hook,0,0,0'
        >>> text.count("Style: Hook,Figtree,60")
        1
    """
    bold = -1 if style.bold else 0
    header = ass_file_header(
        f"Style: {HOOK_STYLE_NAME},{style.font_name},{style.size_px},"
        f"{ass_color(style.text_color)},{ass_color(style.text_color)},"
        f"{ass_color(style.box_color)},{ass_color(style.box_color)},"
        f"{bold},0,0,0,100,100,0,0,3,{style.box_padding_px},0,8,0,0,0,1"
    )
    lines = hook_lines(text, style.max_chars_per_line)
    body = r"\N".join(hook_line_text(line, keywords, style) for line in lines)
    tags = f"\\an8\\pos({OUTPUT_W // 2},{style.top_px + style.box_padding_px + 1})"
    event = (
        f"Dialogue: 0,{ass_time(0, fps)},{ass_time(end_frame, fps)},"
        f"{HOOK_STYLE_NAME},hook,0,0,0,,{{{tags}}}{body}"
    )
    return f"{header}\n{event}\n"
