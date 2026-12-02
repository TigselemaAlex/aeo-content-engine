from typing import Any

import pytest

from content_engine.piece_types.clip.domain.decision_rules import (
    brand_terms,
    check_decision,
    decision_timeline,
    decision_words,
    edit_distance,
    emphasis_words,
    figures,
    segment_words,
    voiced_decision,
)
from content_engine.piece_types.clip.domain.sound import SoundMap, SoundSpan
from content_engine.piece_types.clip.domain.timeline import (
    Segment,
    build_timeline_from_segments,
    words_to_clip_ms,
)
from content_engine.shared.transcript import Word
from tests.unit.clip_decision_data import MOMENT, SPEC, WORDS, decision


def test_valid_decision_has_no_errors() -> None:
    assert check_decision(decision(), WORDS, MOMENT, SPEC) == []


def test_cold_open_hook_first_is_valid() -> None:
    segments = [
        {"from_word": 80, "to_word": 85, "role": "hook"},
        {"from_word": 0, "to_word": 70, "role": "body"},
    ]
    story = {"hook_word": 80, "tension_word": None, "answer_word": None, "cta_word": None}
    assert check_decision(decision(segments=segments, story=story), WORDS, MOMENT, SPEC) == []


def test_duration_outside_range_is_reported_in_seconds() -> None:
    spec = SPEC.model_copy(update={"max_seconds": 40})
    # 99 x 500 + 300 ms of words plus the 120 ms margin after; the 60 ms margin before
    # cannot go below 0 ms: 49 920 ms.
    assert check_decision(decision(), WORDS, MOMENT, spec) == [
        "The clip lasts 49.9 s; it must last between 30 and 40 s."
    ]


def test_hook_word_must_start_within_three_seconds() -> None:
    story = {"hook_word": 20, "tension_word": None, "answer_word": None, "cta_word": None}
    # Word 20 starts at 10 000 ms, 60 ms into the only cut (which starts at -60 -> 0 ms).
    assert check_decision(decision(story=story), WORDS, MOMENT, SPEC) == [
        "`story.hook_word` 20 starts at 10.0 s in the clip; the opening line must start "
        "within the first 3 s."
    ]


@pytest.mark.parametrize(
    ("segments", "expected"),
    [
        (
            [
                {"from_word": 0, "to_word": 50, "role": "body"},
                {"from_word": 40, "to_word": 99, "role": "body"},
            ],
            "Segments 0 and 1 overlap; a word can play only once.",
        ),
        (
            [
                {"from_word": 0, "to_word": 70, "role": "body"},
                {"from_word": 80, "to_word": 85, "role": "hook"},
            ],
            "The 'hook' segment must be the first segment.",
        ),
        (
            [
                {"from_word": 50, "to_word": 99, "role": "body"},
                {"from_word": 0, "to_word": 40, "role": "body"},
            ],
            "The 'body' segments must keep the spoken order (increasing word indices).",
        ),
    ],
)
def test_segment_rules(segments: list[dict[str, Any]], expected: str) -> None:
    assert expected in check_decision(decision(segments=segments), WORDS, MOMENT, SPEC)


def test_segment_outside_the_margin_is_reported() -> None:
    moment = Segment(from_word=40, to_word=99)
    # 15 s before word 40 (20 000 ms) reaches word 10 (5000 ms); word 0 is outside.
    errors = check_decision(decision(), WORDS, moment, SPEC)
    assert errors == ["Segment 0 (words 0–99) goes outside the usable words 10–99."]


def test_cold_open_not_allowed() -> None:
    spec = SPEC.model_copy(update={"allow_cold_open": False})
    segments = [
        {"from_word": 80, "to_word": 85, "role": "hook"},
        {"from_word": 0, "to_word": 70, "role": "body"},
    ]
    assert "This client does not allow a cold open: every segment must be 'body'." in (
        check_decision(decision(segments=segments), WORDS, MOMENT, spec)
    )


def test_extra_cut_must_be_inside_one_segment() -> None:
    cuts = [{"from_word": 95, "to_word": 105, "reason": "past the end"}]
    assert check_decision(decision(extra_cuts=cuts), WORDS, MOMENT, SPEC) == [
        "Extra cut 95–105 must lie inside one segment."
    ]


def test_extra_cut_shortens_the_clip_and_its_words_cannot_carry_emphasis() -> None:
    cuts = [{"from_word": 30, "to_word": 39, "reason": "repeats"}]
    cut_decision = decision(extra_cuts=cuts)
    # Without the cut: 0-49 920 ms. With it: words 0-29 (0-14 920 ms) and 40-99
    # (19 940-49 920 ms) = 14 920 + 29 980 = 44 900 ms.
    assert decision_timeline(decision(), WORDS, SPEC).duration_ms == 49920
    assert decision_timeline(cut_decision, WORDS, SPEC).duration_ms == 44900
    assert check_decision(cut_decision, WORDS, MOMENT, SPEC) == [
        "`story.answer_word` 30 is not a word that stays in the clip.",
        "Emphasis word 30 is not a word that stays in the clip.",
    ]


PAUSED = [
    word.model_copy(update={"start_ms": word.start_ms + 2000, "end_ms": word.end_ms + 2000})
    if word.i >= 50
    else word
    for word in WORDS
]
"""WORDS with a 2200 ms silence after word 49 (2000 ms more than the others)."""


def test_kept_pause_stays_in_the_clip() -> None:
    kept = decision(keep_pauses=[{"after_word": 49, "reason": "before the answer"}])
    # Split at the pause after "answer." (a sentence end, over 1 s): 300 ms on each
    # side, 0-25 100 and 26 700-51 920 ms = 50 320 ms. Kept: one cut 0-51 920 ms.
    assert PAUSED[49].text == "answer."
    assert decision_timeline(decision(), PAUSED, SPEC).duration_ms == 50320
    assert decision_timeline(kept, PAUSED, SPEC).duration_ms == 51920
    assert check_decision(kept, PAUSED, MOMENT, SPEC) == []


def test_kept_pause_rules() -> None:
    no_pauses = SPEC.model_copy(update={"keep_emphasis_pauses": False})
    kept = decision(keep_pauses=[{"after_word": 49, "reason": "emphasis"}])
    assert check_decision(kept, PAUSED, MOMENT, no_pauses) == [
        "This client does not keep pauses: leave `keep_pauses` empty."
    ]
    after_last = decision(keep_pauses=[{"after_word": 99, "reason": "end"}])
    assert check_decision(after_last, PAUSED, MOMENT, SPEC) == [
        "Kept pause after word 99 must be between two words of the same segment."
    ]


def test_zooms_closer_than_four_seconds() -> None:
    emphasis = [{"word": 10, "kind": "zoom"}, {"word": 15, "kind": "zoom"}]
    # Words 10 and 15 start 5 x 500 = 2500 ms apart.
    assert check_decision(decision(emphasis=emphasis), WORDS, MOMENT, SPEC) == [
        "Zooms on words 10 and 15 start 2.5 s apart; they must be at least 4 s apart."
    ]


def test_zoom_gap_is_measured_in_clip_time_across_a_cold_open() -> None:
    segments = [
        {"from_word": 80, "to_word": 85, "role": "hook"},
        {"from_word": 0, "to_word": 70, "role": "body"},
    ]
    story = {"hook_word": 80, "tension_word": None, "answer_word": None, "cta_word": None}
    emphasis = [{"word": 80, "kind": "zoom"}, {"word": 1, "kind": "zoom"}]
    # 39.5 s apart in the original. In the clip, word 80 starts 60 ms into the hook cut
    # (39 940-42 920 ms, 2980 ms) and word 1 at 2980 + 500 = 3480 ms: 3420 ms apart.
    errors = check_decision(
        decision(segments=segments, story=story, emphasis=emphasis), WORDS, MOMENT, SPEC
    )
    assert errors == ["Zooms on words 80 and 1 start 3.4 s apart; they must be at least 4 s apart."]


def test_text_rules_are_reported_even_when_segments_fail() -> None:
    segments = [
        {"from_word": 0, "to_word": 50, "role": "body"},
        {"from_word": 40, "to_word": 99, "role": "body"},
    ]
    assert check_decision(
        decision(segments=segments, end_cta_text="Subscribe"), WORDS, MOMENT, SPEC
    ) == [
        "Segments 0 and 1 overlap; a word can play only once.",
        "`end_cta_text` must be copied from the approved list: 'Full video in the comments'.",
    ]


def test_invented_figure_and_brand_in_hook() -> None:
    hook = {"text": "Only 12% of brands beat SEO", "keywords": ["12%"]}
    assert check_decision(decision(hook=hook), WORDS, MOMENT, SPEC) == [
        "`hook.text` has the figure '12%', which is not said in the moment.",
        "`hook.text` names 'SEO', which is not said in the moment.",
    ]


def test_spelled_figure_matches_the_digits() -> None:
    hook = {"text": "Ten percent of brands show up", "keywords": ["Ten"]}
    title = "Competitors get 40% of answers"
    assert check_decision(decision(hook=hook, title=title), WORDS, MOMENT, SPEC) == []


def test_hook_too_long_and_keyword_missing() -> None:
    hook = {"text": "Here is what most brands miss in every answer", "keywords": ["first"]}
    assert check_decision(decision(hook=hook), WORDS, MOMENT, SPEC) == [
        "`hook.text` has 9 words; at most 8 are allowed.",
        "Hook keyword 'first' is not in `hook.text`.",
    ]


def test_caption_fix_only_changes_spelling() -> None:
    spec = SPEC.model_copy(update={"glossary": ["AEO", "Kompetytorz"]})
    fixes = [
        {"word": 1, "text": "iz"},  # 'is': 1 letter, within the 2 allowed
        {"word": 21, "text": "Kompetytorz"},  # 'competitors': 3 of 11, a glossary term
        {"word": 3, "text": "AEO"},  # 'most': 4 of 4, a glossary term but another word
    ]
    assert check_decision(decision(caption_fixes=fixes), WORDS, MOMENT, spec) == [
        "Caption fix 'most' -> 'AEO' changes 4 letters; only 2, or half the word's letters "
        "for a glossary term, are allowed."
    ]


def test_brand_terms_compare_words_split_the_same_way() -> None:
    words = [w.model_copy(update={"text": "ChatGPT's"}) if w.i == 9 else w for w in WORDS]
    spec = SPEC.model_copy(update={"glossary": ["AI Overviews"]})
    # "ChatGPT's" was said; "AI" only appears inside a two-word glossary term.
    title = "Why AI and ChatGPT skip brands"
    assert check_decision(decision(title=title), words, MOMENT, spec) == []


def test_end_cta_must_be_approved() -> None:
    assert check_decision(decision(end_cta_text="Subscribe now"), WORDS, MOMENT, SPEC) == [
        "`end_cta_text` must be copied from the approved list: 'Full video in the comments'."
    ]


def test_figures_normalize_digits_words_and_percent() -> None:
    assert figures("about 30 days, not 3,000") == {"30", "3000"}
    assert figures("three hundred questions and twenty-five answers") == {"300", "25"}
    assert figures("one two three") == {"1", "2", "3"}
    assert figures("three hundred five, two thousand") == {"305", "2000"}
    assert figures("10% then 40 percent") == {"10%", "40%"}
    assert figures("no numbers here") == set()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("three thousand five hundred", {"3500"}),
        ("one thousand two hundred brands", {"1200"}),
        ("a hundred sites", {"100"}),
        ("five million", {"5000000"}),
        ("5 million", {"5000000"}),
        ("1.5 million", {"1500000"}),
        ("one hundred and fifty", {"150"}),
        ("one and two", {"1", "2"}),
        ("a few", set[str]()),
    ],
)
def test_figures_compound_numbers(text: str, expected: set[str]) -> None:
    assert figures(text) == expected


def test_brand_terms_need_two_capitals() -> None:
    assert brand_terms("Google and ChatGPT read AEO Pages") == {"ChatGPT", "AEO"}


def test_edit_distance() -> None:
    assert edit_distance("", "abc") == 3
    assert edit_distance("kitten", "sitting") == 3


def test_timeline_from_segments_needs_a_segment() -> None:
    with pytest.raises(ValueError, match="at least one segment"):
        build_timeline_from_segments(WORDS, [])


def test_segment_words_follow_the_play_order() -> None:
    cold_open = decision(
        segments=[
            {"from_word": 80, "to_word": 82, "role": "hook"},
            {"from_word": 0, "to_word": 4, "role": "body"},
        ],
        extra_cuts=[{"from_word": 2, "to_word": 3, "reason": "repeats"}],
    )

    assert [word.i for word in segment_words(cold_open, WORDS)] == [80, 81, 82, 0, 1, 2, 3, 4]
    assert [word.i for word in decision_words(cold_open, WORDS)] == [80, 81, 82, 0, 1, 4]


def _repeated(*positions: int) -> list[Word]:
    """WORDS with "second," at `positions`."""
    return [
        word.model_copy(update={"text": "second,"}) if word.i in positions else word
        for word in WORDS
    ]


# Only word 4 (2000-2300 ms) has sound.
VOICED_FOUR = SoundMap(spans=[SoundSpan(start_ms=2000, end_ms=2300)])


def test_a_repeated_word_at_an_extra_cut_keeps_the_copy_with_voice() -> None:
    # Words 3 and 4 say the same word; Claude cuts 4-6 and keeps 3, but only 4 sounds.
    words = _repeated(3, 4)
    cut = decision(
        extra_cuts=[{"from_word": 4, "to_word": 6, "reason": "false start"}],
        emphasis=[
            {"word": 3, "kind": "caption_keyword"},
            {"word": 10, "kind": "zoom"},
            {"word": 30, "kind": "zoom"},
        ],
    )

    final = voiced_decision(cut, words, VOICED_FOUR)

    assert [(c.from_word, c.to_word) for c in final.extra_cuts] == [(3, 3), (5, 6)]
    assert emphasis_words(final, "caption_keyword") == [4]
    assert check_decision(final, words, MOMENT, SPEC, sound=VOICED_FOUR) == []
    timeline = decision_timeline(final, words, SPEC, sound=VOICED_FOUR)
    # Words 0-2 end at 1300 + 120 = 1420 ms of clip; word 4 starts 60 ms into its cut.
    assert words_to_clip_ms([4], words, timeline) == [1480]


def test_no_swap_with_a_copy_outside_the_segment() -> None:
    # The segment starts at word 4: word 3 is not in the clip, so it cannot replace it.
    words = _repeated(3, 4)
    cut = decision(
        segments=[{"from_word": 4, "to_word": 99, "role": "body"}],
        extra_cuts=[{"from_word": 4, "to_word": 6, "reason": "false start"}],
    )

    assert voiced_decision(cut, words, VOICED_FOUR) is cut


def test_a_one_word_cut_between_two_copies_swaps_once() -> None:
    words = _repeated(3, 4, 5)
    cut = decision(extra_cuts=[{"from_word": 4, "to_word": 4, "reason": "stutter"}])

    final = voiced_decision(cut, words, VOICED_FOUR)

    assert [(c.from_word, c.to_word) for c in final.extra_cuts] == [(3, 3)]


def test_emphasis_words_split_zooms_from_caption_keywords() -> None:
    assert emphasis_words(decision(), "zoom") == [10, 30]
    assert emphasis_words(decision(), "caption_keyword") == [5]
