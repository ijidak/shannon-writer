"""Scripted models for whole persuasive runs over ``examples/persuasive-cast-iron``. Nothing here
calls a model.

Import it from a test with ``import persuasive_run_fakes as pfakes``. A run needs two models:

- ``writer(script)`` is a FakeWriter that plays the Writer of the flow, and also the Stitcher and
  the Humanizer of the edit loop (they echo the paragraphs they are sent, as in ``e2e_fakes``).
  It answers each request by the reply schema it is sent and the material in it, so it follows
  whatever the run draws: the proposal always contains the starting truth it was shown, and a
  segment rests on the truths of its part.
- ``reader(script)`` is a FakeWriter that plays the simulated Reader. It answers the thesis, the
  truths, a question or a verdict request from its own queue; when a queue runs out it says
  *yes*, or has no question.

``components(writer, reader)`` wires them, with ``e2e_fakes``' scoring model (every sentence
without the word ``filler`` is signal and conveys the key points of its section), and
``factory(...)`` gives what ``run_persuasive`` and ``shannon run`` call to build them.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import e2e_fakes
from shannon_writer.models import FakeWriter
from shannon_writer.modes.finalize import PARAGRAPHS_SCHEMA
from shannon_writer.persuasive.fakes import BAD_REPLY
from shannon_writer.persuasive.messages import ReaderQuestion, ReaderVerdict
from shannon_writer.persuasive.reader import reader_reply_value
from shannon_writer.runner.assemble import Components

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "persuasive-cast-iron"
CORPUS = ("project.toml", "truths.md", "benefits.md", "personas")

THESIS = (
    "A cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out "
    "that you cannot restore yourself."
)
PROMISE = "Buy one pan and never replace it."
TITLE = "The last frying pan you will buy"
CONCLUSION = (
    "Cast iron has nothing on it that wears out for good. Buy one pan and keep it for life."
)

_BLOCK = re.compile(r"<([a-z_]+)>\n(.*?)\n</\1>", re.S)


def copy_example(folder: Path, persuasive: str = "") -> Path:
    """A copy of the example project in ``folder``, with ``persuasive`` (TOML lines) added as
    its ``[persuasive]`` table. A run writes into its project folder, so tests use a copy."""
    shutil.copytree(EXAMPLE, folder)
    if persuasive:
        toml = folder / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8") + f"\n[persuasive]\n{persuasive}\n")
    return folder


def corpus_snapshot(folder: Path) -> dict[str, bytes]:
    """The bytes of every corpus file, to check that a run changed none of them (PJ-7)."""
    found: dict[str, bytes] = {}
    for name in CORPUS:
        path = folder / name
        paths = sorted(path.rglob("*")) if path.is_dir() else [path]
        for item in paths:
            if item.is_file():
                found[str(item.relative_to(folder))] = item.read_bytes()
    return found


def blocks(call: Any) -> dict[str, Any]:
    """The marked material of a request, decoded: ``{name: value}``."""
    return {
        name: json.loads(text.replace("\\u003c", "<"))
        for name, text in _BLOCK.findall(call.last_user_message)
    }


# ====================================================================== the Writer


@dataclass
class WriterScript:
    """What the scripted Writer does. Every list is used in order; when it runs out the default
    applies.

    - ``benefit`` and ``persona``: chosen when the run leaves them open.
    - ``proof``: the truths a proposal adds after the starting truth, up to the size asked for.
    - ``decisions``: replies after a *no* to the thesis (default: case c, abandon the start).
    - ``rulings``: one reply per question (default: reject, not fundamental).
    - ``fail``: request names that always get a reply that is not JSON (a fault after retries).
    - ``fail_segment_after``: the body segments written before every later one fails.
    - ``on_segment``: called with the number of each body segment as it is written.
    """

    benefit: str = "B1"
    persona: str = "induction-cook"
    proof: tuple[str, ...] = ("T7", "T1", "T2", "T3", "T5", "T4", "T13", "T14")
    decisions: list[dict[str, Any]] = field(default_factory=list)
    rulings: list[dict[str, Any]] = field(default_factory=list)
    fail: set[str] = field(default_factory=set)
    fail_segment_after: int | None = None
    on_segment: Callable[[int], None] | None = None
    on_select: Callable[[], None] | None = None
    segments: int = 0
    asked: list[str] = field(default_factory=list)


def reject(reason: str = "Beside the point for this reader.") -> dict[str, Any]:
    return _ruling("reject", reason, fundamental=False)


def accept(truths: list[str], heading: str = "", reason: str = "It matters to her.") -> dict:
    return _ruling("accept", reason, new_parts=[{"truths": truths, "heading": heading}])


def gap(reason: str = "No truth answers it.") -> dict[str, Any]:
    return _ruling("gap", reason)


def _ruling(kind: str, reason: str, *, fundamental: bool = True, new_parts=()) -> dict:
    return {
        "same_as": "",
        "fundamental": fundamental,
        "ruling": kind,
        "reason": reason,
        "part": "",
        "new_parts": list(new_parts),
        "reorder": [],
        "reorder_reason": "",
    }


def _keys(call: Any) -> frozenset[str]:
    schema = call.json_schema or {}
    return frozenset((schema.get("properties") or {}).keys())


def writer(script: WriterScript | None = None, **options: Any) -> FakeWriter:
    """A FakeWriter that plays the Writer of the flow and the Stitcher and Humanizer."""
    return FakeWriter(default=writer_replies(script), model="fake-writer", **options)


def writer_replies(script: WriterScript | None = None) -> Callable[[Any], Any]:
    """The Writer's answer to each call, by the call's schema and material."""
    script = script or WriterScript()

    def respond(call: Any) -> Any:
        if call.json_schema == PARAGRAPHS_SCHEMA:
            return e2e_fakes._echo_paragraphs(call)
        keys, given = _keys(call), blocks(call)
        name = _request_name(keys, given)
        script.asked.append(name)
        if name in script.fail:
            return BAD_REPLY
        return _REPLIES[name](script, given)

    return respond


def _request_name(keys: frozenset[str], given: dict[str, Any]) -> str:
    if "promise" in keys:
        return "selection"
    if "case" in keys:
        return "decision"
    if keys == {"truths", "thesis"}:
        return "proposal"
    if keys == {"truths"}:
        return "ordering" if "selected" in given else "reordering"
    if keys == {"title"}:
        return "title"
    if "ruling" in keys:
        return "ruling"
    if keys == {"heading", "text", "truths"}:
        return "segment"
    if keys == {"part", "heading", "text", "truths"}:
        return "strengthen"
    if keys == {"text", "truths"}:
        return "conclusion" if "truths_used" in given else "redraft"
    if "rewrites" in keys:
        return "revision"
    if keys == {"unanswerable"}:
        return "gaps"
    raise AssertionError(f"the scripted Writer was asked something new: {sorted(keys)}")


def _selection(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    if script.on_select is not None:
        script.on_select()
    fixed = given["fixed"]
    return {
        "benefit": fixed["benefit"] or script.benefit,
        "benefit_reason": "" if fixed["benefit"] else "She has thrown away two nonstick pans.",
        "persona": fixed["persona"] or script.persona,
        "persona_reason": "" if fixed["persona"] else "Her doubts are the ones the truths answer.",
        "promise": PROMISE,
    }


def _proposal(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    start = given["starting_truth"]["id"]
    truths = [start, *(t for t in script.proof if t != start)][: max(given["size"], 1)]
    return {"truths": truths, "thesis": THESIS}


def _decision(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    if script.decisions:
        return script.decisions.pop(0)
    return {"case": "c", "reason": "No truth answers her doubt.", "truths": [], "thesis": ""}


def _ordering(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"truths": [t["id"] for t in given["selected"]]}


def _reordering(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"truths": [t["id"] for t in given["order"]]}


def _title(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"title": TITLE}


def _ruling_reply(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return script.rulings.pop(0) if script.rulings else reject()


def _segment(script: WriterScript, given: dict[str, Any]) -> Any:
    if script.fail_segment_after is not None and script.segments >= script.fail_segment_after:
        return BAD_REPLY
    script.segments += 1
    part = given["part"]
    truths = [t["id"] for t in given["truths"]]
    if script.on_segment is not None:
        script.on_segment(script.segments)
    return {
        "heading": part["heading"],
        "text": f"Paragraph {script.segments} rests on {', '.join(truths)}. It says so plainly.",
        "truths": truths,
    }


def _conclusion(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"text": CONCLUSION, "truths": [given["truths_used"][0]["id"]]}


def _redraft(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    raise AssertionError("no redraft is expected: every key point is conveyed")


def _revision(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"rewrites": [], "unanswerable": list(given["reasons"])}


def _gaps(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    return {"unanswerable": list(given["reasons"])}


def _strengthen(script: WriterScript, given: dict[str, Any]) -> dict[str, Any]:
    raise AssertionError("no strengthen is scripted")


_REPLIES: dict[str, Callable[[WriterScript, dict[str, Any]], Any]] = {
    "selection": _selection,
    "proposal": _proposal,
    "decision": _decision,
    "ordering": _ordering,
    "reordering": _reordering,
    "title": _title,
    "ruling": _ruling_reply,
    "segment": _segment,
    "strengthen": _strengthen,
    "conclusion": _conclusion,
    "redraft": _redraft,
    "revision": _revision,
    "gaps": _gaps,
}


# ====================================================================== the Reader


@dataclass
class ReaderScript:
    """The Reader's answers, by kind of request, in order. When a list runs out: *yes* to the
    thesis, the truths and a verdict (or ``thesis_default``), and no question."""

    thesis: list[Any] = field(default_factory=list)
    truths: list[Any] = field(default_factory=list)
    questions: list[Any] = field(default_factory=list)
    verdicts: list[Any] = field(default_factory=list)
    thesis_default: Any = None
    asked: list[str] = field(default_factory=list)


def reader(script: ReaderScript | None = None, **options: Any) -> FakeWriter:
    """A FakeWriter that plays the simulated Reader."""
    return FakeWriter(default=reader_replies(script), model="fake-reader", **options)


def reader_replies(script: ReaderScript | None = None) -> Callable[[Any], Any]:
    """The Reader's answer to each call, by the kind of request its material shows."""
    script = script or ReaderScript()

    def respond(call: Any) -> Any:
        given = blocks(call)
        if "truths" in given:
            kind, queue, default = "truths", script.truths, ReaderVerdict.yes()
        elif "article_so_far" in given:
            kind, queue, default = "question", script.questions, ReaderQuestion(None)
        elif "whole_text" in given:
            kind, queue, default = "verdict", script.verdicts, ReaderVerdict.yes()
        else:
            kind, queue = "thesis", script.thesis
            default = script.thesis_default or ReaderVerdict.yes()
        script.asked.append(kind)
        answer = queue.pop(0) if queue else default
        if isinstance(answer, str) and answer != BAD_REPLY:
            answer = ReaderQuestion(answer)
        if isinstance(answer, (ReaderVerdict, ReaderQuestion)):
            return reader_reply_value(answer)
        return answer

    return respond


def one_model(
    writer_script: WriterScript | None = None, reader_script: ReaderScript | None = None
) -> FakeWriter:
    """One FakeWriter that plays both roles: the Reader's requests (a verdict or a question
    schema) go to ``reader``'s replies, everything else to ``writer``'s."""
    writing = writer_replies(writer_script)
    reading = reader_replies(reader_script)

    def respond(call: Any) -> Any:
        return (reading if _keys(call) & {"verdict", "question"} else writing)(call)

    return FakeWriter(default=respond, model="fake-both")


# ====================================================================== wiring


def components(writer_model: FakeWriter, reader_model: FakeWriter) -> Components:
    return Components.assemble(
        {"primary": writer_model, "secondary": reader_model},
        e2e_fakes.scoring_model(),
        roles={"persuasive_writer": "primary", "reader": "secondary"},
        persuasive=True,
    )


def factory(writer_model: FakeWriter, reader_model: FakeWriter, built: list | None = None):
    """A components factory: ``(settings, cache_path, **options) -> Components``."""

    def build(settings: Any, cache_path: Any, **options: Any) -> Components:
        made = components(writer_model, reader_model)
        if built is not None:
            built.append((made, cache_path))
        return made

    return build
