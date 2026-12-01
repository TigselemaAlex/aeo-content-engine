"""Edit decisions that Claude returns for one clip (docs/03 §4).

Claude reads the words of a moment, each with its index, and answers with one
`EditDecision`: which word ranges play and in what order, the hook text, where the
zooms and highlighted words go, and how to spell a misheard word. It never gives
milliseconds or pixels (docs/03 §1, "Claude y el tiempo"). The models only fix the
shape of the JSON; the product rules (ranges, duration, hook within 3 s, no invented
figures) are checked by `check_decision` in `decision_rules.py`, so a broken rule can
be sent back to Claude for one repair (docs/03 §4.3).

The `description` of each field is sent to Claude inside the JSON schema, so it is
part of the instructions.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DecisionSegment(BaseModel):
    """A range of words that plays in the clip, both ends included.

    Attributes:
        from_word: Index of the first word.
        to_word: Index of the last word, included.
        role: `hook` for a strong line moved to the start (cold open), `body` otherwise.
    """

    from_word: int = Field(ge=0, description="Index of the first word, included.")
    to_word: int = Field(ge=0, description="Index of the last word, included.")
    role: Literal["hook", "body"] = Field(
        description=(
            "'hook' for a strong line moved to the very start of the clip (cold open); "
            "'body' for everything else."
        )
    )

    model_config = ConfigDict(frozen=True, extra="forbid")


class ExtraCut(BaseModel):
    """Words removed from inside a segment, besides fillers and long pauses.

    Attributes:
        from_word: Index of the first removed word.
        to_word: Index of the last removed word, included.
        reason: Why they go, for the operator.
    """

    from_word: int = Field(ge=0, description="Index of the first removed word.")
    to_word: int = Field(ge=0, description="Index of the last removed word, included.")
    reason: str = Field(description="Short reason, e.g. 'false start' or 'repeats the idea'.")

    model_config = ConfigDict(frozen=True, extra="forbid")


class KeepPause(BaseModel):
    """A silence that stays at any length, because it gives emphasis.

    Attributes:
        after_word: Index of the word the pause follows.
        reason: Why it stays.
    """

    after_word: int = Field(ge=0, description="Index of the word the pause follows.")
    reason: str = Field(description="Why this pause gives emphasis.")

    model_config = ConfigDict(frozen=True, extra="forbid")


class Hook(BaseModel):
    """Text shown on screen at the start of the clip.

    Attributes:
        text: The on-screen hook.
        keywords: Words of `text` drawn in a different style.
    """

    text: str = Field(
        description=(
            "On-screen hook, within the word limit the task gives. Only facts, figures and "
            "names said in the moment."
        )
    )
    keywords: list[str] = Field(
        description="Words copied from the hook text that get the accent style."
    )

    model_config = ConfigDict(frozen=True, extra="forbid")


class Emphasis(BaseModel):
    """A zoom or a highlighted caption word, anchored to one word.

    Attributes:
        word: Index of the word.
        kind: `zoom` for a subtle punch-in, `caption_keyword` for a highlighted word.
    """

    word: int = Field(ge=0, description="Index of the word.")
    kind: Literal["zoom", "caption_keyword"] = Field(
        description="'zoom' for a subtle punch-in, 'caption_keyword' for a highlighted word."
    )

    model_config = ConfigDict(frozen=True, extra="forbid")


class CaptionFix(BaseModel):
    """How a misheard word is spelled in the captions.

    Attributes:
        word: Index of the word.
        text: The corrected spelling.
    """

    word: int = Field(ge=0, description="Index of the misheard word.")
    text: str = Field(description="Corrected spelling. Spelling only: never change what was said.")

    model_config = ConfigDict(frozen=True, extra="forbid")


class Story(BaseModel):
    """Where the parts of the agency's story structure are.

    Attributes:
        hook_word: First word of the strongest line, the one that opens the clip.
        tension_word: Word where the tension starts ("but", "then"), or `None`.
        answer_word: Word where the answer starts, or `None`.
        cta_word: Word of a spoken call to action, or `None`.
    """

    hook_word: int = Field(ge=0, description="First word of the line that opens the clip.")
    tension_word: int | None = Field(description="Word where the tension starts, or null.")
    answer_word: int | None = Field(description="Word where the answer starts, or null.")
    cta_word: int | None = Field(description="Word of a spoken call to action, or null.")

    model_config = ConfigDict(frozen=True, extra="forbid")


class EditDecision(BaseModel):
    """Every editing decision Claude makes for one clip (docs/03 §4.1 and §4.2).

    Attributes:
        schema_version: Version of this contract; 1.
        title: Working title of the clip.
        segments: Word ranges in the order they play.
        extra_cuts: Ranges removed inside the segments.
        keep_pauses: Pauses kept at any length.
        hook: On-screen hook.
        emphasis: Zooms and highlighted caption words.
        caption_fixes: Spelling fixes for the captions.
        story: Where hook, tension, answer and call to action are.
        end_cta_text: Closing call to action, one of the approved ones, or `None`.
        rationale: Why the clip was built this way, shown to the operator.
    """

    schema_version: Literal[1] = Field(description="Always 1.")
    title: str = Field(description="Working title of the clip, in the output language.")
    segments: list[DecisionSegment] = Field(description="Word ranges in the order they play.")
    extra_cuts: list[ExtraCut] = Field(
        description="Words to remove inside the segments: false starts, repetitions."
    )
    keep_pauses: list[KeepPause] = Field(description="Pauses kept for emphasis.")
    hook: Hook
    emphasis: list[Emphasis] = Field(description="Zooms and highlighted caption words.")
    caption_fixes: list[CaptionFix] = Field(description="Spelling fixes of misheard words.")
    story: Story
    end_cta_text: str | None = Field(
        description="Closing call to action copied from the approved list, or null."
    )
    rationale: str = Field(description="One or two sentences on why the clip is built this way.")

    model_config = ConfigDict(frozen=True, extra="forbid")
