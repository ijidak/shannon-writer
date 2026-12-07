"""The brief interview: the questions the program asks before anything is planned or drafted.

It is a small state machine with no screen of its own. Ask it for the next question, give it an
answer (or skip), and ask whether it is finished. The terminal screen and a script can both run
it::

    interview = BriefInterview()
    while not interview.finished:
        question = interview.next_question()
        interview.answer(input(question.display + "\\n> "))   # an empty answer skips
    interview.add_source_material(notes)                      # at any time, optional
    brief = interview.brief                                   # everything here is supplied

The questions, in order (specification PL-1, plus questions 4 and 5 from ADR 0002):

1. What kind of piece is this, and about how long should it be?
2. What overall thought should the piece convey?
3. What is the reader's goal in reading it?
4. What does the reader already know?
5. What does the reader want to know as they read?
6. What are the main headings?
7. What key points must be covered under each heading?

Question 7 is asked once per heading, so each answer belongs to one heading; the question names
the heading it is about. If the headings were skipped it is asked once, and what the user lists
is kept with the source material for the Planner to place under the headings it works out.

Everything the interview records is marked supplied. Whatever was skipped is left empty, for the
Planner to work out and mark derived (PL-1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from shannon_writer.core.brief import Brief, BriefHeading, BriefKeyPoint

__all__ = [
    "QUESTIONS",
    "BriefInterview",
    "InterviewQuestion",
    "parse_kind_and_length",
    "parse_list",
]

QUESTIONS: tuple[tuple[str, str], ...] = (
    ("kind_and_length", "What kind of piece is this, and about how long should it be?"),
    ("overall_thought", "What overall thought should the piece convey?"),
    ("reader_goal", "What is the reader's goal in reading it?"),
    ("reader_knows", "What does the reader already know?"),
    ("reader_wants", "What does the reader want to know as they read?"),
    ("headings", "What are the main headings?"),
    ("key_points", "What key points must be covered under each heading?"),
)
"""The seven questions as ``(key, wording)``, in the order they are asked."""

_WORDING = dict(QUESTIONS)

KEY_POINT_NOTES_LABEL = "Key points the user listed before any headings were chosen:"
"""Heads the user's key points in the source material when the headings were skipped."""


@dataclass(frozen=True)
class InterviewQuestion:
    """One question of the interview.

    ``number`` is 1 to 7 and ``key`` names it (see ``QUESTIONS``). ``text`` is the question's
    fixed wording. For question 7, ``heading`` is the heading the answer is for and
    ``heading_index`` its position (0-based); both are ``None`` otherwise, and when the headings
    were skipped.
    """

    number: int
    key: str
    text: str
    heading: str | None = None
    heading_index: int | None = None
    hint: str = ""

    @property
    def display(self) -> str:
        """The question as a screen shows it: the wording, then the heading it is about."""
        if self.heading is None:
            return self.text
        return f"{self.text}\nHeading {self.heading_index + 1}: {self.heading}"


_HINTS = {
    "kind_and_length": "For example: an advertorial, about 400 words.",
    "headings": "One heading per line, in order.",
    "key_points": "One key point per line.",
}


class BriefInterview:
    """Asks the seven questions one at a time and builds a brief from the answers.

    ``start`` is a brief to build on (by default an empty one). An answered question replaces
    that brief's answer and marks it supplied; a skipped question leaves it as it was.
    """

    def __init__(self, start: Brief | None = None) -> None:
        self._brief = start if start is not None else Brief()
        self._position = 0  # index into QUESTIONS of the question being asked
        self._heading_position = 0  # for question 7: which heading is being asked about
        self._key_point_notes: list[str] = []
        self.answered: list[str] = []
        """The keys of the questions answered, in order (question 7 once per heading)."""
        self.skipped: list[str] = []
        """The keys of the questions skipped, in order (question 7 once per heading)."""

    # ------------------------------------------------------------------ the state machine

    @property
    def finished(self) -> bool:
        """Whether every question has been answered or skipped."""
        return self._position >= len(QUESTIONS)

    def next_question(self) -> InterviewQuestion | None:
        """Return the question to ask now, or ``None`` when the interview is finished.

        Asking again without answering returns the same question.
        """
        if self.finished:
            return None
        key, text = QUESTIONS[self._position]
        number = self._position + 1
        if key == "key_points" and self._brief.headings:
            index = self._heading_position
            return InterviewQuestion(
                number, key, text, self._brief.headings[index].text, index, _HINTS[key]
            )
        return InterviewQuestion(number, key, text, hint=_HINTS.get(key, ""))

    def answer(self, text: str) -> None:
        """Answer the current question. An empty or blank answer skips it.

        Raises ``RuntimeError`` if the interview is already finished.
        """
        question = self._current()
        text = text.strip()
        if not text:
            self.skip()
            return
        handler = getattr(self, f"_answer_{question.key}")
        handler(text, question)
        self.answered.append(question.key)
        self._advance()

    def skip(self) -> None:
        """Skip the current question; the Planner will work its answer out."""
        question = self._current()
        self.skipped.append(question.key)
        self._advance()

    def add_source_material(self, text: str) -> None:
        """Add pasted source material. It may be called at any time, more than once."""
        text = text.strip()
        if not text:
            return
        existing = self._brief.source_material.strip()
        combined = f"{existing}\n\n{text}" if existing else text
        self._brief = self._brief.supply(source_material=combined)

    @property
    def brief(self) -> Brief:
        """The brief built so far. Every answer in it that came from the interview is supplied."""
        if not self._key_point_notes:
            return self._brief
        notes = KEY_POINT_NOTES_LABEL + "\n" + "\n".join(f"- {n}" for n in self._key_point_notes)
        existing = self._brief.source_material.strip()
        return replace(self._brief, source_material=f"{existing}\n\n{notes}" if existing else notes)

    # ------------------------------------------------------------------ internals

    def _current(self) -> InterviewQuestion:
        question = self.next_question()
        if question is None:
            raise RuntimeError("the interview is finished; there is no question to answer")
        return question

    def _advance(self) -> None:
        key = QUESTIONS[self._position][0]
        if key == "key_points" and self._brief.headings:
            self._heading_position += 1
            if self._heading_position < len(self._brief.headings):
                return
        self._position += 1

    def _answer_kind_and_length(self, text: str, _question: InterviewQuestion) -> None:
        form, length = parse_kind_and_length(text)
        answers: dict[str, object] = {}
        if form:
            answers["form"] = form
        if length is not None:
            answers["target_length"] = length
        if not answers:  # nothing recognisable: keep the whole answer as the form
            answers["form"] = text
        self._brief = self._brief.supply(**answers)

    def _answer_overall_thought(self, text: str, _question: InterviewQuestion) -> None:
        self._brief = self._brief.supply(overall_thought=text)

    def _answer_reader_goal(self, text: str, _question: InterviewQuestion) -> None:
        self._brief = self._brief.supply(reader_goal=text)

    def _answer_reader_knows(self, text: str, _question: InterviewQuestion) -> None:
        self._brief = self._brief.supply(reader_knows=text)

    def _answer_reader_wants(self, text: str, _question: InterviewQuestion) -> None:
        self._brief = self._brief.supply(reader_wants=text)

    def _answer_headings(self, text: str, _question: InterviewQuestion) -> None:
        headings = parse_list(text, allow_semicolons=True)
        self._brief = replace(self._brief, headings=tuple(BriefHeading(h) for h in headings))

    def _answer_key_points(self, text: str, question: InterviewQuestion) -> None:
        points = parse_list(text)
        if question.heading_index is None:
            self._key_point_notes.extend(points)
            return
        headings = list(self._brief.headings)
        index = question.heading_index
        headings[index] = replace(
            headings[index], key_points=tuple(BriefKeyPoint(p) for p in points)
        )
        self._brief = replace(self._brief, headings=tuple(headings))


# ---------------------------------------------------------------------- answer parsing

_BULLET = re.compile(r"^\s*(?:[-*•+]|#+|\d+[.)]|[A-Za-z][.)](?=\s))\s*")


def parse_list(text: str, *, allow_semicolons: bool = False) -> list[str]:
    """Split an answer into items: one per line, with bullets and numbering removed.

    With ``allow_semicolons``, an answer on a single line may also separate its items with
    semicolons. Commas never separate items, because a heading may contain one.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if allow_semicolons and len(lines) == 1 and ";" in lines[0]:
        lines = lines[0].split(";")
    items = [_BULLET.sub("", line, count=1).strip() for line in lines]
    return [item for item in items if item]


_NUMBER = r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?"
_LENGTH = re.compile(
    rf"(?P<lead>\b(?:about|around|roughly|approximately|approx\.?|some|under|up to|at most|"
    rf"no more than|maybe|circa|ca\.)\s+|~\s*)?"
    rf"(?P<low>{_NUMBER})\s*(?P<lowk>k\b)?"
    rf"(?:\s*(?:-|–|to)\s*(?P<high>{_NUMBER})\s*(?P<highk>k\b)?)?"
    rf"\s*(?P<unit>words?\b)?",
    re.IGNORECASE,
)
_CONNECTOR_WORDS = (
    r"(?:and|of|at|with|in|it should be|should be|it is|it's|is|long|in length|length|"
    r"words?|total|in total)"
)
_LEADING = re.compile(rf"^{_CONNECTOR_WORDS}\s+", re.IGNORECASE)
_TRAILING = re.compile(rf"\s+{_CONNECTOR_WORDS}$", re.IGNORECASE)
_EDGE_PUNCTUATION = " ,;:-\u2013\u2014.()"


def _to_words(number: str, thousands: str | None) -> float:
    value = float(number.replace(",", ""))
    return value * 1000 if thousands else value


def parse_kind_and_length(text: str) -> tuple[str, int | None]:
    """Read the answer to question 1 as ``(form, target length in words)``.

    "An advertorial, about 400 words" gives ``("An advertorial", 400)``. A range gives its middle
    ("300-500 words" is 400) and "1.5k words" is 1500. A number without the word "words" counts
    only if it is the only number in the answer. Either part is empty (or ``None``) when the
    answer does not contain it; the Planner then works it out.
    """
    matches = [m for m in _LENGTH.finditer(text)]
    chosen = next((m for m in matches if m.group("unit") or m.group("lowk")), None)
    if chosen is None and len(matches) == 1:
        chosen = matches[0]
    if chosen is None:
        return _clean_form(text), None
    low = _to_words(chosen.group("low"), chosen.group("lowk"))
    high_text = chosen.group("high")
    if high_text:
        high = _to_words(high_text, chosen.group("highk") or chosen.group("lowk"))
        words = (low + high) / 2
    else:
        words = low
    length = int(round(words)) if words >= 1 else None
    form = _clean_form(text[: chosen.start()] + " " + text[chosen.end() :])
    return form, length


def _clean_form(text: str) -> str:
    text = " ".join(text.split())
    previous = None
    while previous != text:
        previous = text
        text = text.strip(_EDGE_PUNCTUATION)
        text = _LEADING.sub("", text)
        text = _TRAILING.sub("", text)
    return text
