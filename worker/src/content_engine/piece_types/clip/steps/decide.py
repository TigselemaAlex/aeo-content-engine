"""`clip.decide`: Claude turns a moment into edit decisions, with one repair (docs/03 §4.3).

The orchestrator's `Step` wrapper arrives in Sprint 4; until then the `decide-clip`
command calls `decide_clip` directly with the Claude adapter.
"""

from pydantic import BaseModel, ConfigDict, ValidationError

from content_engine.piece_types.clip.domain.clip_spec import ClipDecideSpec
from content_engine.piece_types.clip.domain.decide_prompt import format_moment
from content_engine.piece_types.clip.domain.decision import EditDecision
from content_engine.piece_types.clip.domain.decision_rules import check_decision
from content_engine.piece_types.clip.domain.timeline import Segment
from content_engine.ports.llm import JsonLlm, LlmUsage
from content_engine.shared.errors import PermanentError
from content_engine.shared.prompt import PromptTemplate
from content_engine.shared.transcript import Word


class Repair(BaseModel):
    """What the repair prompt shows Claude: its previous answer and what was wrong.

    Attributes:
        previous_json: The answer that failed, as Claude wrote it.
        errors: The broken rules, one sentence each.
    """

    previous_json: str
    errors: list[str]

    model_config = ConfigDict(frozen=True)


class DecisionRejected(PermanentError):
    """The answer still broke a rule after the repair.

    Attributes:
        errors: The rules the second answer broke.
        usage: Tokens of both calls: they were spent although the step failed
            (docs/04 §8).
    """

    def __init__(self, errors: list[str], usage: list[LlmUsage]) -> None:
        """Keep the broken rules and the tokens spent."""
        super().__init__(
            "clip.decide: the answer still breaks the rules after the repair: " + " | ".join(errors)
        )
        self.errors = errors
        self.usage = usage


class DecideResult(BaseModel):
    """The valid decision and how it was reached.

    Attributes:
        decision: The edit decision, valid against the schema and the rules.
        prompt_ref: Prompt that made it, `id@version` (docs/05 §6), stored with the piece.
        attempts: 1, or 2 when the repair was needed.
        first_errors: What the first answer broke; empty if it was valid.
        usage: Tokens of each call, in order, to record their cost.
    """

    decision: EditDecision
    prompt_ref: str
    attempts: int
    first_errors: list[str]
    usage: list[LlmUsage]

    model_config = ConfigDict(frozen=True)


def _problems(
    text: str, words: list[Word], moment: Segment, spec: ClipDecideSpec
) -> tuple[EditDecision | None, list[str]]:
    """Validate an answer: its shape against the schema, then the product rules."""
    try:
        decision = EditDecision.model_validate_json(text)
    except ValidationError as error:
        return None, [
            f"`{'.'.join(str(part) for part in issue['loc'])}`: {issue['msg']}"
            for issue in error.errors()
        ]
    return decision, check_decision(decision, words, moment, spec)


def decide_clip(
    llm: JsonLlm,
    template: PromptTemplate,
    system: str,
    words: list[Word],
    moment: Segment,
    spec: ClipDecideSpec,
) -> DecideResult:
    """Ask Claude for the edit decisions of one moment; repair once if a rule breaks.

    Args:
        llm: The text AI port.
        template: The parsed `clip_decide` prompt.
        system: The shared system prompt (`prompts/_shared/system.md`).
        words: The transcript words, indexed by position.
        moment: The moment to edit.
        spec: The clip rules of the client.

    Returns:
        The valid decision, the prompt used, the attempts and the usage of each call.

    Raises:
        DecisionRejected: If the answer still breaks a rule after the repair; it
            carries the rules and the tokens of both calls.
        PermanentError: If the moment is outside the transcript or the prompt does
            not answer with `EditDecision`, before any call; also raised by `llm` for
            a rejected request.
        RetryableError: Raised by `llm` when Claude is unreachable or rate limited.
    """
    header = template.header
    if header.output_schema != EditDecision.__name__:
        raise PermanentError(
            f"clip.decide: prompt {header.id}@{header.version} answers with "
            f"{header.output_schema}, not {EditDecision.__name__}"
        )
    if moment.to_word >= len(words):
        raise PermanentError(
            f"clip.decide: moment {moment.from_word}–{moment.to_word} ends past the last "
            f"word of the transcript ({len(words) - 1})"
        )
    view = format_moment(words, moment, spec)
    usage: list[LlmUsage] = []
    first_errors: list[str] = []
    repair: Repair | None = None
    for attempt in (1, 2):
        reply = llm.generate_json(
            model_role=header.model_role,
            system=system,
            prompt=template.render(spec=spec, moment=moment, view=view, repair=repair),
            schema=EditDecision.model_json_schema(),
            max_tokens=header.max_tokens,
            effort=header.effort,
        )
        usage.append(reply.usage)
        decision, errors = _problems(reply.text, words, moment, spec)
        if decision is not None and not errors:
            return DecideResult(
                decision=decision,
                prompt_ref=f"{header.id}@{header.version}",
                attempts=attempt,
                first_errors=first_errors,
                usage=usage,
            )
        if attempt == 1:
            first_errors = errors
            repair = Repair(previous_json=reply.text, errors=errors)
        else:
            raise DecisionRejected(errors, usage)
    raise AssertionError("unreachable")  # pragma: no cover
