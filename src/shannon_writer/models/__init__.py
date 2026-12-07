"""Clients for the language models the harness talks to.

The one doorway is the ``Writer`` interface (``writer.py``): a system prompt and messages in, text
out, whole or streamed, optionally as JSON that follows a schema. Four adapters implement it over
httpx: OpenRouter (the recommended route), Anthropic, Google Gemini and Cerebras. Build one with
``build_writer(provider, model, api_key, ...)``. Failures come back as the typed errors in
``errors.py``. ``FakeWriter`` returns scripted replies for tests, which must never reach a real
model or the network.

The scoring model (``scoring.py``) turns a Writer, normally a small fast model, into a source of
typed answers for the Utility and Disjointedness Scorers: ``ScoringModel.ask(instructions,
context, questions)`` with rating, choice and yes/no questions, checked replies, retries, an
answer cache and parallel ``ask_many``. Build it with ``build_scoring_model(settings,
cache_path)``; in tests, use ``FakeScoringModel``.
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
from .scoring import (
    Answers,
    FakeScoringModel,
    FakeScoringModelExhausted,
    InvalidAnswerError,
    LLMScoringModel,
    Question,
    ScoringError,
    ScoringModel,
    ScoringRequest,
    ScoringUsage,
    build_scoring_model,
)
from .writer import JsonMode, Message, Writer, WriterReply, WriterStream, parse_json_reply

__all__ = [
    "PROVIDERS",
    "AnthropicWriter",
    "Answers",
    "AuthenticationError",
    "CerebrasWriter",
    "FakeCall",
    "FakeReply",
    "FakeScoringModel",
    "FakeScoringModelExhausted",
    "FakeWriter",
    "FakeWriterExhausted",
    "GeminiWriter",
    "InsufficientCreditError",
    "InvalidAnswerError",
    "InvalidJSONError",
    "JsonMode",
    "LLMScoringModel",
    "Message",
    "NetworkError",
    "OpenRouterModel",
    "OpenRouterWriter",
    "Question",
    "RateLimitError",
    "RequestError",
    "RetryPolicy",
    "ScoringError",
    "ScoringModel",
    "ScoringRequest",
    "ScoringUsage",
    "UnavailableError",
    "UnknownModelError",
    "Writer",
    "WriterError",
    "WriterReply",
    "WriterStream",
    "build_scoring_model",
    "build_writer",
    "canonical_provider",
    "list_openrouter_models",
    "parse_json_reply",
]
