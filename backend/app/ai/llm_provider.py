"""LLM provider abstraction.

The rest of the AI package talks to `LLMProvider`, never to a specific SDK
directly — swapping providers means writing one new class here, nothing else
in app/ai/ or app/services/ai_service.py needs to change.
"""

import json
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

Stage = str  # 'extraction' | 'classification' | 'risk' | 'recommendation' | 'copilot_intent'

ResultT = TypeVar('ResultT', bound=BaseModel)


class LLMProviderError(Exception):
    """Base class for all LLM provider failures. Callers should catch this
    (or a subclass) rather than letting SDK-specific exceptions leak out."""


class LLMConfigError(LLMProviderError):
    """Provider is not configured at all (e.g. missing API key)."""


class LLMAuthError(LLMProviderError):
    """Provider rejected the credentials it was given."""


class LLMTimeoutError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMResponseError(LLMProviderError):
    """Provider responded, but the content was empty/unusable."""


class LLMProvider(Protocol):
    name: str
    model: str

    def complete_json(self, system_prompt: str, user_prompt: str, *, stage: Stage) -> str:
        """Return raw text expected to be a single JSON object. Raises an
        LLMProviderError subclass on any failure — never returns None and
        never raises an unrelated/SDK-specific exception."""
        ...


class GroqProvider:
    """Real provider backed by the Groq API. The `groq` SDK is imported
    lazily so the rest of the app never has a hard import-time dependency on
    it beyond this one module."""

    name = 'groq'

    def __init__(self, api_key: str, model: str, timeout: float = 20.0):
        if not api_key:
            raise LLMConfigError('GROQ_API_KEY is not configured')

        from groq import Groq

        self.model = model
        self._client = Groq(api_key=api_key, timeout=timeout, max_retries=0)

    def complete_json(self, system_prompt: str, user_prompt: str, *, stage: Stage) -> str:
        import groq as groq_sdk

        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {'role': 'system', 'content': system_prompt},
                    {'role': 'user', 'content': user_prompt},
                ],
                temperature=0.0,
                response_format={'type': 'json_object'},
            )
        except groq_sdk.AuthenticationError as exc:
            raise LLMAuthError(f'Groq rejected the configured API key ({stage} stage)') from exc
        except groq_sdk.RateLimitError as exc:
            raise LLMRateLimitError(f'Groq rate limit exceeded ({stage} stage)') from exc
        except groq_sdk.APITimeoutError as exc:
            raise LLMTimeoutError(f'Groq request timed out ({stage} stage)') from exc
        except groq_sdk.APIError as exc:
            # Covers auth/connection/server errors not already handled above
            # without ever surfacing the raw exception (which may include
            # request headers) to a caller.
            raise LLMProviderError(f'Groq API error during {stage} stage') from exc

        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise LLMResponseError(f'Groq returned an empty response ({stage} stage)')
        return content


def call_llm_stage(
    provider: LLMProvider,
    *,
    stage: Stage,
    system_prompt: str,
    user_prompt: str,
    result_model: type[ResultT],
    fallback: ResultT,
    messages: list[str],
    errors: list[str],
) -> ResultT:
    """Shared by the analysis graph (app/ai/nodes.py) and the Copilot intent
    parser (app/ai/tools.py) — the one place that calls a provider, validates
    the JSON against `result_model`, and retries exactly once on any
    failure. If it still fails, records why and returns `fallback`; never
    raises, so a single bad call can never crash its caller."""
    last_error: str | None = None

    for _attempt in range(2):
        try:
            raw = provider.complete_json(system_prompt, user_prompt, stage=stage)
            parsed = json.loads(raw)
            result = result_model.model_validate(parsed)
        except LLMProviderError as exc:
            last_error = f'{stage}: {exc}'
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = f'{stage}: model returned malformed output ({type(exc).__name__})'
        except Exception as exc:  # noqa: BLE001 - a stage must never crash its caller
            last_error = f'{stage}: unexpected error ({type(exc).__name__})'
        else:
            messages.append(f'{stage.capitalize()} stage completed.')
            return result

    errors.append(last_error or f'{stage}: failed for an unknown reason')
    messages.append(f'{stage.capitalize()} stage unavailable — using a conservative default.')
    return fallback


def get_llm_provider() -> LLMProvider:
    """Factory used by app/services/ai_service.py. Tests monkeypatch this
    function (or the ai_service reference to it) rather than ever
    constructing a real GroqProvider / calling the network."""
    settings = get_settings()
    return GroqProvider(api_key=settings.groq_api_key, model=settings.groq_model or 'gemma2-9b-it')
