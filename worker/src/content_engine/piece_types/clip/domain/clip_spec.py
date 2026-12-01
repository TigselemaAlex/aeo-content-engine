"""The part of the effective Edit Spec that `clip_decide` reads (docs/03 §2 and §4).

Until the Edit Spec model exists (Sprint 3, `modules/clients/domain/spec.py`), the
prototype reads this reduced model from a JSON file. Defaults are the agency's
baseline values from docs/03 §2.3 and the validation limits of docs/03 §4.2.
"""

from pydantic import BaseModel, ConfigDict, Field


class ClipDecideSpec(BaseModel):
    """Rules Claude follows when it edits a clip, and the limits its answer is checked against.

    Attributes:
        client_name: Client the clip is for, shown to Claude.
        output_language: Language of the title and hook, `en-US` by default (docs/05 §1).
        min_seconds: Shortest clip, `format_length.min_seconds` (30 s).
        max_seconds: Longest clip, `format_length.max_seconds` (60 s; at most 90).
        hook_max_seconds: The strongest line must start within this many seconds of the
            clip, `hook.max_seconds` (3 s).
        hook_max_words: Longest on-screen hook, ~8 words (docs/03 §4.2).
        allow_cold_open: Whether a later line can open the clip, `hook.allow_cold_open`.
        keep_emphasis_pauses: Whether Claude can keep pauses, `pacing.keep_emphasis_pauses`.
        pause_max_ms: Longest silence kept, `pacing.pause_max_ms` (500 ms).
        j_cut_frames: `(min, max)` frames of the J cut, `pacing.j_cut_frames` (3, 5).
        zoom_min_gap_ms: Least time between two zoom starts in the clip, 4 s (docs/03 §4.2).
        moment_margin_ms: How far outside the chosen moment a segment may reach, 15 s
            (docs/03 §4.2).
        caption_fix_max_edits: Largest spelling change allowed for a word outside the
            glossary, in letters added, removed or changed: 2. Chosen by the developer
            in T2.6 without testing alternatives (docs/03 §4.2). A glossary term may
            change up to half the letters of the heard word (decided by Alex, T2.6).
        approved_ctas: Calls to action Claude may copy into `end_cta_text`.
        glossary: Terms that must be spelled exactly so (`voice.glossary`).
        rules: Rule texts by area (`hook`, `pacing`, `tone`...), base rules first.
        never_do: Things the client has rejected.
    """

    client_name: str
    output_language: str = "en-US"
    min_seconds: int = Field(default=30, ge=1)
    max_seconds: int = Field(default=60, ge=1, le=90)
    hook_max_seconds: float = Field(default=3.0, gt=0)
    hook_max_words: int = Field(default=8, ge=1)
    allow_cold_open: bool = True
    keep_emphasis_pauses: bool = True
    pause_max_ms: int = Field(default=500, ge=0)
    j_cut_frames: tuple[int, int] = (3, 5)
    zoom_min_gap_ms: int = Field(default=4000, ge=0)
    moment_margin_ms: int = Field(default=15000, ge=0)
    caption_fix_max_edits: int = Field(default=2, ge=0)
    approved_ctas: list[str] = Field(default_factory=list[str])
    glossary: list[str] = Field(default_factory=list[str])
    rules: dict[str, list[str]] = Field(default_factory=dict[str, list[str]])
    never_do: list[str] = Field(default_factory=list[str])

    model_config = ConfigDict(frozen=True, extra="forbid")
