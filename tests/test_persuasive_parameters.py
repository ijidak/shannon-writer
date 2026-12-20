"""The limits of the persuasive flow (Table 3): PersuasiveParameters, its precedence rule (PJ-5)
and the size of the starting outline (Equation 1). No model is called."""

from __future__ import annotations

import pytest

from shannon_writer.config import defaults
from shannon_writer.config.settings import load_settings
from shannon_writer.persuasive.parameters import PersuasiveParameters, starting_outline_size

WHOLE = (
    "max_starts",
    "max_rounds",
    "answers_per_question",
    "pause_every",
    "max_revisions",
    "length",
    "min_truths",
)

# ---- the defaults ----------------------------------------------------------------------------


def test_the_defaults_are_table_3():
    p = PersuasiveParameters()
    assert (p.max_starts, p.max_rounds, p.answers_per_question) == (3, 3, 1)
    assert (p.pause_every, p.max_revisions, p.length) == (20, 2, 8)
    assert (p.accept_rate, p.min_truths) == (0.4, 3)
    assert p.problems() == []


def test_the_dataclass_defaults_are_the_settings_defaults():
    assert PersuasiveParameters().to_dict() == defaults.DEFAULT_PERSUASIVE


def test_the_settings_start_from_the_same_defaults():
    assert PersuasiveParameters.resolve(settings=load_settings().persuasive) == (
        PersuasiveParameters()
    )


def test_it_round_trips_through_json():
    p = PersuasiveParameters(max_starts=5, accept_rate=0.25)
    assert PersuasiveParameters.from_json(p.to_json()) == p
    with pytest.raises(ValueError, match="unknown key.*bogus"):
        PersuasiveParameters.from_dict({"bogus": 1})


# ---- ranges ----------------------------------------------------------------------------------


@pytest.mark.parametrize("name", WHOLE)
@pytest.mark.parametrize("bad", [0, -1, 2.5, "3", True, None])
def test_each_whole_number_must_be_one_or_more(name, bad):
    found = PersuasiveParameters(**{name: bad}).problems()
    assert len(found) == 1
    assert found[0].startswith(f"{name} must be a whole number of 1 or more")


@pytest.mark.parametrize("name", WHOLE)
def test_one_is_the_smallest_whole_number_allowed(name):
    assert PersuasiveParameters(**{name: 1}).problems() == []


@pytest.mark.parametrize("bad", [-0.1, 1, 1.0, 1.5, float("nan"), float("inf"), "0.4", True, None])
def test_the_accept_rate_runs_from_zero_up_to_but_not_including_one(bad):
    found = PersuasiveParameters(accept_rate=bad).problems()
    assert len(found) == 1
    assert found[0].startswith("accept_rate must be a number from 0 up to but not including 1")


@pytest.mark.parametrize("good", [0, 0.0, 0.4, 0.999999])
def test_accept_rates_inside_the_range_are_fine(good):
    assert PersuasiveParameters(accept_rate=good).problems() == []


def test_every_bad_value_is_named():
    found = PersuasiveParameters(max_starts=0, length=-2, accept_rate=1).problems()
    assert [line.split()[0] for line in found] == ["max_starts", "length", "accept_rate"]


# ---- the three places a value can come from (PJ-5) -------------------------------------------


def test_with_nothing_set_anywhere_the_built_in_defaults_apply():
    assert PersuasiveParameters.resolve() == PersuasiveParameters()


def test_the_settings_alone_set_a_value():
    p, where = PersuasiveParameters.resolve_with_sources(settings={"max_starts": 5})
    assert p.max_starts == 5 and where["max_starts"] == "settings"
    assert where["max_rounds"] == "default"


def test_the_project_beats_the_settings():
    p, where = PersuasiveParameters.resolve_with_sources(
        project={"max_starts": 4}, settings={"max_starts": 5, "max_rounds": 6}
    )
    assert (p.max_starts, p.max_rounds) == (4, 6)
    assert (where["max_starts"], where["max_rounds"]) == ("project", "settings")


def test_the_run_beats_the_project_and_the_settings():
    p, where = PersuasiveParameters.resolve_with_sources(
        run={"max_starts": 2},
        project={"max_starts": 4, "length": 12},
        settings={"max_starts": 5, "length": 9, "pause_every": 7},
    )
    assert (p.max_starts, p.length, p.pause_every) == (2, 12, 7)
    assert (where["max_starts"], where["length"], where["pause_every"]) == (
        "run",
        "project",
        "settings",
    )


def test_a_value_the_run_leaves_out_is_not_hidden_by_the_run():
    p = PersuasiveParameters.resolve(run={"length": 3}, project={"max_rounds": 5})
    assert (p.length, p.max_rounds) == (3, 5)


def test_a_loaded_settings_object_can_be_the_settings_level(write_user_file):
    write_user_file("[persuasive]\nmax_starts = 6\nlength = 10\n")
    settings = load_settings()
    p = PersuasiveParameters.resolve(run={"length": 4}, settings=settings.persuasive)
    assert (p.max_starts, p.length) == (6, 4)


def test_an_unknown_name_is_refused_and_the_level_is_named():
    with pytest.raises(ValueError, match="from the project.*max_start"):
        PersuasiveParameters.resolve(project={"max_start": 4})


def test_a_bad_value_is_refused_and_the_level_that_gave_it_is_named():
    with pytest.raises(ValueError, match=r"max_starts must be.*\(from the run\)"):
        PersuasiveParameters.resolve(run={"max_starts": 0}, project={"max_starts": 4})
    with pytest.raises(ValueError, match=r"accept_rate must be.*\(from the project\)"):
        PersuasiveParameters.resolve(project={"accept_rate": 1})


def test_a_bad_value_that_a_nearer_level_overrides_is_not_an_error():
    p = PersuasiveParameters.resolve(run={"max_starts": 2}, settings={"max_starts": 0})
    assert p.max_starts == 2


# ---- Equation 1: the size of the starting outline --------------------------------------------


def test_at_the_defaults_the_outline_starts_with_four_truths():
    assert PersuasiveParameters().starting_outline_size(10) == 4  # 8 * 0.6 - 0.4 = 4.4
    assert starting_outline_size(10, length=8, accept_rate=0.4, min_truths=3) == 4


def test_the_project_having_few_truths_binds():
    p = PersuasiveParameters()
    assert p.starting_outline_size(3) == 3
    assert p.starting_outline_size(4) == 4
    assert p.starting_outline_size(5) == 4
    assert p.starting_outline_size(0) == 0


def test_the_minimum_binds_when_the_length_is_short():
    p = PersuasiveParameters(length=2)  # 2 * 0.6 - 0.4 = 0.8, which rounds to 1
    assert p.starting_outline_size(10) == 3
    assert PersuasiveParameters(length=2, min_truths=5).starting_outline_size(10) == 5


def test_the_rounded_length_binds_when_it_exceeds_the_minimum():
    assert PersuasiveParameters(length=20).starting_outline_size(100) == 12  # 12 - 0.4 = 11.6
    assert PersuasiveParameters(length=20, min_truths=15).starting_outline_size(100) == 15


def test_the_limit_of_the_project_beats_the_minimum():
    # A project with fewer truths than the minimum cannot be asked for more than it has.
    assert PersuasiveParameters(min_truths=6).starting_outline_size(4) == 4


def test_halves_round_up_not_to_the_nearest_even_number():
    # 8 * 0.5 - 0.5 = 3.5: round() gives 4 (even) and so does round-half-up.
    p = PersuasiveParameters(length=8, accept_rate=0.5, min_truths=1)
    assert p.starting_outline_size(100) == 4
    # 6 * 0.5 - 0.5 = 2.5: round() gives 2 (even); half up gives 3.
    q = PersuasiveParameters(length=6, accept_rate=0.5, min_truths=1)
    assert q.starting_outline_size(100) == 3
    # 2 * 0.5 - 0.5 = 0.5: round() gives 0; half up gives 1.
    r = PersuasiveParameters(length=2, accept_rate=0.5, min_truths=1)
    assert r.starting_outline_size(100) == 1


def test_rounding_is_exact_for_rates_a_float_cannot_hold():
    # 0.1 is not exact in binary; read as the decimal 0.1, 15 * 0.9 - 0.1 = 13.4 exactly.
    assert starting_outline_size(100, length=15, accept_rate=0.1, min_truths=1) == 13
    # 5 * 0.7 - 0.3 = 3.2.
    assert starting_outline_size(100, length=5, accept_rate=0.3, min_truths=1) == 3
    # 3 * 0.9 - 0.1 = 2.6 and 1 * 0.5 - 0.5 = 0 (a half that float arithmetic can miss).
    assert starting_outline_size(100, length=3, accept_rate=0.1, min_truths=1) == 3
    assert starting_outline_size(100, length=1, accept_rate=0.5, min_truths=1) == 1


def test_a_zero_accept_rate_asks_for_the_whole_length():
    assert PersuasiveParameters(accept_rate=0).starting_outline_size(100) == 8


def test_the_method_refuses_out_of_range_values_and_the_function_refuses_negative_truths():
    with pytest.raises(ValueError, match="accept_rate"):
        PersuasiveParameters(accept_rate=1).starting_outline_size(10)
    with pytest.raises(ValueError, match="negative"):
        starting_outline_size(-1, length=8, accept_rate=0.4, min_truths=3)
