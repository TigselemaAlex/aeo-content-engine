"""Port to the text AI: send a prompt, get JSON that follows a schema back (docs/05 §1).

The steps only see these types, never the provider's response (CLAUDE.md, "Límites").
"""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

ModelRole = Literal["generate", "validate"]
"""Which model a prompt uses: `generate` (Sonnet) or `validate` (Haiku), docs/00 "IA de texto"."""

Effort = Literal["low", "medium", "high", "xhigh", "max"]
"""How hard the model thinks before answering."""


class LlmUsage(BaseModel):
    """Tokens one call used, to record its cost (docs/04 §8).

    Attributes:
        model: Model that answered.
        input_tokens: Input tokens billed at the full price.
        output_tokens: Output tokens, thinking included.
        cache_read_input_tokens: Input tokens read from the prompt cache.
        cache_creation_input_tokens: Input tokens written to the prompt cache.
    """

    model: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    cache_read_input_tokens: int = Field(default=0, ge=0)
    cache_creation_input_tokens: int = Field(default=0, ge=0)

    model_config = ConfigDict(frozen=True)


class LlmReply(BaseModel):
    """The JSON text the model answered and what it cost.

    Attributes:
        text: The answer, JSON that follows the requested schema.
        usage: Tokens used.
    """

    text: str
    usage: LlmUsage

    model_config = ConfigDict(frozen=True)


class JsonLlm(Protocol):
    """A text AI that answers with JSON constrained to a schema."""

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
        """Send one prompt and return the JSON answer.

        Args:
            model_role: Which model to use.
            system: The system prompt (role and global rules).
            prompt: The user message.
            schema: JSON schema of the answer, from `Model.model_json_schema()`.
            max_tokens: Ceiling of the answer, thinking included.
            effort: How hard the model thinks.

        Returns:
            The answer text and its usage.

        Raises:
            RetryableError: On a timeout, network error, rate limit or server error.
            PermanentError: On a rejected request, a refusal or an answer cut short.
        """
        ...
