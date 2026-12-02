"""Where the original's audio has sound, so the cuts follow the voice, not the transcript.

Pure code: the media adapter measures the level of every 10 ms block of the original's
audio (`measure_sound_levels`); this module turns those levels into the stretches with sound,
and the timeline stretches each cut edge to them (docs/03 §5.1, step 4). The transcript
alone is not enough: on the test recording AssemblyAI ends "40%." 437 ms before the
voice does and starts "So," 195 ms after it (T2.7, 1 dec 2026). Times are milliseconds
of the original video; levels are dB of the RMS of each block (0 dB = full scale).
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator

BLOCK_MS = 10
"""Length of each measured block of audio, in milliseconds."""

NOISE_PERCENTILE = 10
"""The room noise is the level that 10 % of the blocks stay under: the quietest pauses."""

SOUND_OVER_NOISE_DB = 12.0
"""A block has sound when it is at least 12 dB over the room noise.

Chosen in T2.7 with `MAX_QUIET_MS` and `MIN_SOUND_MS` from 27 combinations (6, 9 and
12 dB; 40, 80 and 120 ms; 0, 30 and 60 ms) on the words of the test clips: with 6 dB
the rustle after the last word of clip C ("it.", -43 to -50 dB over a -56 dB room)
counted as sound and stretched the clip's end into the speaker moving out of frame.
"""

MAX_QUIET_MS = 120
"""Silences of up to 120 ms inside a word do not split a stretch.

"40%." on test clip B goes quiet for about 100 ms before its last 300 ms of sound (the
"-cent" AssemblyAI left out of the word); 40 and 80 ms split it off.
"""

SPILL_SILENCE_MS = 200
"""Silence that marks the end of a removed word's own sound (`SoundMap.spilled_start`).

On test clip A, "about" goes quiet for 290 ms before the "A" of "AEO", and the "A" is
150 ms from the "E". Chosen by the developer in T2.7, not compared with other values.
"""

MIN_SOUND_MS = 60
"""Stretches shorter than 60 ms are clicks or noise and are dropped before joining."""

DIGITAL_SILENCE_DB = -90.0
"""Blocks at or under this level are digital silence and do not count as room noise.

The quietest sample other than 0 in 16-bit audio is 1/32768: 20 x log10(1/32768) =
-90.3 dB (a change of units). Without this, audio with more than 10 % exact zeros (a
noise gate, a silent intro) put the room noise at the -120 dB floor of
`measure_sound_levels`, and the room noise itself counted as sound.
"""


class SoundSpan(BaseModel):
    """One stretch of the original's audio with sound, in milliseconds.

    Attributes:
        start_ms: Where the sound starts.
        end_ms: Where it ends, after `start_ms`.
    """

    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def _ends_after_start(self) -> "SoundSpan":
        """Reject a stretch that does not end after it starts."""
        if self.end_ms <= self.start_ms:
            raise ValueError("end_ms must be after start_ms")
        return self


class SoundMap(BaseModel):
    """The stretches of the original's audio with sound, sorted and not touching.

    Attributes:
        spans: The stretches, in time order.
    """

    spans: list[SoundSpan]

    model_config = ConfigDict(frozen=True)

    def _span_at(self, ms: int, ahead_ms: int = 0, behind_ms: int = 0) -> SoundSpan | None:
        """The stretch around `ms`, if any.

        It contains `ms`, starts up to `ahead_ms` after it or ends up to `behind_ms`
        before it.
        """
        for span in self.spans:
            if span.start_ms - ahead_ms <= ms <= span.end_ms + behind_ms:
                return span
            if span.start_ms - ahead_ms > ms:
                return None
        return None

    def start_before(self, ms: int, floor_ms: int) -> int:
        """Return where the sound that is playing at `ms` started, but not before `floor_ms`.

        Args:
            ms: A word start from the transcript.
            floor_ms: The earliest allowed answer: the previous word's end, or the most
                the cut may move.

        Returns:
            The start of the stretch with sound around `ms` (or ending up to
            `MAX_QUIET_MS` before it), at least `floor_ms` and at most `ms`; `ms` itself
            when there is no sound there.

        Example:
            >>> sound = SoundMap(spans=[SoundSpan(start_ms=1000, end_ms=2000)])
            >>> sound.start_before(1200, floor_ms=700), sound.start_before(1200, floor_ms=1100)
            (1000, 1100)
            >>> sound.start_before(500, floor_ms=0)
            500
        """
        span = self._span_at(ms, behind_ms=MAX_QUIET_MS)
        if span is None:
            return ms
        return min(ms, max(span.start_ms, floor_ms))

    def share(self, start_ms: int, end_ms: int) -> float:
        """Return the share of a time range that has sound, from 0 to 1.

        Args:
            start_ms: Start of the range, such as a word's start.
            end_ms: End of the range, after `start_ms`.

        Returns:
            The milliseconds with sound divided by the range's length; 0 for an empty
            range.

        Example:
            >>> SoundMap(spans=[SoundSpan(start_ms=1000, end_ms=2000)]).share(500, 1500)
            0.5
        """
        if end_ms <= start_ms:
            return 0.0
        heard = sum(
            max(0, min(end_ms, span.end_ms) - max(start_ms, span.start_ms)) for span in self.spans
        )
        return heard / (end_ms - start_ms)

    def spilled_start(self, word_start_ms: int, word_end_ms: int, next_start_ms: int) -> int | None:
        """Return where a removed word's time runs into the next word's sound, if it does.

        AssemblyAI can stretch a word over the start of the next one: on test clip A,
        "about" (38463-39366 ms) ends at 38810, then 290 ms of silence, and its last
        stretch (39100-39340) is the "A" of the spelled "AEO" that follows (T2.7). The
        last stretch inside the word counts as the next word's when at least
        `SPILL_SILENCE_MS` of silence separates it from the word's earlier sound and at
        most `SPILL_SILENCE_MS` separate it from the next word's sound.

        Args:
            word_start_ms: Start of the removed word, from the transcript.
            word_end_ms: End of the removed word, from the transcript.
            next_start_ms: Start of the next word, from the transcript.

        Returns:
            Where the spilled sound starts, or None if the word does not spill.

        Example:
            >>> about = SoundMap(spans=[
            ...     SoundSpan(start_ms=38400, end_ms=38810),
            ...     SoundSpan(start_ms=39100, end_ms=39340),
            ...     SoundSpan(start_ms=39490, end_ms=39640),
            ... ])
            >>> about.spilled_start(38463, 39366, 39592)
            39100
        """
        inside = [
            span
            for span in self.spans
            if span.end_ms > word_start_ms and span.start_ms < word_end_ms
        ]
        if len(inside) < 2:
            return None
        last, before = inside[-1], inside[-2]
        following = self._span_at(next_start_ms, behind_ms=MAX_QUIET_MS)
        if following is None or following.start_ms < last.end_ms:
            return None
        if (
            last.start_ms >= word_start_ms
            and last.start_ms - before.end_ms >= SPILL_SILENCE_MS
            and following.start_ms - last.end_ms <= SPILL_SILENCE_MS
        ):
            return last.start_ms
        return None

    def end_after(self, ms: int, ceiling_ms: int, join_ms: int = MAX_QUIET_MS) -> int:
        """Return where the sound that is playing at `ms` ends, but not after `ceiling_ms`.

        Args:
            ms: A word end from the transcript.
            ceiling_ms: The latest allowed answer: the next word's start, or the most the
                cut may move.
            join_ms: Longest silence the sound may pause and go on. `MAX_QUIET_MS` by
                default, the same as the stretches; `NUMBER_JOIN_MS` after a figure.

        Returns:
            The end of the stretch with sound around `ms` (or starting up to
            `MAX_QUIET_MS` after it, as the "-cent" of "40%."), at most `ceiling_ms` and
            at least `ms`; `ms` itself when there is no sound there.

        Example:
            >>> sound = SoundMap(spans=[SoundSpan(start_ms=1000, end_ms=2000)])
            >>> sound.end_after(1800, ceiling_ms=2500), sound.end_after(1800, ceiling_ms=1900)
            (2000, 1900)
            >>> sound.end_after(900, ceiling_ms=2500)
            2000

            "10%." on test clip B: "ten" sounds at 98440-98650 and "percent", after
            250 ms of silence, at 98900-99250.

            >>> ten_percent = SoundMap(spans=[
            ...     SoundSpan(start_ms=98440, end_ms=98650), SoundSpan(start_ms=98900, end_ms=99250)
            ... ])
            >>> ten_percent.end_after(98542, 99600), ten_percent.end_after(98542, 99600, 300)
            (98650, 99250)
        """
        span = self._span_at(ms, ahead_ms=join_ms)
        if span is None:
            return ms
        end = span.end_ms
        for later in self.spans:
            if later.start_ms > end + join_ms:
                break
            if later.start_ms >= span.start_ms:
                end = max(end, later.end_ms)
        return max(ms, min(end, ceiling_ms))


def sound_map(levels_db: list[float], block_ms: int = BLOCK_MS) -> SoundMap:
    """Turn the level of each block of audio into the stretches with sound.

    The room noise is the `NOISE_PERCENTILE` level of all the blocks; a block has sound
    when it is `SOUND_OVER_NOISE_DB` over it. Stretches shorter than `MIN_SOUND_MS` are
    dropped, then stretches apart by `MAX_QUIET_MS` or less are joined.

    Args:
        levels_db: Level of each block, in dB, in time order, from `measure_sound_levels`.
        block_ms: Length of each block, in milliseconds.

    Returns:
        The stretches with sound. Empty for no blocks.

    Example:
        Room noise at -60 dB: blocks of -40 dB have sound. The 100 ms gap between the
        first two stretches is joined; the 20 ms blip at the end is dropped.

        >>> levels = (
        ...     [-60.0] * 20 + [-40.0] * 8 + [-60.0] * 10 + [-40.0] * 8 + [-60.0] * 20
        ...     + [-40.0] * 2 + [-60.0] * 20
        ... )
        >>> sound_map(levels).spans
        [SoundSpan(start_ms=200, end_ms=460)]
    """
    ordered = sorted(level for level in levels_db if level > DIGITAL_SILENCE_DB)
    if not ordered:
        return SoundMap(spans=[])
    noise = ordered[len(ordered) * NOISE_PERCENTILE // 100]
    threshold = noise + SOUND_OVER_NOISE_DB
    spans: list[SoundSpan] = []
    start: int | None = None
    for k, level in enumerate([*levels_db, float("-inf")]):
        if level >= threshold and start is None:
            start = k * block_ms
        elif level < threshold and start is not None:
            end = k * block_ms
            if end - start < MIN_SOUND_MS:
                pass
            elif spans and start - spans[-1].end_ms <= MAX_QUIET_MS:
                spans[-1] = SoundSpan(start_ms=spans[-1].start_ms, end_ms=end)
            else:
                spans.append(SoundSpan(start_ms=start, end_ms=end))
            start = None
    return SoundMap(spans=spans)
