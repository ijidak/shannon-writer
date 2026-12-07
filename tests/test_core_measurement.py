"""Tests for the derived quantities, the measurement and the pair table.

The expected numbers are the ones ``system-design/worked-example.py`` prints.
"""

import itertools
from dataclasses import replace

import pytest

import worked_example
from shannon_writer.core import Measurement, PairTable, Parameters, Reason, Structure, UtilityScore
from shannon_writer.core.measurement import (
    body_utilities,
    cumulative_utility,
    mean_disjointedness,
    missing_key_points,
    noise_count,
    outside_disjointedness_band,
    outside_signal_band,
    paragraph_signals,
    signal,
    signal_smoothness,
    signal_thresholds,
    total_disjointedness,
    windowed_signal,
)

DRAFT_SIGNALS = [3, 11, 1, 1, 4, 5, 4]
FINAL_SIGNALS = [3, 2, 5, 6, 4, 5, 4]


def rises(utilities) -> int:
    """How many sentences leave cumulative utility no higher than before them."""
    totals = (0.0, *cumulative_utility(utilities))
    return sum(1 for before, after in itertools.pairwise(totals) if after <= before)


# ---------------------------------------------------------------------- on plain numbers


def test_signal_counts_only_utility_above_zero():
    assert signal([2, -1, 1]) == 3
    assert signal([3, 2, 2, 3, 1]) == 11
    assert signal([-1, 0]) == 0
    assert signal([]) == 0


def test_signal_smoothness_matches_the_worked_example():
    assert round(signal_smoothness(DRAFT_SIGNALS), 2) == 0.76
    assert round(signal_smoothness(FINAL_SIGNALS), 2) == 0.30


def test_signal_smoothness_is_zero_for_equal_or_absent_signal():
    assert signal_smoothness([4, 4, 4]) == 0
    assert signal_smoothness([]) == 0
    assert signal_smoothness([0, 0]) == 0
    assert signal_smoothness([5]) == 0


def test_windowed_signal_matches_the_worked_example():
    assert [round(v, 2) for v in windowed_signal([2, -1, 1], 3)] == [0.67]
    assert windowed_signal([2, -1, 1], 1) == (2, -1, 1)
    assert windowed_signal([2, -1, 1], 2) == (0.5, 0)
    assert windowed_signal([2, -1], 3) == ()
    with pytest.raises(ValueError):
        windowed_signal([1, 2], 0)


def test_cumulative_utility_is_a_running_total():
    assert cumulative_utility([2, -1, 1]) == (2, 1, 2)
    assert cumulative_utility([]) == ()


def test_signal_thresholds_match_the_worked_example():
    assert signal_thresholds([3, 1, 1, 11, 4, 5, 4], 0.5, 2) == (2, 8)
    assert signal_thresholds([3, 5], 0.5, 2) is None  # fewer than three body paragraphs
    assert signal_thresholds([2, 4, 6, 8], 0.5, 2) == (2.5, 10)


def test_outside_signal_band():
    signals = dict(zip("ABCDEFG", DRAFT_SIGNALS, strict=True))
    assert outside_signal_band(signals, (2, 8)) == ("B", "C", "D")
    assert outside_signal_band({"A": 2, "B": 8}, (2, 8)) == ()  # the ends are inside the band
    assert outside_signal_band(signals, None) == ()


# ---------------------------------------------------------------------- on the worked example


def test_paragraph_signals_of_the_draft():
    assert paragraph_signals(worked_example.structure()) == {
        "A": 3, "B": 11, "C": 1, "D": 1, "E": 4, "F": 5, "G": 4,
    }  # fmt: skip


def test_body_utilities_run_in_reading_order_and_skip_anchors():
    utilities = body_utilities(worked_example.structure())
    assert utilities == (2, -1, 1, 3, 2, 2, 3, 1, -1, 1, 1, 2, 2, -1, 2, 1, 2, -1, 2, 2)
    assert sum(utilities) == 25


def test_disjointedness_noise_and_windows_of_the_draft():
    draft = worked_example.structure()
    assert total_disjointedness(draft) == pytest.approx(5.1)
    assert mean_disjointedness(draft) == pytest.approx(0.51)
    assert noise_count(draft) == 4
    windows = windowed_signal(body_utilities(draft), 3)
    assert len(windows) == 18
    assert round(min(windows), 2) == 0.33
    assert round(max(windows), 2) == 2.33
    assert rises(body_utilities(draft)) == 4


def test_the_draft_after_one_pass():
    after = worked_example.after_one_pass()
    assert list(paragraph_signals(after).values()) == FINAL_SIGNALS
    assert round(signal_smoothness(list(paragraph_signals(after).values())), 2) == 0.30
    utilities = body_utilities(after)
    assert utilities == (2, 1, 1, 1, 3, 2, 2, 3, 1, 2, 2, 2, 1, 2, 2, 2)
    assert sum(utilities) == 29
    assert noise_count(after) == 0
    windows = windowed_signal(utilities, 3)
    assert round(min(windows), 2) == 1.00
    assert round(max(windows), 2) == 2.33
    assert rises(utilities) == 0
    band = signal_thresholds(list(paragraph_signals(after).values()), 0.5, 2)
    assert band == (2, 8)
    assert outside_signal_band(paragraph_signals(after), band) == ()


def test_pruning_leaves_total_signal_unchanged():
    draft = worked_example.structure()
    pruned = draft
    for sentence in draft.body_sentences:
        if sentence.is_noise:
            pruned = pruned.remove_sentence(sentence.id)
    assert len(pruned.body_sentences) == 16
    assert paragraph_signals(pruned) == paragraph_signals(draft)


def test_missing_key_points():
    draft = worked_example.structure()
    outline = worked_example.outline()
    assert missing_key_points(draft, outline) == ()
    assert missing_key_points(draft.remove_sentence("C2").remove_sentence("F1"), outline) == (
        "k2",
        "k6",
    )
    # A key point named only by a noise sentence is still missing.
    as_noise = draft.with_scores({"D1": UtilityScore(-1, Reason.IRRELEVANT, key_points=("k3",))})
    assert missing_key_points(as_noise, outline) == ("k3",)


def test_outside_disjointedness_band():
    draft = worked_example.structure()
    assert outside_disjointedness_band(draft, 0.1, 0.7) == ("C",)
    assert outside_disjointedness_band(draft, 0.3, 0.6) == ("B", "C", "D")
    assert outside_disjointedness_band(draft, 0.0, 1.0) == ()


def test_quantities_need_a_measured_structure():
    unmeasured = worked_example.structure(measured=False)
    for quantity in (
        body_utilities,
        paragraph_signals,
        noise_count,
        total_disjointedness,
        mean_disjointedness,
    ):
        with pytest.raises(ValueError, match="has not been measured"):
            quantity(unmeasured)
    with pytest.raises(ValueError, match="has not been measured"):
        missing_key_points(unmeasured, worked_example.outline())
    with pytest.raises(ValueError, match="has not been measured"):
        outside_disjointedness_band(unmeasured, 0.1, 0.7)
    with pytest.raises(ValueError, match="has not been measured"):
        Measurement.of(unmeasured, worked_example.outline(), Parameters())


# ---------------------------------------------------------------------- the measurement


def test_measurement_of_the_draft():
    draft = worked_example.structure()
    m = Measurement.of(draft, worked_example.outline(), worked_example.parameters())
    assert m.structure is draft
    assert list(m.paragraph_signal.values()) == DRAFT_SIGNALS
    assert m.total_signal == 29
    assert m.total_disjointedness == pytest.approx(5.1)
    assert m.mean_disjointedness == pytest.approx(0.51)
    assert m.noise_count == 4
    assert round(m.signal_smoothness, 2) == 0.76
    assert set(m.windowed_signal) == {3, 9}
    assert len(m.windowed_signal[3]) == 18 and len(m.windowed_signal[9]) == 12
    assert round(min(m.windowed_signal[3]), 2) == 0.33
    assert m.cumulative_utility[-1] == 25
    assert m.missing_key_points == ()
    assert m.signal_band == (2, 8)
    assert m.outside_signal_band == ("B", "C", "D")
    assert m.outside_disjointedness_band == ("C",)


def test_measuring_does_not_change_the_structure():
    draft = worked_example.structure()
    before = draft.to_json()
    Measurement.of(draft, worked_example.outline(), Parameters())
    assert draft.to_json() == before


def test_measurement_uses_the_parameters_it_is_given():
    draft = worked_example.structure()
    parameters = Parameters(windows=(2,), theta_lo=1.0, theta_hi=1.25, delta_lo=0.3, delta_hi=0.6)
    m = Measurement.of(draft, worked_example.outline(), parameters)
    assert set(m.windowed_signal) == {2}
    assert m.signal_band == (4, 5)
    assert m.outside_signal_band == ("A", "B", "C", "D")
    assert m.outside_disjointedness_band == ("B", "C", "D")


def test_a_work_with_fewer_than_three_body_paragraphs_has_no_signal_band():
    short = Structure.from_texts(
        [("title", ["T"]), ("heading", ["H"]), ("body", ["One.", "Two."]), ("body", ["Three."])]
    )
    scored = short.with_scores(
        {s.id: UtilityScore(2, Reason.SIGNAL) for s in short.sentences},
        {p.id: 0.4 for p in short.paragraphs[1:]},
    )
    outline = replace(worked_example.outline(), sections=worked_example.outline().sections[:1])
    m = Measurement.of(scored, outline, Parameters())
    assert m.signal_band is None and m.outside_signal_band == ()
    assert m.windowed_signal == {3: (2,), 9: ()}


# ---------------------------------------------------------------------- the pair table


def test_pair_table_prices_the_orders_of_the_worked_example():
    table = worked_example.pair_table()
    assert table.link("B", "E") == 0.3 and table.link("E", "B") == 0.7
    assert table.cost(["h1", "A", "B", "C", "D", "E", "h2"]) == pytest.approx(3.0)
    assert table.cost(["h1", *worked_example.BEST_ORDER, "h2"]) == pytest.approx(1.9)
    costs = sorted(
        round(table.cost(["h1", *order, "h2"]), 6) for order in itertools.permutations("ABCDE")
    )
    assert len(costs) == 120 and costs[0] == 1.9 and costs[1] == 2.5
    assert table.cost(["h2", "F", "G"]) < table.cost(["h2", "G", "F"])
    assert table.cost(["h1"]) == 0
    with pytest.raises(KeyError):
        table.link("A", "F")


def test_required_pairs_are_the_pairs_of_each_section():
    draft = worked_example.structure()
    required = PairTable.required_pairs(draft)
    assert len(required) == 5 * 6 + 2 + 2  # section 1 has a next heading; section 2 does not
    assert len(set(required)) == len(required)
    assert set(required) == set(worked_example.pair_table().scores)
    assert ("h1", "A") in required and ("E", "h2") in required and ("G", "F") in required
    assert ("E", "F") not in required and ("G", "h2") not in required
    assert PairTable.required_pairs(draft) == required


def test_missing_pairs():
    draft = worked_example.structure()
    table = worked_example.pair_table()
    assert table.missing_pairs(draft) == ()
    fewer = PairTable({pair: d for pair, d in table.scores.items() if pair != ("C", "D")})
    assert fewer.missing_pairs(draft) == (("C", "D"),)
    assert len(PairTable({}).missing_pairs(draft)) == 34
