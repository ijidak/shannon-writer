"""The report of a persuasive run: what RC-6 adds to the base report (FD-5), for a person and for
programs.

``build_report(facts)`` turns what a run ended with (``ReportFacts``: the outcome, the project,
the state, the record's entries and the results of each piece) into one JSON-ready mapping, which
the run saves as ``persuasive-report.json`` in its folder. ``render_report(data, base)`` writes
the same facts as Markdown for ``report.md``, followed by the base report of the edit loop
(``runner.report.render_report``) when the draft went through it.

What it holds (RC-6): the project and its version; the type; the persona, benefit, promise,
thesis and starting truth; the negotiation exchange; every question with its ruling; the gaps;
the number of accepted questions and whether the pause was reached; both verdicts with their
reasons; the truths behind each paragraph (HO-7); and every answer the edit moved away from its
question.

Three facts go at the top when they are true (Section 8): the pause was reached, gaps were
found, a verdict was *no*. A run with any of them is never presented as free of it, and a draft
whose last verdict is *no* is never called convincing (EN-6).

Everything here is a pure function of the facts: it reads no file, calls no model and prints
nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shannon_writer.core.record import Outcome
from shannon_writer.persuasive.ending import EndingResult, FinalVerdict
from shannon_writer.persuasive.handover import HandoverResult
from shannon_writer.persuasive.loop import LoopResult
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    PauseChoice,
    ReaderRequestKind,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.record import Entry, EntryKind
from shannon_writer.persuasive.state import RunState
from shannon_writer.projects.model import Defaults, ProjectContent
from shannon_writer.runner.report import exit_code, outcome_line

__all__ = [
    "REPORT_JSON",
    "ReportFacts",
    "build_report",
    "headline",
    "render_report",
]

REPORT_JSON = "persuasive-report.json"
"""The report's JSON, in the run folder. ``report.json`` beside it is the edit loop's own."""

TYPE_NAME = "persuasive"


@dataclass(frozen=True)
class ReportFacts:
    """What a persuasive run ended with, for its report.

    ``state`` and the pieces' results are ``None`` when the run ended before they existed.
    ``entries`` are the record's entries as written. ``text`` is the article delivered, if any;
    ``final_path`` and ``article_path`` are where it was saved.
    """

    outcome: Outcome
    reason: str | None
    content: ProjectContent
    parameters: PersuasiveParameters
    fixed: Defaults
    seed: int
    models: Mapping[str, Mapping[str, str]]
    attended: bool
    run_folder: Path
    record_path: Path
    notes: tuple[str, ...] = ()
    state: RunState | None = None
    entries: tuple[Entry, ...] = ()
    loop: LoopResult | None = None
    ending: EndingResult | None = None
    final: FinalVerdict | None = None
    handed: HandoverResult | None = None
    text: str | None = None
    final_path: Path | None = None
    article_path: Path | None = None
    problems: tuple[str, ...] = field(default=())
    """The completeness problems of a project that was not complete (PJ-3)."""


# ====================================================================== the data


def build_report(facts: ReportFacts) -> dict[str, Any]:
    """Everything the report says, as plain JSON values. See the module docstring."""
    state = facts.state
    content = facts.content
    selection = None if state is None else state.selection
    agreement = None if state is None else state.agreement

    data: dict[str, Any] = {
        "outcome": facts.outcome.value,
        "reason": facts.reason,
        "exit_code": exit_code(facts.outcome),
        "type": TYPE_NAME,
        "project": {
            "name": content.name,
            "version": content.version,
            "folder": None if content.root is None else str(content.root),
        },
        "problems": list(facts.problems),
        "models": {role: dict(model) for role, model in facts.models.items()},
        "attended": facts.attended,
        "seed": facts.seed,
        "parameters": facts.parameters.to_dict(),
        "fixed": facts.fixed.to_dict(),
        "selection": None if selection is None else selection.to_dict(),
        "title": None if state is None else state.title,
        "thesis": None if agreement is None else agreement.thesis,
        "truths": [] if agreement is None else list(agreement.truths),
        "starting_truth": None if agreement is None or state is None else state.starting_truth,
        "negotiation": _negotiation(facts.entries),
        "questions": [] if state is None else [_question(q) for q in state.questions],
        "accepted": 0 if state is None else state.accepted,
        "pauses": _pauses(facts.loop),
        "gaps": [] if state is None else [gap.to_dict() for gap in state.gaps],
        "draft_verdicts": [] if state is None else [v.to_dict() for v in state.verdicts],
        "draft_verdict_missing": bool(facts.ending is not None and facts.ending.verdict_missing),
        "final_verdict": _final(facts.final),
        "final_verdict_missing": bool(facts.final is not None and facts.final.missing),
        "paragraphs": _paragraphs(facts),
        "displaced": []
        if facts.handed is None
        else [d.to_dict() for d in facts.handed.tracing.displaced],
        "edited": facts.handed is not None,
        "edit_loop_outcome": None if facts.handed is None else facts.handed.outcome.value,
        "article": None if facts.final_path is None else str(facts.final_path),
        "article_copy": None if facts.article_path is None else str(facts.article_path),
        "words": None if facts.text is None else len(facts.text.split()),
        "run_folder": str(facts.run_folder),
        "record": str(facts.record_path),
        "notes": list(facts.notes),
    }
    data["pause_reached"] = bool(data["pauses"])
    data["convincing"] = _convincing(data)
    data["headline"] = headline(data)
    return data


def _question(question: Any) -> dict[str, Any]:
    ruling = question.ruling
    return {
        "id": question.id,
        "text": question.text,
        "asked_after": question.asked_after,
        "ruling": None if ruling is None else ruling.kind.value,
        "reason": None if ruling is None else ruling.reason,
        "earlier": None if ruling is None else ruling.earlier,
        "part": None if ruling is None else ruling.part,
    }


def _pauses(loop: LoopResult | None) -> list[dict[str, Any]]:
    if loop is None:
        return []
    return [{**pause.to_dict(), "outcome": pause.outcome.value} for pause in loop.pauses]


def _final(final: FinalVerdict | None) -> dict[str, Any] | None:
    if final is None or final.verdict is None:
        return None
    return final.verdict.to_dict()


def _convincing(data: Mapping[str, Any]) -> bool:
    """True only when every verdict given was the last word and it was *yes* (EN-6): the last
    draft verdict is *yes*, none is missing, and the final verdict, if asked, is *yes*."""
    drafts = data["draft_verdicts"]
    if not drafts or drafts[-1]["verdict"] != "yes" or data["draft_verdict_missing"]:
        return False
    if data["final_verdict_missing"]:
        return False
    final = data["final_verdict"]
    return final is None or final["verdict"] == "yes"


def _paragraphs(facts: ReportFacts) -> dict[str, Any]:
    """The truths behind each paragraph (HO-7): of the final text when the edit loop ran, else of
    the draft as it was delivered."""
    if facts.handed is not None:
        tracing = facts.handed.tracing
        return {
            "level": tracing.level,
            "items": [
                {
                    "number": p.number,
                    "heading": p.heading,
                    "sources": list(p.sources),
                    "truths": list(p.truths),
                }
                for p in tracing.paragraphs
            ],
        }
    state = facts.state
    if facts.text is None or state is None:
        return {"level": None, "items": []}
    segments = [*state.body, *([state.conclusion] if state.conclusion is not None else [])]
    return {
        "level": "draft",
        "items": [
            {
                "number": number,
                "heading": segment.heading,
                "sources": [segment.part],
                "truths": list(segment.truths),
            }
            for number, segment in enumerate(segments, start=1)
        ],
    }


def _negotiation(entries: Sequence[Entry]) -> list[dict[str, Any]]:
    """The negotiation exchange, one item per start, from the record: what the Writer proposed,
    decided and ordered, and each answer of the Reader, in order (RC-6)."""
    starts: list[dict[str, Any]] = []
    kinds: dict[int, str] = {}
    rounds = {"thesis": 0, "truths": 0}
    for entry in entries:
        kind = entry.kind
        if kind in (EntryKind.OUTLINE_CHANGE, EntryKind.SEGMENT, EntryKind.HANDOVER):
            break
        data = entry.data
        if kind is EntryKind.DRAW:
            rounds = {"thesis": 0, "truths": 0}
            starts.append(
                {
                    "start": data.get("start"),
                    "starting_truth": data.get("truth"),
                    "fixed": bool(data.get("fixed")),
                    "steps": [],
                }
            )
            continue
        if not starts:
            continue
        steps = starts[-1]["steps"]
        if kind is EntryKind.PROPOSAL:
            steps.append(
                {"step": "proposal", "thesis": data.get("thesis"), "truths": data.get("truths")}
            )
        elif kind is EntryKind.READER_REQUEST:
            kinds[entry.seq] = str(data.get("kind"))
        elif kind is EntryKind.READER_ANSWER:
            asked = kinds.get(entry.refs[0]) if entry.refs else None
            if asked in (ReaderRequestKind.THESIS.value, ReaderRequestKind.TRUTHS.value):
                rounds[asked] += 1
                steps.append(
                    {
                        "step": asked,
                        "round": rounds[asked],
                        "verdict": data.get("verdict"),
                        "reasons": list(data.get("reasons") or ()),
                    }
                )
        elif kind is EntryKind.DECISION:
            steps.append(
                {
                    "step": "decision",
                    "case": data.get("case"),
                    "reason": data.get("reason"),
                    "thesis": data.get("thesis"),
                    "truths": data.get("truths"),
                }
            )
        elif kind is EntryKind.ORDERING:
            steps.append({"step": "ordering", "truths": data.get("truths")})
        elif kind is EntryKind.AGREEMENT:
            steps.append({"step": "agreement", "thesis": data.get("thesis")})
        elif kind is EntryKind.FAULT:
            steps.append(
                {
                    "step": "fault",
                    "role": data.get("role"),
                    "request": data.get("step"),
                    "error": data.get("error"),
                }
            )
    return starts


# ====================================================================== the three facts


def headline(data: Mapping[str, Any]) -> list[str]:
    """The facts that go at the top of the report when they are true (Section 8): the pause was
    reached, gaps were found, a verdict was *no*. Also used for the ``run_end`` notes."""
    lines: list[str] = []
    pauses = data.get("pauses") or []
    if pauses:
        last = pauses[-1]
        if last["choice"] is None:
            how = (
                "nobody was there to answer, so the run wrapped up"
                if not last["attended"]
                else "the question at the pause got no answer, so the run wrapped up"
            )
        else:
            how = f"the person chose {_CHOICE_WORDS[last['choice']]}"
        after = {
            PauseChoice.WRAP_UP.value: " The Reader was not consulted after that.",
            PauseChoice.STOP.value: " The run ended there, with the draft as it stood.",
        }.get(last["outcome"], "")
        lines.append(f"The pause was reached at {last['x']} accepted questions, and {how}.{after}")
    gaps = data.get("gaps") or []
    if gaps:
        lines.append(
            f"Gaps were found ({len(gaps)}): questions or reasons that matter to this reader and "
            "that no truth in the project answers. The article does not answer them; adding "
            "truths to the project may close them."
        )
    said_no = [
        where
        for where, verdict in (
            ("the draft", _last(data.get("draft_verdicts"))),
            ("the final text", data.get("final_verdict")),
        )
        if verdict is not None and verdict.get("verdict") == "no"
    ]
    if any(v.get("verdict") == "no" for v in data.get("draft_verdicts") or ()) and (
        "the draft" not in said_no
    ):
        said_no.insert(0, "an earlier draft")
    if said_no:
        lines.append(
            f"The Reader's verdict was no on {' and on '.join(said_no)}: the article did not "
            "convince this reader"
            + (
                " at first, and was revised."
                if said_no == ["an earlier draft"]
                else ", and it is not presented as convincing."
            )
        )
    return lines


_CHOICE_WORDS = {"continue": "to continue", "wrap_up": "to wrap up", "stop": "to stop"}


def _last(items: Any) -> Any:
    return items[-1] if items else None


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# ====================================================================== the Markdown


def render_report(data: Mapping[str, Any], base: str | None = None) -> str:
    """The report a person reads (``report.md``): the outcome, the three facts, the notes, what
    RC-6 adds, and then ``base``, the edit loop's own report, under its own heading."""
    project = data["project"]
    title = _article_title(data) or project["name"] or "Untitled"
    lines = [f"# Report: {title}", "", f"**Outcome: {_outcome_line(data)}**", ""]
    for fact in data["headline"]:
        lines.append(f"> **{fact}**")
        lines.append(">")
    if data["headline"]:
        lines[-1] = ""
    for note in data["notes"]:
        if note not in data["headline"]:
            lines.append(f"- {note}")
    if any(note not in data["headline"] for note in data["notes"]):
        lines.append("")
    if data["article"] is None:
        lines.append("No article was written.")
    else:
        lines.append(
            f"The article (`{Path(data['article']).name}`) is {data['words']:,} words long. A copy "
            f"that the next run will not replace is `{data['article_copy']}`."
        )
    lines.append(f"Every turn of the run is in `{data['record']}`.")

    lines += ["", "## The run", ""]
    lines += _run_table(data)

    if data["problems"]:
        lines += ["", "## Why the project is not complete", ""]
        lines += [f"- {problem}" for problem in data["problems"]]

    if data["negotiation"]:
        lines += ["", "## Negotiation", ""]
        lines += _negotiation_lines(data["negotiation"])

    if data["selection"] is not None and data["thesis"] is not None:
        lines += ["", "## Questions and rulings", ""]
        lines += _question_lines(data)

        lines += ["", "## Gaps", ""]
        if data["gaps"]:
            for gap in data["gaps"]:
                where = (
                    f"ruled a gap on question {gap['question']}"
                    if gap["source"] == "ruling"
                    else "a reason in a verdict"
                )
                lines.append(f"- {gap['text']} ({where})")
        else:
            lines.append("No gap was found.")

        lines += ["", "## Verdicts", ""]
        lines += _verdict_lines(data)

    if data["paragraphs"]["items"]:
        lines += ["", "## The truths behind each paragraph", ""]
        lines += _paragraph_lines(data["paragraphs"])

    if data["edited"]:
        lines += ["", "## Answers the edit moved away from their question", ""]
        if data["displaced"]:
            for item in data["displaced"]:
                lines.append(
                    f"- {item['part']} answers {item['question']} "
                    f"(\u201c{item['question_text']}\u201d): {item['why']}"
                )
        else:
            lines.append(
                "Every answer still directly follows the segment that raised its question."
            )

    if base:
        lines += ["", "## Editing and Final draft", ""]
        lines += _demoted(base)
    return "\n".join(lines).rstrip("\n") + "\n"


def _outcome_line(data: Mapping[str, Any]) -> str:
    line = outcome_line(Outcome(data["outcome"]))
    reason = data["reason"]
    if reason:
        line += f" (reason: {reason})"
    return line


def _article_title(data: Mapping[str, Any]) -> str | None:
    return data.get("title")


def _run_table(data: Mapping[str, Any]) -> list[str]:
    project, models = data["project"], data["models"]
    rows = [
        ("Project", f"{project['name']} (version {project['version']})"),
        ("Project folder", project["folder"] or ""),
        ("Type", data["type"]),
        ("Attended", "yes" if data["attended"] else "no"),
    ]
    for role in ("writer", "reader"):
        model = models.get(role)
        if model:
            rows.append((role.capitalize(), f"{model.get('model')} ({model.get('provider')})"))
    parameters = data["parameters"]
    rows.append(("Limits", ", ".join(f"{k} {v}" for k, v in parameters.items())))
    rows.append(("Seed of the draws", str(data["seed"])))
    selection = data["selection"]
    if selection is not None:
        rows.append(("Persona", _chosen(selection["persona"], selection["persona_reason"])))
        rows.append(("Benefit", _chosen(selection["benefit"], selection["benefit_reason"])))
        rows.append(("Promise", selection["promise"]))
    if data["thesis"] is not None:
        rows.append(("Thesis", data["thesis"]))
        rows.append(("Starting truth", data["starting_truth"] or ""))
        rows.append(("Truths in proving order", ", ".join(data["truths"])))
    lines = ["| | |", "|---|---|"]
    lines += [f"| {_cell(name)} | {_cell(value)} |" for name, value in rows]
    return lines


def _chosen(identifier: str, reason: str | None) -> str:
    return f"{identifier}: fixed for the run" if reason is None else f"{identifier}: {reason}"


def _negotiation_lines(starts: Sequence[Mapping[str, Any]]) -> list[str]:
    lines: list[str] = []
    for start in starts:
        how = "fixed for the run" if start["fixed"] else "drawn at random"
        lines += [
            f"**Attempt {start['start']}**, from truth {start['starting_truth']} ({how}):",
            "",
        ]
        for number, step in enumerate(start["steps"], start=1):
            lines.append(f"{number}. {_step(step)}")
        lines.append("")
    return lines[:-1] if lines else lines


def _step(step: Mapping[str, Any]) -> str:
    kind = step["step"]
    if kind == "proposal":
        return (
            f"The Writer proposed the thesis \u201c{step['thesis']}\u201d on "
            f"{', '.join(step['truths'] or [])}."
        )
    if kind in ("thesis", "truths"):
        what = "the thesis" if kind == "thesis" else "the truths in that order"
        said = f"Round {step['round']} on {what}: the Reader said {step['verdict']}"
        if step["reasons"]:
            said += ": " + " ".join(step["reasons"])
        return said if said.endswith((".", "?", "!")) else said + "."
    if kind == "decision":
        text = f"The Writer decided case ({step['case']}): {step['reason']}"
        if step.get("thesis"):
            text += f" New thesis: \u201c{step['thesis']}\u201d on {', '.join(step['truths'])}."
        return text
    if kind == "ordering":
        return f"The Writer put the truths in proving order: {', '.join(step['truths'] or [])}."
    if kind == "agreement":
        return "Agreed."
    if kind == "fault":
        return f"The {step['role']} failed at {step['request']}: {step['error']}"
    return str(dict(step))


def _question_lines(data: Mapping[str, Any]) -> list[str]:
    pause_every = data["parameters"]["pause_every"]
    lines = [
        f"{_count(data['accepted'], 'question was', 'questions were')} accepted. The pause "
        f"comes every {pause_every} accepted questions, and it was "
        f"{'reached' if data['pause_reached'] else 'not reached'}.",
        "",
    ]
    if not data["questions"]:
        lines.append("The Reader asked no question.")
        return lines
    lines += ["| Question | Asked after | Ruling | Reason |", "|---|---|---|---|"]
    for q in data["questions"]:
        after = "the title" if q["asked_after"] == 0 else f"{q['asked_after']} segment(s)"
        ruling = q["ruling"] or "unruled (the Writer failed to rule)"
        if q["earlier"]:
            ruling += f" ({q['earlier']})"
        if q["part"]:
            ruling += f" ({q['part']})"
        lines.append(
            f"| {q['id']}: {_cell(q['text'])} | {after} | {_cell(ruling)} | "
            f"{_cell(q['reason'] or '')} |"
        )
    return lines


def _verdict_lines(data: Mapping[str, Any]) -> list[str]:
    lines: list[str] = []
    drafts = data["draft_verdicts"]
    for number, verdict in enumerate(drafts, start=1):
        label = "On the draft" if len(drafts) == 1 else f"On the draft, verdict {number}"
        lines.append(f"- {label}: {_verdict(verdict)}")
    if data["draft_verdict_missing"]:
        lines.append("- On the draft: missing (the Reader failed to answer).")
    if not drafts and not data["draft_verdict_missing"]:
        lines.append("- On the draft: not asked (the drafting was cut short).")
    final = data["final_verdict"]
    if final is not None:
        lines.append(f"- On the final text: {_verdict(final)}")
    elif data["final_verdict_missing"]:
        lines.append("- On the final text: missing (the Reader failed to answer).")
    else:
        lines.append("- On the final text: not asked (the draft did not go through the edit loop).")
    lines += [
        "",
        "The Reader was convinced and would act."
        if data["convincing"]
        else "The article is not presented as convincing: the Reader's last word was not a yes.",
    ]
    return lines


def _verdict(verdict: Mapping[str, Any]) -> str:
    text = str(verdict["verdict"])
    if verdict.get("reasons"):
        text += ". " + " ".join(verdict["reasons"])
    return text if text.endswith((".", "?", "!")) else text + "."


def _paragraph_lines(paragraphs: Mapping[str, Any]) -> list[str]:
    level = paragraphs["level"]
    what = {
        "final": "Each body paragraph of the final text",
        "edited": "Each body paragraph of the edited work the final text was made from (the "
        "final text's paragraphs do not match it one to one)",
        "draft": "Each paragraph of the draft as delivered (it did not go through the edit loop)",
    }.get(level, "Each paragraph")
    lines = [f"{what}, and the truths it rests on:", ""]
    lines += ["| Paragraph | Heading | Written from | Truths |", "|---|---|---|---|"]
    for item in paragraphs["items"]:
        sources = ", ".join(
            "the conclusion" if source == CONCLUSION else source for source in item["sources"]
        )
        lines.append(
            f"| {item['number']} | {_cell(item['heading'] or '')} | {_cell(sources)} | "
            f"{', '.join(item['truths'])} |"
        )
    return lines


def _demoted(base: str) -> list[str]:
    """The edit loop's report, under this report: its title dropped, its outcome named as the
    edit loop's, and its headings one level down."""
    lines = base.rstrip("\n").splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    out: list[str] = []
    for line in lines:
        if line.startswith("**Outcome: "):
            out.append("The edit loop's own outcome: " + line[len("**Outcome: ") :].rstrip("*"))
        elif line.startswith("#"):
            out.append("#" + line)
        else:
            out.append(line)
    while out and not out[0].strip():
        out.pop(0)
    return out


def _cell(text: Any) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")
