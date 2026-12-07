"""The OpenRouter adapter, and the list of models OpenRouter offers.

OpenRouter is the route we recommend: one key reaches Claude models, Gemini models and open models
hosted by Cerebras and others. It speaks the OpenAI-style chat completions protocol at
``https://openrouter.ai/api/v1/chat/completions``.

On OpenRouter, Cerebras is a *hosting provider* for certain open models, not a model family. To send
a request only to chosen hosts, pass ``providers=["cerebras"]``; every request then carries
``"provider": {"order": ["cerebras"], "allow_fallbacks": false}`` (see OpenRouter's provider
selection guide). A base slug such as ``cerebras`` matches all of that host's endpoints.

OpenRouter routes a JSON request to a model that may or may not support structured output, and
quietly drops parameters a model does not support. So by default this adapter asks for JSON both
ways (``json_mode="both"``): the native ``response_format`` and the schema in the system prompt.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from ._http import DEFAULT_TIMEOUT, RetryPolicy
from .errors import UnavailableError
from .openai_compat import OpenAICompatibleWriter
from .writer import JsonMode

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

__all__ = ["OPENROUTER_BASE_URL", "OpenRouterModel", "OpenRouterWriter", "list_openrouter_models"]


class OpenRouterWriter(OpenAICompatibleWriter):
    """A Writer that reaches any model through OpenRouter.

    ``providers`` is an optional list of OpenRouter provider slugs (such as ``["cerebras"]``). When
    given, requests go only to those hosts, in that order, with no fallback to others.
    """

    provider = "openrouter"
    default_json_mode: JsonMode = "both"

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        providers: Sequence[str] | None = None,
        base_url: str = OPENROUTER_BASE_URL,
        retry: RetryPolicy | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
        json_mode: JsonMode | None = None,
        app_title: str | None = "Shannon Writer",
    ):
        super().__init__(
            model,
            api_key,
            base_url=base_url,
            retry=retry,
            timeout=timeout,
            http_client=http_client,
            json_mode=json_mode,
        )
        if isinstance(providers, str):
            raise TypeError("providers must be a list of provider names, not one string")
        self.providers = [p.strip() for p in providers or [] if p and p.strip()]
        self.app_title = app_title

    def _headers(self) -> dict[str, str]:
        headers = super()._headers()
        if self.app_title:
            # Optional attribution header that OpenRouter shows in its activity page.
            headers["X-Title"] = self.app_title
        return headers

    def _extra_body(self) -> dict[str, Any]:
        if not self.providers:
            return {}
        return {"provider": {"order": list(self.providers), "allow_fallbacks": False}}


@dataclass(frozen=True)
class OpenRouterModel:
    """One model in OpenRouter's catalogue, for a setup screen to choose from.

    Prices are in US dollars per token, as OpenRouter gives them (``None`` if not given).
    """

    id: str
    name: str
    context_length: int | None = None
    prompt_price: float | None = None
    completion_price: float | None = None
    supported_parameters: tuple[str, ...] = field(default_factory=tuple)

    @property
    def supports_structured_output(self) -> bool:
        return "structured_outputs" in self.supported_parameters or (
            "response_format" in self.supported_parameters
        )


def _price(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def list_openrouter_models(
    api_key: str | None = None,
    *,
    base_url: str = OPENROUTER_BASE_URL,
    http_client: httpx.Client | None = None,
    timeout: float = 30.0,
    retry: RetryPolicy | None = None,
) -> list[OpenRouterModel]:
    """Return the text models OpenRouter offers, sorted by id.

    The catalogue can be read without a key; a key is sent when given. Raises the same typed errors
    as a Writer (``NetworkError``, ``AuthenticationError``, ...).
    """
    # Reuse the writer's error handling and retries; the model name is not used.
    helper = OpenRouterWriter(
        "catalogue",
        api_key or "none",
        base_url=base_url,
        http_client=http_client,
        timeout=timeout,
        retry=retry,
        app_title=None,
    )
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    url: str | None = f"{helper.base_url}/models"
    models: dict[str, OpenRouterModel] = {}
    try:
        pages = 0
        while url and pages < 20:
            pages += 1
            data = helper._with_retries(lambda u=url: _get(helper, u, headers))
            for item in data.get("data") or []:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                pricing = item.get("pricing") or {}
                models[item["id"]] = OpenRouterModel(
                    id=item["id"],
                    name=item.get("name") or item["id"],
                    context_length=item.get("context_length"),
                    prompt_price=_price(pricing.get("prompt")),
                    completion_price=_price(pricing.get("completion")),
                    supported_parameters=tuple(item.get("supported_parameters") or ()),
                )
            next_url = (data.get("links") or {}).get("next")
            if next_url and next_url.startswith("/"):
                next_url = str(httpx.URL(helper.base_url).join(next_url))
            url = next_url
    finally:
        helper.close()
    return sorted(models.values(), key=lambda m: m.id)


def _get(helper: OpenRouterWriter, url: str, headers: dict[str, str]) -> dict[str, Any]:
    try:
        response = helper._client.get(url, headers=headers)
    except httpx.TransportError as exc:
        raise helper._transport_error(exc) from None
    if response.status_code >= 400:
        raise helper._error_from_response(response)
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise UnavailableError(
            "the model list was not JSON", provider=helper.provider, status=response.status_code
        )
    return data

