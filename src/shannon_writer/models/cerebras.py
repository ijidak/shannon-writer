"""The Cerebras adapter, for calling Cerebras's own API directly.

Cerebras speaks the OpenAI-style chat completions protocol at
``https://api.cerebras.ai/v1/chat/completions`` with a bearer key. The output limit is
``max_completion_tokens`` (it includes reasoning tokens), and structured output is
``response_format: {"type": "json_schema", "json_schema": {"name", "strict", "schema"}}``; with
``strict`` the schema's objects must set ``"additionalProperties": false``.

To reach Cerebras-hosted models through OpenRouter instead, use the OpenRouter adapter with
``providers=["cerebras"]``.
"""

from __future__ import annotations

import httpx

from ._http import DEFAULT_TIMEOUT, RetryPolicy
from .openai_compat import OpenAICompatibleWriter
from .writer import JsonMode

CEREBRAS_BASE_URL = "https://api.cerebras.ai/v1"

__all__ = ["CEREBRAS_BASE_URL", "CerebrasWriter"]


class CerebrasWriter(OpenAICompatibleWriter):
    """A Writer that calls Cerebras directly."""

    provider = "cerebras"
    max_tokens_field = "max_completion_tokens"

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str = CEREBRAS_BASE_URL,
        retry: RetryPolicy | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
        json_mode: JsonMode | None = None,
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
