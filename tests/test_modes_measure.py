"""Tests for Stage 1 of the edit loop (modes/measure.py), with the fake scoring model."""

from __future__ import annotations

from importlib import resources

import pytest

from shannon_writer.core import (
    UTILITY_SCALE,
    Brief,
    DisjointednessScorer,
    KeyPoint,
    Measurement,
    Measurer,
    Metric,
    Outline,
    OutlineSection,
    PairTable,
    Parameters,
    Reason,
    ScoringFault,
    Structure,
    UtilityScore,
    UtilityScorer,
)
from shannon_writer.models import FakeScoringModel, InvalidAnswerError
from shannon_writer.modes.measure import (
    ANCHOR_SCORE,
    UTILITY_VALUES,
    MeasurePrompts,
    ModelDisjointednessScorer,
    ModelMeasurer,
    ModelUtilityScorer,
)

BRIEF = Brief(
    form="how-to article",
    reader_goal="Keep a basil plant alive.",
    reader="A first-time plant owner.",
    reader_knows="Plants need water.",
    reader_wants="How much sun basil needs.",
    title="An old working title",
)

# Title, heading 1 with two body paragraphs, heading 2 with one.
TEXTS = [
    ("title", ["Keeping basil alive"]),
    ("heading", ["Light"]),
    ("body", ["Basil wants six hours of sun.", "A south window is best."]),  # p2: s3, s4
    ("body", ["Turn the pot every week.", "The Eiffel Tower is tall."]),  # p3: s5, s6
    ("heading", ["Water"]),
    ("body", ["Water when the soil is dry."]),  # p5: s8
]


def make_structure() -> Structure:
    return Structure.from_texts(TEXTS)


def make_outline() -> Outline:
    return Outline(
        Metric("Advice the reader can act on.", UTILITY_SCALE, "m1"),
        (
            OutlineSection("Keeping basil alive", "Basil is easy.", (), 10),
            OutlineSection(
                "Light",
                "Basil needs sun.",
                (KeyPoint("k1", "Six hours of sun", 2), KeyPoint("k2", "Turn the pot", 1)),
                40,
            ),
            OutlineSection("Water", "Water with care.", (KeyPoint("k3", "Water when dry", 2),), 20),
        ),
    )


def sentence_of(request) -> str:
    """The sentence a utility request judges: the context ends with it."""
    return request.context.rstrip().splitlines()[-1]


def utility_responder(answers_by_sentence, default=None):
    """Answer each utility request from a table keyed by the sentence's text.

    Each entry is the gain, or a dict of answers. Unlisted questions get a neutral answer, and
    a second look at a key point is answered "not conveyed".
    """
    default = default if default is not None else {"gain": 3}

    def respond(request):
        if is_second_look(request):
            return no_second_look(request)
        given = answers_by_sentence.get(sentence_of(request), default)
        given = {"gain": given} if isinstance(given, int) else dict(given)
        out = {}
        for question in request.questions:
            if question.id in given:
                out[question.id] = given[question.id]
            elif question.kind == "rating":
                out[question.id] = 0
            elif question.kind == "choice":
                out[question.id] = (
                    question.options[-1] if question.id == "repeats" else "irrelevant"
                )
            else:
                out[question.id] = False
        return out

    return respond


def disjointedness_responder(rating_by_pair=None, default=5):
    """Answer each disjointedness request: the rating for the (first, second) texts, by position."""
    rating_by_pair = rating_by_pair or {}

    def respond(request):
        context = request.context + "\n"
        for (first, second), rating in rating_by_pair.items():
            a, b = context.find("\n" + first + "\n"), context.find("\n" + second + "\n")
            if 0 <= a < b:
                return {"disjointedness": rating}
        return {"disjointedness": default}

    return respond


def is_second_look(request) -> bool:
    return {q.id for q in request.questions} == {"conveyed", "carrier"}


def no_second_look(request):
    """The section does not convey the key point."""
    return {"conveyed": False, "carrier": "none"}


def router(utility=None, disjointedness=None, second_look=None):
    """One responder for every kind of request."""
    utility = utility or utility_responder({})
    disjointedness = disjointedness or disjointedness_responder()
    second_look = second_look or no_second_look

    def respond(request):
        ids = {q.id for q in request.questions}
        if "gain" in ids:
            return utility(request)
        return second_look(request) if is_second_look(request) else disjointedness(request)

    return respond


class CountingFake(FakeScoringModel):
    """A FakeScoringModel that also records each ask_many batch."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.batches: list[int] = []

    def ask_many(self, requests, **kwargs):
        requests = list(requests)
        self.batches.append(len(requests))
        return super().ask_many(requests, **kwargs)


def score_one(answers, structure=None, outline=None):
    """Score the structure, answering every sentence with ``answers``; return s4's score."""
    model = FakeScoringModel(default=utility_responder({}, default=answers))
    scores = ModelUtilityScorer(model).score(
        structure or make_structure(), BRIEF, outline or make_outline()
    )
    return scores["s4"]


# ------------------------------------------------------------------------------- the prompts


def test_prompt_file_ships_with_the_package_and_loads():
    path = resources.files("shannon_writer.modes").joinpath("prompts/measure.toml")
    assert path.is_file()
    prompts = MeasurePrompts.load()
    assert len(prompts["utility.gain.steps"]) == 5
    assert len(prompts["disjointedness.rating.steps"]) == 11  # 0 to 10
    assert ModelDisjointednessScorer(FakeScoringModel(), prompts).steps == 11


def shipped_text() -> str:
    return resources.files("shannon_writer.modes").joinpath("prompts/measure.toml").read_text()


def with_disjointedness_steps(steps: list[str]) -> str:
    """The shipped prompt file with its disjointedness steps replaced."""
    text = shipped_text()
    head, rest = text.split("[disjointedness.rating]", 1)
    question = rest.split("steps = [", 1)[0]
    lines = "".join(f'  "{step}",\n' for step in steps)
    return f"{head}[disjointedness.rating]{question}steps = [\n{lines}]\n"


def test_prompt_file_needs_five_gain_steps_and_every_field():
    text = shipped_text()
    with pytest.raises(ValueError, match="needs 5 lines"):
        MeasurePrompts(text.replace('  "one new fact, step or reason', '  # "'))
    with pytest.raises(ValueError, match="not_given"):
        MeasurePrompts(text.replace("not_given =", "not_given_x ="))
    with pytest.raises(ValueError, match="at least 3 lines"):
        MeasurePrompts(with_disjointedness_steps(["expected", "unexpected"]))
    with pytest.raises(ValueError, match="second_look.conveyed.question"):
        MeasurePrompts(text.replace("[second_look.conveyed]", "[second_look.conveyed_x]"))
    with pytest.raises(ValueError, match="second_look.carrier.none"):
        end = "\n\n[disjointedness]"
        MeasurePrompts(text.replace(f'none = "none"{end}', f'none = "7"{end}'))


def test_the_disjointedness_scale_comes_from_the_prompt_file():
    prompts = MeasurePrompts(with_disjointedness_steps(["expected", "half", "unexpected"]))
    model = FakeScoringModel([{"disjointedness": 1}, {"disjointedness": 2}], max_concurrency=1)
    scorer = ModelDisjointednessScorer(model, prompts)
    assert scorer.score([("a", "b"), ("b", "c")], BRIEF) == [0.5, 1.0]
    assert model.calls[0].questions[0].values == (0, 1, 2)


def test_utility_scale_is_gain_minus_the_cost_of_attention():
    assert tuple(point.value for point in UTILITY_SCALE) == UTILITY_VALUES == (-1, 0, 1, 2, 3)
    assert Metric("m", UTILITY_SCALE, "v").problems() == []


def test_components_satisfy_their_interfaces():
    model = FakeScoringModel()
    assert isinstance(ModelUtilityScorer(model), UtilityScorer)
    assert isinstance(ModelDisjointednessScorer(model), DisjointednessScorer)
    assert isinstance(ModelMeasurer.from_scoring_model(model), Measurer)


# ------------------------------------------------------------------------------- utility


@pytest.mark.parametrize(
    ("gain", "utility", "signal"),
    [(0, -1, False), (1, 0, False), (2, 1, True), (3, 2, True), (4, 3, True)],
)
def test_utility_is_gain_minus_one_and_above_zero_is_signal(gain, utility, signal):
    score = score_one({"gain": gain, "reason": "irrelevant"})
    assert score.utility == utility
    assert score.is_signal is signal
    assert score.reason is (Reason.SIGNAL if signal else Reason.IRRELEVANT)


def test_a_signal_sentence_ignores_the_noise_reason():
    score = score_one({"gain": 3, "reason": "repeats", "repeats": "1"})
    assert score == UtilityScore(2, Reason.SIGNAL)


@pytest.mark.parametrize("reason", [Reason.IRRELEVANT, Reason.KNOWN])
def test_noise_takes_the_reason_given(reason):
    score = score_one({"gain": 0, "reason": reason.value, "repeats": "1"})
    assert score == UtilityScore(-1, reason)  # a repeat named under another reason is ignored


def test_repeats_names_the_earlier_sentence_by_its_number():
    # s5 is the third body sentence; "1" is s3 and "2" is s4.
    model = FakeScoringModel(
        default=utility_responder(
            {"Turn the pot every week.": {"gain": 1, "reason": "repeats", "repeats": "2"}}
        )
    )
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert scores["s5"] == UtilityScore(0, Reason.REPEATS, repeats="s4")


def test_repeats_with_no_sentence_named_falls_back_to_irrelevant():
    score = score_one({"gain": 0, "reason": "repeats", "repeats": "none"})
    assert score == UtilityScore(-1, Reason.IRRELEVANT)


def test_the_first_body_sentence_has_nothing_to_repeat():
    model = FakeScoringModel(
        default=utility_responder(
            {"Basil wants six hours of sun.": {"gain": 0, "reason": "repeats"}}
        )
    )
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    first = next(c for c in model.calls if sentence_of(c) == "Basil wants six hours of sun.")
    assert "repeats" not in {q.id for q in first.questions}
    assert scores["s3"] == UtilityScore(-1, Reason.IRRELEVANT)


def test_repeat_choices_are_the_earlier_body_sentences_and_none():
    model = FakeScoringModel(default=utility_responder({}))
    ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    by_sentence = {sentence_of(c): c for c in model.calls}
    question = next(
        q for q in by_sentence["Water when the soil is dry."].questions if q.id == "repeats"
    )
    assert question.options == ("1", "2", "3", "4", "none")
    reason = next(
        q for q in by_sentence["Water when the soil is dry."].questions if q.id == "reason"
    )
    assert reason.options == ("irrelevant", "repeats", "known")


def test_key_points_are_asked_per_key_point_of_the_section_and_named_for_signal():
    model = FakeScoringModel(
        default=utility_responder(
            {
                "Basil wants six hours of sun.": {"gain": 4, "key_point_1": True},
                "Turn the pot every week.": {"gain": 3, "key_point_1": True, "key_point_2": True},
                "The Eiffel Tower is tall.": {"gain": 0, "key_point_2": True},
                "Water when the soil is dry.": {"gain": 3, "key_point_1": True},
            }
        )
    )
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert scores["s3"].key_points == ("k1",)
    assert scores["s5"].key_points == ("k1", "k2")
    assert scores["s6"].key_points == ()  # noise names no key points
    assert scores["s8"].key_points == ("k3",)  # section 2's first key point
    by_sentence = {sentence_of(c): c for c in model.calls}
    asked = {q.id for q in by_sentence["Water when the soil is dry."].questions}
    assert asked == {"gain", "reason", "repeats", "key_point_1"}


def test_anchors_get_a_fixed_score_without_a_request():
    model = CountingFake(default=utility_responder({}))
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert list(scores) == [s.id for s in make_structure().sentences]
    for anchor_id in ("s1", "s2", "s7"):
        assert scores[anchor_id] == ANCHOR_SCORE
    assert sum(not is_second_look(call) for call in model.calls) == 5  # the five body sentences
    # In one parallel batch; then one second look for each of the three uncredited key points.
    assert model.batches == [5, 3]


def test_utility_context_holds_the_brief_the_key_points_and_the_numbered_text():
    model = FakeScoringModel(default=utility_responder({}))
    ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    request = next(c for c in model.calls if sentence_of(c) == "The Eiffel Tower is tall.")
    context = request.context
    for text in (
        "how-to article",
        "Keep a basil plant alive.",
        "Advice the reader can act on.",
        "Plants need water.",
        "How much sun basil needs.",
        "A first-time plant owner.",
        "1. Six hours of sun",
        "2. Turn the pot",
        "# Keeping basil alive",
        "## Light",
        "[1] Basil wants six hours of sun. [2] A south window is best.",
        "[3] Turn the pot every week.",
    ):
        assert text in context
    assert context.rstrip().endswith("The Eiffel Tower is tall.")
    assert "Water when the soil is dry." not in context  # nothing after the sentence
    # The brief and the text are data: none of it is in the instructions or the questions.
    wording = request.instructions + " ".join(q.text for q in request.questions)
    for text in ("basil", "Basil", "Eiffel", "Plants need water", "Six hours of sun"):
        assert text not in wording


def test_an_empty_answer_of_the_brief_is_marked_not_given():
    model = FakeScoringModel(default=utility_responder({}))
    ModelUtilityScorer(model).score(make_structure(), Brief(reader_goal="g"), make_outline())
    assert "What the reader already knows: (not given)" in model.calls[0].context


def test_a_failed_utility_request_is_a_scoring_fault_naming_the_sentence():
    def respond(request):
        if sentence_of(request) == "Turn the pot every week.":
            return InvalidAnswerError(["gain: no answer"], attempts=3)
        return utility_responder({})(request)

    model = FakeScoringModel(default=respond)
    with pytest.raises(ScoringFault, match="sentence s5.*gain: no answer"):
        ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())


def test_a_structure_with_more_sections_than_the_outline_is_a_fault():
    outline = make_outline()
    short = Outline(outline.metric, outline.sections[:2])
    with pytest.raises(ScoringFault, match="section 2"):
        ModelUtilityScorer(FakeScoringModel(default=utility_responder({}))).score(
            make_structure(), BRIEF, short
        )


# ------------------------------------------------------------------------------- the second look

# Every sentence is useful, and the model credits no single sentence with k1 or k3; k2 is
# credited to "Turn the pot every week." as usual. "The Eiffel Tower is tall." is noise.
SPREAD = {
    "Basil wants six hours of sun.": 3,
    "A south window is best.": 3,
    "Turn the pot every week.": {"gain": 3, "key_point_2": True},
    "The Eiffel Tower is tall.": {"gain": 0, "reason": "irrelevant"},
    "Water when the soil is dry.": 3,
}


def key_point_of(request) -> str:
    """The key point a second look asks about: the line after its label in the context."""
    lines = request.context.splitlines()
    return lines[lines.index("The key point to look for:") + 1]


def second_look_responder(answers_by_key_point):
    """Answer each second look from a table keyed by the key point's statement."""

    def respond(request):
        given = answers_by_key_point.get(key_point_of(request))
        if given is None:
            return no_second_look(request)
        conveyed, carrier = given
        return {"conveyed": conveyed, "carrier": carrier}

    return respond


def spread_model(second_look):
    return CountingFake(
        default=router(utility_responder(SPREAD), second_look=second_look_responder(second_look))
    )


def second_looks(model):
    return [call for call in model.calls if is_second_look(call)]


def test_a_key_point_spread_over_two_sentences_is_credited_to_the_one_named():
    """No sentence states "Six hours of sun" alone, but the section conveys it: the sentence
    the model names is credited, so the key point is not missing (ME-4)."""
    model = spread_model({"Six hours of sun": (True, "2"), "Water when dry": (True, "1")})
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert scores["s3"].key_points == ()
    assert scores["s4"].key_points == ("k1",)  # sentence 2 of the section "Light"
    assert scores["s5"].key_points == ("k2",)
    assert scores["s8"].key_points == ("k3",)  # sentence 1 of the section "Water"
    assert [key_point_of(call) for call in second_looks(model)] == [
        "Six hours of sun",
        "Water when dry",
    ]
    assert model.batches == [5, 2]  # the sentences, then the two second looks together

    measurer = ModelMeasurer.from_scoring_model(
        spread_model({"Six hours of sun": (True, "2"), "Water when dry": (True, "1")}),
        Parameters(),
    )
    measurement = measurer.measure(make_structure(), BRIEF, make_outline())
    assert measurement.missing_key_points == ()
    assert measurement.structure.sentence("s4").key_points == ("k1",)


def test_a_second_look_adds_to_the_key_points_a_sentence_already_conveys():
    model = spread_model({"Six hours of sun": (True, "3")})
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert scores["s5"].key_points == ("k2", "k1")


@pytest.mark.parametrize(
    "answer",
    [(False, "none"), (True, "none"), (False, "1")],
    ids=["not conveyed", "conveyed but no sentence named", "a sentence named but not conveyed"],
)
def test_a_key_point_that_is_really_absent_is_still_missing(answer):
    """Credit needs both answers: the section conveys the key point, and a sentence carries it."""
    model = spread_model({"Six hours of sun": answer, "Water when dry": answer})
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert [scores[s].key_points for s in ("s3", "s4", "s5", "s8")] == [(), (), ("k2",), ()]
    measurer = ModelMeasurer.from_scoring_model(
        spread_model({"Six hours of sun": answer, "Water when dry": answer}), Parameters()
    )
    measurement = measurer.measure(make_structure(), BRIEF, make_outline())
    assert measurement.missing_key_points == ("k1", "k3")


def test_only_the_signal_sentences_of_the_section_can_be_named():
    """The choice offered is the numbers of the section's own signal sentences, and "none"."""
    model = spread_model({})
    ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    light, water = second_looks(model)
    carrier = {q.id: q for q in light.questions}["carrier"]
    assert carrier.options == ("1", "2", "3", "none")  # not 4, the noise sentence
    assert {q.id: q for q in water.questions}["carrier"].options == ("1", "none")
    assert {q.id: q.kind for q in light.questions} == {"conveyed": "yes_no", "carrier": "choice"}


@pytest.mark.parametrize("label", ["4", "5", "0"])
def test_naming_a_sentence_that_is_not_a_signal_sentence_of_the_section_is_a_fault(label):
    """4 is the section's noise sentence; 5 would be a sentence of the next section."""
    model = spread_model({"Six hours of sun": (True, label)})
    with pytest.raises(ScoringFault, match="second look at key point k1"):
        ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())


def test_reading_a_second_look_checks_the_named_sentence_itself():
    """The check does not rest on the scoring model's own: an answer outside the offered
    sentences is refused when it is read (GL-3, IF-1)."""
    model = spread_model({})
    scorer = ModelUtilityScorer(model)
    scores = scorer.score(make_structure(), BRIEF, make_outline())
    look = scorer.second_looks(make_structure(), BRIEF, make_outline(), scores)[0]
    assert look.key_point == "k1" and dict(look.signals) == {"1": "s3", "2": "s4", "3": "s5"}
    assert scorer.read_second_look(look, {"conveyed": True, "carrier": "3"}) == "s5"
    assert scorer.read_second_look(look, {"conveyed": False, "carrier": "3"}) is None
    assert scorer.read_second_look(look, {"conveyed": True, "carrier": "none"}) is None
    for answers in (
        {"conveyed": True, "carrier": "4"},
        {"conveyed": True, "carrier": "s3"},
        {"conveyed": True},
    ):
        with pytest.raises(ScoringFault, match="not one of the section's signal sentences"):
            scorer.read_second_look(look, answers)
    with pytest.raises(ScoringFault, match="no yes or no"):
        scorer.read_second_look(look, {"conveyed": "yes", "carrier": "3"})


def test_no_second_look_is_made_when_nothing_is_missing():
    conveying = {
        "Basil wants six hours of sun.": {"gain": 4, "key_point_1": True},
        "Turn the pot every week.": {"gain": 3, "key_point_2": True},
        "Water when the soil is dry.": {"gain": 3, "key_point_1": True},
    }
    model = CountingFake(default=router(utility_responder(conveying)))
    measurement = ModelMeasurer.from_scoring_model(model, Parameters()).measure(
        make_structure(), BRIEF, make_outline()
    )
    assert measurement.missing_key_points == ()
    assert second_looks(model) == []
    assert model.batches == [5, 5]  # the sentences, then the paragraph links: nothing between


def test_a_section_with_no_signal_sentence_gets_no_second_look():
    """There is no sentence its key point could be credited to, so nothing is asked."""
    answers = {**SPREAD, "Water when the soil is dry.": {"gain": 1, "reason": "known"}}
    model = CountingFake(default=router(utility_responder(answers)))
    scores = ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    assert [key_point_of(call) for call in second_looks(model)] == ["Six hours of sun"]
    assert scores["s8"].key_points == ()


def test_second_look_context_holds_the_brief_the_key_point_and_the_numbered_section():
    model = spread_model({})
    ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())
    light, water = second_looks(model)
    for text in (
        "Form: how-to article",
        "Reader: A first-time plant owner.",
        "The reader's goal: Keep a basil plant alive.",
        "The key point to look for:\nSix hours of sun",
        "# Light",
        "[1] Basil wants six hours of sun. [2] A south window is best.",
        "[3] Turn the pot every week. [4] The Eiffel Tower is tall.",
    ):
        assert text in light.context
    assert "Water when the soil is dry." not in light.context  # only its own section
    assert "Keeping basil alive" not in light.context
    assert "# Water\n\n[1] Water when the soil is dry." in water.context
    # The brief and the text are data: none of it is in the instructions or the questions.
    wording = light.instructions + " ".join(q.text for q in light.questions)
    for text in ("basil", "Basil", "Eiffel", "Six hours of sun", "plant"):
        assert text not in wording


def test_a_failed_second_look_is_a_scoring_fault_naming_the_key_point():
    def failing(request):
        return InvalidAnswerError(["conveyed: no answer"], attempts=3)

    model = CountingFake(default=router(utility_responder(SPREAD), second_look=failing))
    with pytest.raises(ScoringFault, match="second look at key point k1.*conveyed: no answer"):
        ModelUtilityScorer(model).score(make_structure(), BRIEF, make_outline())


def test_a_second_look_in_the_opening_shows_the_title_as_the_heading():
    """The opening's own key points are the Planner's; the title stands as its heading."""
    structure = Structure.from_texts(
        [
            ("title", ["Keeping basil alive"]),
            ("body", ["Most basil dies in a month.", "Two habits prevent that."]),
            ("heading", ["Light"]),
            ("body", ["Basil wants six hours of sun."]),
        ]
    )
    outline = Outline(
        Metric("Advice the reader can act on.", UTILITY_SCALE, "m1"),
        (
            OutlineSection("Keeping basil alive", "Easy.", (KeyPoint("k0", "Two habits", 1),), 10),
            OutlineSection("Light", "Sun.", (KeyPoint("k1", "Six hours of sun", 2),), 40),
        ),
    )
    answers = {"Basil wants six hours of sun.": {"gain": 4, "key_point_1": True}}
    second_look = second_look_responder({"Two habits": (True, "2")})
    model = CountingFake(default=router(utility_responder(answers), second_look=second_look))
    scores = ModelUtilityScorer(model).score(structure, BRIEF, outline)
    (look,) = second_looks(model)
    assert "# Keeping basil alive\n\n[1] Most basil dies in a month. [2] Two habits" in look.context
    assert scores["s3"].key_points == ("k0",)


# ------------------------------------------------------------------------------- disjointedness


def test_disjointedness_is_the_rating_divided_by_four():
    model = FakeScoringModel(
        [{"disjointedness": 0}, {"disjointedness": 3}, {"disjointedness": 10}], max_concurrency=1
    )
    scores = ModelDisjointednessScorer(model).score([("a", "b"), ("b", "c"), ("c", "d")], BRIEF)
    assert scores == [0.0, 0.3, 1.0]


def test_a_verbatim_repeat_scores_zero_without_a_request():
    model = FakeScoringModel([{"disjointedness": 5}])
    scores = ModelDisjointednessScorer(model).score(
        [("Same words here.", "Same  words\nhere."), ("one", "two")], BRIEF
    )
    assert scores == [0.0, 0.5]
    assert len(model.calls) == 1


def test_equal_pairs_are_asked_once_and_position_never_enters_the_request():
    model = CountingFake(default={"disjointedness": 1})
    scorer = ModelDisjointednessScorer(model)
    assert scorer.score([("a", "b"), ("c", "d"), ("a", "b")], BRIEF) == [0.1, 0.1, 0.1]
    assert len(model.calls) == 2 and model.batches == [2]
    assert scorer.request("a", "b", BRIEF) == scorer.request("a", "b", BRIEF)


def test_disjointedness_context_holds_form_goal_title_and_the_two_texts():
    model = FakeScoringModel(default={"disjointedness": 1})
    ModelDisjointednessScorer(model).score([("First text.", "Second text.")], BRIEF)
    request = model.calls[0]
    for text in (
        "how-to article",
        "Keep a basil plant alive.",
        "An old working title",
        "First text.",
        "Second text.",
    ):
        assert text in request.context
    assert request.context.index("First text.") < request.context.index("Second text.")
    assert "Plants need water." not in request.context  # only form, goal and title (c0)
    assert "First text." not in request.instructions


def test_a_failed_disjointedness_request_is_a_scoring_fault():
    model = FakeScoringModel([InvalidAnswerError(["disjointedness: no answer"], attempts=3)])
    with pytest.raises(ScoringFault, match="pair 2"):
        ModelDisjointednessScorer(model).score([("x", "x"), ("a", "b")], BRIEF)


# ------------------------------------------------------------------------------- measure


def test_measure_scores_everything_and_leaves_the_structure_unchanged():
    structure = make_structure()
    before = structure.to_dict()
    model = CountingFake(
        default=router(
            utility_responder(
                {
                    "Basil wants six hours of sun.": {"gain": 4, "key_point_1": True},
                    "A south window is best.": 2,
                    "Turn the pot every week.": {"gain": 3, "key_point_2": True},
                    "The Eiffel Tower is tall.": {"gain": 0, "reason": "irrelevant"},
                    "Water when the soil is dry.": 3,
                }
            ),
            disjointedness_responder({("Water", "Water when the soil is dry."): 2}),
        )
    )
    measurer = ModelMeasurer.from_scoring_model(model, Parameters())
    measurement = measurer.measure(structure, BRIEF, make_outline())

    assert structure.to_dict() == before  # ME-7
    assert isinstance(measurement, Measurement)
    scored = measurement.structure
    assert scored.is_measured and scored.same_as(structure)
    assert scored.paragraph("p0").disjointedness == 1.0  # ME-5: the title gets 1
    assert scored.paragraph("p5").disjointedness == 0.2
    assert scored.paragraph("p2").disjointedness == 0.5
    assert [s.utility for s in scored.body_sentences] == [3, 1, 2, -1, 2]
    assert measurement.noise_count == 1
    assert measurement.paragraph_signal == {"p2": 4, "p3": 2, "p5": 2}
    assert measurement.missing_key_points == ("k3",)  # s8 conveys nothing it was asked about
    assert measurement == Measurement.of(scored, make_outline(), Parameters())
    # Five sentences, then the second look at k3, then five paragraph links.
    assert model.batches == [5, 1, 5]


def test_measure_gives_the_disjointedness_scorer_the_title_of_the_work():
    model = FakeScoringModel(default=router())
    ModelMeasurer.from_scoring_model(model).measure(make_structure(), BRIEF, make_outline())
    pair_requests = [c for c in model.calls if c.questions[0].id == "disjointedness"]
    assert all("Title: Keeping basil alive" in c.context for c in pair_requests)


class FixedUtility:
    """A UtilityScorer that returns given scores, to test the Measurer's own checks."""

    def __init__(self, **overrides):
        self.overrides = overrides

    def score(self, structure, brief, outline):
        scores = {s.id: UtilityScore(2, Reason.SIGNAL) for s in structure.sentences}
        scores.update(self.overrides)
        return {k: v for k, v in scores.items() if v is not None}


class FixedDisjointedness:
    def __init__(self, value=0.5):
        self.value = value

    def score(self, pairs, brief):
        return [self.value for _ in pairs]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"s4": UtilityScore(2, Reason.IRRELEVANT)}, "contradicts"),
        ({"s4": UtilityScore(-1, Reason.REPEATS, repeats="s5")}, "not an earlier sentence"),
        ({"s4": UtilityScore(2, Reason.SIGNAL, key_points=("k9",))}, "k9"),
        ({"s4": UtilityScore(5, Reason.SIGNAL)}, "not on the scale"),
        ({"s4": None}, "no utility score for sentence"),
    ],
)
def test_measure_rejects_an_invalid_utility_score(overrides, message):
    measurer = ModelMeasurer(FixedUtility(**overrides), FixedDisjointedness())
    with pytest.raises(ScoringFault, match=message):
        measurer.measure(make_structure(), BRIEF, make_outline())


@pytest.mark.parametrize("value", [1.5, -0.1, True])
def test_measure_rejects_a_disjointedness_outside_zero_to_one(value):
    measurer = ModelMeasurer(FixedUtility(), FixedDisjointedness(value))
    with pytest.raises(ScoringFault, match="disjointedness"):
        measurer.measure(make_structure(), BRIEF, make_outline())


def test_measure_needs_the_title_first():
    structure = Structure.from_texts([("body", ["No title here."])])
    with pytest.raises(ScoringFault, match="title"):
        ModelMeasurer(FixedUtility(), FixedDisjointedness()).measure(
            structure, BRIEF, make_outline()
        )


# ------------------------------------------------------------------------------- pair table


def test_pair_table_holds_exactly_the_required_pairs_in_one_batch():
    structure = make_structure()
    model = CountingFake(default=router())
    table = ModelMeasurer.from_scoring_model(model).pair_table(structure, BRIEF)
    required = PairTable.required_pairs(structure)
    assert tuple(table.scores) == required
    assert table.missing_pairs(structure) == ()
    assert model.batches == [len(required)]
    assert all(value == 0.5 for value in table.scores.values())
    # Section 1: heading p1 to p2 and p3, p2 <-> p3, p2 and p3 to heading p4. Section 2: p4 to p5.
    assert set(required) == {
        ("p1", "p2"),
        ("p1", "p3"),
        ("p2", "p3"),
        ("p3", "p2"),
        ("p2", "p4"),
        ("p3", "p4"),
        ("p4", "p5"),
    }


def test_pair_table_asks_the_same_requests_as_measure():
    structure = make_structure()
    model = FakeScoringModel(default=router())
    measurer = ModelMeasurer.from_scoring_model(model)
    measurer.measure(structure, BRIEF, make_outline())
    links = {(c.instructions, c.context) for c in model.calls if c.questions[0].id != "gain"}
    model.calls.clear()
    measurer.pair_table(structure, BRIEF)
    table = {(c.instructions, c.context) for c in model.calls}
    # The four links of the current order after the title are the same requests, so a real
    # scoring model's cache answers them.
    assert len(links & table) == 4


def test_pair_table_scores_ordered_pairs_directionally():
    structure = make_structure()
    model = FakeScoringModel(
        default=router(
            disjointedness=disjointedness_responder(
                {
                    (
                        "Basil wants six hours of sun. A south window is best.",
                        "Turn the pot every week. The Eiffel Tower is tall.",
                    ): 2
                },
                default=8,
            )
        )
    )
    table = ModelMeasurer.from_scoring_model(model).pair_table(structure, BRIEF)
    assert table.link("p2", "p3") == 0.2
    assert table.link("p3", "p2") == 0.8
