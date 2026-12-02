from content_engine.piece_types.clip.domain.captions_ass import read_ass_style
from content_engine.piece_types.clip.domain.hook_ass import (
    HOOK_STYLE_NAME,
    HookStyle,
    hook_ass,
    hook_end_frame,
    hook_line_text,
    hook_lines,
)

STYLE = HookStyle()
WHITE = "&HFFFFFF&"
ORANGE = "&H2A7BFF&"


def test_hook_lines_take_the_fewest_lines_and_the_shortest_longest_line() -> None:
    assert hook_lines("Great SEO, yet under 10% of ChatGPT answers", 26) == [
        "Great SEO, yet under",
        "10% of ChatGPT answers",
    ]
    assert hook_lines("ChatGPT gives one answer, not 10 blue links", 26) == [
        "ChatGPT gives one",
        "answer, not 10 blue links",
    ]
    assert hook_lines("3 things AI tools need to trust you", 26) == [
        "3 things AI tools",
        "need to trust you",
    ]


def test_a_short_hook_is_one_line_and_a_long_word_goes_alone() -> None:
    assert hook_lines("Stop guessing", 26) == ["Stop guessing"]
    assert hook_lines("Supercalifragilistic word", 10) == ["Supercalifragilistic", "word"]
    assert hook_lines("", 26) == []


def test_keywords_are_colored_and_their_punctuation_is_not() -> None:
    text = hook_line_text("answer, not 10 blue links", ["one", "answer"], STYLE)

    assert text == f"{{\\1c{ORANGE}}}answer{{\\1c{WHITE}}}, not 10 blue links"


def test_a_keyword_of_two_words_colors_both() -> None:
    text = hook_line_text("3 things AI tools", ["AI tools"], STYLE)

    assert text == (
        f"3 things {{\\1c{ORANGE}}}AI{{\\1c{WHITE}}} {{\\1c{ORANGE}}}tools{{\\1c{WHITE}}}"
    )


def test_hook_end_frame_is_the_hook_seconds_but_never_past_the_clip() -> None:
    assert hook_end_frame(3.0, 1449) == 90
    assert hook_end_frame(3.0, 60) == 60


def test_hook_file_has_one_event_from_frame_zero_at_the_top_of_the_safe_zone() -> None:
    ass = hook_ass("Great SEO, yet under 10% of ChatGPT answers", ["ChatGPT"], STYLE, 90)

    dialogues = [row for row in ass.splitlines() if row.startswith("Dialogue:")]
    assert len(dialogues) == 1
    assert dialogues[0].startswith("Dialogue: 0,0:00:00.00,0:00:02.98,Hook,hook,")
    # Box top 160 + padding 16 + the 1 px libass draws above: the text starts at 177.
    assert "{\\an8\\pos(540,177)}Great SEO, yet under\\N10% of " in dialogues[0]


def test_hook_style_reads_back_from_the_file() -> None:
    style = read_ass_style(hook_ass("Hook", [], STYLE, 90), HOOK_STYLE_NAME)

    assert (style.font_name, style.size_px, style.bold) == ("Figtree", 60, True)
    assert (style.text_color, style.box_color, style.box_padding_px) == ("#FFFFFF", "#000000", 16)
