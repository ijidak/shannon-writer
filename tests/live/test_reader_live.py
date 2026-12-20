"""Live test: one question request to the simulated Reader, played by a real model.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and ``GEMINI_API_KEY`` is in the environment, so
``uv run pytest`` never reaches the network. The Reader is Google's ``gemini-3.5-flash-lite`` (or
``SHANNON_LIVE_GOOGLE_MODEL``), the least expensive model the live tests use. The persona, the
thesis and the article are made up and a few sentences long. One request, two if the first reply
is not well formed. Run with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_reader_live.py -v -rs
"""

from __future__ import annotations

from test_writer_live import _live_writer

from shannon_writer.persuasive import (
    EntryKind,
    ReaderQuestion,
    ReaderRequestKind,
    RecordWriter,
    read_record,
)
from shannon_writer.persuasive.reader import Reader

SOUL = """# Busy parent

I cook dinner for two children every weeknight and have about twenty minutes to do it. I have
burnt myself on heavy pans before. I distrust anything that needs special care or a ritual, and
I believe a claim when someone tells me exactly what I would do differently on a Tuesday night.
"""
THESIS = "A cast-iron pan saves a busy parent time on weeknight dinners."
PROMISE = "Get weeknight dinners on the table faster."
ARTICLE = """# One pan for busy weeknights

A cast-iron pan stays hot when cold food goes in, so a chicken thigh browns in the time it
takes to set the table. That heat is the whole trick: less waiting, fewer pans to wash.
"""


def test_live_reader_question(tmp_path):
    with _live_writer("google") as model:
        with RecordWriter(tmp_path / "record.jsonl") as record:
            reader = Reader(model, SOUL, record, retries=1, max_tokens=1024)
            reply = reader.question(THESIS, PROMISE, ARTICLE)
    assert isinstance(reply.answer, ReaderQuestion)
    assert reply.request.kind is ReaderRequestKind.QUESTION
    contents = read_record(tmp_path / "record.jsonl")
    kinds = [entry.kind for entry in contents.entries]
    assert kinds[0] is EntryKind.READER_REQUEST and kinds[-1] is EntryKind.READER_ANSWER
    assert contents.entries[-1].refs == (1,)
    print(f"\nreader {model.model}, {reply.attempts} attempt(s): {reply.answer.question!r}")
