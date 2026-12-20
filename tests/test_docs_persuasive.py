"""The persuasive walk-through (docs/persuasive-walkthrough.md) quotes what the program printed
for a run over ``examples/persuasive-cast-iron`` whose two models are scripted to give the answers
of the specification's worked example (Section 9.2, Table 13) and, for the run that fails, to
refuse every thesis. Nothing here calls a model.

These tests make the same two runs again and check that every quoted block is what the program
prints now, so that the page cannot drift from the program. A block is marked by a line
``<!-- check: NAME -->`` just before its fence. A line of ``...`` in a block stands for lines left
out. Two things are normalized, and the page says so: the project folder is shown as
``/home/you/cast-iron``, and the date and time column of ``shannon record`` is left out. The run
folder's name (a time) is replaced by ``RUN`` on both sides.
"""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

import persuasive_run_fakes as pfakes
from shannon_writer.cli import main
from shannon_writer.models import FakeWriter
from shannon_writer.modes.finalize import PARAGRAPHS_SCHEMA
from shannon_writer.persuasive.messages import ReaderVerdict
from shannon_writer.runner import assemble

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "persuasive-walkthrough.md"
SHOWN_AS = "/home/you/cast-iron"

THESIS = (
    "A cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out "
    "that you cannot restore yourself."
)
THESIS_WITH_RUST = THESIS[:-1] + ", even rust."
TITLE = "The last frying pan you will buy"
PROSE = {
    "T7": "A nonstick pan has a coating, and a coating wears with use. Once it has worn you cannot "
    "renew it at home, so you buy another pan, and then another.",
    "T1": "A Brindlecast pan is one piece of iron, handle included. It has no nonstick coating, "
    "so there is no coating to wear off.",
    "T2": "Cast iron is not hard work. Its seasoning is only oil baked onto the iron, and when it "
    "wears you can redo it at home in about an hour in an ordinary oven.",
    "T3": "If the pan rusts, scrub the rust off with steel wool and season the pan again. "
    "Rust is a job for an afternoon, not a reason to throw the pan away.",
    "T4": "The pan works on gas, electric and induction hobs, and it goes in the oven. Iron is "
    "magnetic, which is what an induction hob needs.",
    "T5": "Brindlecast guarantees every pan for life against cracking, and replaces a cracked pan "
    "free.",
}
STRONGER_T2 = (
    "Is cast iron a lot of work? Less than you fear. Its seasoning is only oil baked onto the "
    "iron. When it wears you redo it at home in about an hour in an ordinary oven, and that is "
    "the whole job."
)
CONCLUSION = (
    "Nothing on a cast-iron pan wears out for good. You can season it again, scrub the rust off, "
    "and the maker guarantees it for life against cracking."
)


def ruling(kind: str, reason: str, **fields) -> dict:
    reply = {
        "same_as": "",
        "fundamental": kind in ("planned", "accept", "gap"),
        "ruling": kind,
        "reason": reason,
        "part": "",
        "new_parts": [],
        "reorder": [],
        "reorder_reason": "",
    }
    reply.update(fields)
    return reply


def worked_example_models():
    """The Writer and the Reader of the worked example: every reply is scripted."""
    script = pfakes.WriterScript(
        benefit="B1",
        persona="induction-cook",
        proof=("T1", "T7", "T2", "T5"),
        decisions=[
            {
                "case": "a",
                "reason": "A truth about removing rust answers the Reader's doubt.",
                "truths": ["T1", "T7", "T2", "T5", "T3"],
                "thesis": THESIS_WITH_RUST,
            }
        ],
        rulings=[
            ruling(
                "planned",
                "A part already planned answers it: seasoning is easy to redo.",
                part="p3",
            ),
            ruling("planned", "A part already planned answers it: rust comes off.", part="p4"),
            ruling(
                "accept",
                "Her hob is induction, and T4 answers the question.",
                new_parts=[{"truths": ["T4"], "heading": ""}],
            ),
            ruling(
                "reject", "She would believe every step without knowing who founded the company."
            ),
            ruling("gap", "No truth says anything about acidic food."),
            ruling(
                "strengthen", "It is the first question again.", same_as="q1", fundamental=False
            ),
        ],
    )
    reader = pfakes.ReaderScript(
        thesis=[
            ReaderVerdict.no(
                "I have heard that cast iron rusts, and I do not want a pan that needs rescuing."
            ),
            ReaderVerdict.yes("The rust is answered."),
        ],
        truths=[ReaderVerdict.yes("These steps would convince me.")],
        questions=[
            "Isn't cast iron a lot of work?",
            "What if it rusts?",
            "Will it work on my induction hob?",
            "Who founded the company?",
            "Can I cook tomato sauce in it?",
            "Isn't it a lot of work to keep up?",
        ],
        verdicts=[
            ReaderVerdict.yes("It answered what I would have asked."),
            ReaderVerdict.yes("Still convinced after editing."),
        ],
    )
    base = pfakes.writer_replies(script)

    def respond(call):
        if call.json_schema == PARAGRAPHS_SCHEMA:
            return base(call)
        name = pfakes._request_name(pfakes._keys(call), pfakes.blocks(call))
        given = pfakes.blocks(call)
        if name == "segment":
            script.segments += 1
            truths = [t["id"] for t in given["truths"]]
            return {
                "heading": given["part"]["heading"],
                "text": " ".join(PROSE[t] for t in truths),
                "truths": truths,
            }
        if name == "strengthen":
            part = given["answer"][0]
            return {
                "part": part["part"],
                "heading": part["heading"],
                "text": STRONGER_T2,
                "truths": part["truths"],
            }
        if name == "ordering":
            return {"truths": ["T7", "T1", "T2", "T3", "T5"]}
        if name == "conclusion":
            return {"text": CONCLUSION, "truths": ["T7", "T2", "T5"]}
        if name == "title":
            return {"title": TITLE}
        return base(call)

    return FakeWriter(default=respond, model="fake-writer"), pfakes.reader(reader)


def failing_models():
    """The run with benefit B3: the Reader refuses every thesis and no truth can answer it."""
    writer = pfakes.WriterScript(
        benefit="B3",
        decisions=[
            {
                "case": "c",
                "reason": "No truth says a pan needs no fat; several say the opposite.",
                "truths": [],
                "thesis": "",
            }
        ]
        * 3,
    )
    reader = pfakes.ReaderScript(
        thesis_default=ReaderVerdict.no(
            "I have read that seasoning is oil, so how can a pan like this need no fat?"
        )
    )
    return pfakes.writer(writer), pfakes.reader(reader)


class Shown:
    """What the program printed for a project, with the run's folder and times normalized."""

    def __init__(self, root: Path, capsys) -> None:
        self.root = root
        self.capsys = capsys

    def command(self, *args: str) -> str:
        self.capsys.readouterr()
        main([*args])
        return self.normalize(self.capsys.readouterr().out)

    def normalize(self, text: str) -> str:
        text = text.replace(str(self.root), SHOWN_AS).replace(str(self.root.resolve()), SHOWN_AS)
        text = re.sub(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d", "RUN", text)
        return re.sub(r"(?m)^( *\d+)  \d{4}-\d\d-\d\d \d\d:\d\d:\d\d  ", r"\1  ", text)

    def file(self, name: str) -> str:
        return self.normalize((self.root / name).read_text(encoding="utf-8"))


def blocks_of(page: str) -> list[tuple[str, list[str]]]:
    found = re.findall(r"<!-- check: ([a-z-]+) -->\n```[a-z]*\n(.*?)\n```", page, re.S)
    return [(name, text.split("\n")) for name, text in found]


def is_subsequence(wanted: list[str], actual: list[str]) -> str | None:
    """None if ``wanted`` appears in order in ``actual`` (``...`` matches any run of lines),
    else the first wanted line that was not found."""
    position = 0
    for line in wanted:
        if line == "...":
            continue
        try:
            position = actual.index(line, position) + 1
        except ValueError:
            return line
    return None


@pytest.fixture
def runs(tmp_path, monkeypatch, capsys):
    """The two scripted runs, and what the program printed for each."""
    monkeypatch.setattr(random.SystemRandom, "randrange", lambda self, *a, **k: 31)
    monkeypatch.setattr(pfakes, "THESIS", THESIS)

    good = pfakes.copy_example(tmp_path / "good")
    shown_good = Shown(good, capsys)
    out: dict[str, str] = {
        "project": shown_good.command("project", "check", "--project", str(good))
    }
    writer, reader = worked_example_models()
    monkeypatch.setattr(assemble, "build_components", pfakes.factory(writer, reader))
    out["run"] = shown_good.command("run", "--type", "persuasive", "--project", str(good))
    out["record"] = shown_good.command("record", "--project", str(good))
    out["rulings"] = shown_good.command(
        "record", "--project", str(good), "--kind", "ruling", "--kind", "gap"
    )
    out["check"] = shown_good.command("check", str(next((good / ".shannon" / "runs").iterdir())))
    report = shown_good.file("report.md")
    out["report-top"] = report
    out["report-questions"] = report
    out["final"] = (good / "final.md").read_text(encoding="utf-8")

    monkeypatch.setattr(
        pfakes,
        "THESIS",
        "A well-seasoned cast-iron pan lets you cook without any oil or butter, "
        "because the seasoning does the work of the fat.",
    )
    monkeypatch.setattr(pfakes, "PROMISE", "Cook your food without adding any fat.")
    bad = pfakes.copy_example(tmp_path / "bad")
    writer, reader = failing_models()
    monkeypatch.setattr(assemble, "build_components", pfakes.factory(writer, reader))
    out["fail"] = Shown(bad, capsys).command(
        "run",
        "--type",
        "persuasive",
        "--project",
        str(bad),
        "--benefit",
        "B3",
        "--persona",
        "induction-cook",
    )
    return out


def test_every_quoted_block_is_what_the_program_prints(runs):
    page = re.sub(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d", "RUN", PAGE.read_text(encoding="utf-8"))
    blocks = blocks_of(page)
    assert {name for name, _ in blocks} == set(runs)
    problems = []
    for name, lines in blocks:
        wanted = [line for line in lines if not line.startswith("$ ")]
        actual = runs[name].split("\n")
        missing = is_subsequence(wanted, actual)
        if missing is not None:
            problems.append(
                f"block {name!r}: this line is not what the program prints: {missing!r}"
            )
    assert not problems, "\n".join(problems)


def test_the_worked_example_run_ends_as_the_page_says(runs):
    assert "Converged: the edit loop reached stability" in runs["run"]
    assert "32 checks: 29 passed, 0 failed, 3 not applicable. The run conforms." in runs["check"]
    assert "Rejected: no text was produced." in runs["fail"]


def test_the_page_says_the_transcript_was_not_a_real_run():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    assert "It was not produced by a real model run" in text
    assert "No real run has been made yet" in text
    assert "persuasive-walkthrough.md" in (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
