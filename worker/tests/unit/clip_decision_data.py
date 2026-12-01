"""Synthetic words and a valid edit decision shared by the clip_decide tests.

100 words of 300 ms every 500 ms (200 ms silences), cycling through SENTENCES, so every
number can be worked out by hand: the whole range lasts 99 x 500 + 300 = 49 800 ms,
plus the 120 ms margin after the last word (the 60 ms before the first stops at 0).
"""

from typing import Any

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.decision import EditDecision
from content_engine.piece_types.clip.domain.timeline import Segment
from content_engine.shared.transcript import Word

SENTENCES = [
    "Here is what most brands miss.",
    "When people ask ChatGPT they get one answer.",
    "Only 10% of brands show up.",
    "Their competitors show up in about forty percent.",
    "So write the answer in the first line.",
]


def make_words(count: int = 100, step_ms: int = 500, length_ms: int = 300) -> list[Word]:
    """Words of `length_ms` every `step_ms`, cycling through SENTENCES."""
    texts = " ".join(SENTENCES * 5).split()[:count]
    return [
        Word(
            i=k,
            text=text,
            start_ms=k * step_ms,
            end_ms=k * step_ms + length_ms,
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
