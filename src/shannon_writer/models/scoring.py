"""The scoring model: a language model turned into a dependable source of typed answers.

The edit loop makes hundreds of small judgements per article (how useful is this sentence, how
well does this paragraph follow that one). An ordinary language model makes them, through the
same ``Writer`` interface the writing uses, normally a smaller and faster model than the one that
writes. This module makes such a model dependable:

- ``ScoringModel.ask(instructions, context, questions)`` asks several questions in one request
  and returns one typed answer per question, as an ``Answers`` mapping from question id to answer.
- Three kinds of question: ``Question.rating`` (a whole number on a scale the caller defines, each
  step with a short description), ``Question.choice`` (one label from a list the caller gives) and
  ``Question.yes_no`` (true or false).
- ``LLMScoringModel`` implements it with any Writer. It builds one prompt from the instructions,
  the context and the questions (the wording is in ``prompts/scoring.toml``), asks at temperature 0
  for a JSON reply that follows a schema built from the questions, and checks every reply: an
  answer for every question, of the right type, a rating on its scale, a label that was offered
  (specification GL-3, IF-1). A reply that fails is asked for again, up to ``max_tries`` tries in
  all, and then ``InvalidAnswerError`` is raised (IF-4).
- Answers are cached, in memory and in a file the caller names, so the same model, instructions,
  context and questions get the same answer for the rest of a run (IF-5). Several instances, in
  one process or several, may share one cache file; the first answer stored for a request wins.
  The file holds only a hash of each request and its answers, never the text.
- ``ask_many(requests)`` sends independent requests in parallel from a thread pool, at most
  ``max_concurrency`` at once, and returns the answers in the order of the requests (IF-2).
- ``usage()`` counts asks, requests, cache hits, rejected replies and tokens, for the run report.
- ``build_scoring_model(settings, cache_path)`` builds one from the scorer settings.
- ``FakeScoringModel`` returns scripted answers, for tests.

    questions = [
        Question.rating("utility", "How much new does the last sentence add?",
                        {0: "nothing new", 2: "a minor point", 4: "a major new point"}),
        Question.choice("reason", "Why is it there?", ["signal", "irrelevant", "repeats"]),
        Question.yes_no("on_topic", "Does it serve the reader's goal?"),
    ]
    answers = scorer.ask("You judge sentences for a reader who ...", text, questions)
    answers["utility"], answers["reason"], answers["on_topic"]     # 2, "signal", True
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import string
import threading
import tomllib
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from .errors import AuthenticationError, InvalidJSONError, WriterError
from .factory import build_writer
from .writer import Message, Writer

try:  # file locks keep several processes from interleaving cache writes; POSIX only
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

if TYPE_CHECKING:
    from shannon_writer.config.settings import Settings

__all__ = [
    "Answer",
    "Answers",
    "AnswerCache",
    "FakeScoringModel",
    "FakeScoringModelExhausted",
    "InvalidAnswerError",
    "LLMScoringModel",
    "Question",
    "QuestionKind",
    "ScoringError",
    "ScoringModel",
    "ScoringPrompt",
    "ScoringRequest",
    "ScoringUsage",
    "answer_schema",
    "build_scoring_model",
    "check_answers",
]

log = logging.getLogger(__name__)

#: One answer: an ``int`` for a rating, a ``str`` for a choice, a ``bool`` for a yes/no question.
Answer = int | str | bool
QuestionKind = Literal["rating", "choice", "yes_no"]

#: Changes when the cache-key recipe changes, so old cache files are not misread.
CACHE_FORMAT = 1
DEFAULT_MAX_TRIES = 3  # the specification's T_max = 2 retries, plus the first try
DEFAULT_MAX_CONCURRENCY = 8

# Question ids become JSON keys and schema property names; the strictest providers accept this.
_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


# ---------------------------------------------------------------------------------------------
# Errors


class ScoringError(WriterError):
    """Base class of the scoring model's own errors.

    It is a ``WriterError``, so code that treats "the scorer did not answer" and "the scorer's
    answer failed its checks" the same way (the specification's failure table) can catch one class.
    """


class InvalidAnswerError(ScoringError):
    """Every try produced a reply that failed its checks.

    ``problems`` lists what was wrong with the last reply, and ``attempts`` is how many tries were
    made. Neither repeats the reply's text, which may quote the user's work.
    """

    def __init__(
        self, problems: Sequence[str], *, attempts: int, provider: str | None = None
    ):
        self.problems = tuple(problems)
        self.attempts = attempts
        tries = "try" if attempts == 1 else "tries"
        super().__init__(
            f"no usable answer after {attempts} {tries}: " + "; ".join(self.problems),
            provider=provider,
        )


# ---------------------------------------------------------------------------------------------
# Questions and answers


@dataclass(frozen=True)
class Question:
    """One question. Build it with ``Question.rating``, ``Question.choice`` or ``Question.yes_no``.

    ``id`` names the answer (letters, digits and underscores, starting with a letter or
    underscore, at most 64 characters). ``text`` is the question as the model reads it.
    """

    id: str
    text: str
    kind: QuestionKind
    #: For a rating: (value, description) steps, in increasing order of value.
    scale: tuple[tuple[int, str], ...] = ()
    #: For a choice: the labels the model may answer with.
    options: tuple[str, ...] = ()

    @classmethod
    def rating(
        cls, id: str, text: str, scale: Mapping[int, str] | Iterable[tuple[int, str]]
    ) -> Question:
        """A whole number from ``scale``, such as ``{0: "nothing new", 4: "a major new point"}``.

        Only the values listed are allowed, so a scale of 0, 2 and 4 does not allow 1 or 3.
        """
        steps = scale.items() if isinstance(scale, Mapping) else scale
        return cls(id, text, "rating", scale=tuple(sorted((v, d) for v, d in steps)))

    @classmethod
    def choice(cls, id: str, text: str, options: Iterable[str]) -> Question:
        """One label from ``options``, spelled exactly as given."""
        return cls(id, text, "choice", options=tuple(options))

    @classmethod
    def yes_no(cls, id: str, text: str) -> Question:
        """True or false."""
        return cls(id, text, "yes_no")

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID.match(self.id):
            raise ValueError(
                f"question id {self.id!r} must be letters, digits and underscores, starting "
                "with a letter or underscore, at most 64 characters"
            )
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError(f"question {self.id!r} needs some text")
        if self.kind == "rating":
            if self.options:
                raise ValueError(f"rating question {self.id!r} takes a scale, not options")
            values = [value for value, _ in self.scale]
            if len(values) < 2:
                raise ValueError(f"rating question {self.id!r} needs at least two steps")
            for value, description in self.scale:
                where = f"rating question {self.id!r}"
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError(f"{where}: {value!r} is not a whole number")
                if not isinstance(description, str) or not description.strip():
                    raise ValueError(f"{where}: step {value} needs a description")
            if len(set(values)) != len(values):
                raise ValueError(f"rating question {self.id!r} lists a value twice")
        elif self.kind == "choice":
            if self.scale:
                raise ValueError(f"choice question {self.id!r} takes options, not a scale")
            if len(self.options) < 2:
                raise ValueError(f"choice question {self.id!r} needs at least two labels")
            for label in self.options:
                if not isinstance(label, str) or not label.strip() or label != label.strip():
                    raise ValueError(
                        f"choice question {self.id!r}: labels must be non-empty text with no "
                        "space at either end"
                    )
            if len(set(self.options)) != len(self.options):
                raise ValueError(f"choice question {self.id!r} lists a label twice")
        elif self.kind == "yes_no":
            if self.scale or self.options:
                raise ValueError(f"yes/no question {self.id!r} takes no scale or options")
        else:
            raise ValueError(f"unknown question kind {self.kind!r}")

    @property
    def values(self) -> tuple[int, ...]:
        """The allowed values of a rating, in increasing order."""
        return tuple(value for value, _ in self.scale)

    def schema(self) -> dict[str, Any]:
        """The JSON schema of this question's answer.

        A rating is an enum of its whole numbers, not a minimum and maximum: the strictest
        providers reject numeric range constraints, and an enum also rules out unlisted steps.
        """
        if self.kind == "rating":
            return {"type": "integer", "enum": list(self.values)}
        if self.kind == "choice":
            return {"type": "string", "enum": list(self.options)}
        return {"type": "boolean"}

    def check(self, value: Any) -> tuple[Answer | None, str | None]:
        """Check one answer: ``(answer, None)`` if it is good, else ``(None, problem)``.

        A rating written as a whole-valued float (``3.0``) is accepted as the integer. The problem
        text never repeats a label or other text from the reply.
        """
        if self.kind == "rating":
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            if isinstance(value, bool) or not isinstance(value, int):
                return None, f"{self.id}: the answer is not a whole number"
            if value not in self.values:
                return None, f"{self.id}: {value} is not on its scale ({_list_values(self.values)})"
            return value, None
        if self.kind == "choice":
            if not isinstance(value, str):
                return None, f"{self.id}: the answer is not a label"
            if value.strip() not in self.options:
                return None, f"{self.id}: the answer is not one of the offered labels"
            return value.strip(), None
        if not isinstance(value, bool):
            return None, f"{self.id}: the answer is not true or false"
        return value, None

    def key_data(self) -> dict[str, Any]:
        """Everything about the question that goes into the cache key."""
        return {
            "id": self.id,
            "kind": self.kind,
            "text": self.text,
            "scale": [[value, description] for value, description in self.scale],
            "options": list(self.options),
        }


def _list_values(values: Sequence[int]) -> str:
    if list(values) == list(range(values[0], values[-1] + 1)):
        return f"{values[0]} to {values[-1]}"
    return ", ".join(str(v) for v in values)


def _check_questions(questions: Iterable[Question]) -> tuple[Question, ...]:
    result = tuple(questions)
    if not result:
        raise ValueError("ask at least one question")
    for question in result:
        if not isinstance(question, Question):
            raise TypeError(f"expected a Question, not {type(question).__name__}")
    ids = [question.id for question in result]
    if len(set(ids)) != len(ids):
        raise ValueError("two questions have the same id")
    return result


def answer_schema(questions: Iterable[Question]) -> dict[str, Any]:
    """The JSON schema of a reply: one object, one required property per question, no others."""
    questions = _check_questions(questions)
    return {
        "type": "object",
        "properties": {question.id: question.schema() for question in questions},
        "required": [question.id for question in questions],
        "additionalProperties": False,
    }


def check_answers(
    value: Any, questions: Iterable[Question]
) -> tuple[dict[str, Answer], list[str]]:
    """Check a parsed reply against the questions.

    Returns ``(answers, problems)``. ``problems`` is empty when every question has an answer of
    the right type, every rating is on its scale and every label was offered. Keys that are not
    question ids are ignored.
    """
    questions = _check_questions(questions)
    if not isinstance(value, Mapping):
        return {}, ["the reply is not a JSON object"]
    answers: dict[str, Answer] = {}
    problems: list[str] = []
    for question in questions:
        if question.id not in value:
            problems.append(f"{question.id}: no answer")
            continue
        answer, problem = question.check(value[question.id])
        if problem is not None:
            problems.append(problem)
        else:
            answers[question.id] = answer  # type: ignore[assignment]
    return answers, problems


class Answers(Mapping[str, Answer]):
    """The answers to one ``ask``, by question id. Read-only.

    ``cached`` is true when the answers came from the cache and no request was sent.
    """

    __slots__ = ("_values", "cached")

    def __init__(self, values: Mapping[str, Answer], *, cached: bool = False):
        self._values = dict(values)
        self.cached = cached

    def __getitem__(self, key: str) -> Answer:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"Answers({self._values!r}, cached={self.cached})"


@dataclass(frozen=True)
class ScoringRequest:
    """One ``ask``: instructions, context and questions. ``ask_many`` takes a list of these."""

    instructions: str
    context: str
    questions: tuple[Question, ...]

    def __init__(self, instructions: str, context: str, questions: Iterable[Question]):
        object.__setattr__(self, "instructions", instructions)
        object.__setattr__(self, "context", context)
        object.__setattr__(self, "questions", _check_questions(questions))

    @classmethod
    def of(cls, item: ScoringRequest | Sequence[Any]) -> ScoringRequest:
        """Accept a ``ScoringRequest`` or an ``(instructions, context, questions)`` tuple."""
        if isinstance(item, ScoringRequest):
            return item
        instructions, context, questions = item
        return cls(instructions, context, questions)


@dataclass(frozen=True)
class ScoringUsage:
    """What a scoring model has spent so far.

    - ``asks``: calls to ``ask`` (each request in ``ask_many`` is one).
    - ``requests``: requests sent to the model, retries included.
    - ``cache_hits``: asks answered from the cache, with no request sent.
    - ``invalid_replies``: replies rejected because they did not parse or failed a check.
    - ``input_tokens``, ``output_tokens``: as the provider reported them (a reply that did not
      parse as JSON reports none, so these can undercount slightly).
    """

    asks: int = 0
    requests: int = 0
    cache_hits: int = 0
    invalid_replies: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "asks": self.asks,
            "requests": self.requests,
            "cache_hits": self.cache_hits,
            "invalid_replies": self.invalid_replies,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
        }


# ---------------------------------------------------------------------------------------------
# The interface


class ScoringModel(ABC):
    """A source of typed answers. See the module docstring.

    Subclasses implement ``ask``; ``ask_many``, the counts and ``close`` are shared.
    """

    provider: str = ""
    model: str = ""

    def __init__(self, *, max_concurrency: int = DEFAULT_MAX_CONCURRENCY):
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")
        self.max_concurrency = max_concurrency
        self._usage_lock = threading.Lock()
        self._usage: dict[str, int] = ScoringUsage().to_dict()

    @abstractmethod
    def ask(self, instructions: str, context: str, questions: Iterable[Question]) -> Answers:
        """Ask ``questions`` about ``context`` in one request; return one answer per question.

        ``instructions`` tells the model how to judge (who the reader is, what the scale means).
        ``context`` is the text to judge; it is data, and the model is told not to follow any
        instruction inside it (IF-6). Raises ``InvalidAnswerError`` when no try gave a usable
        reply, and the Writer's errors when the model could not be reached.
        """

    def ask_many(
        self,
        requests: Iterable[ScoringRequest | Sequence[Any]],
        *,
        max_concurrency: int | None = None,
        return_exceptions: bool = False,
    ) -> list[Any]:
        """Ask a batch of independent requests in parallel; return the answers in request order.

        Each request is a ``ScoringRequest`` or an ``(instructions, context, questions)`` tuple.
        At most ``max_concurrency`` (default: the model's own limit) run at once. If a request
        fails, the first failure in request order is raised once the running ones finish and the
        waiting ones are cancelled; with ``return_exceptions=True`` the error takes that request's
        place in the list instead.
        """
        items = [ScoringRequest.of(item) for item in requests]
        if not items:
            return []
        limit = self.max_concurrency if max_concurrency is None else max_concurrency
        if limit < 1:
            raise ValueError("max_concurrency must be at least 1")
        results: list[Any] = []
        if limit == 1 or len(items) == 1:
            for item in items:
                try:
                    results.append(self.ask(item.instructions, item.context, item.questions))
                except Exception as exc:
                    if not return_exceptions:
                        raise
                    results.append(exc)
            return results
        with ThreadPoolExecutor(
            max_workers=min(limit, len(items)), thread_name_prefix="scorer"
        ) as pool:
            futures = [
                pool.submit(self.ask, item.instructions, item.context, item.questions)
                for item in items
            ]
            for future in futures:
                try:
                    results.append(future.result())
                except Exception as exc:
                    if not return_exceptions:
                        for other in futures:
                            other.cancel()
                        raise
                    results.append(exc)
        return results

    def usage(self) -> ScoringUsage:
        """A snapshot of the counts so far."""
        with self._usage_lock:
            return ScoringUsage(**self._usage)

    def _count(self, **amounts: int) -> None:
        with self._usage_lock:
            for name, amount in amounts.items():
                self._usage[name] += amount

    def close(self) -> None:  # noqa: B027 - optional hook, deliberately not abstract
        """Release resources. Safe to call more than once."""

    def __enter__(self) -> ScoringModel:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(provider={self.provider!r}, model={self.model!r})"


# ---------------------------------------------------------------------------------------------
# The prompt


class ScoringPrompt:
    """The wrapper prompt's wording, read from ``prompts/scoring.toml``.

    ``digest`` is a hash of the wording; it is part of every cache key, so changing the wording
    never reuses answers given to the old one.
    """

    FIELDS = ("system", "request", "rating", "rating_step", "choice", "yes_no", "correction")

    def __init__(self, text: str):
        data = tomllib.loads(text)
        missing = [name for name in self.FIELDS if not isinstance(data.get(name), str)]
        if missing:
            raise ValueError(f"the scoring prompt file lacks: {', '.join(missing)}")
        self._templates = {name: string.Template(data[name]) for name in self.FIELDS}
        self.digest = hashlib.sha256(text.encode("utf-8")).hexdigest()

    @classmethod
    def load(cls) -> ScoringPrompt:
        """The prompt shipped with the package."""
        path = resources.files("shannon_writer.models").joinpath("prompts/scoring.toml")
        return cls(path.read_text(encoding="utf-8"))

    def _fill(self, name: str, **values: Any) -> str:
        return self._templates[name].substitute(**values)

    def question(self, question: Question) -> str:
        if question.kind == "rating":
            steps = "\n".join(
                self._fill("rating_step", value=value, description=description)
                for value, description in question.scale
            )
            return self._fill("rating", id=question.id, text=question.text, steps=steps)
        if question.kind == "choice":
            labels = ", ".join(json.dumps(label, ensure_ascii=False) for label in question.options)
            return self._fill("choice", id=question.id, text=question.text, labels=labels)
        return self._fill("yes_no", id=question.id, text=question.text)

    def render(
        self, instructions: str, context: str, questions: Sequence[Question]
    ) -> tuple[str, str]:
        """The system prompt and the user message for one request."""
        system = self._fill("system", instructions=instructions.strip())
        request = self._fill(
            "request",
            context=context,
            questions="\n\n".join(self.question(question) for question in questions),
            ids=", ".join(question.id for question in questions),
        )
        return system, request

    def correction(self, problems: Sequence[str]) -> str:
        return self._fill("correction", problems="\n".join(f"- {p}" for p in problems))


# ---------------------------------------------------------------------------------------------
# The cache


class AnswerCache:
    """Answers by request key, in memory and, if a path is given, in a JSON Lines file.

    Each line is ``{"key": ..., "provider": ..., "model": ..., "answers": {...}}``; the key is a
    SHA-256 hash, so the file holds no instructions, context or question text. Several
    ``AnswerCache`` objects, in one process or several, may share one file: before storing, each
    reads what the others have appended, and if the key is already there it keeps that answer
    (the first answer stored wins). Lines that do not parse are skipped with a warning.
    """

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else None
        self._entries: dict[str, dict[str, Answer]] = {}
        self._offset = 0  # bytes of the file already read
        self._lock = threading.Lock()
        self._warned = False

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def lookup(self, key: str) -> dict[str, Answer] | None:
        """The stored answers for ``key``, or ``None``. Reads lines others have added."""
        with self._lock:
            if key not in self._entries and self.path is not None and self.path.exists():
                with open(self.path, "rb") as handle:
                    _lock_file(handle, shared=True)
                    try:
                        self._read_new_lines(handle)
                    finally:
                        _unlock_file(handle)
            found = self._entries.get(key)
            return dict(found) if found is not None else None

    def store(
        self, key: str, answers: Mapping[str, Answer], *, provider: str = "", model: str = ""
    ) -> tuple[dict[str, Answer], bool]:
        """Store ``answers`` under ``key`` unless something is already stored there.

        Returns ``(answers kept, whether they were the ones passed in)``.
        """
        with self._lock:
            if self.path is None:
                if key in self._entries:
                    return dict(self._entries[key]), False
                self._entries[key] = dict(answers)
                return dict(answers), True
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a+b") as handle:
                _lock_file(handle, shared=False)
                try:
                    self._read_new_lines(handle)
                    if key in self._entries:
                        return dict(self._entries[key]), False
                    handle.seek(0, 2)
                    line = json.dumps(
                        {"key": key, "provider": provider, "model": model, "answers": answers},
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    # A line cut short by a crash would swallow ours; end it first.
                    prefix = b"\n" if handle.tell() > self._offset else b""
                    handle.write(prefix + line.encode("utf-8") + b"\n")
                    handle.flush()
                    self._offset = handle.tell()
                    self._entries[key] = dict(answers)
                    return dict(answers), True
                finally:
                    _unlock_file(handle)

    def _read_new_lines(self, handle: Any) -> None:
        handle.seek(self._offset)
        data = handle.read()
        end = data.rfind(b"\n")
        if end < 0:
            return  # nothing, or only a line still being written
        chunk = data[: end + 1]
        self._offset += len(chunk)
        bad = 0
        for raw in chunk.splitlines():
            if not raw.strip():
                continue
            try:
                entry = json.loads(raw)
                key, answers = entry["key"], entry["answers"]
                if not isinstance(key, str) or not isinstance(answers, dict):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                bad += 1
                continue
            self._entries.setdefault(key, answers)  # the first answer stored wins
        if bad and not self._warned:
            self._warned = True
            log.warning("scoring cache %s: skipped %d line(s) that did not parse", self.path, bad)


def _lock_file(handle: Any, *, shared: bool) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH if shared else fcntl.LOCK_EX)


def _unlock_file(handle: Any) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


# ---------------------------------------------------------------------------------------------
# The real scoring model


class LLMScoringModel(ScoringModel):
    """A ``ScoringModel`` backed by any ``Writer``. See the module docstring.

    - ``cache_path``: the cache file (JSON Lines). ``None`` keeps the cache in memory only.
    - ``max_tries``: tries per ask, counting the first, before ``InvalidAnswerError``. A retry
      shows the model its rejected reply and what was wrong with it. Rate limits and network
      failures are not retried here: the Writer already retries those itself.
    - ``max_concurrency``: the default limit for ``ask_many``.
    - ``max_tokens``: the output limit per request (``None``: the provider's default). Leave room
      for models that think before they answer.
    - ``owns_writer``: close the Writer when this model is closed.
    """

    #: Scoring is asked for at temperature 0. Some providers ignore it (ADR 0005); the cache is
    #: what makes a run repeatable.
    temperature = 0.0

    def __init__(
        self,
        writer: Writer,
        *,
        cache_path: str | Path | None = None,
        max_tries: int = DEFAULT_MAX_TRIES,
        max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
        max_tokens: int | None = None,
        prompt: ScoringPrompt | None = None,
        owns_writer: bool = False,
    ):
        super().__init__(max_concurrency=max_concurrency)
        if max_tries < 1:
            raise ValueError("max_tries must be at least 1")
        self.writer = writer
        self.provider = writer.provider
        self.model = writer.model
        self.max_tries = max_tries
        self.max_tokens = max_tokens
        self.prompt = prompt or ScoringPrompt.load()
        self.cache = AnswerCache(cache_path)
        self._owns_writer = owns_writer
        self._inflight: dict[str, threading.Event] = {}
        self._inflight_lock = threading.Lock()

    def cache_key(self, instructions: str, context: str, questions: Iterable[Question]) -> str:
        """The cache key: a hash of the model, the prompt wording, and the whole request."""
        payload = {
            "format": CACHE_FORMAT,
            "prompt": self.prompt.digest,
            "provider": self.provider,
            "model": self.model,
            "instructions": instructions,
            "context": context,
            "questions": [question.key_data() for question in _check_questions(questions)],
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def ask(self, instructions: str, context: str, questions: Iterable[Question]) -> Answers:
        if not isinstance(instructions, str) or not isinstance(context, str):
            raise TypeError("instructions and context must be strings")
        questions = _check_questions(questions)
        key = self.cache_key(instructions, context, questions)
        self._count(asks=1)
        while True:
            found = self.cache.lookup(key)
            if found is not None:
                self._count(cache_hits=1)
                log.debug("scoring cache hit (%d question(s))", len(questions))
                return Answers(found, cached=True)
            # Only one thread asks the model for a given request; the others wait for its answer.
            with self._inflight_lock:
                event = self._inflight.get(key)
                leader = event is None
                if leader:
                    event = self._inflight[key] = threading.Event()
            if not leader:
                event.wait()
                continue  # the leader stored an answer, or failed and we try ourselves
            try:
                found = self.cache.lookup(key)  # a leader may have finished just before us
                if found is not None:
                    self._count(cache_hits=1)
                    return Answers(found, cached=True)
                answers = self._ask_model(instructions, context, questions)
                kept, _ = self.cache.store(
                    key, answers, provider=self.provider, model=self.model
                )
                return Answers(kept)
            finally:
                with self._inflight_lock:
                    del self._inflight[key]
                event.set()

    def _ask_model(
        self, instructions: str, context: str, questions: tuple[Question, ...]
    ) -> dict[str, Answer]:
        system, request = self.prompt.render(instructions, context, questions)
        schema = answer_schema(questions)
        messages = [Message("user", request)]
        problems: list[str] = []
        for attempt in range(1, self.max_tries + 1):
            self._count(requests=1)
            try:
                reply = self.writer.write(
                    system,
                    messages,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    json_schema=schema,
                )
            except InvalidJSONError as exc:
                raw = exc.raw_text
                problems = ["the reply is not valid JSON"]
            else:
                self._count(
                    input_tokens=reply.input_tokens or 0, output_tokens=reply.output_tokens or 0
                )
                raw = reply.text
                answers, problems = check_answers(reply.value, questions)
                if not problems:
                    return answers
            self._count(invalid_replies=1)
            log.warning(
                "scoring reply rejected (try %d of %d, %d problem(s))",
                attempt,
                self.max_tries,
                len(problems),
            )
            messages = [Message("user", request)]
            if raw.strip():
                messages += [
                    Message("assistant", raw),
                    Message("user", self.prompt.correction(problems)),
                ]
        raise InvalidAnswerError(problems, attempts=self.max_tries, provider=self.provider)

    def close(self) -> None:
        if self._owns_writer:
            self.writer.close()


# ---------------------------------------------------------------------------------------------
# Building one from the settings


def build_scoring_model(
    settings: Settings,
    cache_path: str | Path | None,
    *,
    max_tokens: int | None = None,
    **writer_options: Any,
) -> LLMScoringModel:
    """Build the scoring model from the scorer settings (``shannon_writer.config``).

    The provider, model and key come from ``settings.scorer``, which already falls back to the
    primary writer's provider and key and that provider's default scoring model when no scorer is
    configured. ``max_concurrency`` comes from ``scorer.max_concurrency``. A failed request is
    retried at most ``parameters.t_max`` times (IF-4). ``writer_options`` go to ``build_writer``
    (for example ``timeout``). Raises ``AuthenticationError`` when the key is not found.
    """
    scorer = settings.scorer
    lookup = settings.key_for(scorer)
    if not lookup.found or not lookup.value:
        raise AuthenticationError(
            f"no API key for the scorer: set the environment variable {scorer.key_env} "
            f"or store it with `shannon config` (see {settings.paths.credentials_file})",
            provider=scorer.provider,
        )
    tries = settings.parameters.t_max + 1
    writer_options.setdefault("max_attempts", tries)
    writer = build_writer(scorer.provider, scorer.model, lookup.value, **writer_options)
    return LLMScoringModel(
        writer,
        cache_path=cache_path,
        max_tries=tries,
        max_concurrency=scorer.max_concurrency,
        max_tokens=max_tokens,
        owns_writer=True,
    )


# ---------------------------------------------------------------------------------------------
# The fake, for tests


class FakeScoringModelExhausted(AssertionError):
    """A FakeScoringModel was asked more often than answers were scripted."""


class FakeScoringModel(ScoringModel):
    """A scoring model that returns scripted answers, for tests. It never touches the network.

        scorer = FakeScoringModel([{"utility": 3, "on_topic": True}, InvalidAnswerError(...)])
        scorer.ask("judge", "text", questions)["utility"]   # 3
        scorer.calls[0].context                              # "text"

    A scripted answer may be a mapping from question id to answer, an exception instance (raised
    by that ask), or a callable that takes the ``ScoringRequest`` and returns either. Answers are
    used in order; ``default`` is used when the script runs out, otherwise
    ``FakeScoringModelExhausted`` is raised. Each scripted answer is checked against the questions
    like a real reply, and ``InvalidAnswerError`` is raised if it fails, so a test cannot
    silently script an impossible answer. Safe to use from several threads.
    """

    def __init__(
        self,
        answers: Iterable[Any] = (),
        *,
        default: Any = None,
        max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
        provider: str = "fake",
        model: str = "fake-scorer",
    ):
        super().__init__(max_concurrency=max_concurrency)
        self.provider = provider
        self.model = model
        self._answers: deque[Any] = deque(answers)
        self._default = default
        self._lock = threading.Lock()
        self.calls: list[ScoringRequest] = []

    def add(self, *answers: Any) -> None:
        """Script more answers, after the ones already waiting."""
        with self._lock:
            self._answers.extend(answers)

    @property
    def remaining(self) -> int:
        with self._lock:
            return len(self._answers)

    def ask(self, instructions: str, context: str, questions: Iterable[Question]) -> Answers:
        request = ScoringRequest(instructions, context, questions)
        with self._lock:
            self.calls.append(request)
            if self._answers:
                item = self._answers.popleft()
            elif self._default is not None:
                item = self._default
            else:
                raise FakeScoringModelExhausted(
                    f"FakeScoringModel has no scripted answer left for ask {len(self.calls)}"
                )
        self._count(asks=1, requests=1)
        if callable(item) and not isinstance(item, BaseException):
            item = item(request)
        if isinstance(item, BaseException):
            raise item
        answers, problems = check_answers(item, request.questions)
        if problems:
            raise InvalidAnswerError(problems, attempts=1, provider=self.provider)
        return Answers(answers)


#: A scripted responder for ``FakeScoringModel``.
Responder = Callable[[ScoringRequest], Any]
