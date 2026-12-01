from typing import Any

import pytest

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.decision import EditDecision
from content_engine.piece_types.clip.domain.decision_rules import (
    brand_terms,
    check_decision,
    edit_distance,
    figures,
)
from content_engine.piece_types.clip.domain.timeline import Segment, build_timeline_from_segments
from content_engine.shared.transcript import Word

SENTENCES = [
    "Here is what most brands miss.",
    "When people ask ChatGPT they get one answer.",
    "Only 10% of brands show up.",
    "Their competitors show up in about forty percent.",
    "So write the answer in the first line.",
]


def make_words(count: int = 100) -> list[Word]:
    """Words of 300 ms every 500 ms, cycling through SENTENCES."""
    texts = " ".join(SENTENCES * 5).split()[:count]
    return [
        Word(
            i=k,
            text=text,
            start_ms=k * 500,
            end_ms=k * 500 + 300,
            speaker="A",
            confidence=1.0,
            is_disfluency=False,
        )
        for k, text in enumerate(texts)
    ]


WORDS = make_words()
MOMENT = Segment(from_word=0, to_word=99)
SPEC = ClipDecideSpec(client_name="Demo", approved_ctas=["Full video in the comments"])


def decision(**changes: Any) -> EditDecision:
    """A valid decision for WORDS, with some fields replaced."""
    data: dict[str, Any] = {
        "schema_version": 1,
        "title": "Why brands miss ChatGPT answers",
        "segments": [{"from_word": 0, "to_word": 99, "role": "body"}],
        "extra_cuts": [],
        "keep_pauses": [],
        "hook": {"text": "Only 10% of brands show up", "keywords": ["10%"]},
        "emphasis": [
            {"word": 10, "kind": "zoom"},
            {"word": 30, "kind": "zoom"},
            {"word": 5, "kind": "caption_keyword"},
        ],
        "caption_fixes": [],
        "story": {"hook_word": 0, "tension_word": None, "answer_word": 30, "cta_word": None},
        "end_cta_text": "Full video in the comments",
        "rationale": "Opens with the claim.",
    }
    data.update(changes)
    return EditDecision.model_validate(data)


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
    errors = check_decision(decision(extra_cuts=cuts), WORDS, MOMENT, SPEC)
    assert errors == [
        "`story.answer_word` 30 is not a word that stays in the clip.",
        "Emphasis word 30 is not a word that stays in the clip.",
    ]


def test_zooms_closer_than_four_seconds() -> None:
    emphasis = [{"word": 10, "kind": "zoom"}, {"word": 15, "kind": "zoom"}]
    # Words 10 and 15 start 5 x 500 = 2500 ms apart.
    assert check_decision(decision(emphasis=emphasis), WORDS, MOMENT, SPEC) == [
        "Zooms on words 10 and 15 start 2.5 s apart; they must be at least 4 s apart."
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
    spec = SPEC.model_copy(update={"glossary": ["AEO"]})
    fixes = [
        {"word": 1, "text": "iz"},
        {"word": 2, "text": "AEO"},
        {"word": 3, "text": "everyone"},
    ]
    assert check_decision(decision(caption_fixes=fixes), WORDS, MOMENT, spec) == [
        "Caption fix 'most' -> 'everyone' changes 7 letters; only 2 or a glossary term are allowed."
    ]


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


def test_brand_terms_need_two_capitals() -> None:
    assert brand_terms("Google and ChatGPT read AEO Pages") == {"ChatGPT", "AEO"}


def test_edit_distance() -> None:
    assert edit_distance("", "abc") == 3
    assert edit_distance("kitten", "sitting") == 3


def test_timeline_from_segments_needs_a_segment() -> None:
    with pytest.raises(ValueError, match="at least one segment"):
        build_timeline_from_segments(WORDS, [])
