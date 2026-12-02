"""Turn a word range of the transcript into the cuts of a clip (docs/03 §5.1).

Pure code: no disk, network or FFmpeg. Words are addressed by their position in the
transcript word list. Every `Cut` is in milliseconds of the original video's clock;
"clip time" is milliseconds from the start of the clip, which is also the start of the
mezzanine (docs/03 §5.2). Frame counts assume the mezzanine's constant 30 fps.
"""

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from content_engine.piece_types.clip.domain.sound import MAX_QUIET_MS, SoundMap
from content_engine.shared.transcript import Word

SOUND_REACH_MS = 500
"""How far a cut edge may move from the transcript time to reach the real end of a sound.

Measured in T2.7 on the 40 pauses over 500 ms of the test recording: the sound goes on
past the transcript end by 35 ms in the median and 224 ms at the 90th percentile, up to
437 ms after "40%.", and starts before the transcript start by 85 ms in the median and
253 ms at the 90th percentile, up to 422 ms. 500 ms covers them; longer tails are
breaths or noise ("SEO." 887 ms). Chosen by the developer, not compared with others.
"""

NUMBER_REACH_MS = 1000
"""How far the end of a word with digits may move to reach the end of its sound.

AssemblyAI writes several spoken words as one figure, "ten percent" as "10%.", with the
time of the first one only: on test clip B "10%." ends at 98542 ms, after "ten", and
"percent" sounds at 98900-99250, 708 ms later (T2.7, decided by Alex on 1 dec 2026).
"""

NUMBER_JOIN_MS = 300
"""Silence the sound of a figure may pause and go on: 250 ms between "ten" and "percent"."""

LONG_PAUSE_MS = 1000
"""A silence after the end of a sentence longer than this keeps `SENTENCE_PAUSE_MS`."""

SENTENCE_PAUSE_MS = 600
"""Silence kept for a long pause after the end of a sentence, half on each side.

Chosen by Alex in T2.7 (1 dec 2026) after "40%. Why?" on test clip B, where a 2271 ms
pause cut to the 180 ms of the margins sounded abrupt (docs/03 §5.1).
"""

SENTENCE_END = re.compile(r"[.!?…]['\"”’)\]]*$")
"""Punctuation that ends a sentence, optionally followed by closing quotes or brackets."""


class Segment(BaseModel):
    """A range of consecutive transcript words, both ends included.

    It is the unit the edit decisions use (`segments` in docs/03 §4.2) and what the
    timeline splits around fillers and long pauses. Immutable.

    Attributes:
        from_word: Position of the first word in the transcript word list. 0 or more.
        to_word: Position of the last word, included. 0 or more and not lower than
            `from_word`, so a one-word segment has both equal.
    """

    from_word: int = Field(ge=0)
    to_word: int = Field(ge=0)

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        """Reject a segment that ends before it starts.

        Returns:
            The segment itself, unchanged.

        Raises:
            ValueError: If `to_word` is lower than `from_word`. Pydantic reports it
                as a `ValidationError`.
        """
        if self.to_word < self.from_word:
            raise ValueError("to_word must not be lower than from_word")
        return self


class Cut(BaseModel):
    """A time range of the original video that goes into the clip.

    The same type holds the audio ranges (`Timeline.cuts`) and the image ranges
    (`Timeline.video_cuts`). Immutable.

    Attributes:
        start_ms: Where the range starts, in milliseconds of the original video. 0 or more.
        end_ms: Where the range ends, in milliseconds of the original video. Strictly
            after `start_ms`, so a cut always lasts at least 1 ms.
    """

    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        """Reject a cut that does not end after it starts.

        Returns:
            The cut itself, unchanged.

        Raises:
            ValueError: If `end_ms` is equal to or lower than `start_ms`. Pydantic
                reports it as a `ValidationError`.
        """
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be after start_ms")
        return self


class Timeline(BaseModel):
    """The cuts of one clip, in the order they play, for audio and image separately.

    Audio and image differ only by the J cuts (docs/03 §5.1, step 5): at each join the
    audio of the next cut starts before its image. Both lists play back to back, have
    one entry per cut and add up to the same duration, so the clip never drifts out of
    sync. The audio cuts are the reference for clip time, because subtitles follow the
    audio. Immutable.

    Attributes:
        cuts: Audio ranges of the original video, in play order (a hook may come
            before earlier words).
        video_cuts: Image ranges of the original video, one per audio cut, as built by
            `add_j_cuts`. They must last the same total as `cuts`.

    Example:
        Two cuts with a 133 ms J cut (4 frames at 30 fps): the first image runs 133 ms
        longer than its audio and the second starts 133 ms later.

        >>> audio = [Cut(start_ms=0, end_ms=1620), Cut(start_ms=2940, end_ms=5620)]
        >>> timeline = Timeline(cuts=audio, video_cuts=add_j_cuts(audio, j_cut_ms=133))
        >>> timeline.video_cuts
        [Cut(start_ms=0, end_ms=1753), Cut(start_ms=3073, end_ms=5620)]
    """

    cuts: list[Cut]
    video_cuts: list[Cut]

    model_config = ConfigDict(frozen=True)

    @property
    def duration_ms(self) -> int:
        """How long the clip lasts, in milliseconds.

        It is the sum of the audio cut durations; the image cuts add up to the same.

        Example:
            1000 ms + 500 ms = 1500 ms.

            >>> cuts = [Cut(start_ms=0, end_ms=1000), Cut(start_ms=3000, end_ms=3500)]
            >>> Timeline(cuts=cuts, video_cuts=cuts).duration_ms
            1500
        """
        return sum(cut.end_ms - cut.start_ms for cut in self.cuts)

    @model_validator(mode="after")
    def check_video_cuts(self) -> Self:
        """Reject image cuts that would put audio and image out of sync.

        Returns:
            The timeline itself, unchanged.

        Raises:
            ValueError: If `video_cuts` does not have one entry per audio cut, or if
                they do not last the same total as `cuts`. Pydantic reports it as a
                `ValidationError`.
        """
        if len(self.cuts) != len(self.video_cuts):
            raise ValueError("video_cuts must have one cut per audio cut")
        video_cut_duration_ms = sum(
            video_cut.end_ms - video_cut.start_ms for video_cut in self.video_cuts
        )
        if video_cut_duration_ms != self.duration_ms:
            raise ValueError("video_cuts must last the same as the audio cuts")
        return self

    @property
    def video_cut_points_ms(self) -> list[int]:
        """Clip times where the image jumps from one cut to the next.

        Each point is the running total of the image cut durations, so it falls a J
        cut later than the audio join. The camera path places its cut bridges here
        (docs/03 §5.3, step 6). There is one point fewer than cuts: none at the start
        and none at the end.

        Returns:
            Milliseconds from the start of the clip, in increasing order. Empty for a
            single cut.

        Example:
            The first image cut lasts 1620 + 133 = 1753 ms, so the image jumps at 1753 ms
            while the audio joins at 1620 ms.

            >>> audio = [Cut(start_ms=0, end_ms=1620), Cut(start_ms=2940, end_ms=5620)]
            >>> timeline = Timeline(cuts=audio, video_cuts=add_j_cuts(audio, j_cut_ms=133))
            >>> timeline.video_cut_points_ms
            [1753]
        """
        points: list[int] = []
        elapsed_ms = 0
        for video_cut in self.video_cuts[:-1]:
            elapsed_ms += video_cut.end_ms - video_cut.start_ms
            points.append(elapsed_ms)
        return points

    def to_clip_ms(self, original_ms: int) -> int | None:
        """Return where a time of the original video lands in the clip.

        This is the time map of docs/03 §5.1, built on the audio cuts. It walks the
        cuts in play order and, for the first one that contains `original_ms` as the
        start of a word (`locate` with `edge="start"`), adds the offset inside that cut
        to the time the cut starts in the clip.

        Args:
            original_ms: A time in milliseconds of the original video.

        Returns:
            Milliseconds from the start of the clip, or `None` if that moment was cut
            out (a filler, a long pause or anything outside the cuts).

        Example:
            With cuts 0-1000 and 2000-3500 ms, the second cut starts at 1000 ms in the
            clip, so 2500 ms lands at 1000 + (2500 - 2000) = 1500 ms. 1500 ms was in the
            removed pause.

            >>> cuts = [Cut(start_ms=0, end_ms=1000), Cut(start_ms=2000, end_ms=3500)]
            >>> timeline = Timeline(cuts=cuts, video_cuts=cuts)
            >>> timeline.to_clip_ms(2500)
            1500
            >>> timeline.to_clip_ms(1500) is None
            True
        """
        found = self.locate(original_ms)
        return None if found is None else found[1]

    def locate(
        self, original_ms: int, edge: Literal["start", "end"] = "start"
    ) -> tuple[int, int] | None:
        """Return the audio cut that plays a time of the original video, and its clip time.

        The time map behind `to_clip_ms`: it walks the cuts in play order and, for the
        first one that contains `original_ms`, returns its index and the time it starts
        in the clip plus the offset inside it. The index lets the captions keep a word
        whole inside one cut and break a line where a cut joins the next
        (`words_in_clip`, `split_into_phrases`).

        Two cuts can touch: a cut's margin after its last word stops where the next word
        starts, and the next cut's margin before that word starts earlier (T2.6: 177 of
        the 308 silences of the test recording are 120 ms or shorter). So a time is
        looked up with one end of the cut left out: the start of a word belongs to the
        cut where it starts (end left out), the end of a word to the cut where it ends
        (start left out).

        Args:
            original_ms: A time in milliseconds of the original video.
            edge: `"start"` for the start of a word, `"end"` for its end.

        Returns:
            `(index in cuts, clip milliseconds)`, or `None` if that moment was cut out.

        Example:
            With cuts 0-1000 and 2000-3500 ms, 2500 ms is in the second cut (index 1),
            which starts at 1000 ms in the clip: 1000 + (2500 - 2000) = 1500 ms. Test
            stretch (words 29 to 108): "you" starts at 30974 ms, in the second cut
            (30914-33264 ms), which starts at 29728 - 26655 = 3073 ms in the clip, so
            it lands at (1, 3073 + 60) = (1, 3133).

            >>> cuts = [Cut(start_ms=0, end_ms=1000), Cut(start_ms=2000, end_ms=3500)]
            >>> Timeline(cuts=cuts, video_cuts=cuts).locate(2500)
            (1, 1500)
            >>> stretch = [Cut(start_ms=26655, end_ms=29728), Cut(start_ms=30914, end_ms=33264)]
            >>> Timeline(cuts=stretch, video_cuts=stretch).locate(30974)
            (1, 3133)

            A cold open whose hook cut ends at 1000 ms, where the body's next word
            starts: that start belongs to the body cut, not to the end of the hook.

            >>> touching = [Cut(start_ms=500, end_ms=1000), Cut(start_ms=940, end_ms=2000)]
            >>> timeline = Timeline(cuts=touching, video_cuts=touching)
            >>> timeline.locate(1000), timeline.locate(1000, edge="end")
            ((1, 560), (0, 500))
        """
        cut_start_in_clip_ms = 0
        for k, cut in enumerate(self.cuts):
            if edge == "start":
                inside = cut.start_ms <= original_ms < cut.end_ms
            else:
                inside = cut.start_ms < original_ms <= cut.end_ms
            if inside:
                return k, cut_start_in_clip_ms + (original_ms - cut.start_ms)
            cut_start_in_clip_ms += cut.end_ms - cut.start_ms
        return None


def _check_segment_in_transcript(segment: Segment, words: list[Word]) -> None:
    """Raise `ValueError` if the segment ends past the last word of the transcript."""
    if segment.to_word >= len(words):
        raise ValueError(
            f"segment ends at word index {segment.to_word} "
            f"but the transcript only has indices 0 to {len(words) - 1}"
        )


def segment_to_cut(segment: Segment, words: list[Word]) -> Cut:
    """Return the exact time range a segment covers, with no margin.

    The cut starts where the first word starts and ends where the last word ends.
    `segment_to_padded_cut` adds the margins that keep syllables whole.

    Args:
        segment: The word range.
        words: The transcript words, indexed by position.

    Returns:
        A cut in milliseconds of the original video.

    Raises:
        ValueError: If the segment ends past the last word of `words`.

    Example:
        Words that start every 1000 ms and last 500 ms: word 1 starts at 1000 ms and
        word 3 ends at 3000 + 500 = 3500 ms.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=False)
        ...     for k in range(6)
        ... ]
        >>> segment_to_cut(Segment(from_word=1, to_word=3), words)
        Cut(start_ms=1000, end_ms=3500)
    """
    _check_segment_in_transcript(segment=segment, words=words)

    first = words[segment.from_word]
    last = words[segment.to_word]
    return Cut(start_ms=first.start_ms, end_ms=last.end_ms)


def split_out_fillers(
    segment: Segment, words: list[Word], also_remove: frozenset[int] = frozenset()
) -> list[Segment]:
    """Split a segment into the runs of words that are not fillers.

    Fillers are the words marked `is_disfluency` ("um", "uh"; docs/03 §3). Each run of
    one or more fillers is dropped and the words around it become separate segments
    (docs/03 §5.1, step 2). Fillers at the edges are dropped too. The words in
    `also_remove` are dropped the same way: the `extra_cuts` Claude decides.

    Args:
        segment: The word range to clean.
        words: The transcript words, indexed by position.
        also_remove: Positions of other words to drop, such as a false start.

    Returns:
        The remaining segments in order. Empty if every word is a filler.

    Raises:
        ValueError: If the segment ends past the last word of `words`.

    Example:
        Word 2 is a filler, so words 0 to 5 become 0-1 and 3-5.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=k == 2)
        ...     for k in range(6)
        ... ]
        >>> split_out_fillers(Segment(from_word=0, to_word=5), words)
        [Segment(from_word=0, to_word=1), Segment(from_word=3, to_word=5)]
    """
    _check_segment_in_transcript(segment=segment, words=words)

    pieces: list[Segment] = []
    start: int | None = None

    for k in range(segment.from_word, segment.to_word + 1):
        if words[k].is_disfluency or k in also_remove:
            if start is not None:
                pieces.append(Segment(from_word=start, to_word=k - 1))
                start = None
        elif start is None:
            start = k

    if start is not None:
        pieces.append(Segment(from_word=start, to_word=segment.to_word))

    return pieces


def split_at_long_pauses(
    segment: Segment, words: list[Word], pause_max_ms: int, keep_pauses_after: tuple[int, ...] = ()
) -> list[Segment]:
    """Split a segment at every silence longer than `pause_max_ms`.

    The silence between two words is the next word's start minus this word's end.
    When it is longer than `pause_max_ms` the segment is split there, the same way a
    filler splits it (docs/03 §5.1, step 3). There is no separate pause length: the
    silence left in the clip is made by the cut margins (decision "Pausas largas en el
    timeline", docs/00). Those are 120 + 60 = 180 ms plus whatever the real sound goes
    past the transcript marks (`segment_to_padded_cut` with `sound`). After `.`, `?` or
    `!` and an original pause over `LONG_PAUSE_MS` (1 s), `build_timeline_from_segments`
    gives each side 300 ms instead, 600 ms in total (`SENTENCE_PAUSE_MS`).

    Args:
        segment: The word range to split.
        words: The transcript words, indexed by position.
        pause_max_ms: Longest silence kept, in milliseconds. A silence of exactly this
            length is kept. Edit Spec `pacing.pause_max_ms`, 500 by default
            (docs/03 §2.3).
        keep_pauses_after: Positions of words whose following silence is kept at any
            length: the emphasis pauses (`keep_pauses.after_word`, docs/03 §4.2).

    Returns:
        The pieces in order. A single piece equal to `segment` if no silence is too long.

    Raises:
        ValueError: If the segment ends past the last word of `words`.

    Example:
        Words that start every 1000 ms and last 500 ms leave 1000 - 500 = 500 ms of
        silence. With 500 ms nothing splits, because 500 is not longer than 500. With
        400 ms every silence splits, except the one after word 3, kept as emphasis.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=False)
        ...     for k in range(6)
        ... ]
        >>> split_at_long_pauses(Segment(from_word=3, to_word=5), words, pause_max_ms=500)
        [Segment(from_word=3, to_word=5)]
        >>> split_at_long_pauses(
        ...     Segment(from_word=3, to_word=5), words, pause_max_ms=400, keep_pauses_after=(3,)
        ... )
        [Segment(from_word=3, to_word=4), Segment(from_word=5, to_word=5)]
    """
    _check_segment_in_transcript(segment=segment, words=words)

    pieces: list[Segment] = []
    start: int = segment.from_word

    for k in range(segment.from_word, segment.to_word):
        gap_ms = words[k + 1].start_ms - words[k].end_ms

        if gap_ms > pause_max_ms and k not in keep_pauses_after:
            pieces.append(Segment(from_word=start, to_word=k))
            start = k + 1

    pieces.append(Segment(from_word=start, to_word=segment.to_word))
    return pieces


def segment_to_padded_cut(
    segment: Segment,
    words: list[Word],
    pad_before_ms: int = 60,
    pad_after_ms: int = 120,
    sound: SoundMap | None = None,
    previous_removed: bool = False,
) -> Cut:
    """Return the time range of a segment with a margin on each side.

    The margins keep the first and last syllables whole: the cut never ends inside a
    word (docs/03 §5.1, step 4). With `sound`, each edge first moves to where the
    sound around the word really starts or ends, at most `SOUND_REACH_MS` (500 ms)
    away: AssemblyAI can mark a word shorter than it sounds (T2.7). Then the start
    moves `pad_before_ms` earlier but never before 0 nor before the previous word
    ends, and the end moves `pad_after_ms` later but never past the start of the next
    word. After the last word of the transcript the end is not limited.

    The sound rules (docs/03 §5.1, step 4) are:

    - A word with digits ("10%.") may stretch its end up to `NUMBER_REACH_MS` and jump
      silences up to `NUMBER_JOIN_MS`, because AssemblyAI writes "ten percent" as one
      word with the time of "ten" alone.
    - If the previous word was removed and its time runs into the first sound of this
      segment (`SoundMap.spilled_start`), the segment starts at that sound.
    - If the sound at the start runs on without a break into a removed word, the start
      stays put, so the tail of the removed word does not come back.

    Args:
        segment: The word range.
        words: The transcript words, indexed by position.
        pad_before_ms: Margin before the first word, in milliseconds. 60 by default
            (docs/03 §5.1); kept after listening to a 51 s stretch (words 185 to 298)
            of the first test recording, replaced in T2.1 (decision "Extracción del
            intermedio", docs/00).
        pad_after_ms: Margin after the last word, in milliseconds. 120 by default, from
            the same source and test.
        sound: Where the original's audio has sound (`sound_map`). None uses the
            transcript times alone.
        previous_removed: Whether the word before the segment is cut (a filler or an
            extra cut). Then, if that word's time runs into this segment's first sound
            (`SoundMap.spilled_start`), the segment starts at that sound.

    Returns:
        A cut in milliseconds of the original video.

    Raises:
        ValueError: If the segment ends past the last word of `words`.

    Example:
        Words start every 1000 ms and last 500 ms. Words 0-1: start max(0 - 60, 0) = 0
        and end min(1500 + 120, 2000) = 1620. Words 3-5: start max(3000 - 60, 2500) =
        2940 and end 5500 + 120 = 5620, since word 5 is the last one.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=False)
        ...     for k in range(6)
        ... ]
        >>> segment_to_padded_cut(Segment(from_word=0, to_word=1), words)
        Cut(start_ms=0, end_ms=1620)
        >>> segment_to_padded_cut(Segment(from_word=3, to_word=5), words)
        Cut(start_ms=2940, end_ms=5620)
    """
    cut = segment_to_cut(segment=segment, words=words)
    lower_ms = words[segment.from_word - 1].end_ms if segment.from_word > 0 else 0
    upper_ms = words[segment.to_word + 1].start_ms if segment.to_word < len(words) - 1 else None
    first_ms, last_ms = cut.start_ms, cut.end_ms
    spill = None
    if sound is not None and previous_removed and segment.from_word > 0:
        previous_word = words[segment.from_word - 1]
        spill = sound.spilled_start(previous_word.start_ms, previous_word.end_ms, first_ms)
    if spill is not None:
        first_ms = spill
        lower_ms = max(spill - pad_before_ms, 0)
    elif sound is not None:
        moved_ms = sound.start_before(first_ms, floor_ms=max(lower_ms, first_ms - SOUND_REACH_MS))
        # The sound runs on into a removed word: it may be that word's tail, so stay put.
        if not (previous_removed and moved_ms == lower_ms):
            first_ms = moved_ms
    if sound is not None:
        figure = any(char.isdigit() for char in words[segment.to_word].text)
        ceiling_ms = last_ms + (NUMBER_REACH_MS if figure else SOUND_REACH_MS)
        last_ms = sound.end_after(
            last_ms,
            ceiling_ms=ceiling_ms if upper_ms is None else min(upper_ms, ceiling_ms),
            join_ms=NUMBER_JOIN_MS if figure else MAX_QUIET_MS,
        )

    start_ms = max(first_ms - pad_before_ms, lower_ms, 0)
    end_ms = last_ms + pad_after_ms
    if upper_ms is not None:
        end_ms = min(end_ms, upper_ms)

    return Cut(start_ms=start_ms, end_ms=end_ms)


def sentence_pause_after(words: list[Word], word: int) -> bool:
    """Whether the silence after a word is a long pause at the end of a sentence.

    True when the word ends with `.`, `?`, `!` or `…` (closing quotes allowed) and the
    next word starts more than `LONG_PAUSE_MS` (1000 ms) later. Such a pause keeps about
    `SENTENCE_PAUSE_MS` (600 ms) of silence instead of the cut margins (decided by Alex
    in T2.7: on test clip B, 2271 ms after "40%." became 180 ms and "Why?" came in too
    fast).

    Args:
        words: The transcript words, indexed by position.
        word: Position of the word before the silence.

    Returns:
        Whether the pause is kept at `SENTENCE_PAUSE_MS`.
    """
    if word + 1 >= len(words):
        return False
    gap_ms = words[word + 1].start_ms - words[word].end_ms
    return gap_ms > LONG_PAUSE_MS and SENTENCE_END.search(words[word].text) is not None


def frames_to_ms(frames: int, fps: int = 30) -> int:
    """Return how many milliseconds a number of frames lasts.

    The count is frames x 1000 / fps -> ms, rounded to the nearest millisecond.

    Args:
        frames: Number of frames. 0 or more.
        fps: Frames per second. Positive; 30 by default, the mezzanine's frame rate
            (docs/03 §5.2).

    Returns:
        The duration in milliseconds.

    Raises:
        ValueError: If `frames` is negative or `fps` is 0 or less.

    Example:
        4 x 1000 / 30 = 133.3 -> 133 ms, and 5 x 1000 / 30 = 166.7 -> 167 ms.

        >>> frames_to_ms(4)
        133
        >>> frames_to_ms(5)
        167
    """
    if frames < 0:
        raise ValueError("frames must not be negative")
    if fps <= 0:
        raise ValueError("fps must be positive")

    return round(frames * 1000 / fps)


def ms_to_frame(ms: int, fps: int = 30) -> int:
    """Return the frame whose start is nearest to a time: round(ms x fps / 1000).

    The cut is ms x 30 / 1000 -> frame (the mezzanine and the clip run at 30 fps,
    docs/03 §5.2), the inverse of `frames_to_ms`. A time exactly between two frame
    starts is a tie, and Python's round() gives the even frame. The same rounding
    places the cut frames (`cut_at_frames`), counts the keyframes of `camera_path`
    (round(duration x 30 / 1000), as the mezzanine cuts its stretches) and puts each
    caption word on its frame (`plan_captions`), so they all agree.

    Args:
        ms: A time in clip milliseconds.
        fps: Frames per second. 30 by default (docs/03 §5.2).

    Returns:
        The index of the frame whose start is nearest to `ms`.

    Example:
        Test stretch (words 29 to 108): "if" starts at 365 ms, 365 x 30 / 1000 = 10.95
        -> frame 11; the first cut, at 3206 ms, is 96.18 -> frame 96; "the" starts at
        17050 ms, 511.5, a tie that goes to the even 512; the clip lasts 33476 ms,
        1004.28 -> 1004 frames.

        >>> ms_to_frame(365), ms_to_frame(3206), ms_to_frame(17050), ms_to_frame(33476)
        (11, 96, 512, 1004)
    """
    return round(ms * fps / 1000)


def add_j_cuts(cuts: list[Cut], j_cut_ms: int) -> list[Cut]:
    """Build the image cuts so that, at each join, the next audio starts first.

    The audio cuts stay as they are. At every join the image of the earlier cut runs
    `j_cut_ms` longer and the image of the later cut starts `j_cut_ms` later
    (docs/03 §5.1, step 5). So the first image lasts `j_cut_ms` more than its audio,
    the last one `j_cut_ms` less and the middle ones the same: in total the image
    lasts as long as the audio. A single cut is returned unchanged.

    Args:
        cuts: Audio cuts in play order, in milliseconds of the original video.
        j_cut_ms: How long the next audio plays over the earlier image, in
            milliseconds. 0 or more; `build_timeline` passes 133 (4 frames at 30 fps).

    Returns:
        One image cut per audio cut, in the same order.

    Raises:
        ValueError: If `j_cut_ms` is negative, or if a cut would end up with no image,
            which happens when the last cut lasts `j_cut_ms` or less.

    Example:
        With 133 ms: the first image ends at 1620 + 133 = 1753 ms and the second
        starts at 2940 + 133 = 3073 ms. 1753 + 2547 = 4300 ms, the same as the audio
        1620 + 2680.

        >>> add_j_cuts([Cut(start_ms=0, end_ms=1620), Cut(start_ms=2940, end_ms=5620)], 133)
        [Cut(start_ms=0, end_ms=1753), Cut(start_ms=3073, end_ms=5620)]
    """
    if j_cut_ms < 0:
        raise ValueError("j_cut_ms must not be negative")

    last_index = len(cuts) - 1
    video_cuts: list[Cut] = []

    for k, cut in enumerate(cuts):
        start_ms = cut.start_ms + (j_cut_ms if k > 0 else 0)
        end_ms = cut.end_ms + (j_cut_ms if k < last_index else 0)

        if end_ms <= start_ms:
            raise ValueError(
                f"cut {k} lasts {cut.end_ms - cut.start_ms} ms too short for {j_cut_ms} ms J cut"
            )
        video_cuts.append(Cut(start_ms=start_ms, end_ms=end_ms))

    return video_cuts


def build_timeline(
    words: list[Word],
    segment: Segment,
    pause_max_ms: int = 500,
    j_cut_frames: tuple[int, int] = (3, 5),
    keep_pauses_after: tuple[int, ...] = (),
    fps: int = 30,
) -> Timeline:
    """Build the timeline of a clip from one word range of the transcript.

    It follows docs/03 §5.1: drop the fillers (`split_out_fillers`), split each
    remaining piece at the long pauses (`split_at_long_pauses`), add the margins to
    each piece (`segment_to_padded_cut`) and build the image cuts with a J cut at every
    join (`add_j_cuts`). Fillers are always removed. The J cut is always the middle of
    `j_cut_frames`, (min + max) // 2 frames, so running it again gives the same result
    (decision "J cuts en el timeline", docs/00).

    Args:
        words: The transcript words, indexed by position.
        segment: The word range the clip is made of.
        pause_max_ms: Longest silence kept, in milliseconds. Edit Spec
            `pacing.pause_max_ms`, 500 by default (docs/03 §2.3).
        j_cut_frames: `(min, max)` frames the next audio starts before its image. Edit
            Spec `pacing.j_cut_frames`, (3, 5) by default (docs/03 §2.3).
        keep_pauses_after: Positions of words whose following silence is kept at any
            length (`keep_pauses.after_word`, docs/03 §4.2).
        fps: Frame rate used to turn `j_cut_frames` into milliseconds. 30 by default,
            the mezzanine's frame rate (docs/03 §5.2).

    Returns:
        The audio cuts and the image cuts of the clip.

    Raises:
        ValueError: If the segment ends past the last word of `words`, if every word in
            it is a filler, or if the last cut lasts no longer than the J cut.

    Example:
        Words start every 1000 ms, last 500 ms and word 2 is a filler. The fillers
        leave words 0-1 and 3-5; with margins the cuts are 0-1620 and 2940-5620 ms.
        The J cut is (3 + 5) // 2 = 4 frames, 4 x 1000 / 30 = 133 ms, so the image cuts
        are 0-1753 and 3073-5620 ms. The clip lasts 1620 + 2680 = 4300 ms.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=k == 2)
        ...     for k in range(6)
        ... ]
        >>> timeline = build_timeline(words, Segment(from_word=0, to_word=5))
        >>> timeline.cuts
        [Cut(start_ms=0, end_ms=1620), Cut(start_ms=2940, end_ms=5620)]
        >>> timeline.video_cuts
        [Cut(start_ms=0, end_ms=1753), Cut(start_ms=3073, end_ms=5620)]
        >>> timeline.duration_ms
        4300
    """
    return build_timeline_from_segments(
        words=words,
        segments=[segment],
        pause_max_ms=pause_max_ms,
        j_cut_frames=j_cut_frames,
        keep_pauses_after=keep_pauses_after,
        fps=fps,
    )


def build_timeline_from_segments(
    words: list[Word],
    segments: list[Segment],
    also_remove: frozenset[int] = frozenset(),
    pause_max_ms: int = 500,
    j_cut_frames: tuple[int, int] = (3, 5),
    keep_pauses_after: tuple[int, ...] = (),
    fps: int = 30,
    sound: SoundMap | None = None,
) -> Timeline:
    """Build the timeline of a clip from several word ranges, in the order they play.

    The same steps as `build_timeline` (docs/03 §5.1), run on each segment in turn:
    this is how Claude's `segments` become a clip, with a cold-open hook placed before
    earlier words. A segment that starts on the word right after the previous one ends
    is joined to it first, so a split Claude did not need adds no join and no repeated
    audio. The words in `also_remove` (Claude's `extra_cuts`) are dropped like fillers.
    The J cut goes at every join, including the joins between segments.

    Two neighbouring cuts can cross once the sound has stretched their edges (a pause
    full of breathing, for example). When a cut plays words that come earlier in the
    original than the next cut's, and it ends after that one starts, both edges move to
    the midpoint, `(end + start) // 2`, so no audio is heard twice. Found by the reviewer in T2.7:
    with `pause_max_ms` 400 the test recording repeated 418 and 466 ms (docs/03 §5.1).

    Args:
        words: The transcript words, indexed by position.
        segments: The word ranges in play order.
        also_remove: Positions of words dropped besides the fillers.
        pause_max_ms: Longest silence kept, in milliseconds (`pacing.pause_max_ms`).
        j_cut_frames: `(min, max)` frames of the J cut (`pacing.j_cut_frames`).
        keep_pauses_after: Positions of words whose following silence is kept.
        fps: Frame rate used to turn `j_cut_frames` into milliseconds.
        sound: Where the original's audio has sound, to move each cut edge to the real
            start and end of the voice (`segment_to_padded_cut`). None uses the
            transcript times alone. A pause split off at the end of a sentence that
            lasted more than 1 s keeps half of `SENTENCE_PAUSE_MS` on each side
            (`sentence_pause_after`).

    Returns:
        The audio cuts and the image cuts of the clip.

    Raises:
        ValueError: If there are no segments, if a segment ends past the last word, if
            every word of a segment is removed, or if the last cut lasts no longer than
            the J cut.

    Example:
        A cold open: words 4-5 play first (3940-5620 ms with margins), then words 0-2.
        Word 2 is a filler and word 1 an extra cut, so only word 0 is left (0-620 ms).
        The clip lasts 1680 + 620 = 2300 ms.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=k == 2)
        ...     for k in range(6)
        ... ]
        >>> timeline = build_timeline_from_segments(
        ...     words,
        ...     [Segment(from_word=4, to_word=5), Segment(from_word=0, to_word=2)],
        ...     also_remove=frozenset({1}),
        ... )
        >>> timeline.cuts
        [Cut(start_ms=3940, end_ms=5620), Cut(start_ms=0, end_ms=620)]
        >>> timeline.duration_ms
        2300
    """
    if not segments:
        raise ValueError("a clip needs at least one segment")

    joined: list[Segment] = []
    for segment in segments:
        if joined and segment.from_word == joined[-1].to_word + 1:
            joined[-1] = Segment(from_word=joined[-1].from_word, to_word=segment.to_word)
        else:
            joined.append(segment)

    pieces: list[Segment] = []
    for segment in joined:
        kept = split_out_fillers(segment=segment, words=words, also_remove=also_remove)
        if not kept:
            raise ValueError(
                f"words {segment.from_word} to {segment.to_word} are all fillers or cut, "
                "nothing left to play"
            )
        for part in kept:
            pieces.extend(
                split_at_long_pauses(
                    segment=part,
                    words=words,
                    pause_max_ms=pause_max_ms,
                    keep_pauses_after=keep_pauses_after,
                )
            )

    half_pause_ms = SENTENCE_PAUSE_MS // 2
    cuts: list[Cut] = []
    for k, piece in enumerate(pieces):
        after_pause = k > 0 and pieces[k - 1].to_word + 1 == piece.from_word
        before_pause = k + 1 < len(pieces) and pieces[k + 1].from_word == piece.to_word + 1
        cuts.append(
            segment_to_padded_cut(
                segment=piece,
                words=words,
                pad_before_ms=half_pause_ms
                if after_pause and sentence_pause_after(words, piece.from_word - 1)
                else 60,
                pad_after_ms=half_pause_ms
                if before_pause and sentence_pause_after(words, piece.to_word)
                else 120,
                sound=sound,
                previous_removed=piece.from_word > 0
                and not after_pause
                and (
                    piece.from_word - 1 in also_remove or words[piece.from_word - 1].is_disfluency
                ),
            )
        )

    for k in range(1, len(cuts)):
        before, after = cuts[k - 1], cuts[k]
        if pieces[k - 1].to_word < pieces[k].from_word and before.end_ms > after.start_ms:
            middle_ms = (before.end_ms + after.start_ms) // 2
            cuts[k - 1] = Cut(start_ms=before.start_ms, end_ms=middle_ms)
            cuts[k] = Cut(start_ms=middle_ms, end_ms=after.end_ms)

    min_frames, max_frames = j_cut_frames
    j_cut_ms = frames_to_ms(frames=(min_frames + max_frames) // 2, fps=fps)
    video_cuts = add_j_cuts(cuts=cuts, j_cut_ms=j_cut_ms)

    return Timeline(cuts=cuts, video_cuts=video_cuts)


def words_to_clip_ms(word_indices: list[int], words: list[Word], timeline: Timeline) -> list[int]:
    """Return the clip time where each word starts.

    Claude marks moments with word positions, never milliseconds (docs/03 §4). This
    turns them into clip time with `Timeline.to_clip_ms` on each word's start, so the
    camera path can place its zooms (docs/03 §5.3, step 5).

    Args:
        word_indices: Positions of the words in the transcript word list.
        words: The transcript words, indexed by position.
        timeline: The clip's timeline, built from the same `words`.

    Returns:
        Milliseconds from the start of the clip, one per index and in the same order.

    Raises:
        ValueError: If an index is outside `words`, or if its word's start is not in
            any cut (for example, a filler that was removed).

    Example:
        With cuts 0-1620 and 2940-5620 ms, word 3 starts at 3000 ms: 60 ms into the
        second cut, which starts at 1620 ms in the clip, so 1620 + 60 = 1680 ms.

        >>> words = [
        ...     Word(i=k, text=f"word{k}", start_ms=k * 1000, end_ms=k * 1000 + 500,
        ...          speaker="A", confidence=1.0, is_disfluency=k == 2)
        ...     for k in range(6)
        ... ]
        >>> timeline = build_timeline(words, Segment(from_word=0, to_word=5))
        >>> words_to_clip_ms([0, 3], words, timeline)
        [0, 1680]
    """
    clip_ms: list[int] = []
    for index in word_indices:
        if not 0 <= index < len(words):
            raise ValueError(f"word {index} is not in the transcript")
        ms = timeline.to_clip_ms(words[index].start_ms)
        if ms is None:
            raise ValueError(f"word {index} ({words[index].text!r}) is not in the clip")
        clip_ms.append(ms)
    return clip_ms


def moment_window(words: list[Word], moment: Segment, margin_ms: int) -> Segment:
    """Return the words a decision may use: the moment plus `margin_ms` on each side.

    A word is inside when it starts no earlier than `margin_ms` before the moment's
    first word and ends no later than `margin_ms` after its last word (docs/03 §4.2).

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
