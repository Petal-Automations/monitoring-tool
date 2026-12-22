import json

import anthropic
from anthropic import DefaultAsyncHttpxClient
from anthropic.types.beta import BetaMessage, BetaUsage
from pydantic import BaseModel, ValidationError

from app.ai.provider import Answer, ProviderError, Tokens
from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)

SECONDS = 120
MAX_TOKENS = 16_000
FALLBACK = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    def __init__(self, settings: Settings, http_client: DefaultAsyncHttpxClient | None = None):
        key = settings.ai_api_key
        self._model = settings.ai_model
        self._client = anthropic.AsyncAnthropic(
            api_key=key.get_secret_value() if key else None,
            base_url=settings.ai_base_url,
            timeout=SECONDS,
            max_retries=2,
            http_client=http_client,
        )

    async def ask[T: BaseModel](self, instructions: str, data: str, output: type[T]) -> Answer[T]:
        spent = Tokens()
        # Output that does not match the schema can be right the second time.
        for last_try in (False, True):
            message = await self._send(instructions, data, output)
            spent += _tokens(message.usage)
            if message.stop_reason == "end_turn":
                text = next((b.text for b in reversed(message.content) if b.type == "text"), "")
                try:
                    return Answer(output.model_validate_json(text), message.model, spent)
                except ValidationError as error:
                    # Without the text, because it is about employees.
                    log.warning("ai_output_invalid", errors=error.error_count())
            elif message.stop_reason != "schema_enforcement_failed":
                log.warning("ai_stopped", reason=message.stop_reason, request=message._request_id)
                code = "refused" if message.stop_reason == "refusal" else "bad_output"
                raise ProviderError(code, spent)
            if last_try:
                break
        raise ProviderError("bad_output", spent)

    async def _send(self, instructions: str, data: str, output: type[BaseModel]) -> BetaMessage:
        try:
            return await self._client.beta.messages.create(
                model=self._model,
                max_tokens=MAX_TOKENS,
                system=instructions,
                messages=[{"role": "user", "content": data}],
                output_config={
                    "effort": "medium",
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(output),
                    },
                },
                # If a safety check declines the request by mistake, a substitute model answers.
                betas=[FALLBACK],
                fallbacks="default",
            )
        except (
            anthropic.AuthenticationError,
            anthropic.PermissionDeniedError,
            anthropic.NotFoundError,
        ) as error:
            _log(error)
            raise ProviderError("provider_setup") from error
        except anthropic.RateLimitError as error:
            _log(error)
            raise ProviderError("provider_busy") from error
        except anthropic.APIStatusError as error:
            _log(error)
            code = "provider_busy" if error.status_code >= 500 else "provider_setup"
            raise ProviderError(code) from error
        except (anthropic.APIConnectionError, json.JSONDecodeError) as error:
            log.error("ai_unreachable", error=type(error).__name__)
            raise ProviderError("provider_busy") from error


def _log(error: anthropic.APIStatusError) -> None:
    log.error("ai_error", status=error.status_code, type=error.type, request=error.request_id)


def _tokens(usage: BetaUsage) -> Tokens:
    """Everything that was read and written, also by a model whose answer was not used."""
    parts = [*usage.iterations] if usage.iterations else [usage]
    return Tokens(
        sum(
            p.input_tokens + (p.cache_creation_input_tokens or 0) + (p.cache_read_input_tokens or 0)
            for p in parts
        ),
        sum(p.output_tokens for p in parts),
    )
