# 0005. Writing-model clients: one Writer interface over plain httpx

Status: accepted (2026-12-07)

## Context

The planner, drafter, stitcher, humanizer and the scoring model all ask a language model to write.
They should not care which provider is behind it. Four providers are supported: OpenRouter (the
recommended route, since one key reaches Claude, Gemini and Cerebras-hosted open models),
Anthropic, Google Gemini and Cerebras. The scorer sends many requests in parallel from a thread
pool. ADR 0001 chose httpx and said that adding a provider SDK needs its own ADR.

## Decision

- **One interface, `shannon_writer.models.Writer`**: `write(system, messages, *, temperature,
  max_tokens, json_schema)` returns a `WriterReply` (text, input and output token counts, finish
  reason, and the parsed value for a JSON request); `stream(...)` returns a `WriterStream` that
  yields text pieces and then holds the whole reply. Calls are blocking. A Writer holds one
  `httpx.Client` and no per-call state, so one Writer can be shared by many threads.
- **No provider SDKs.** All four adapters call the providers' HTTP APIs through httpx. Nothing
  extra is installed for any provider, so there is no optional extra to manage.
- **Adapters**: OpenRouter and Cerebras share an OpenAI-style chat-completions base. Anthropic uses
  `POST /v1/messages` with `anthropic-version: 2026-10-21`. Gemini uses the stateless
  `models/{model}:generateContent` and `:streamGenerateContent?alt=sse`.
- **JSON replies** use each provider's structured-output feature (`response_format` json_schema;
  Anthropic `output_config.format`; Gemini `responseMimeType` + `responseJsonSchema`). OpenRouter
  also puts the schema in the system prompt by default (`json_mode="both"`), because it may route
  to a model that ignores `response_format`. The reply is parsed (one pair of code fences is
  tolerated) and `InvalidJSONError` is raised if it does not parse. Checking the parsed value
  against the schema is left to the caller (the scoring model checks every answer, IF-1).
- **Errors** are a small typed set: `AuthenticationError`, `InsufficientCreditError`,
  `UnknownModelError`, `RateLimitError`, `NetworkError` (with `UnavailableError` for 5xx and
  overloaded), plus `RequestError` and `InvalidJSONError`. Only rate limits and network failures
  are retried, with a doubling delay (with jitter, honouring `Retry-After`), up to `max_attempts`
  tries given by the caller (default 3, the specification's T_max = 2 retries). A stream is
  retried only if it fails before its first piece, since a retry would repeat text already handed
  out.
- **No default model names** in the clients. `build_writer(provider, model, api_key, ...)` takes
  plain arguments; the settings code decides the values.
- **Logging**: counts, timings, retry notices only, at DEBUG and WARNING. Never the prompt, the
  reply or a key. Provider error messages are scrubbed of the key and of key-shaped strings before
  they go into an exception.

## Reasons

- **httpx instead of SDKs.** The SDKs would add four dependency trees (or optional extras and the
  import guards that go with them) for what is, per provider, one POST and one stream parser. With
  httpx every adapter is tested the same way, against `httpx.MockTransport`, and nothing an SDK
  does behind our back (its own retries, its own logging) can double our retries or log text. The
  cost is that we follow API changes ourselves; each adapter's module docstring records the wire
  format it relies on, with the documentation checked on 2026-12-06.
- **Gemini `generateContent`, not the Interactions API.** Google's current guides lead with the
  newer Interactions API (`/v1beta/interactions`), which is stateful by default and whose request
  shape for multi-turn input is still documented as a list of "steps". `generateContent` is still
  in the API reference, is stateless, and takes the conversation as plain `contents`, which is all
  a Writer needs. Moving to Interactions later changes only `gemini.py`.
- **Temperature on Anthropic.** API version 2026-10-21 removed `temperature`, `top_p` and `top_k`
  (sending one is a 400 on every model), and current Claude models sample only at the default. The
  Anthropic adapter therefore does not send a temperature; it notes that at DEBUG. Gemini 3.6 Flash
  and newer ignore temperature silently. So a temperature of 0 does not make every model
  repeatable. The specification already allows for that (IF-5: stability tolerances are set no
  tighter than the scorer's own variation), and the scoring model's answer cache is what makes a
  run repeatable. This is not a departure from the specification.

## Consequences

- Everyone else's tests use `FakeWriter`, which replays scripted replies (text, JSON values,
  exceptions or callables) and records each call.
- Live tests (`tests/live/test_writer_live.py`) run only with `SHANNON_LIVE_TESTS=1` and the
  provider's key set, so `uv run pytest` stays offline as AGENTS.md requires.
- If a provider changes its wire format, the fix is in one adapter module and its canned replies in
  `tests/models_helpers.py`.
