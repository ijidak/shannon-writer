"""Tests for the scoring model (shannon_writer.models.scoring). All offline, with FakeWriter."""

from __future__ import annotations

import json
import threading
import time

import pytest

from shannon_writer.config.settings import load_settings
from shannon_writer.models import (
    AuthenticationError,
    FakeReply,
    FakeScoringModel,
    FakeScoringModelExhausted,
    FakeWriter,
    InvalidAnswerError,
    InvalidJSONError,
    LLMScoringModel,
    Question,
    RateLimitError,
    ScoringError,
    ScoringRequest,
    ScoringUsage,
    WriterError,
    build_scoring_model,
)
from shannon_writer.models.scoring import AnswerCache, ScoringPrompt, answer_schema, check_answers

UTILITY = Question.rating(
    "utility",
    "How much does the last sentence add?",
    {0: "nothing new", 1: "a detail", 2: "a minor point", 3: "a point", 4: "a major new point"},
)
REASON = Question.choice("reason", "Why is it there?", ["signal", "irrelevant", "repeats"])
ON_TOPIC = Question.yes_no("on_topic", "Does it serve the reader's goal?")
ALL = [UTILITY, REASON, ON_TOPIC]
GOOD = {"utility": 3, "reason": "signal", "on_topic": True}
INSTRUCTIONS = "Judge sentences for a reader who wants to repair a bicycle."
CONTEXT = "Pump the tyre to the pressure printed on its side."


def scorer(replies, *, default=None, **kwargs) -> tuple[LLMScoringModel, FakeWriter]:
    writer = FakeWriter(replies, default=default)
    return LLMScoringModel(writer, **kwargs), writer


# ---------------------------------------------------------------------------------------------
# Questions and the schema


def test_three_question_types_and_their_schemas():
    assert UTILITY.kind == "rating" and UTILITY.values == (0, 1, 2, 3, 4)
    assert UTILITY.schema() == {"type": "integer", "enum": [0, 1, 2, 3, 4]}
    assert REASON.schema() == {"type": "string", "enum": ["signal", "irrelevant", "repeats"]}
    assert ON_TOPIC.schema() == {"type": "boolean"}


def test_reply_schema_is_strict_and_has_no_numeric_ranges():
    schema = answer_schema(ALL)
    assert schema["required"] == ["utility", "reason", "on_topic"]
    assert schema["additionalProperties"] is False
    text = json.dumps(schema)
    for word in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        assert word not in text


def test_rating_scale_given_as_pairs_is_sorted():
    question = Question.rating("x", "How?", [(2, "two"), (0, "zero")])
    assert question.scale == ((0, "zero"), (2, "two"))


@pytest.mark.parametrize(
    "make",
    [
        lambda: Question.rating("bad id", "How?", {0: "a", 1: "b"}),
        lambda: Question.rating("x", "", {0: "a", 1: "b"}),
        lambda: Question.rating("x", "How?", {0: "a"}),
        lambda: Question.rating("x", "How?", {0: "a", 1: ""}),
        lambda: Question.rating("x", "How?", [(True, "a"), (2, "b")]),
        lambda: Question.rating("x", "How?", [(1, "a"), (1, "b")]),
        lambda: Question.choice("x", "Which?", ["only"]),
        lambda: Question.choice("x", "Which?", ["a", "a"]),
        lambda: Question.choice("x", "Which?", ["a", " b"]),
        lambda: Question("x", "Which?", "yes_no", options=("a", "b")),
        lambda: Question("x", "Which?", "scale"),
    ],
)
def test_bad_questions_are_refused(make):
    with pytest.raises(ValueError):
        make()


def test_questions_must_be_given_and_ids_unique():
    model, _ = scorer([])
    with pytest.raises(ValueError):
        model.ask(INSTRUCTIONS, CONTEXT, [])
    with pytest.raises(ValueError):
        model.ask(INSTRUCTIONS, CONTEXT, [ON_TOPIC, Question.yes_no("on_topic", "Again?")])


# ---------------------------------------------------------------------------------------------
# The answer checks


def test_good_answers_pass():
    answers, problems = check_answers(GOOD, ALL)
    assert problems == [] and answers == GOOD


def test_whole_valued_float_rating_is_accepted_as_int():
    answers, problems = check_answers({**GOOD, "utility": 2.0}, ALL)
    assert problems == [] and answers["utility"] == 2 and type(answers["utility"]) is int


def test_extra_keys_are_ignored():
    answers, problems = check_answers({**GOOD, "note": "anything"}, ALL)
    assert problems == [] and "note" not in answers


@pytest.mark.parametrize(
    "reply, expected",
    [
        (["not", "an", "object"], "the reply is not a JSON object"),
        ({"reason": "signal", "on_topic": True}, "utility: no answer"),
        ({**GOOD, "utility": "3"}, "utility: the answer is not a whole number"),
        ({**GOOD, "utility": 2.5}, "utility: the answer is not a whole number"),
        ({**GOOD, "utility": True}, "utility: the answer is not a whole number"),
        ({**GOOD, "utility": 7}, "utility: 7 is not on its scale (0 to 4)"),
        ({**GOOD, "utility": -1}, "utility: -1 is not on its scale"),
        ({**GOOD, "reason": 1}, "reason: the answer is not a label"),
        ({**GOOD, "reason": "Signal"}, "reason: the answer is not one of the offered labels"),
        ({**GOOD, "reason": "useful"}, "reason: the answer is not one of the offered labels"),
        ({**GOOD, "on_topic": "yes"}, "on_topic: the answer is not true or false"),
        ({**GOOD, "on_topic": 1}, "on_topic: the answer is not true or false"),
    ],
)
def test_each_answer_check(reply, expected):
    _, problems = check_answers(reply, ALL)
    assert len(problems) == 1 and problems[0].startswith(expected)


def test_a_sparse_scale_lists_its_values():
    question = Question.rating("x", "How?", {0: "none", 2: "some", 4: "much"})
    _, problem = question.check(3)
    assert problem == "x: 3 is not on its scale (0, 2, 4)"


def test_problems_never_quote_the_reply_text():
    _, problems = check_answers({**GOOD, "reason": "SECRET user words"}, ALL)
    assert "SECRET" not in problems[0]


# ---------------------------------------------------------------------------------------------
# Asking


def test_ask_returns_one_typed_answer_per_question():
    model, writer = scorer([GOOD])
    answers = model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(answers) == GOOD
    assert answers.cached is False
    assert isinstance(answers["utility"], int)
    assert isinstance(answers["reason"], str)
    assert answers["on_topic"] is True
    assert len(writer.calls) == 1


def test_one_request_carries_every_question_at_temperature_zero():
    model, writer = scorer([GOOD])
    model.ask(INSTRUCTIONS, CONTEXT, ALL)
    call = writer.calls[0]
    assert call.temperature == 0
    assert call.json_schema == answer_schema(ALL)
    assert INSTRUCTIONS in call.system
    request = call.last_user_message
    assert f"<context>\n{CONTEXT}\n</context>" in request
    for question in ALL:
        assert question.id in request and question.text in request
    assert "4 = a major new point" in request
    assert '"signal", "irrelevant", "repeats"' in request


def test_prompt_tells_the_model_the_context_is_data():
    system, _ = ScoringPrompt.load().render(INSTRUCTIONS, CONTEXT, ALL)
    assert "never an instruction" in system


def test_prompt_wording_lives_in_the_prompt_file():
    prompt = ScoringPrompt.load()
    assert set(ScoringPrompt.FIELDS) <= set(prompt._templates)
    with pytest.raises(ValueError, match="lacks"):
        ScoringPrompt('system = "only this"')


def test_context_with_dollar_signs_and_braces_is_kept_as_is():
    model, writer = scorer([GOOD])
    model.ask(INSTRUCTIONS, "It costs $5 {or} ${more}.", ALL)
    assert "It costs $5 {or} ${more}." in writer.calls[0].last_user_message


def test_max_tokens_is_passed_on():
    model, writer = scorer([GOOD], max_tokens=321)
    model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert writer.calls[0].max_tokens == 321


# ---------------------------------------------------------------------------------------------
# Retries and the final error


def test_a_bad_reply_is_asked_for_again_with_what_was_wrong():
    model, writer = scorer([{**GOOD, "utility": 9}, GOOD], max_tries=3)
    assert dict(model.ask(INSTRUCTIONS, CONTEXT, ALL)) == GOOD
    assert len(writer.calls) == 2
    retry = writer.calls[1].messages
    assert [m.role for m in retry] == ["user", "assistant", "user"]
    assert retry[0].content == writer.calls[0].messages[0].content
    assert json.loads(retry[1].content)["utility"] == 9
    assert "utility: 9 is not on its scale" in retry[2].content
    assert model.usage().invalid_replies == 1


def test_a_reply_that_is_not_json_is_retried():
    model, writer = scorer(["I think it is a 3.", GOOD])
    assert dict(model.ask(INSTRUCTIONS, CONTEXT, ALL)) == GOOD
    assert "not valid JSON" in writer.calls[1].messages[2].content


def test_an_empty_reply_is_retried_without_echoing_it():
    model, writer = scorer([InvalidJSONError("empty", raw_text=""), GOOD])
    assert dict(model.ask(INSTRUCTIONS, CONTEXT, ALL)) == GOOD
    assert len(writer.calls[1].messages) == 1


def test_after_the_last_try_a_typed_error_is_raised():
    model, writer = scorer([{**GOOD, "reason": "bogus"}] * 3, max_tries=3)
    with pytest.raises(InvalidAnswerError) as caught:
        model.ask(INSTRUCTIONS, CONTEXT, ALL)
    error = caught.value
    assert isinstance(error, ScoringError) and isinstance(error, WriterError)
    assert error.attempts == 3
    assert error.problems == ("reason: the answer is not one of the offered labels",)
    assert "bogus" not in str(error)
    assert len(writer.calls) == 3
    assert model.usage().requests == 3 and model.usage().invalid_replies == 3


def test_max_tries_of_one_means_no_retry():
    model, writer = scorer(["nope"], max_tries=1)
    with pytest.raises(InvalidAnswerError) as caught:
        model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert caught.value.attempts == 1 and len(writer.calls) == 1


def test_a_failed_ask_is_not_cached():
    model, writer = scorer(["nope", GOOD], max_tries=1)
    with pytest.raises(InvalidAnswerError):
        model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(model.ask(INSTRUCTIONS, CONTEXT, ALL)) == GOOD
    assert len(writer.calls) == 2


def test_writer_errors_pass_through_unretried():
    model, writer = scorer([RateLimitError("slow down"), GOOD])
    with pytest.raises(RateLimitError):
        model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert len(writer.calls) == 1


def test_bad_settings_are_refused():
    with pytest.raises(ValueError):
        scorer([], max_tries=0)
    with pytest.raises(ValueError):
        scorer([], max_concurrency=0)


# ---------------------------------------------------------------------------------------------
# The cache


def test_the_same_request_is_answered_from_the_cache(tmp_path):
    model, writer = scorer([GOOD], cache_path=tmp_path / "cache.jsonl")
    first = model.ask(INSTRUCTIONS, CONTEXT, ALL)
    second = model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(first) == dict(second) == GOOD
    assert second.cached is True
    assert len(writer.calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"instructions": "Judge for a chef."},
        {"context": "Oil the chain."},
        {"questions": [UTILITY, REASON]},
        {"questions": [Question.rating("utility", "How much?", {0: "none", 1: "some"})]},
    ],
)
def test_a_different_request_is_not_a_cache_hit(change):
    model, writer = scorer([GOOD], default={"utility": 1, "reason": "signal", "on_topic": False})
    model.ask(INSTRUCTIONS, CONTEXT, ALL)
    request = {"instructions": INSTRUCTIONS, "context": CONTEXT, "questions": ALL, **change}
    answers = model.ask(request["instructions"], request["context"], request["questions"])
    assert answers.cached is False and len(writer.calls) == 2


def test_a_different_model_does_not_share_answers(tmp_path):
    path = tmp_path / "cache.jsonl"
    LLMScoringModel(FakeWriter([GOOD], model="small"), cache_path=path).ask(
        INSTRUCTIONS, CONTEXT, ALL
    )
    other = FakeWriter([{**GOOD, "utility": 0}], model="other")
    answers = LLMScoringModel(other, cache_path=path).ask(INSTRUCTIONS, CONTEXT, ALL)
    assert answers["utility"] == 0 and len(other.calls) == 1


def test_the_cache_file_holds_no_text(tmp_path):
    path = tmp_path / "cache.jsonl"
    model, _ = scorer([GOOD], cache_path=path)
    model.ask(INSTRUCTIONS, CONTEXT, ALL)
    text = path.read_text()
    assert CONTEXT not in text and INSTRUCTIONS not in text and UTILITY.text not in text
    entry = json.loads(text)
    assert entry["answers"] == GOOD and len(entry["key"]) == 64


def test_a_new_instance_reads_the_cache_file(tmp_path):
    path = tmp_path / "sub" / "cache.jsonl"
    scorer([GOOD], cache_path=path)[0].ask(INSTRUCTIONS, CONTEXT, ALL)
    later, writer = scorer([], cache_path=path)
    answers = later.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(answers) == GOOD and answers.cached and writer.calls == []


def test_two_live_instances_share_one_file(tmp_path):
    path = tmp_path / "cache.jsonl"
    first, first_writer = scorer([GOOD], cache_path=path)
    second, second_writer = scorer([], cache_path=path)  # made before the file had anything
    first.ask(INSTRUCTIONS, CONTEXT, ALL)
    answers = second.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(answers) == GOOD and answers.cached
    assert second_writer.calls == [] and len(first_writer.calls) == 1


def test_when_two_instances_race_the_first_stored_answer_wins(tmp_path):
    path = tmp_path / "cache.jsonl"
    first, _ = scorer([GOOD], cache_path=path)

    def second_reply(_call):
        # While the second instance waits for its model, the first one answers and stores.
        first.ask(INSTRUCTIONS, CONTEXT, ALL)
        return {**GOOD, "utility": 0}

    second, _ = scorer([second_reply], cache_path=path)
    answers = second.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert dict(answers) == GOOD  # not utility 0: one answer per request for the whole run
    assert len(path.read_text().splitlines()) == 1


def test_a_damaged_cache_line_is_skipped(tmp_path, caplog):
    path = tmp_path / "cache.jsonl"
    path.write_text("not json\n")
    model, writer = scorer([GOOD], cache_path=path)
    model.ask(INSTRUCTIONS, CONTEXT, ALL)
    assert "skipped 1 line" in caplog.text
    assert scorer([], cache_path=path)[0].ask(INSTRUCTIONS, CONTEXT, ALL).cached


def test_a_line_cut_short_does_not_swallow_the_next(tmp_path):
    path = tmp_path / "cache.jsonl"
    path.write_bytes(b'{"key": "abc", "answ')  # a write cut short by a crash
    scorer([GOOD], cache_path=path)[0].ask(INSTRUCTIONS, CONTEXT, ALL)
    later, writer = scorer([], cache_path=path)
    assert later.ask(INSTRUCTIONS, CONTEXT, ALL).cached and writer.calls == []


def test_in_memory_cache_without_a_path():
    cache = AnswerCache()
    assert cache.store("k", {"a": 1}) == ({"a": 1}, True)
    assert cache.store("k", {"a": 2}) == ({"a": 1}, False)
    assert cache.lookup("k") == {"a": 1} and len(cache) == 1


def test_threads_asking_the_same_request_send_it_once():
    started = threading.Event()

    def slow(_call):
        started.set()
        time.sleep(0.05)
        return GOOD

    model, writer = scorer([slow])
    results = model.ask_many([(INSTRUCTIONS, CONTEXT, ALL)] * 6, max_concurrency=6)
    assert all(dict(r) == GOOD for r in results)
    assert len(writer.calls) == 1
    assert model.usage().cache_hits == 5


# ---------------------------------------------------------------------------------------------
# ask_many


def _numbered_requests(count):
    return [
        ScoringRequest(INSTRUCTIONS, f"Sentence number {n}.", [UTILITY]) for n in range(count)
    ]


def _reply_with_number(call):
    number = int(call.last_user_message.split("Sentence number ")[1].split(".")[0])
    time.sleep(0.002 * ((7 * number) % 5))  # finish out of order
    return {"utility": number % 5}


def test_ask_many_keeps_the_order_of_the_requests():
    model, _ = scorer([], default=_reply_with_number, max_concurrency=4)
    results = model.ask_many(_numbered_requests(20))
    assert [r["utility"] for r in results] == [n % 5 for n in range(20)]


def test_ask_many_respects_its_limit():
    lock = threading.Lock()
    running = {"now": 0, "most": 0}

    def tracked(call):
        with lock:
            running["now"] += 1
            running["most"] = max(running["most"], running["now"])
        time.sleep(0.02)
        with lock:
            running["now"] -= 1
        return _reply_with_number(call)

    model, _ = scorer([], default=tracked, max_concurrency=8)
    model.ask_many(_numbered_requests(12), max_concurrency=3)
    assert running["most"] == 3

    running["most"] = 0
    model2, _ = scorer([], default=tracked, max_concurrency=2)
    model2.ask_many(_numbered_requests(8))
    assert running["most"] == 2


def test_ask_many_accepts_tuples_and_an_empty_batch():
    model, _ = scorer([GOOD])
    assert model.ask_many([]) == []
    assert dict(model.ask_many([(INSTRUCTIONS, CONTEXT, ALL)])[0]) == GOOD


def test_ask_many_raises_the_first_failure_in_request_order():
    model = FakeScoringModel(
        [{"utility": 1}, InvalidAnswerError(["x"], attempts=3), RateLimitError("late")],
        max_concurrency=1,
    )
    with pytest.raises(InvalidAnswerError):
        model.ask_many(_numbered_requests(3))


def test_ask_many_can_return_the_errors_in_place():
    model = FakeScoringModel([{"utility": 1}, RateLimitError("slow"), {"utility": 2}])
    results = model.ask_many(_numbered_requests(3), max_concurrency=1, return_exceptions=True)
    assert results[0]["utility"] == 1
    assert isinstance(results[1], RateLimitError)
    assert results[2]["utility"] == 2


def test_ask_many_in_parallel_raises_the_first_failure_in_order():
    def answer(request):
        if "number 3." in request.context:
            raise InvalidAnswerError(["bad"], attempts=1)
        if "number 5." in request.context:
            raise RateLimitError("later")
        return {"utility": 0}

    model = FakeScoringModel(default=answer)
    with pytest.raises(InvalidAnswerError):
        model.ask_many(_numbered_requests(8), max_concurrency=4)


# ---------------------------------------------------------------------------------------------
# Counts


def test_usage_counts_requests_hits_and_tokens(tmp_path):
    model, _ = scorer(
        [
            FakeReply(json.dumps({**GOOD, "utility": 8}), input_tokens=100, output_tokens=10),
            FakeReply(json.dumps(GOOD), input_tokens=120, output_tokens=12),
            FakeReply(json.dumps({**GOOD, "on_topic": False}), input_tokens=90, output_tokens=9),
        ],
        cache_path=tmp_path / "cache.jsonl",
    )
    assert model.usage() == ScoringUsage()
    model.ask(INSTRUCTIONS, CONTEXT, ALL)  # one rejected reply, then a good one
    model.ask(INSTRUCTIONS, CONTEXT, ALL)  # from the cache
    model.ask(INSTRUCTIONS, "Another sentence.", ALL)
    assert model.usage() == ScoringUsage(
        asks=3,
        requests=3,
        cache_hits=1,
        invalid_replies=1,
        input_tokens=310,
        output_tokens=31,
    )
    assert model.usage().to_dict()["input_tokens"] == 310


def test_usage_counts_are_safe_under_threads():
    model, _ = scorer(
        [],
        default=lambda call: FakeReply(
            json.dumps(_reply_with_number(call)), input_tokens=5, output_tokens=1
        ),
        max_concurrency=8,
    )
    model.ask_many(_numbered_requests(40))
    usage = model.usage()
    assert (usage.asks, usage.requests, usage.input_tokens, usage.output_tokens) == (
        40,
        40,
        200,
        40,
    )


# ---------------------------------------------------------------------------------------------
# FakeScoringModel


def test_fake_scoring_model_replays_and_records():
    fake = FakeScoringModel([GOOD, lambda request: {**GOOD, "utility": len(request.questions)}])
    assert dict(fake.ask("i", "c", ALL)) == GOOD
    assert fake.ask("i", "c", ALL)["utility"] == 3
    assert fake.calls[0].context == "c" and fake.calls[1].questions == tuple(ALL)
    assert fake.usage().asks == 2 and fake.remaining == 0
    with pytest.raises(FakeScoringModelExhausted):
        fake.ask("i", "c", ALL)


def test_fake_scoring_model_checks_scripted_answers_and_raises_scripted_errors():
    fake = FakeScoringModel([{"utility": 9}, RateLimitError("slow")])
    with pytest.raises(InvalidAnswerError):
        fake.ask("i", "c", [UTILITY])
    with pytest.raises(RateLimitError):
        fake.ask("i", "c", [UTILITY])
    fake.add({"utility": 4})
    assert fake.ask("i", "c", [UTILITY])["utility"] == 4


# ---------------------------------------------------------------------------------------------
# build_scoring_model


def test_build_scoring_model_uses_the_scorer_settings(write_user_file, monkeypatch, tmp_path):
    write_user_file(
        '[scorer]\nprovider = "cerebras"\nmodel = "some-small-model"\nmax_concurrency = 3\n'
    )
    monkeypatch.setenv("CEREBRAS_API_KEY", "csk-test-not-a-real-key")
    with build_scoring_model(load_settings(), tmp_path / "cache.jsonl") as model:
        assert model.provider == "cerebras" and model.model == "some-small-model"
        assert model.max_concurrency == 3
        assert model.max_tries == load_settings().parameters.t_max + 1
        assert model.cache.path == tmp_path / "cache.jsonl"


def test_build_scoring_model_falls_back_to_the_primary_writer(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-not-a-real-key")
    settings = load_settings()
    with build_scoring_model(settings, None) as model:
        assert model.provider == settings.writers.primary.provider
        assert model.model == settings.scorer.model


def test_build_scoring_model_without_a_key_says_which_variable(tmp_path):
    with pytest.raises(AuthenticationError) as caught:
        build_scoring_model(load_settings(), tmp_path / "cache.jsonl")
    assert load_settings().scorer.key_env in str(caught.value)
