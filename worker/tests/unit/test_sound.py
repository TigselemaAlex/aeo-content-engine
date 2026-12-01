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
