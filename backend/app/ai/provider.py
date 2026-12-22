"""The border to an AI provider. Everything else in WorkPulse knows only this file.

To add a provider, write a class like ``AnthropicProvider`` and name it in ``PROVIDERS``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.errors import ApiError


@dataclass(frozen=True)
class Tokens:
    input: int = 0
    output: int = 0

    def __add__(self, other: "Tokens") -> "Tokens":
        return Tokens(self.input + other.input, self.output + other.output)


@dataclass(frozen=True)
class Answer[T: BaseModel]:
    output: T
    # The model that answered, which can be a substitute.
    model: str
    tokens: Tokens


class ProviderError(Exception):
    """No usable answer. ``code`` is safe to show, and the tokens were billed all the same."""

    def __init__(self, code: str, tokens: Tokens | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.tokens = tokens or Tokens()


class Provider(Protocol):
    async def ask[T: BaseModel](self, instructions: str, data: str, output: type[T]) -> Answer[T]:
        """Send one request and return output that matches the schema, or raise ProviderError."""
        ...


def _anthropic(settings: Settings) -> Provider:
    # The library is large, so it is loaded only where it is needed.
    from app.ai.anthropic import AnthropicProvider

    return AnthropicProvider(settings)


@dataclass(frozen=True)
class Kind:
    title: str
    make: Callable[[Settings], Provider]


PROVIDERS = {"anthropic": Kind("Anthropic (Claude)", _anthropic)}


def configured() -> str | None:
    return get_settings().ai_provider


def get_provider() -> Provider:
    name = configured()
    if name is None:
        raise ApiError(503, "ai_unavailable", "No AI provider is set up on this server.")
    return PROVIDERS[name].make(get_settings())
