"""``shannon record``: the record of a persuasive run, read as one line per turn.

``shannon record [RUN] [--project DIR] [--json] [--kind KIND ...]`` reads the ``record.jsonl`` of
a run of the project and prints each entry on a line with its sequence number, its time, its
kind, who acted and a short summary of what was said or decided. With no ``RUN`` it reads the
latest run of the project (the newest folder under ``.shannon/runs/``). ``--kind`` shows only
the entries of the kinds named; ``--json`` prints the raw lines instead.

The summaries are short on purpose. They say that a segment was written, how many words it has and
which truths it rests on, but never print its text, and they cut a question, a reason or a thesis
off after a few words. The full text of the project and of the article is printed only by
``--json``, which prints the lines of the file as they are (each entry's ``data`` holds them).
The record is the file ``docs/run-record.md`` describes. Nothing here calls a model.

Exit codes: 0 when the record was printed (an empty selection too), 2 when there was no record to
print: no such run, no runs, a run with no ``record.jsonl`` (an outlined run), or a record that
cannot be read.
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from shannon_writer.persuasive.record import (
    RECORD_FILE,
    Entry,
    EntryKind,
    RecordContents,
    RecordError,
    read_record,
)
from shannon_writer.tui.project import Project

NO_RECORD_EXIT_CODE = 2
CLIP = 70
"""How many characters of a question, a reason or a thesis a summary keeps."""

_RUN_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})(?:-(\d+))?$")
"""A run folder's name: ``<date>_<time>``, then ``-2``, ``-3`` ... for runs in the same second
(``Project.new_run_dir``)."""

EPILOG = f"""\
Each line is one turn of the run: its sequence number, its time (UTC), its kind, who acted
(writer, reader, controller or human) and a short summary. The summary says what was said or
decided in a few words. It does not print the project's text or the article: a segment shows its
part, its word count and the truths it rests on, and a question or a reason is cut off after
{CLIP} characters. Only --json prints the full lines, text included, so take care where it goes.

Exit code 0 when the record was printed, 2 when there was none to print.

examples:
  shannon record                          # the latest run of this project
  shannon record 2026-12-20_10-15-00      # a run, by its folder name
  shannon record --kind reader_answer --kind ruling
  shannon record --json > record.jsonl
"""


class NoRecord(Exception):
    """There is no record to print. The message is a sentence for the person."""


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = EPILOG
    parser.add_argument(
        "run",
        nargs="?",
        metavar="RUN",
        help="the run: its folder name under .shannon/runs/, or the path of its folder or of its "
        "record.jsonl (default: the latest run of the project)",
    )
    parser.add_argument(
        "--project",
        metavar="DIR",
        default=None,
        help="the project folder (default: the current folder)",
    )
    parser.add_argument(
        "--kind",
        metavar="KIND",
        action="append",
        default=None,
        help="show only entries of this kind (repeat it for several kinds): "
        + ", ".join(kind.value for kind in EntryKind),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the raw lines of the record, with the full text of the project and the "
        "article. Without it only a short summary of each entry is printed",
    )


def run(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    """Run ``shannon record`` and return its exit code."""
    try:
        kinds = _kinds(args.kind)
        root = Path(args.project).expanduser() if args.project else Path.cwd()
        folder = find_run(root, args.run)
        path = folder / RECORD_FILE
        if not path.is_file():
            raise NoRecord(_no_record_file(folder))
        try:
            contents = read_record(path)
        except RecordError as problem:
            raise NoRecord(f"The record of {folder.name} cannot be read: {problem}.") from None
    except NoRecord as problem:
        print(f"shannon record: {problem}")
        return NO_RECORD_EXIT_CODE
    chosen = [entry for entry in contents.entries if not kinds or entry.kind in kinds]
    if args.json:
        for entry in chosen:
            out(_raw_line(path, entry))
        return 0
    for line in render(folder, contents, chosen, filtered=bool(kinds)):
        out(line)
    return 0


def _kinds(names: list[str] | None) -> frozenset[EntryKind]:
    kinds: set[EntryKind] = set()
    for name in names or ():
        try:
            kinds.add(EntryKind(name.strip().lower()))
        except ValueError:
            known = ", ".join(kind.value for kind in EntryKind)
            raise NoRecord(
                f"--kind {name} is not a kind of entry. The kinds are: {known}."
            ) from None
    return frozenset(kinds)


def _no_record_file(folder: Path) -> str:
    if (folder / "run.json").is_file():
        return (
            f"The run {folder.name} has no {RECORD_FILE}: it is an outlined run, which keeps its "
            "record in run.json. `shannon check` reads that one."
        )
    return f"The folder {folder} has no {RECORD_FILE}, so there is no record of a run to print."


def find_run(root: Path, name: str | None) -> Path:
    """The run folder: ``name`` as a path to a folder or to its record, or as a folder name under
    the project's ``.shannon/runs/``, or the latest run when ``name`` is ``None``. Raises
    ``NoRecord``."""
    if name is not None:
        given = Path(name).expanduser()
        for candidate in (given, root / given):
            if candidate.name == RECORD_FILE and candidate.is_file():
                return candidate.parent
            if candidate.is_dir():
                return candidate
        named = Project.at(root).runs_dir / name
        if named.is_dir():
            return named
        raise NoRecord(
            f"There is no run called {name} in {Project.at(root).runs_dir}. Run `shannon record` "
            "with no name for the latest run."
        )
    runs = Project.at(root).runs_dir
    if not runs.is_dir():
        raise NoRecord(f"There are no runs in {root.resolve()} ({runs} does not exist).")
    dated = []
    for child in runs.iterdir():
        match = _RUN_NAME.match(child.name)
        if child.is_dir() and match:
            dated.append((match.group(1), int(match.group(2) or 1), child))
    if not dated:
        raise NoRecord(f"There are no run folders in {runs}.")
    return max(dated)[2]


def _raw_line(path: Path, entry: Entry) -> str:
    import json

    return json.dumps(entry.to_dict(), ensure_ascii=False)


# ====================================================================== the readable form


def render(
    folder: Path, contents: RecordContents, chosen: list[Entry], *, filtered: bool
) -> list[str]:
    """The lines ``shannon record`` prints: a heading, then one line per entry."""
    total = len(contents.entries)
    shown = f"{len(chosen)} of {total} entries" if filtered else f"{total} entries"
    lines = [
        f"Record of the run {folder.name} ({shown}; times are UTC), in {folder / RECORD_FILE}",
        "",
    ]
    width = max((len(str(entry.seq)) for entry in chosen), default=1)
    kind_width = max((len(entry.kind.value) for entry in chosen), default=1)
    for entry in chosen:
        lines.append(
            f"{entry.seq:>{width}}  {_time(entry.time)}  {entry.kind.value:<{kind_width}}  "
            f"{entry.actor.value:<10}  {summarize(entry)}".rstrip()
        )
    if not chosen:
        lines.append("No entry has that kind.")
    if contents.cut_short is not None:
        lines += ["", "The last line of the record was cut short: the run did not finish writing."]
    return lines


def _time(stamp: str) -> str:
    """``2026-12-20T14:03:07.123456Z`` as ``2026-12-20 14:03:07``."""
    return stamp[:19].replace("T", " ")


def summarize(entry: Entry) -> str:
    """A short summary of one entry. It never holds the text of a segment, and it cuts what a
    person said off after ``CLIP`` characters."""
    summary = _SUMMARIES.get(entry.kind)
    try:
        return summary(entry.data) if summary is not None else ""
    except (KeyError, TypeError, ValueError, AttributeError):
        return "(the entry's data is not in the shape docs/run-record.md describes)"


def _clip(value: Any, limit: int = CLIP) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def _words(text: Any) -> str:
    count = len(str(text).split())
    return f"{count} word{'' if count == 1 else 's'}"


def _ids(values: Any) -> str:
    return ", ".join(str(value) for value in values)


def _s(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _run_start(data: Mapping[str, Any]) -> str:
    project = data["project"]
    parts = [
        f"type {data['type']}",
        f"project {_clip(project['name'], 40)} (version {project['version']}: "
        f"{_s(len(project['truths']), 'truth')}, {_s(len(project['benefits']), 'benefit')}, "
        f"{_s(len(project['personas']), 'persona')})",
        "attended" if data["attended"] else "unattended",
        f"seed {data['seed']}",
    ]
    return "; ".join(parts)


def _selection(data: Mapping[str, Any]) -> str:
    return (
        f"persona {data['persona']}, benefit {data['benefit']}; promise: {_clip(data['promise'])}"
    )


def _draw(data: Mapping[str, Any]) -> str:
    how = (
        "fixed for the run"
        if data.get("fixed")
        else (f"drawn from {_s(len(data.get('candidates', [])), 'untried truth')}")
    )
    return f"start {data['start']} begins from truth {data['truth']} ({how})"


def _proposal(data: Mapping[str, Any]) -> str:
    return (
        f"{_s(len(data['truths']), 'truth')}: {_ids(data['truths'])}; "
        f"thesis: {_clip(data['thesis'])}"
    )


def _decision(data: Mapping[str, Any]) -> str:
    return f"case {data['case']}: {_clip(data['reason'])}"


def _ordering(data: Mapping[str, Any]) -> str:
    return f"proving order: {_ids(data['truths'])}"


def _reader_request(data: Mapping[str, Any]) -> str:
    return f"asks for its {data['kind']}"


def _reader_answer(data: Mapping[str, Any]) -> str:
    if "verdict" in data:
        reasons = data.get("reasons") or []
        if data["verdict"] == "yes" or not reasons:
            return str(data["verdict"])
        more = f" (+{len(reasons) - 1} more)" if len(reasons) > 1 else ""
        return f"no: {_clip(reasons[0])}{more}"
    question = data.get("question")
    return "has no question" if question is None else f"asks: {_clip(question)}"


def _agreement(data: Mapping[str, Any]) -> str:
    return (
        f"start {data['start']} agrees: a thesis and {_s(len(data['truths']), 'truth')} in order "
        f"{_ids(data['truths'])}"
    )


def _outline_change(data: Mapping[str, Any]) -> str:
    parts = f" {_ids(data['parts'])}" if data["change"] in ("add", "move") else ""
    return (
        f"{data['change']}{parts}: the outline has {_s(len(data['outline']), 'part')}, "
        f"{data['pointer']} written"
    )


def _ruling(data: Mapping[str, Any]) -> str:
    if data["kind"] == "none":
        return "no question to rule on"
    return f"question {data['question']} {data['kind']}: {_clip(data['reason'])}"


def _segment(data: Mapping[str, Any]) -> str:
    part, words = data["part"], _words(data["text"])
    if part == "title":
        return f"the title is written ({words})"
    rests = f", rests on {_ids(data['truths'])}" if data.get("truths") else ""
    return f"part {part} is written ({words}{rests})"


def _rewrite(data: Mapping[str, Any]) -> str:
    return (
        f"part {data['part']} is rewritten ({data['cause']}; {_words(data['text'])}, rests on "
        f"{_ids(data['truths'])})"
    )


def _gap(data: Mapping[str, Any]) -> str:
    return f"a gap from a {data['source']}: {_clip(data['text'])}"


def _pause(data: Mapping[str, Any]) -> str:
    if not data["attended"]:
        what = "unattended, so the run wraps up"
    elif data["choice"] is None:
        what = "no answer, so the run wraps up"
    else:
        what = f"the person chose {str(data['choice']).replace('_', ' ')}"
    return f"at {_s(data['x'], 'accepted question')}: {what}"


def _handover(data: Mapping[str, Any]) -> str:
    return (
        f"the draft goes to the edit loop with {_s(len(data['sections']), 'section')} and "
        f"{_s(len(data['key_points']), 'key point')}"
    )


def _redraft(data: Mapping[str, Any]) -> str:
    return (
        f"{_s(len(data['key_points']), 'key point')} redrafted for section {data['section']} "
        f"({_words(data['text'])})"
    )


def _edit_pass(data: Mapping[str, Any]) -> str:
    return f"pass {data['number']}: {_s(len(data['operations']), 'operation')}"


def _fault(data: Mapping[str, Any]) -> str:
    return (
        f"the {data['role']} failed at {data['step']} after {_s(data['attempts'], 'attempt')}: "
        f"{_clip(data['error'])}"
    )


def _retry(data: Mapping[str, Any]) -> str:
    return (
        f"the {data['role']}'s {data['step']} failed (attempt {data['attempt']}): "
        f"{_clip(data['error'])}"
    )


def _run_end(data: Mapping[str, Any]) -> str:
    reason = f" ({data['reason']})" if data.get("reason") else ""
    return f"{data['outcome']}{reason}; {_s(len(data.get('notes', [])), 'note')}"


_SUMMARIES: dict[EntryKind, Callable[[Mapping[str, Any]], str]] = {
    EntryKind.RUN_START: _run_start,
    EntryKind.SELECTION: _selection,
    EntryKind.DRAW: _draw,
    EntryKind.PROPOSAL: _proposal,
    EntryKind.DECISION: _decision,
    EntryKind.ORDERING: _ordering,
    EntryKind.READER_REQUEST: _reader_request,
    EntryKind.READER_ANSWER: _reader_answer,
    EntryKind.AGREEMENT: _agreement,
    EntryKind.OUTLINE_CHANGE: _outline_change,
    EntryKind.RULING: _ruling,
    EntryKind.SEGMENT: _segment,
    EntryKind.REWRITE: _rewrite,
    EntryKind.GAP: _gap,
    EntryKind.PAUSE: _pause,
    EntryKind.HANDOVER: _handover,
    EntryKind.REDRAFT: _redraft,
    EntryKind.EDIT_PASS: _edit_pass,
    EntryKind.FAULT: _fault,
    EntryKind.RETRY: _retry,
    EntryKind.RUN_END: _run_end,
}
