"""Clients for the language models the harness talks to.

The one doorway is the ``Writer`` interface (``writer.py``): a system prompt and messages in, text
out, whole or streamed, optionally as JSON that follows a schema. Four adapters implement it over
httpx: OpenRouter (the recommended route), Anthropic, Google Gemini and Cerebras. Build one with
``build_writer(provider, model, api_key, ...)``. Failures come back as the typed errors in
``errors.py``. ``FakeWriter`` returns scripted replies for tests, which must never reach a real
model or the network.

Planned: the scoring-model client used by the Utility and Disjointedness Scorers, built on the
Writer.
"""

from ._http import RetryPolicy
from .anthropic import AnthropicWriter
from .cerebras import CerebrasWriter
from .errors import (
    AuthenticationError,
    InsufficientCreditError,
    InvalidJSONError,
    NetworkError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
    WriterError,
)
from .factory import PROVIDERS, build_writer, canonical_provider
from .fake import FakeCall, FakeReply, FakeWriter, FakeWriterExhausted
from .gemini import GeminiWriter
from .openrouter import OpenRouterModel, OpenRouterWriter, list_openrouter_models
from .writer import JsonMode, Message, Writer, WriterReply, WriterStream, parse_json_reply

__all__ = [
    "PROVIDERS",
    "AnthropicWriter",
    "AuthenticationError",
    "CerebrasWriter",
    "FakeCall",
    "FakeReply",
    "FakeWriter",
    "FakeWriterExhausted",
    "GeminiWriter",
    "InsufficientCreditError",
    "InvalidJSONError",
    "JsonMode",
    "Message",
    "NetworkError",
    "OpenRouterModel",
    "OpenRouterWriter",
    "RateLimitError",
    "RequestError",
    "RetryPolicy",
    "UnavailableError",
    "UnknownModelError",
    "Writer",
    "WriterError",
    "WriterReply",
    "WriterStream",
    "build_writer",
    "canonical_provider",
    "list_openrouter_models",
    "parse_json_reply",
]
