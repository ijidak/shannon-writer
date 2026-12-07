"""Tests for changing one setting in a TOML file while keeping everything else."""

from __future__ import annotations

import tomllib

import pytest

from shannon_writer.config.edit import render_value, set_in_text
from shannon_writer.config.errors import SettingsError


def edit(text, name, value):
    return set_in_text(text, name, value, source="config.toml")


def test_a_new_setting_in_an_empty_file():
    assert edit("", "scorer.model", "m") == '[scorer]\nmodel = "m"\n'


def test_a_new_table_goes_at_the_end_after_a_blank_line():
    text = "# my settings\n[review]\nrounds = 2\n"
    assert edit(text, "scorer.model", "m") == text + '\n[scorer]\nmodel = "m"\n'


def test_a_setting_is_replaced_in_place_and_comments_stay():
    text = '# top\n[scorer]\n# which one\nmodel = "old"  # trailing\nmax_concurrency = 4\n'
    result = edit(text, "scorer.model", "new")
    assert result == '# top\n[scorer]\n# which one\nmodel = "new"\nmax_concurrency = 4\n'


def test_a_setting_is_added_to_the_end_of_its_existing_table():
    text = '[scorer]\nmodel = "m"\n\n[review]\nrounds = 2\n'
    result = edit(text, "scorer.max_concurrency", 3)
    assert result == '[scorer]\nmodel = "m"\nmax_concurrency = 3\n\n[review]\nrounds = 2\n'


def test_the_same_key_name_in_another_table_is_left_alone():
    text = '[writers.primary]\nmodel = "a"\n[writers.secondary]\nmodel = "b"\n'
    result = tomllib.loads(edit(text, "writers.secondary.model", "c"))
    assert result["writers"]["primary"]["model"] == "a"
    assert result["writers"]["secondary"]["model"] == "c"


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (True, "true"),
        (False, "false"),
        (3, "3"),
        (0.25, "0.25"),
        ("abc", '"abc"'),
        ('a"b\\c', '"a\\"b\\\\c"'),
        ((3, 9), "[3, 9]"),
        (("outline", "final"), '["outline", "final"]'),
    ],
)
def test_render_value(value, text):
    assert render_value(value) == text


def test_lists_round_trip():
    result = tomllib.loads(edit("", "review.stages", ("outline", "draft")))
    assert result["review"]["stages"] == ["outline", "draft"]


def test_an_edit_that_would_break_the_file_is_refused():
    text = 'writers.primary.model = "x"\n'  # dotted-key style that the editor does not follow
    with pytest.raises(SettingsError, match="could not change 'writers.primary.model'"):
        edit(text, "writers.primary.model", "y")


def test_a_setting_written_as_a_multi_line_array_is_refused_if_it_cannot_be_edited_safely():
    text = "[parameters]\nwindows = [\n  3,\n  9,\n]\n"
    with pytest.raises(SettingsError, match="Edit the file by hand"):
        edit(text, "parameters.windows", (4, 8))
