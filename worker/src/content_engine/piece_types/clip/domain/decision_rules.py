"""Product rules an `EditDecision` must meet before the clip is rendered (docs/03 §4.2-4.3).

Pure code. `check_decision` returns every broken rule as a sentence written for Claude,
so the same list can be sent back for the one repair attempt (docs/03 §4.3). An empty
list means the decision is valid.
"""

import re
from decimal import Decimal
from typing import Literal

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.decision import EditDecision
from content_engine.piece_types.clip.domain.sound import SoundMap
from content_engine.piece_types.clip.domain.timeline import (
    Segment,
    Timeline,
    build_timeline_from_segments,
    moment_window,
)
from content_engine.shared.transcript import Word

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
"""English number words up to ninety, turned into digits to compare figures."""

_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
"""English number words that multiply the number before them."""

_LETTERS = re.compile(r"[A-Za-z]+")
"""A run of letters: how `brand_terms` and `_letter_words` split a text into words."""

_TOKEN = re.compile(r"[A-Za-z]+|\d+(?:[.,]\d+)*%?|%")
"""A word, a number (with its decimals, thousands separators and `%`) or a lone `%`."""


def _spelled_number(tokens: list[str], k: int) -> tuple[int, int] | None:
    """Read a number written in words from `tokens[k]`; return it and the next position.

    A unit joins the number only where it can continue it: at the start, after a ten
    ("twenty five"), after "hundred" or after a scale word ("three thousand five");
    otherwise it starts a new number ("one two" -> 1, then 2). "and" is skipped after
    "hundred" or a scale word ("one hundred and fifty"), and "a" counts as one before a
    scale word ("a hundred"). Returns `None` if no number starts at `k`.
    """
    if tokens[k] == "a" and k + 1 < len(tokens) and tokens[k + 1] in _SCALES:
        k += 1
    elif tokens[k] not in _UNITS:
        return None
    total, current, start = 0, 0, k
    while k < len(tokens):
        word = tokens[k]
        if word in _UNITS:
            last_two = current % 100
            fresh = current == 0
            after_ten = last_two >= 20 and last_two % 10 == 0 and _UNITS[word] < 10
            after_hundred = current >= 100 and last_two == 0
            if not (fresh or after_ten or after_hundred):
                break
            current += _UNITS[word]
        elif word == "hundred" and current < 100:
            current = max(current, 1) * 100
        elif word in _SCALES and word != "hundred":
            total += max(current, 1) * _SCALES[word]
            current = 0
        elif (
            word == "and"
            and k > start
            and tokens[k - 1] in _SCALES
            and k + 1 < len(tokens)
            and tokens[k + 1] in _UNITS
        ):
            pass
        else:
            break
        k += 1
    return total + current, k


def figures(text: str) -> set[str]:
    """Return the figures in a text, written as digits so they can be compared.

    Digits keep their decimals and lose thousands commas, and a scale word after them
    multiplies them ("5 million" -> "5000000"); number words become digits ("thirty" ->
    "30", "three thousand five hundred" -> "3500", see `_spelled_number`); "percent" or
    "%" after a number joins it ("ten percent" -> "10%").

    Args:
        text: Any text: the hook, the title or the words of the moment.

    Returns:
        The figures found, as strings.

    Example:
        >>> sorted(figures("Ten percent of 1,200 sites in thirty days"))
        ['10%', '1200', '30']
        >>> sorted(figures("less than 10% of the answers, about 40%."))
        ['10%', '40%']
    """
    found: set[str] = set()
    matches: list[str] = _TOKEN.findall(text.replace("-", " "))
    tokens = [token.lower() for token in matches]
    k = 0
    while k < len(tokens):
        token = tokens[k]
        number: str
        if token[0].isdigit():
            digits = token.rstrip("%").replace(",", "")
            k += 1
            if token.endswith("%"):
                number = digits + "%"
            elif k < len(tokens) and tokens[k] in _SCALES:
                number = format((Decimal(digits) * _SCALES[tokens[k]]).normalize(), "f")
                k += 1
            else:
                number = digits
        else:
            spelled = _spelled_number(tokens, k)
            if spelled is None:
                k += 1
                continue
            value, k = spelled
            number = str(value)
        if not number.endswith("%") and k < len(tokens) and tokens[k] in ("percent", "%"):
            number += "%"
            k += 1
        found.add(number)
    return found


def brand_terms(text: str) -> set[str]:
    """Return the acronyms and brand-like words: two or more capital letters.

    "AEO", "ChatGPT" and "HubSpot" count; "Google" or a word in a Title Case heading do
    not, because a capital first letter alone cannot tell a name from a heading.

    Args:
        text: The hook or the title.

    Returns:
        The words found, as written.

    Example:
        >>> sorted(brand_terms("Why ChatGPT Ignores Your AEO Work"))
        ['AEO', 'ChatGPT']
    """
    return {word for word in _LETTERS.findall(text) if sum(c.isupper() for c in word) >= 2}


def _letter_words(text: str) -> set[str]:
    """The runs of letters of a text, in lower case: "ChatGPT's" gives "chatgpt" and "s".

    `brand_terms` splits words the same way, so a term is compared with what was said
    under the same rule.
    """
    return {word.lower() for word in _LETTERS.findall(text)}


def bare_word(text: str) -> str:
    """A word without punctuation, in lower case, to compare spellings."""
    return re.sub(r"[^\w%]", "", text).lower()


def edit_distance(a: str, b: str) -> int:
    """Return the letters to add, remove or change to turn `a` into `b` (Levenshtein distance).

    Used to tell a spelling fix from a change of word: `check_decision` allows a caption
    fix only if this distance is at most `caption_fix_max_edits` (2), or half the word's
    letters for a glossary term (docs/03 §4.2).

    Args:
        a: The text as heard, usually already stripped by `bare_word`.
        b: The text it would become.

    Returns:
        The number of single-letter edits, 0 if the texts are equal.

    Example:
        "AIO" -> "AEO" changes one letter.

        >>> edit_distance("aio", "aeo")
        1
        >>> edit_distance("pau", "paul")
        1
    """
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i]
        for j, char_b in enumerate(b, start=1):
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b))
            )
        previous = current
    return previous[-1]


def _clip_seconds(timeline: Timeline, word: Word) -> float | None:
    """Where a word starts in the clip, in seconds, or `None` if it was cut."""
    clip_ms = timeline.to_clip_ms(word.start_ms)
    return None if clip_ms is None else clip_ms / 1000


def _removed_words(decision: EditDecision) -> frozenset[int]:
    """Positions of every word inside Claude's `extra_cuts`."""
    return frozenset(
        k for cut in decision.extra_cuts for k in range(cut.from_word, cut.to_word + 1)
    )


def removed_words(
    decision: EditDecision, words: list[Word], sound: SoundMap | None = None
) -> frozenset[int]:
    """Return the words Claude's `extra_cuts` remove, keeping the voiced copy of a repeat.

    A false start often repeats the word at the edge of the cut ("Second, | second, use
    the exact word- …"). When the word just before an extra cut is the same word as the
    first one cut (or the word just after it, the same as the last one cut), the copy
    with more sound stays: the transcript can put the spoken word on the copy Claude
    cut. On test clip C, AssemblyAI wrote "Second," twice and put the first, the one
    Claude kept, on near-silence (-48 to -55 dB over a -56 dB room), so the clip said
    only "Se" (T2.7, decided by Alex on 1 dec 2026). Without `sound` nothing is swapped.

    Args:
        decision: Claude's edit decisions.
        words: The transcript words, indexed by position.
        sound: Where the original's audio has sound, or None.

    Returns:
        The positions of the removed words.
    """
    removed = set(_removed_words(decision))
    if sound is None:
        return frozenset(removed)

    def heard(k: int) -> float:
        return sound.share(words[k].start_ms, words[k].end_ms)

    for cut in decision.extra_cuts:
        for kept, cut_word in ((cut.from_word - 1, cut.from_word), (cut.to_word + 1, cut.to_word)):
            if (
                0 <= kept < len(words)
                and kept not in removed
                and bare_word(words[kept].text) == bare_word(words[cut_word].text)
                and heard(cut_word) > heard(kept)
            ):
                removed.discard(cut_word)
                removed.add(kept)
    return frozenset(removed)


def decision_timeline(
    decision: EditDecision,
    words: list[Word],
    spec: ClipDecideSpec,
    sound: SoundMap | None = None,
) -> Timeline:
    """Build the clip's timeline from Claude's decisions (docs/03 §5.1).

    Segments play in Claude's order; fillers, `extra_cuts` and pauses longer than
    `pause_max_ms` go, except those in `keep_pauses`; J cuts join every cut.

    Args:
        decision: Claude's edit decisions.
        words: The transcript words, indexed by position.
        spec: The clip rules (pause limit, J cut).
        sound: Where the original's audio has sound, so each cut edge follows the real
            voice (`segment_to_padded_cut`). None uses the transcript times alone, as
            `check_decision` does: Claude's step has no sound map yet.

    Returns:
        The audio and image cuts of the clip.

    Raises:
        ValueError: If a segment ends past the last word or every word of a segment
            is removed (see `build_timeline_from_segments`).
    """
    return build_timeline_from_segments(
        words=words,
        segments=[Segment(from_word=s.from_word, to_word=s.to_word) for s in decision.segments],
        also_remove=removed_words(decision, words, sound),
        pause_max_ms=spec.pause_max_ms,
        j_cut_frames=spec.j_cut_frames,
        keep_pauses_after=tuple(pause.after_word for pause in decision.keep_pauses),
        sound=sound,
    )


def decision_words(
    decision: EditDecision, words: list[Word], sound: SoundMap | None = None
) -> list[Word]:
    """Return the words of Claude's segments in play order, without its `extra_cuts`.

    Segments come in the order the clip plays them, so a cold open's hook comes first.
    Fillers stay: the captions drop them (`words_in_clip`).

    Args:
        decision: Claude's edit decisions.
        words: The transcript words, indexed by position.
        sound: Where the original's audio has sound, so a repeated word keeps its voiced
            copy (`removed_words`); the same one `decision_timeline` gets.

    Returns:
        The words, in the order the clip plays them.
    """
    removed = removed_words(decision, words, sound)
    return [
        words[k]
        for segment in decision.segments
        for k in range(segment.from_word, segment.to_word + 1)
        if k not in removed
    ]


def emphasis_words(decision: EditDecision, kind: Literal["zoom", "caption_keyword"]) -> list[int]:
    """Return the word indices of Claude's emphasis of one kind, in the order Claude gave.

    Args:
        decision: Claude's edit decisions.
        kind: `zoom` for the camera path, `caption_keyword` for the captions.

    Returns:
        The word indices.
    """
    return [emphasis.word for emphasis in decision.emphasis if emphasis.kind == kind]


def _check_segments(decision: EditDecision, window: Segment, spec: ClipDecideSpec) -> list[str]:
    """Ranges, overlaps and the order of hook and body segments."""
    errors: list[str] = []
    segments = decision.segments
    if not segments:
        return ["`segments` is empty: a clip needs at least one segment."]
    for n, segment in enumerate(segments):
        if segment.to_word < segment.from_word:
            errors.append(
                f"Segment {n} ends (word {segment.to_word}) before it starts "
                f"(word {segment.from_word})."
            )
        if segment.from_word < window.from_word or segment.to_word > window.to_word:
            errors.append(
                f"Segment {n} (words {segment.from_word}–{segment.to_word}) goes outside "
                f"the usable words {window.from_word}–{window.to_word}."
            )
    ordered = sorted(range(len(segments)), key=lambda n: segments[n].from_word)
    for a, b in zip(ordered, ordered[1:], strict=False):
        if segments[b].from_word <= segments[a].to_word:
            errors.append(f"Segments {a} and {b} overlap; a word can play only once.")
    hooks = [n for n, segment in enumerate(segments) if segment.role == "hook"]
    if hooks and not spec.allow_cold_open:
        errors.append("This client does not allow a cold open: every segment must be 'body'.")
    elif len(hooks) > 1:
        errors.append(f"There are {len(hooks)} 'hook' segments; at most one is allowed.")
    elif hooks and hooks[0] != 0:
        errors.append("The 'hook' segment must be the first segment.")
    bodies = [segment.from_word for segment in segments if segment.role == "body"]
    if bodies != sorted(bodies):
        errors.append("The 'body' segments must keep the spoken order (increasing word indices).")
    return errors


def check_decision(
    decision: EditDecision, words: list[Word], moment: Segment, spec: ClipDecideSpec
) -> list[str]:
    """Return every rule of docs/03 §4.2 the decision breaks, as sentences for Claude.

    Checks, in order: segments (inside the moment plus its margin, no overlap, at most
    one hook and first, bodies in spoken order); extra cuts and kept pauses inside a
    segment; the duration of the timeline they make (`min_seconds`-`max_seconds`);
    `story.hook_word` starting within `hook_max_seconds`; story and emphasis words that
    stay in the clip; zooms at least `zoom_min_gap_ms` apart; the hook's length and
    keywords; no figure or brand term in the hook or title that is not in the moment's
    words; caption fixes that only change spelling; and an approved call to action.

    Args:
        decision: Claude's answer, already valid against the `EditDecision` schema.
        words: The transcript words, indexed by position.
        moment: The moment Claude was given.
        spec: The clip rules.

    Returns:
        The broken rules; empty if the decision is valid.

    Raises:
        ValueError: If the moment ends past the last word.
    """
    window = moment_window(words, moment, spec.moment_margin_ms)
    text_errors = _check_text(decision, words, window, spec)
    errors = _check_segments(decision, window, spec)
    if errors:
        return errors + text_errors

    def inside(word: int) -> bool:
        return any(s.from_word <= word <= s.to_word for s in decision.segments)

    for cut in decision.extra_cuts:
        if cut.to_word < cut.from_word or not any(
            s.from_word <= cut.from_word and cut.to_word <= s.to_word for s in decision.segments
        ):
            errors.append(f"Extra cut {cut.from_word}–{cut.to_word} must lie inside one segment.")
    for pause in decision.keep_pauses:
        if not spec.keep_emphasis_pauses:
            errors.append("This client does not keep pauses: leave `keep_pauses` empty.")
            break
        if not any(s.from_word <= pause.after_word < s.to_word for s in decision.segments):
            errors.append(
                f"Kept pause after word {pause.after_word} must be between two words of "
                "the same segment."
            )
    if errors:
        return errors + text_errors

    removed = _removed_words(decision)
    try:
        timeline = decision_timeline(decision, words, spec)
    except ValueError as error:
        return [f"The segments do not make a playable clip: {error}.", *text_errors]

    seconds = timeline.duration_ms / 1000
    if not spec.min_seconds <= seconds <= spec.max_seconds:
        errors.append(
            f"The clip lasts {seconds:.1f} s; it must last between {spec.min_seconds} and "
            f"{spec.max_seconds} s."
        )

    def kept(word: int) -> bool:
        return inside(word) and word not in removed and not words[word].is_disfluency

    story = decision.story
    for name, word in (
        ("hook_word", story.hook_word),
        ("tension_word", story.tension_word),
        ("answer_word", story.answer_word),
        ("cta_word", story.cta_word),
    ):
        if word is not None and not kept(word):
            errors.append(f"`story.{name}` {word} is not a word that stays in the clip.")
    if kept(story.hook_word):
        hook_at = _clip_seconds(timeline, words[story.hook_word])
        if hook_at is not None and hook_at > spec.hook_max_seconds:
            errors.append(
                f"`story.hook_word` {story.hook_word} starts at {hook_at:.1f} s in the clip; "
                f"the opening line must start within the first {spec.hook_max_seconds:g} s."
            )

    zoom_times: list[tuple[float, int]] = []
    for emphasis in decision.emphasis:
        if not kept(emphasis.word):
            errors.append(f"Emphasis word {emphasis.word} is not a word that stays in the clip.")
            continue
        at = _clip_seconds(timeline, words[emphasis.word])
        if emphasis.kind == "zoom" and at is not None:
            zoom_times.append((at, emphasis.word))
    zoom_times.sort()
    for (at_a, word_a), (at_b, word_b) in zip(zoom_times, zoom_times[1:], strict=False):
        if (at_b - at_a) * 1000 < spec.zoom_min_gap_ms:
            errors.append(
                f"Zooms on words {word_a} and {word_b} start {at_b - at_a:.1f} s apart; "
                f"they must be at least {spec.zoom_min_gap_ms / 1000:g} s apart."
            )

    glossary = {bare_word(term) for term in spec.glossary}
    for fix in decision.caption_fixes:
        if not kept(fix.word):
            errors.append(f"Caption fix on word {fix.word}, which does not stay in the clip.")
            continue
        heard = bare_word(words[fix.word].text)
        distance = edit_distance(heard, bare_word(fix.text))
        small = distance <= spec.caption_fix_max_edits
        glossary_spelling = bare_word(fix.text) in glossary and distance * 2 <= len(heard)
        if not (small or glossary_spelling):
            errors.append(
                f"Caption fix {words[fix.word].text!r} -> {fix.text!r} changes {distance} "
                f"letters; only {spec.caption_fix_max_edits}, or half the word's letters for "
                "a glossary term, are allowed."
            )
    return errors + text_errors


def _check_text(
    decision: EditDecision, words: list[Word], window: Segment, spec: ClipDecideSpec
) -> list[str]:
    """Rules on the written fields, which do not depend on the timeline.

    The hook's length and keywords, no figure or brand term in the hook or the title
    that is not said in the window, and an approved call to action. Words are split
    with the same `_letter_words` on both sides of each comparison.
    """
    errors: list[str] = []
    hook_words = decision.hook.text.split()
    if len(hook_words) > spec.hook_max_words:
        errors.append(
            f"`hook.text` has {len(hook_words)} words; at most {spec.hook_max_words} are allowed."
        )
    in_hook = _letter_words(decision.hook.text) | {bare_word(word) for word in hook_words}
    for keyword in decision.hook.keywords:
        if not all(bare_word(part) in in_hook for part in keyword.split()):
            errors.append(f"Hook keyword {keyword!r} is not in `hook.text`.")

    window_text = " ".join(words[k].text for k in range(window.from_word, window.to_word + 1))
    said_figures = figures(window_text)
    said_words = _letter_words(window_text + " " + " ".join(spec.glossary))
    for field, text in (("hook.text", decision.hook.text), ("title", decision.title)):
        for figure in sorted(figures(text) - said_figures):
            errors.append(f"`{field}` has the figure {figure!r}, which is not said in the moment.")
        for term in sorted(brand_terms(text)):
            if term.lower() not in said_words:
                errors.append(f"`{field}` names {term!r}, which is not said in the moment.")

    if decision.end_cta_text is not None and decision.end_cta_text not in spec.approved_ctas:
        allowed = ", ".join(repr(cta) for cta in spec.approved_ctas) or "none (use null)"
        errors.append(f"`end_cta_text` must be copied from the approved list: {allowed}.")
    return errors
