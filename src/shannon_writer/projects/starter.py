"""The starter files ``shannon project init`` writes, and the writing of them.

``init`` is the one place in the program that writes a corpus file (PJ-7 is about runs). It
never overwrites a file that exists.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

PERSONA_EXAMPLE_FILE = "personas/example-reader.md.example"


def project_toml(name: str) -> str:
    return f"""\
# The project: a corpus of truths, benefits and personas prepared in advance, so that a
# persuasive run needs nothing from a person. The format is in docs/projects.md.
name = {json.dumps(name)}

# type = "persuasive"     # the default writing type; leave it out to default to "outlined"

# [defaults]              # choices fixed for every run; leave one out to let the Writer choose
# persona = "example-reader"
# benefit = "B1"
# starting_truth = "T1"
# length = 8              # requested length, in body segments

# [persuasive]            # settings that override the defaults for runs of this project
"""


TRUTHS = """\
# Truths

A truth is a statement you vouch for. Write one per list item, as `- T1: the statement`, with
an optional `Source:` line under it. Each identifier (T1, T2...) must be different. Anything
that is not a list item, such as this paragraph, is a note to yourself and is ignored. A
persuasive run needs at least three truths. Take the comment marks off the example to use it.

<!--
- T1: The kettle in the example shop boils a litre of water in under three minutes.
  Source: the shop's own test, March 2026
-->
"""

BENEFITS = """\
# Benefits

A benefit is something a reader might want. Write one per list item, as `- B1: the statement`.
Anything that is not a list item is a note to yourself and is ignored. A persuasive run needs
at least one. Take the comment marks off the example to use it.

<!--
- B1: A hot drink without the wait.
-->
"""

PERSONA_EXAMPLE = """\
# Early-morning commuter

This is an example of a soul document. Save a copy as personas/<identifier>.md (the file name,
without .md, is the persona's identifier) and describe your own reader. The first # heading is
the persona's name. Nothing else in the file has to follow any form, but it helps to say who
the reader is, what they already believe, what they need, when they doubt a claim, and what
settles the doubt.

Priya leaves home before six and drinks tea at her desk. She already believes that small
appliances are over-priced and that "fast" on a box means little. She needs her tea before her
first meeting. She doubts any claim with no number in it, and a number from a test she could
repeat settles it.
"""


@dataclass(frozen=True)
class Written:
    path: str
    created: bool


def write_starter(folder: Path) -> list[Written]:
    """Create ``folder`` if needed and write each starter file that does not exist yet."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "project.toml": project_toml(folder.resolve().name),
        "truths.md": TRUTHS,
        "benefits.md": BENEFITS,
        PERSONA_EXAMPLE_FILE: PERSONA_EXAMPLE,
    }
    results = []
    for relative, text in files.items():
        path = folder / relative
        if path.exists():
            results.append(Written(relative, False))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as handle:  # "x": never overwrite
                handle.write(text)
        except FileExistsError:
            results.append(Written(relative, False))
            continue
        results.append(Written(relative, True))
    return results
