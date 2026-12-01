"""`JsonLlm` on the Claude API, with structured outputs (docs/05 §1, "Salida").

The only module that imports `anthropic`. The schema goes in `output_config.format`,
so the API guarantees JSON that follows it; `anthropic.transform_schema` first removes
the limits the API does not accept (`minimum`, `maxLength`...), which the caller still
checks with Pydantic. The request asks for the server-side fallback: if the model
declines for policy reasons, the API runs the same request on its default substitute.
"""

from typing import Any

import anthropic

from content_engine.ports.llm import Effort, LlmReply, LlmUsage, ModelRole
from content_engine.shared.errors import PermanentError, RetryableError

_FALLBACK_BETA = "server-side-fallback-2026-07-01"
"""Beta flag that enables `fallbacks` on the Messages API."""

REQUEST_TIMEOUT_S = 120.0
"""Longest wait for one call, instead of the SDK's 10 minutes. A clip_decide call took
19-30 s in T2.6; `clip.decide` may make two (docs/04 §4.1 gives the step 3 min)."""


def _retry_after_s(error: anthropic.APIStatusError) -> float | None:
    """Seconds the API asked to wait (`retry-after` header), or `None`."""
    value = error.response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


class AnthropicJsonLlm:
    """Calls Claude and returns its JSON answer as an `LlmReply`.

    Args:
        api_key: Claude API key (`ANTHROPIC_API_KEY`).
        model_generate: Model id for `generate` (`CLAUDE_MODEL_GENERATE`).
        model_validate: Model id for `validate` (`CLAUDE_MODEL_VALIDATE`).
        client: An already built client, for tests; built from `api_key` if `None`.
    """

    def __init__(
        self,
        api_key: str,
        model_generate: str,
        model_validate: str,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        """Keep the models and build the client."""
        self._client = (
            client
            if client is not None
            else anthropic.Anthropic(api_key=api_key, timeout=REQUEST_TIMEOUT_S)
        )
        self._models: dict[ModelRole, str] = {
            "generate": model_generate,
            "validate": model_validate,
        }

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
        """Send one prompt with the schema as the output format; see `JsonLlm`.

        The SDK already retries twice on connection errors, 408, 409, 429 and 5xx;
        what still fails after that is raised as `RetryableError`.

        Raises:
            RetryableError: On a timeout, network error, rate limit or server error.
            PermanentError: On any other rejected request, a refusal, an answer cut at
                `max_tokens` or an answer with no text.
        """
        try:
            response = self._client.beta.messages.create(
                model=self._models[model_role],
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={
                    "effort": effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(schema),
                    },
                },
                betas=[_FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.RateLimitError as error:
            raise RetryableError(f"Claude rate limit: {error}", _retry_after_s(error)) from error
        except (anthropic.InternalServerError, anthropic.APIConnectionError) as error:
            raise RetryableError(f"Claude unavailable: {error}") from error
        except anthropic.APIStatusError as error:
            raise PermanentError(f"Claude rejected the request: {error}") from error

        if response.stop_reason == "refusal":
            raise PermanentError("Claude declined to answer (refusal)")
        if response.stop_reason == "max_tokens":
            raise PermanentError(f"Claude's answer was cut at max_tokens={max_tokens}")
        if response.stop_reason == "model_context_window_exceeded":
            raise PermanentError("The prompt does not fit in the model's context window")
        # After a fallback the content is: what the declining model wrote, a `fallback`
        # block, then the substitute's answer. Only the last part is the answer.
        last_fallback = max(
            (k for k, block in enumerate(response.content) if block.type == "fallback"),
            default=-1,
        )
        texts = [
            block.text for block in response.content[last_fallback + 1 :] if block.type == "text"
        ]
        if not texts:
            raise PermanentError("Claude's answer has no text")

        usage = response.usage
        return LlmReply(
            text=texts[0],
            usage=LlmUsage(
                model=response.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_input_tokens=usage.cache_read_input_tokens or 0,
                cache_creation_input_tokens=usage.cache_creation_input_tokens or 0,
            ),
        )
