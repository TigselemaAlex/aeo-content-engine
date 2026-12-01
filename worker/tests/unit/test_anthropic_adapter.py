from types import SimpleNamespace
from typing import Any, cast

import anthropic
import httpx2 as httpx
import pytest

from content_engine.adapters.llm.anthropic import AnthropicJsonLlm
from content_engine.shared.errors import PermanentError, RetryableError

REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


class FakeMessages:
    """Stands in for `client.beta.messages`: records the call, answers or raises."""

    def __init__(self, outcome: Any) -> None:
        self.outcome = outcome
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def make_llm(outcome: Any) -> tuple[AnthropicJsonLlm, FakeMessages]:
    messages = FakeMessages(outcome)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    llm = AnthropicJsonLlm(
        api_key="unused",
        model_generate="model-generate",
        model_validate="model-validate",
        client=cast(anthropic.Anthropic, client),
    )
    return llm, messages


def call(llm: AnthropicJsonLlm) -> Any:
    schema = {"type": "object", "properties": {"n": {"type": "integer", "minimum": 0}}}
    return llm.generate_json(
        model_role="generate",
        system="sys",
        prompt="hi",
        schema=schema,
        max_tokens=100,
        effort="high",
    )


def response(stop_reason: str = "end_turn", text: str | None = '{"n": 1}') -> Any:
    content = [SimpleNamespace(type="thinking")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    usage = SimpleNamespace(
        input_tokens=10,
        output_tokens=5,
        cache_read_input_tokens=None,
        cache_creation_input_tokens=3,
    )
    return SimpleNamespace(stop_reason=stop_reason, content=content, model="m", usage=usage)


def test_answer_text_and_usage() -> None:
    llm, messages = make_llm(response())
    reply = call(llm)
    assert reply.text == '{"n": 1}'
    assert reply.usage.model_dump() == {
        "model": "m",
        "input_tokens": 10,
        "output_tokens": 5,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 3,
    }
    sent = messages.kwargs
    assert sent["model"] == "model-generate"
    assert sent["fallbacks"] == "default"
    assert sent["betas"] == ["server-side-fallback-2026-07-01"]
    assert sent["output_config"]["effort"] == "high"
    # The API does not accept `minimum`: transform_schema moves it into the description.
    number = sent["output_config"]["format"]["schema"]["properties"]["n"]
    assert "minimum" not in number


def test_after_a_fallback_only_the_substitute_answer_counts() -> None:
    answer = response()
    answer.content = [
        SimpleNamespace(type="text", text='{"n": "declined half"}'),
        SimpleNamespace(type="fallback"),
        SimpleNamespace(type="text", text='{"n": 2}'),
    ]
    llm, _ = make_llm(answer)
    assert call(llm).text == '{"n": 2}'


def test_rate_limit_is_retryable_with_the_wait() -> None:
    error = anthropic.RateLimitError(
        "slow down",
        response=httpx.Response(429, headers={"retry-after": "12"}, request=REQUEST),
        body=None,
    )
    llm, _ = make_llm(error)
    with pytest.raises(RetryableError) as raised:
        call(llm)
    assert raised.value.retry_after_s == 12.0


def test_server_and_network_errors_are_retryable() -> None:
    overloaded = anthropic.InternalServerError(
        "overloaded", response=httpx.Response(529, request=REQUEST), body=None
    )
    for error in (overloaded, anthropic.APIConnectionError(request=REQUEST)):
        llm, _ = make_llm(error)
        with pytest.raises(RetryableError):
            call(llm)


def test_bad_key_is_permanent() -> None:
    error = anthropic.AuthenticationError(
        "invalid key", response=httpx.Response(401, request=REQUEST), body=None
    )
    llm, _ = make_llm(error)
    with pytest.raises(PermanentError, match="rejected the request"):
        call(llm)


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (response(stop_reason="refusal"), "declined"),
        (response(stop_reason="max_tokens"), "cut at max_tokens=100"),
        (response(stop_reason="model_context_window_exceeded"), "context window"),
        (response(text=None), "no text"),
    ],
)
def test_unusable_answers_are_permanent(answer: Any, message: str) -> None:
    llm, _ = make_llm(answer)
    with pytest.raises(PermanentError, match=message):
        call(llm)
