"""Prompt files: a YAML version header plus a Jinja2 body (docs/05 §6).

Every file in `worker/prompts/` starts with a header between `---` lines that names
the prompt, its version and how to call Claude. Pure code: the caller reads the file
and passes its text, so this module never touches the disk.
"""

from typing import Any, Literal, Self

import yaml
from jinja2 import Environment, StrictUndefined
from pydantic import BaseModel, ConfigDict, Field

_JINJA = Environment(
    undefined=StrictUndefined,
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)
"""Shared Jinja2 environment: a missing variable is an error, never an empty string."""

ModelRole = Literal["generate", "validate"]
"""Which model a prompt uses: `generate` (Sonnet) or `validate` (Haiku), docs/00 "IA de texto"."""

Effort = Literal["low", "medium", "high", "xhigh", "max"]
"""How hard the model thinks before answering (`output_config.effort`)."""


class PromptHeader(BaseModel):
    """The version header of a prompt file (docs/05 §6).

    Attributes:
        id: Name of the prompt, the file name without `.md.j2`.
        version: Raised on every change, so each piece records which prompt made it.
        model_role: `generate` (Sonnet) or `validate` (Haiku); the model id comes from
            the settings.
        max_tokens: Ceiling of the answer, thinking included.
        effort: How hard Claude thinks (`output_config.effort`).
        output_schema: Name of the Pydantic model the answer must follow.
    """

    id: str
    version: int = Field(ge=1)
    model_role: ModelRole
    max_tokens: int = Field(ge=1)
    effort: Effort
    output_schema: str

    model_config = ConfigDict(frozen=True, extra="forbid")


class PromptTemplate(BaseModel):
    """A parsed prompt file: its header and its Jinja2 body.

    Attributes:
        header: The version header.
        body: The Jinja2 text after the header.
    """

    header: PromptHeader
    body: str

    model_config = ConfigDict(frozen=True)

    @classmethod
    def parse(cls, text: str) -> Self:
        r"""Split a prompt file into its header and body.

        Args:
            text: Whole content of the file.

        Returns:
            The parsed template.

        Raises:
            ValueError: If the text does not start with a `---` header closed by
                another `---` line.
            pydantic.ValidationError: If a header field is missing or wrong.

        Example:
            >>> template = PromptTemplate.parse(
            ...     "---\nid: demo\nversion: 2\nmodel_role: generate\nmax_tokens: 100\n"
            ...     "effort: low\noutput_schema: Demo\n---\nHello {{ name }}.\n"
            ... )
            >>> template.header.version
            2
            >>> template.render(name="Pau")
            'Hello Pau.\n'
        """
        lines = text.replace("\r\n", "\n").split("\n")
        if not lines or lines[0].strip() != "---":
            raise ValueError("a prompt file must start with a '---' header")
        try:
            end = next(k for k in range(1, len(lines)) if lines[k].strip() == "---")
        except StopIteration:
            raise ValueError("the prompt header is not closed by a '---' line") from None
        header: Any = yaml.safe_load("\n".join(lines[1:end]))
        return cls(header=PromptHeader.model_validate(header), body="\n".join(lines[end + 1 :]))

    def render(self, **variables: object) -> str:
        """Fill the body with the given variables.

        Args:
            **variables: Values the body refers to.

        Returns:
            The text sent to Claude.

        Raises:
            jinja2.UndefinedError: If the body uses a variable that was not given.
        """
        return _JINJA.from_string(self.body).render(**variables)
