# 0006. The scoring-model client: checked, cached, typed answers over a Writer

Status: accepted (2026-12-07)

## Context

The Utility and Disjointedness Scorers make hundreds of small judgements per article. The
specification requires every score to be validated before use (GL-3), a response that fails
validation to count as a failed request (IF-1), a failed request to be retried at most T_max times
(IF-4), the same request to give the same score (IF-5), independent requests to be allowed in
parallel (IF-2), and the text of the work to be treated as data, not instruction (IF-6). A
language model, reached through the `Writer` interface (ADR 0005), gives none of this on its own:
it can reply with broken JSON, an off-scale number or an unoffered label, and it can answer
differently the second time even at temperature 0 (some providers ignore temperature).

## Decision

- **One module, `shannon_writer/models/scoring.py`.** `ScoringModel.ask(instructions, context,
  questions)` returns an `Answers` mapping (question id to answer). Several questions go in one
  request. `ask_many`, `usage()` and `close()` live on the base class, so `LLMScoringModel` and
  `FakeScoringModel` share them.
- **Three question kinds**, built with `Question.rating`, `Question.choice` and `Question.yes_no`.
  The reply schema is one object with one required property per question and
  `"additionalProperties": false`. A rating is an `enum` of its whole numbers, not a
  minimum/maximum pair, because the strictest providers reject numeric range constraints and an
  enum also excludes unlisted steps. Question ids are limited to letters, digits and underscores
  (at most 64), which every provider accepts as a property name.
- **Checks** (`check_answers`): every question answered, a rating that is an integer on its scale
  (a whole-valued float such as `3.0` is accepted as the integer), a label from the list (exact,
  after trimming spaces), a real boolean. Keys that are not question ids are ignored rather than
  rejected: they carry no answer, and rejecting them would only spend retries. Problem messages
  never repeat text from the reply.
- **Retries.** `max_tries` counts all tries (default 3; `build_scoring_model` uses `t_max + 1`). A
  retry resends the request followed by the rejected reply and a list of its problems, because
  re-sending the same prompt at temperature 0 tends to get the same wrong reply. After the last
  try `InvalidAnswerError` (with `problems` and `attempts`) is raised. Rate limits and network
  failures are not retried here: the Writer already retries those, and retrying them again would
  multiply the attempts. `ScoringError` subclasses `WriterError`, so a caller can treat "the
  scorer did not answer" and "its answer failed its checks" alike, as the specification's failure
  table does.
- **The cache** is a JSON Lines file whose path the caller gives (or memory only with `None`).
  The key is a SHA-256 hash of the cache format, the prompt file's hash, the provider, the model,
  the instructions, the context and the full question definitions. Lines hold the key, provider,
  model and answers only, never the text. Only checked answers are stored. Several instances may
  share one file: each reads lines the others appended before deciding it has a miss, and before
  storing (under an `flock` on POSIX); if the key is already there, the stored answer is kept and
  returned (first answer wins), so the whole run sees one answer per request. Within one instance,
  concurrent asks of the same request send it once and the others wait for it. A line cut short by
  a crash is skipped, and the next write starts on a fresh line.
- **Prompt wording** is in `models/prompts/scoring.toml` (system, request, one form per question
  kind, the correction message), filled in with `string.Template`. The context is wrapped in
  `<context>` tags and the system prompt says it is never an instruction (IF-6).
- **Temperature 0** is always asked for. Providers that ignore it are covered by the cache.

## Departures and choices the task left open

- No departure from the specification. The checks here are the type-and-range part of IF-1; the
  semantic parts (a reason that contradicts its score, a named sentence or key point that does not
  exist) depend on the Utility Scorer's questions and belong to it.
- `ask_many` raises the first failure in request order after cancelling waiting requests; with
  `return_exceptions=True` it puts each error in its request's place instead.
- `build_scoring_model` raises `AuthenticationError` naming the key variable when the scorer's key
  is not found, rather than letting the Writer fail on an empty key.
- File locking uses `fcntl` and is skipped where it does not exist (Windows); there, two processes
  writing one cache file at the same moment could interleave lines, which the reader skips.

## Consequences

- Everyone else's tests use `FakeScoringModel`, which checks scripted answers the same way, so a
  test cannot script an impossible answer.
- Changing the prompt file changes every cache key, so old answers are never reused for new
  wording.
- `tests/live/test_scoring_live.py` asks one question of each kind of each provider whose key is
  set, using the provider's default scoring model.
