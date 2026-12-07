"""Tests for the brief, its supplied-or-derived marks and its brief.toml file."""

import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from shannon_writer.core import Brief, BriefHeading, BriefKeyPoint, Origin


def full_brief() -> Brief:
    return Brief(
        title="Stop paying to pay your suppliers",
        form="advertorial",
        target_length=400,
        overall_thought="The service pays for itself by ending late fees and manual entry.",
        reader_goal="Learn how the service would save their business money.",
        reader="The owner of a small business.",
        reader_knows="What an invoice is, and that suppliers charge late fees.",
        reader_wants="How much they lose today, what it costs, and when it pays back.",
        source_material="Late fees average 1.5% a month.\nManual entry takes 12 minutes.\n",
        headings=(
            BriefHeading(
                "Where the money goes",
                (
                    BriefKeyPoint("The cost of late fees"),
                    BriefKeyPoint("The cost of rework after errors", Origin.DERIVED),
                ),
            ),
            BriefHeading(
                "What it costs to fix",
                (BriefKeyPoint("The price", Origin.DERIVED),),
                Origin.DERIVED,
            ),
        ),
        derived=frozenset({"reader_goal", "title"}),
    )


# ---------------------------------------------------------------------- the fields


def test_an_empty_brief_has_every_field_and_no_answers():
    brief = Brief()
    for name in ("overall_thought", "reader_goal", "form", "title", "reader", "source_material"):
        assert getattr(brief, name) == ""
    assert brief.reader_knows == "" and brief.reader_wants == ""
    assert brief.headings == () and brief.target_length is None and brief.derived == frozenset()
    assert brief.missing_answers() == ("overall_thought", "reader_goal", "headings", "key_points")


def test_missing_answers_names_the_four_questions():
    brief = full_brief()
    assert brief.missing_answers() == ()
    assert replace(brief, overall_thought="").missing_answers() == ("overall_thought",)
    assert replace(brief, reader_goal="").missing_answers() == ("reader_goal",)
    assert replace(brief, headings=()).missing_answers() == ("headings", "key_points")
    bare = replace(brief, headings=(brief.headings[0], BriefHeading("No points yet")))
    assert bare.missing_answers() == ("key_points",)


def test_every_answer_is_marked_supplied_or_derived():
    brief = full_brief()
    assert brief.origin_of("reader_goal") is Origin.DERIVED
    assert brief.origin_of("title") is Origin.DERIVED
    assert brief.origin_of("overall_thought") is Origin.SUPPLIED
    assert brief.origin_of("reader_knows") is Origin.SUPPLIED
    assert brief.origin_of("target_length") is Origin.SUPPLIED
    assert [h.origin for h in brief.headings] == [Origin.SUPPLIED, Origin.DERIVED]
    assert [p.origin for p in brief.headings[0].key_points] == [Origin.SUPPLIED, Origin.DERIVED]
    assert brief.heading_texts == ("Where the money goes", "What it costs to fix")
    with pytest.raises(KeyError):
        brief.origin_of("headings")


def test_derive_and_supply_set_the_answer_and_its_mark():
    brief = Brief(overall_thought="A thought.")
    planned = brief.derive(reader_goal="Save money.", target_length=600)
    assert planned.reader_goal == "Save money." and planned.target_length == 600
    assert planned.derived == {"reader_goal", "target_length"}
    assert planned.origin_of("overall_thought") is Origin.SUPPLIED
    assert brief.reader_goal == "" and brief.derived == frozenset()  # the original is untouched
    edited = planned.supply(reader_goal="Cut costs.")
    assert edited.reader_goal == "Cut costs." and edited.derived == {"target_length"}
    with pytest.raises(KeyError):
        brief.derive(headings=())
    with pytest.raises(KeyError):
        brief.supply(nonsense="x")


def test_derived_may_only_name_single_value_answers():
    with pytest.raises(ValueError, match="headings"):
        Brief(derived=frozenset({"headings"}))
    assert Brief(derived={"title"}).derived == frozenset({"title"})  # any set is accepted


# ---------------------------------------------------------------------- brief.toml


def test_toml_round_trip(tmp_path):
    brief = full_brief()
    assert Brief.from_toml(brief.to_toml()) == brief
    path = tmp_path / "brief.toml"
    brief.save_toml(path)
    assert Brief.load_toml(path) == brief
    assert path.read_text(encoding="utf-8") == brief.to_toml()


def test_toml_round_trip_of_an_empty_brief():
    assert Brief.from_toml(Brief().to_toml()) == Brief()
    assert "# target_length = 800" in Brief().to_toml()


def test_the_toml_file_is_plain_and_commented():
    text = full_brief().to_toml()
    parsed = tomllib.loads(text)
    assert parsed["form"] == "advertorial" and parsed["target_length"] == 400
    assert parsed["derived"] == ["reader_goal", "title"]
    assert parsed["headings"][0] == {
        "text": "Where the money goes",
        "key_points": [
            "The cost of late fees",
            {"statement": "The cost of rework after errors", "origin": "derived"},
        ],
    }
    assert parsed["headings"][1]["origin"] == "derived"
    assert 'reader_knows = "What an invoice is, and that suppliers charge late fees."' in text
    assert "# What the reader already knows." in text
    assert "# What the reader wants to know as they read." in text
    # Text with line breaks is written as a readable block, not as one line of \n escapes.
    assert 'source_material = """\nLate fees average 1.5% a month.\nManual entry' in text


def test_a_hand_written_brief_loads():
    brief = Brief.from_toml(
        """
        form = "email"
        overall_thought = 'Switching takes one afternoon.'
        reader_knows = "They already use a spreadsheet."

        [[headings]]
        text = "What changes"
        key_points = ["Nothing is retyped", "The old file still opens"]

        [[headings]]
        text = "What it costs"
        """
    )
    assert brief.form == "email" and brief.reader_goal == "" and brief.target_length is None
    assert brief.reader_knows == "They already use a spreadsheet."
    assert brief.headings[0] == BriefHeading(
        "What changes",
        (BriefKeyPoint("Nothing is retyped"), BriefKeyPoint("The old file still opens")),
    )
    assert brief.headings[1] == BriefHeading("What it costs")
    assert brief.derived == frozenset()
    assert brief.missing_answers() == ("reader_goal", "key_points")


def test_headings_may_be_written_as_a_plain_list():
    brief = Brief.from_toml('headings = ["What changes", "What it costs"]')
    assert brief.headings == (BriefHeading("What changes"), BriefHeading("What it costs"))
    assert brief.missing_answers() == ("overall_thought", "reader_goal", "key_points")
    assert Brief.from_toml(brief.to_toml()) == brief


def test_a_misspelt_key_is_reported():
    with pytest.raises(ValueError, match="reader_know"):
        Brief.from_toml('reader_know = "x"')
    with pytest.raises(ValueError, match="keypoints"):
        Brief.from_toml('[[headings]]\ntext = "H"\nkeypoints = []')
    with pytest.raises(ValueError, match="weight"):
        Brief.from_toml('[[headings]]\ntext = "H"\nkey_points = [{ statement = "s", weight = 2 }]')
    with pytest.raises(ValueError, match="target_length"):
        Brief.from_toml('target_length = "long"')
    with pytest.raises(ValueError, match="title must be text"):
        Brief.from_toml("title = 5")
    with pytest.raises(ValueError):
        Brief.from_toml('[[headings]]\ntext = "H"\norigin = "guessed"')


AWKWARD = [
    'She said "stop" and left.',
    'Ends with a quote"',
    'Three """ quotes inside, and four """" too',
    '"""""',
    "A backslash \\ and a \\n that is not a line break",
    "Line one\nLine two\n",
    "\nStarts and ends with a line break\n",
    'Line one with "quotes"\nand a last line ending in a quote"',
    'Quotes at a line end ""\n"" and at a line start',
    "Windows line\r\nbreaks",
    "A tab\tand a bell\x07 and a delete\x7f",
    "Unicode: café, 日本語, emoji-free",
    "trailing backslash\\",
    "multi\nline trailing backslash\\",
    "",
    "   leading and trailing spaces   ",
]


@pytest.mark.parametrize("text", AWKWARD)
def test_any_text_survives_the_toml_file(text):
    brief = Brief(
        title=text,
        source_material=text,
        reader_knows=text,
        headings=(BriefHeading(text, (BriefKeyPoint(text), BriefKeyPoint(text, Origin.DERIVED))),),
    )
    assert Brief.from_toml(brief.to_toml()) == brief


def test_the_brief_in_the_readme_loads_and_means_what_the_readme_says():
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    section = readme.split("### `brief.toml`", 1)[1]
    example = section.split("```toml\n", 1)[1].split("```", 1)[0]
    brief = Brief.from_toml(example)
    assert brief.missing_answers() == ()
    assert brief.origin_of("reader_goal") is Origin.DERIVED
    assert brief.origin_of("overall_thought") is Origin.SUPPLIED
    assert brief.target_length == 400 and brief.reader_knows and brief.reader_wants
    assert brief.source_material.startswith("Late fees average 1.5% a month.\n")
    assert brief.heading_texts == ("Where the money goes", "What it costs to fix")
    assert brief.headings[0].key_points[1].origin is Origin.DERIVED
    assert Brief.from_toml(brief.to_toml()) == brief
    for key in tomllib.loads(example):
        assert f"`{key}`" in section or f"`[[{key}]]`" in section, f"{key} is not explained"


# ---------------------------------------------------------------------- JSON


def test_json_round_trip(tmp_path):
    brief = full_brief()
    assert Brief.from_json(brief.to_json()) == brief
    assert Brief.from_dict(brief.to_dict()) == brief
    path = tmp_path / "brief.json"
    brief.save_json(path)
    assert Brief.load_json(path) == brief
    assert Brief.from_json(Brief().to_json()) == Brief()
    assert brief.to_dict()["derived"] == ["reader_goal", "title"]
    assert brief.to_dict()["headings"][0]["origin"] == "supplied"
