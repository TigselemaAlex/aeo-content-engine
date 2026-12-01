import json
from pathlib import Path
from typing import Any

import pytest

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.timeline import Segment
from content_engine.piece_types.clip.steps.decide import DecisionRejected, decide_clip
from content_engine.ports.llm import Effort, LlmReply, LlmUsage, ModelRole
from content_engine.shared.errors import PermanentError
from content_engine.shared.prompt import PromptTemplate
from tests.unit.clip_decision_data import WORDS, decision

PROMPTS = Path(__file__).parents[2] / "prompts"
TEMPLATE = PromptTemplate.parse((PROMPTS / "clip_decide.md.j2").read_text(encoding="utf8"))
SPEC = ClipDecideSpec(client_name="Demo", approved_ctas=["Full video in the comments"])
MOMENT = Segment(from_word=0, to_word=99)


class FakeLlm:
    """Answers with recorded texts, in order, and keeps every prompt it got."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = answers
        self.prompts: list[str] = []
        self.calls: list[dict[str, Any]] = []

    def generate_json(
        self,
        *,
        model_role: ModelRole,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        max_tokens: int,
        effort: Effort,
    ) -> LlmReply:
        self.prompts.append(prompt)
        self.calls.append({"model_role": model_role, "max_tokens": max_tokens, "effort": effort})
        usage = LlmUsage(model="fake", input_tokens=100, output_tokens=50)
        return LlmReply(text=self.answers[len(self.prompts) - 1], usage=usage)


def run(answers: list[str]) -> tuple[FakeLlm, Any]:
    llm = FakeLlm(answers)
    result = decide_clip(llm, TEMPLATE, "system", WORDS, MOMENT, SPEC)
    return llm, result


def test_valid_first_answer_needs_one_call() -> None:
    llm, result = run([decision().model_dump_json()])
    assert result.attempts == 1
    assert result.first_errors == []
    assert result.prompt_ref == "clip_decide@1"
    assert llm.calls == [{"model_role": "generate", "max_tokens": 16000, "effort": "high"}]
    assert "<errors>" not in llm.prompts[0]


def test_broken_rule_is_sent_back_once_with_the_errors() -> None:
    bad = decision(end_cta_text="Subscribe now").model_dump_json()
    llm, result = run([bad, decision().model_dump_json()])
    assert result.attempts == 2
    assert result.first_errors == [
        "`end_cta_text` must be copied from the approved list: 'Full video in the comments'."
    ]
    assert len(result.usage) == 2
    repair_prompt = llm.prompts[1]
    assert bad in repair_prompt
    assert "- `end_cta_text` must be copied from the approved list" in repair_prompt


def test_answer_with_the_wrong_shape_is_repaired() -> None:
    broken = json.loads(decision().model_dump_json())
    del broken["story"]
    llm, result = run([json.dumps(broken), decision().model_dump_json()])
    assert result.attempts == 2
    assert result.first_errors == ["`story`: Field required"]
    assert "`story`: Field required" in llm.prompts[1]


def test_second_failure_is_permanent_and_keeps_the_usage() -> None:
    bad = decision(end_cta_text="Subscribe now").model_dump_json()
    with pytest.raises(DecisionRejected, match="still breaks the rules after the repair") as raised:
        run([bad, bad])
    assert isinstance(raised.value, PermanentError)
    assert len(raised.value.usage) == 2
    assert raised.value.errors == [
        "`end_cta_text` must be copied from the approved list: 'Full video in the comments'."
    ]


def test_moment_past_the_transcript_fails_before_calling_claude() -> None:
    llm = FakeLlm([])
    with pytest.raises(PermanentError, match="ends past the last word"):
        decide_clip(llm, TEMPLATE, "system", WORDS, Segment(from_word=90, to_word=100), SPEC)
    assert llm.prompts == []


def test_prompt_with_another_schema_is_rejected() -> None:
    header = TEMPLATE.header.model_copy(update={"output_schema": "PostOutput"})
    template = TEMPLATE.model_copy(update={"header": header})
    llm = FakeLlm([])
    with pytest.raises(PermanentError, match="answers with PostOutput, not EditDecision"):
        decide_clip(llm, template, "system", WORDS, MOMENT, SPEC)
    assert llm.prompts == []


def test_prompt_shows_the_moment_and_the_limits() -> None:
    llm, _ = run([decision().model_dump_json()])
    prompt = llm.prompts[0]
    assert "Moment chosen for this clip: words 0–99." in prompt
    assert "between 30 and 60 s" in prompt
    # Words 0-5: 0 to 5 x 500 + 300 = 2800 ms, plus the 120 ms margin after: 2.9 s.
    assert "w0–w5 · 2.9 s · [0]Here [1]is [2]what [3]most [4]brands [5]miss." in prompt
    assert '"Full video in the comments"' in prompt


def test_prompt_file_needs_a_header() -> None:
    with pytest.raises(ValueError, match="must start with a '---' header"):
        PromptTemplate.parse("Hello")
    with pytest.raises(ValueError, match="not closed"):
        PromptTemplate.parse("---\nid: x\n")
