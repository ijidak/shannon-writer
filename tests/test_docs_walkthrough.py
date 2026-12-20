"""The walk-through page (docs/walkthrough.md) quotes numbers from a recorded run.

These tests recompute those numbers from the record, so the page and the fixture cannot drift
apart without a test failing.
"""

from pathlib import Path

import pytest

from shannon_writer.core.controller import RunRecord, is_stable
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.restructurer import reshuffle_in_detail

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "tests" / "fixtures" / "reorder-margin-run"
PAGE = ROOT / "docs" / "walkthrough.md"


@pytest.fixture(scope="module")
def record() -> RunRecord:
    return RunRecord.load(RECORD)


def test_the_page_names_its_record_and_is_linked() -> None:
    assert "tests/fixtures/reorder-margin-run" in PAGE.read_text(encoding="utf-8")
    assert "walkthrough.md" in (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    assert "docs/walkthrough.md" in (ROOT / "architecture" / "Architecture.md").read_text(
        encoding="utf-8"
    )


def test_the_run_at_a_glance(record: RunRecord) -> None:
    journal = record.journal
    assert journal["outcome"] == "converged"
    assert journal["stop"] == {"reason": "stable", "pass": 3, "compared_with": 2}
    assert journal["states"] == [
        "Planning",
        "Drafting",
        "Measuring",
        "Reshuffling",
        "Measuring",
        "Reshuffling",
        "Measuring",
        "Finalizing",
        "Delivered",
    ]
    assert journal["planning"][0]["source"] == "given"
    assert not record.brief.derived
    counts = record.report.counts
    assert counts["primary_writer_requests"] == 4
    assert (counts["scorer_requests"], counts["scorer_cache_hits"]) == (93, 61)


def test_the_outline(record: RunRecord) -> None:
    sections = record.outline.sections
    assert [section.length_budget for section in sections] == [30, 55, 160, 55]
    assert [[point.weight for point in section.key_points] for section in sections] == [
        [1.0],
        [3.0],
        [2.0, 3.0, 4.0],
        [3.0],
    ]


def test_pass_1_measurement(record: RunRecord) -> None:
    measurement = record.passes[0].measurement
    structure = measurement.structure
    assert (len(structure.paragraphs), len(structure.sentences)) == (10, 25)
    noise = {s.id: s.score.utility for s in structure.sentences if s.score.utility <= 0}
    assert noise == {"s7": 0, "s11": -1, "s15": -1, "s22": 0, "s25": -1}
    assert measurement.paragraph_signal == {
        "p1": 6.0,
        "p3": 5.0,
        "p5": 5.0,
        "p6": 4.0,
        "p7": 12.0,
        "p9": 4.0,
    }
    assert [p.disjointedness for p in structure.paragraphs] == [
        1.0,
        0.5,
        0.2,
        0.1,
        0.6,
        0.2,
        0.1,
        0.3,
        0.6,
        0.0,
    ]
    assert measurement.total_signal == 36
    assert measurement.mean_disjointedness == pytest.approx(0.36)
    assert measurement.signal_smoothness == pytest.approx(0.46, abs=0.005)
    assert measurement.noise_count == 5
    assert tuple(measurement.signal_band) == (2.5, 10.0)
    assert tuple(measurement.outside_signal_band) == ("p7",)
    assert tuple(measurement.outside_disjointedness_band) == ("p9",)
    assert tuple(measurement.missing_key_points) == ()


def test_pass_1_reshuffle(record: RunRecord) -> None:
    first = record.passes[0]
    table = first.pair_table
    assert len(table.to_dict()["pairs"]) == 17
    orders = {
        order: table.cost(["p4", *order, "p8"])
        for order in (
            ("p5", "p6", "p7"),
            ("p5", "p7", "p6"),
            ("p6", "p5", "p7"),
            ("p6", "p7", "p5"),
            ("p7", "p5", "p6"),
            ("p7", "p6", "p5"),
        )
    }
    assert orders[("p5", "p6", "p7")] == pytest.approx(1.2)
    others = [cost for order, cost in orders.items() if order != ("p5", "p6", "p7")]
    assert min(others) == pytest.approx(1.9) and max(others) == pytest.approx(2.4)

    kinds = [operation.kind.value for operation in first.operations]
    assert kinds == ["remove"] * 5 + ["split"]
    removed = [operation.ids[0] for operation in first.operations[:5]]
    assert removed == ["s7", "s11", "s15", "s22", "s25"]
    split = first.operations[5]
    assert tuple(split.ids) == ("p7", "s17") and tuple(split.created) == ("p7.1", "p7.2")
    assert (split.scores["first_signal"], split.scores["second_signal"]) == (5.0, 7.0)


def test_pass_2_and_the_reorder(record: RunRecord) -> None:
    first, second, _ = record.passes
    measurement = second.measurement
    assert len(measurement.structure.paragraphs) == 11
    assert measurement.total_signal == 34
    assert measurement.mean_disjointedness == pytest.approx(0.39, abs=0.005)
    assert measurement.signal_smoothness == pytest.approx(0.13, abs=0.005)
    assert measurement.noise_count == 0
    assert not is_stable(first.measurement, measurement, record.parameters)

    table = second.pair_table
    assert len(table.to_dict()["pairs"]) == 25
    assert first.pair_table.link("p4", "p5") == 0.2 and table.link("p4", "p5") == 0.4
    assert table.cost(["p4", "p5", "p6", "p7.1", "p7.2", "p8"]) == pytest.approx(1.8)
    assert table.cost(["p4", "p5", "p6", "p7.2", "p7.1", "p8"]) == pytest.approx(1.7)
    assert (table.link("p7.1", "p8"), table.link("p7.2", "p8")) == (0.3, 0.6)
    assert [operation.kind.value for operation in second.operations] == ["move"]


def test_pass_3_is_stable(record: RunRecord) -> None:
    _, second, third = record.passes
    assert third.measurement.mean_disjointedness == pytest.approx(0.38, abs=0.005)
    assert third.measurement.signal_smoothness == pytest.approx(0.11, abs=0.005)
    assert is_stable(second.measurement, third.measurement, record.parameters)
    assert third.operations == ()


def test_the_final_check_numbers(record: RunRecord) -> None:
    edited = record.passes[2].measurement
    final = record.final_measurement
    assert final is not None
    assert len(final.structure.paragraphs) == len(edited.structure.paragraphs) == 11
    assert (edited.total_signal, final.total_signal) == (35, 36)
    assert final.mean_disjointedness == pytest.approx(0.41, abs=0.005)
    assert final.noise_count == 0
    text = record.final_text
    assert text is not None
    assert "After the hour, turn the oven off" in text and "To test it, try an egg" in text


def test_the_drift_the_page_describes(record: RunRecord) -> None:
    def score(number: int, sentence: str):
        structure = record.passes[number - 1].measurement.structure
        return next(s.score for s in structure.sentences if s.id == sentence)

    assert [score(n, "s16").utility for n in (1, 2, 3)] == [3, 2, 3]
    assert "k3.1" in score(1, "s24").key_points and "k3.1" in score(2, "s23").key_points
    assert "k2.2" in score(1, "s14").key_points and score(1, "s15").repeats == "s13"


def test_todays_margin_keeps_the_order_of_pass_2(record: RunRecord) -> None:
    second = record.passes[1]
    assert record.parameters.eps_r == 0
    again = reshuffle_in_detail(
        second.measurement.structure, second.measurement, second.pair_table, Parameters()
    )
    assert again.operations == ()
    assert again.structure.same_as(second.measurement.structure)
    note = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert " ".join(again.notes[0].split()) in note
