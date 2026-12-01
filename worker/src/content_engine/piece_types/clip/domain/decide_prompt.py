"""What Claude reads to edit a clip: the words of the moment with their indices (docs/03 §4).

Pure code. Claude cannot measure time, so every line also says how long it lasts once
the timeline removes its fillers and long pauses (docs/03 §5.1); with that it can keep
the clip between `min_seconds` and `max_seconds` without guessing.
"""

from pydantic import BaseModel, ConfigDict

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.timeline import Segment, build_timeline
from content_engine.shared.transcript import Word

_SENTENCE_ENDS = (".", "?", "!")


class MomentView(BaseModel):
    """The moment as Claude sees it.

    Attributes:
        text: One line per sentence, see `format_moment`.
        window_from: First word Claude may use: the moment start minus the margin.
        window_to: Last word Claude may use: the moment end plus the margin.
        moment_seconds: How long the moment lasts as is, after the timeline removes
            fillers and long pauses.
    """

    text: str
    window_from: int
    window_to: int
    moment_seconds: float

    model_config = ConfigDict(frozen=True)


def moment_window(words: list[Word], moment: Segment, margin_ms: int) -> Segment:
    """Return the words a decision may use: the moment plus `margin_ms` on each side.

    A word is inside when it starts no earlier than `margin_ms` before the moment's
    first word and ends no later than `margin_ms` after its last word.

    Args:
        words: The transcript words, indexed by position.
        moment: The chosen moment.
        margin_ms: Margin on each side, `ClipDecideSpec.moment_margin_ms` (15 s).

    Returns:
        The widened word range.

    Raises:
        ValueError: If the moment ends past the last word.

    Example:
        Words every 1000 ms; a 2000 ms margin around words 5-6 reaches words 3-8.

        >>> words = [
        ...     Word(i=k, text="w", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=False)
        ...     for k in range(12)
        ... ]
        >>> moment_window(words, Segment(from_word=5, to_word=6), 2000)
        Segment(from_word=3, to_word=8)
    """
    if moment.to_word >= len(words):
        raise ValueError(f"moment ends at word {moment.to_word}, past the last word")
    earliest_ms = words[moment.from_word].start_ms - margin_ms
    latest_ms = words[moment.to_word].end_ms + margin_ms
    first = moment.from_word
    while first > 0 and words[first - 1].start_ms >= earliest_ms:
        first -= 1
    last = moment.to_word
    while last + 1 < len(words) and words[last + 1].end_ms <= latest_ms:
        last += 1
    return Segment(from_word=first, to_word=last)


def _lines(window: Segment, moment: Segment, words: list[Word]) -> list[Segment]:
    """Split the window into sentences, also breaking where the moment starts and ends."""
    lines: list[Segment] = []
    start = window.from_word
    for k in range(window.from_word, window.to_word + 1):
        ends_sentence = words[k].text.endswith(_SENTENCE_ENDS)
        next_is_boundary = k + 1 in (moment.from_word, moment.to_word + 1)
        if ends_sentence or next_is_boundary or k == window.to_word:
            lines.append(Segment(from_word=start, to_word=k))
            start = k + 1
    return lines


def _kept_seconds(words: list[Word], segment: Segment, spec: ClipDecideSpec) -> float:
    """Seconds a word range lasts in the clip; 0 if it is all fillers."""
    try:
        timeline = build_timeline(
            words=words,
            segment=segment,
            pause_max_ms=spec.pause_max_ms,
            j_cut_frames=spec.j_cut_frames,
        )
    except ValueError:
        return 0.0
    return timeline.duration_ms / 1000


def format_moment(words: list[Word], moment: Segment, spec: ClipDecideSpec) -> MomentView:
    """Write the moment and its margin as the indexed text Claude reads.

    Each line is one sentence: `w29-w41 · 6.1 s · [29]And [30]if ...`. A filler is
    followed by `<filler>` and a silence longer than `pause_max_ms` by
    `<pause 1.2 s>`. Lines of the margin start with `(margin)`. The seconds are those
    of the line alone in the clip; lines added together come within a few tens of
    milliseconds of the real total, because each cut has its own margins.

    Args:
        words: The transcript words, indexed by position.
        moment: The chosen moment.
        spec: The clip rules (margin, pause limit, J cut).

    Returns:
        The text, the usable window and the moment's own duration.

    Raises:
        ValueError: If the moment ends past the last word.

    Example:
        Two sentences, a filler in the second and a 1600 ms silence. The first line is
        0-1000 ms plus the 120 ms margin after: 1.1 s. In the second the filler goes
        and the silence splits it into two cuts of 60 + 400 + 120 = 580 ms: 1.2 s.

        >>> texts = ["Hi", "there.", "Um,", "so", "yes."]
        >>> starts = [0, 600, 1500, 2100, 4100]
        >>> words = [
        ...     Word(i=k, text=t, start_ms=s, end_ms=s + 400, speaker="A",
        ...          confidence=1.0, is_disfluency=t == "Um,")
        ...     for k, (t, s) in enumerate(zip(texts, starts))
        ... ]
        >>> view = format_moment(words, Segment(from_word=0, to_word=4),
        ...                      ClipDecideSpec(client_name="Demo"))
        >>> print(view.text)
        w0–w1 · 1.1 s · [0]Hi [1]there.
        w2–w4 · 1.2 s · [2]Um,<filler> [3]so <pause 1.6 s> [4]yes.
    """
    window = moment_window(words, moment, spec.moment_margin_ms)
    rendered: list[str] = []
    for line in _lines(window, moment, words):
        tokens: list[str] = []
        for k in range(line.from_word, line.to_word + 1):
            token = f"[{k}]{words[k].text}"
            if words[k].is_disfluency:
                token += "<filler>"
            tokens.append(token)
            if k < window.to_word:
                gap_ms = words[k + 1].start_ms - words[k].end_ms
                if gap_ms > spec.pause_max_ms:
                    tokens.append(f"<pause {gap_ms / 1000:.1f} s>")
        inside = moment.from_word <= line.from_word <= moment.to_word
        prefix = "" if inside else "(margin) "
        seconds = _kept_seconds(words, line, spec)
        rendered.append(
            f"{prefix}w{line.from_word}–w{line.to_word} · {seconds:.1f} s · {' '.join(tokens)}"
        )
    return MomentView(
        text="\n".join(rendered),
        window_from=window.from_word,
        window_to=window.to_word,
        moment_seconds=_kept_seconds(words, moment, spec),
    )
