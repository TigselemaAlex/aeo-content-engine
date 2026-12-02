import pytest
from pydantic import ValidationError

from content_engine.piece_types.clip.domain.sound import SoundMap, SoundSpan, sound_map
from content_engine.piece_types.clip.domain.timeline import (
    Segment,
    build_timeline_from_segments,
    segment_to_padded_cut,
)
from content_engine.shared.transcript import Word


def word(i: int, text: str, start_ms: int, end_ms: int) -> Word:
    return Word(
        i=i, text=text, start_ms=start_ms, end_ms=end_ms, speaker="A", confidence=1.0,
        is_disfluency=False,
    )  # fmt: skip


def test_quiet_blocks_split_the_sound_and_short_gaps_do_not() -> None:
    levels = (
        [-60.0] * 20 + [-30.0] * 8 + [-60.0] * 3 + [-30.0] * 8 + [-60.0] * 20 + [-30.0] * 8
        + [-60.0] * 20
    )  # fmt: skip
    # Noise -60 dB, threshold -48: the 30 ms gap joins, the 200 ms gap splits.
    assert sound_map(levels).spans == [
        SoundSpan(start_ms=200, end_ms=390),
        SoundSpan(start_ms=590, end_ms=670),
    ]


def test_blips_shorter_than_60_ms_are_not_sound() -> None:
    levels = [-60.0] * 20 + [-30.0] * 5 + [-60.0] * 20

    assert sound_map(levels).spans == []


def test_a_word_end_in_a_short_gap_reaches_the_sound_after_it() -> None:
    # "40%." ends at 1500 in a 100 ms gap before its "-cent" (1600-1900).
    sound = SoundMap(
        spans=[SoundSpan(start_ms=1000, end_ms=1480), SoundSpan(start_ms=1600, end_ms=1900)]
    )

    assert sound.end_after(1500, ceiling_ms=2500) == 1900


def test_no_levels_give_no_sound() -> None:
    assert sound_map([]).spans == []


def test_digital_silence_is_not_room_noise() -> None:
    # 20 % exact zeros (-120 dB): the noise is still the -60 dB room, not the zeros.
    levels = [-120.0] * 20 + [-60.0] * 40 + [-40.0] * 20 + [-60.0] * 20

    assert sound_map(levels).spans == [SoundSpan(start_ms=600, end_ms=800)]
    assert sound_map([-120.0] * 50).spans == []


def test_a_sound_span_must_end_after_it_starts() -> None:
    with pytest.raises(ValidationError):
        SoundSpan(start_ms=100, end_ms=100)


# "forty percent." marked 1000-1500 ms but heard until 1900; "Why?" marked at 4000 ms
# but heard from 3750. Between them, 2.5 s of pause.
WORDS = [word(0, "Their", 0, 400), word(1, "40%.", 1000, 1500), word(2, "Why?", 4000, 4300)]
SOUND = SoundMap(
    spans=[
        SoundSpan(start_ms=0, end_ms=1900),
        SoundSpan(start_ms=3750, end_ms=4400),
    ]
)


def test_cut_edges_follow_the_real_sound_then_add_the_margins() -> None:
    cut = segment_to_padded_cut(Segment(from_word=1, to_word=1), WORDS, sound=SOUND)

    # Start: the sound around 1000 ms starts at 0, but the edge moves at most 500 ms,
    # to 500, then 60 ms earlier: 440 (word 0 ends at 400). End: 1900 + 120 = 2020.
    assert cut.start_ms == 440
    assert cut.end_ms == 2020


def test_cut_edges_move_at_most_half_a_second() -> None:
    long_tail = SoundMap(spans=[SoundSpan(start_ms=900, end_ms=3500)])
    words = [WORDS[0], word(1, "forty.", 1000, 1500), WORDS[2]]

    cut = segment_to_padded_cut(Segment(from_word=1, to_word=1), words, sound=long_tail)

    # The tail reaches 3500, but the end moves at most 1500 + 500 = 2000, then + 120.
    # A figure ("40%.") may move up to 1000 ms: 1500 + 1000 + 120.
    assert cut.end_ms == 2120
    assert (
        segment_to_padded_cut(Segment(from_word=1, to_word=1), WORDS, sound=long_tail).end_ms
        == 2620
    )


def test_a_long_pause_after_a_sentence_keeps_600_ms_of_silence() -> None:
    timeline = build_timeline_from_segments(WORDS, [Segment(from_word=1, to_word=2)], sound=SOUND)

    # "40%." ends its sound at 1900, + 300 = 2200; "Why?" starts its sound at 3750, - 300.
    assert [(cut.start_ms, cut.end_ms) for cut in timeline.cuts] == [(440, 2200), (3450, 4520)]


def test_a_long_pause_in_mid_sentence_keeps_only_the_margins() -> None:
    words = [WORDS[0], word(1, "forty", 1000, 1500), WORDS[2]]

    timeline = build_timeline_from_segments(words, [Segment(from_word=1, to_word=2)], sound=SOUND)

    assert [(cut.start_ms, cut.end_ms) for cut in timeline.cuts] == [(440, 2020), (3690, 4520)]


def test_a_figure_reaches_its_last_spoken_word_across_a_short_silence() -> None:
    # "10%." is marked over "ten" (1000-1100); "percent" sounds 250 ms later.
    ten_percent = SoundMap(
        spans=[SoundSpan(start_ms=1000, end_ms=1200), SoundSpan(start_ms=1450, end_ms=1800)]
    )
    words = [word(0, "Only", 0, 400), word(1, "10%", 1000, 1100), word(2, "Their", 4000, 4300)]
    as_text = [*words[:1], word(1, "ten", 1000, 1100), words[2]]

    figure = segment_to_padded_cut(Segment(from_word=1, to_word=1), words, sound=ten_percent)
    plain = segment_to_padded_cut(Segment(from_word=1, to_word=1), as_text, sound=ten_percent)

    # With digits the end reaches "percent" (1800) + 120; a plain word stops at 1200 + 120.
    assert (figure.end_ms, plain.end_ms) == (1920, 1320)


def test_cuts_split_at_a_pause_full_of_sound_meet_and_never_overlap() -> None:
    # 600 ms between "So" and "word" splits them, but the sound never stops (0-1400).
    words = [word(0, "So", 0, 400), word(1, "word", 1000, 1300)]
    sound = SoundMap(spans=[SoundSpan(start_ms=0, end_ms=1400)])

    timeline = build_timeline_from_segments(words, [Segment(from_word=0, to_word=1)], sound=sound)

    # Alone they would be 0-1000 and 440-1520: 560 ms heard twice. They meet halfway,
    # (1000 + 440) // 2 = 720.
    assert [(cut.start_ms, cut.end_ms) for cut in timeline.cuts] == [(0, 720), (720, 1520)]


# "about" (0-900) is cut; its last sound (600-850) is the start of "AEO" (1100-1400).
ABOUT_AEO = [word(0, "about", 0, 900), word(1, "AEO", 1100, 1400)]
ABOUT_SOUND = SoundMap(
    spans=[
        SoundSpan(start_ms=0, end_ms=300),
        SoundSpan(start_ms=600, end_ms=850),
        SoundSpan(start_ms=1000, end_ms=1450),
    ]
)


@pytest.mark.parametrize("filler", [False, True])
def test_a_removed_word_spills_its_last_sound_on_the_next_word(filler: bool) -> None:
    words = [ABOUT_AEO[0].model_copy(update={"is_disfluency": filler}), ABOUT_AEO[1]]

    timeline = build_timeline_from_segments(
        words,
        [Segment(from_word=0, to_word=1)],
        also_remove=frozenset() if filler else frozenset({0}),
        sound=ABOUT_SOUND,
    )

    # The spilled sound starts at 600, then the 60 ms margin: 540.
    assert timeline.cuts[0].start_ms == 540


def test_sound_running_on_from_a_removed_word_does_not_bring_its_tail_back() -> None:
    # "um" (marked 1000-1200) sounds on into "so" (1500-1800) with no silence between.
    words = [
        word(0, "So", 0, 400),
        word(1, "um", 1000, 1200).model_copy(update={"is_disfluency": True}),
        word(2, "so", 1500, 1800),
    ]
    sound = SoundMap(
        spans=[SoundSpan(start_ms=0, end_ms=400), SoundSpan(start_ms=1000, end_ms=1800)]
    )

    timeline = build_timeline_from_segments(words, [Segment(from_word=0, to_word=2)], sound=sound)

    # "so" keeps its own start, 1500 - 60, instead of reaching back to "um" at 1200.
    assert [(cut.start_ms, cut.end_ms) for cut in timeline.cuts] == [(0, 520), (1440, 1920)]
