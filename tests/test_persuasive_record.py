"""Tests for the record of a persuasive run (RC-1 to RC-5): sequence numbers, times, the refusal
to start on a used file, reading a file whose last line was cut short, and that the file only
ever grows."""

import ast
import inspect
import json
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from shannon_writer.persuasive import (
    Actor,
    EntryKind,
    ReaderQuestion,
    ReaderRequest,
    ReaderVerdict,
    RecordError,
    RecordWriter,
    Segment,
    read_record,
    record,
)
from shannon_writer.persuasive.record import ACTORS, RECORD_MODE, Entry, format_time

START = datetime(2026, 12, 20, 14, 3, 7, 123456, tzinfo=UTC)


class FixedClock:
    """A clock that starts at START and moves one second each time it is read."""

    def __init__(self, start=START):
        self.now = start

    def __call__(self):
        moment = self.now
        self.now += timedelta(seconds=1)
        return moment


def lines_of(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_some(path: Path, count: int = 3) -> RecordWriter:
    writer = RecordWriter(path, FixedClock())
    writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {"type": "persuasive"})
    for i in range(count - 1):
        writer.append(EntryKind.DRAW, Actor.CONTROLLER, {"start": i + 1, "truth": f"t{i}"})
    return writer


# ---------------------------------------------------------------------- the entry kinds


def test_entry_kinds_cover_table_10_and_every_kind_has_an_actor():
    assert [kind.value for kind in EntryKind] == [
        "run_start",
        "selection",
        "draw",
        "proposal",
        "decision",
        "ordering",
        "reader_request",
        "reader_answer",
        "agreement",
        "outline_change",
        "ruling",
        "segment",
        "rewrite",
        "gap",
        "pause",
        "handover",
        "redraft",
        "edit_pass",
        "fault",
        "retry",
        "run_end",
    ]
    assert set(ACTORS) == set(EntryKind)
    assert {actor.value for actor in Actor} == {"writer", "reader", "controller", "human"}


def test_the_run_record_page_documents_every_kind():
    page = (Path(__file__).parent.parent / "docs" / "run-record.md").read_text(encoding="utf-8")
    for kind in EntryKind:
        assert f"### `{kind.value}`" in page, kind


# ---------------------------------------------------------------------- writing


def test_sequence_numbers_start_at_one_and_rise_by_one(tmp_path):
    path = tmp_path / "record.jsonl"
    with RecordWriter(path, FixedClock()) as writer:
        assert writer.last_seq == 0
        seqs = [
            writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {"type": "persuasive"}),
            writer.append("reader_request", "controller", {"kind": "thesis"}),
            writer.append(EntryKind.READER_ANSWER, Actor.READER, {"verdict": "yes"}, refs=[2]),
        ]
        assert seqs == [1, 2, 3]
        assert writer.last_seq == 3
    assert [line["seq"] for line in lines_of(path)] == [1, 2, 3]


def test_each_line_is_one_entry_with_the_six_fields(tmp_path):
    path = tmp_path / "record.jsonl"
    with RecordWriter(path, FixedClock()) as writer:
        writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {"type": "persuasive", "n": 1.5})
        request = ReaderRequest.question_request("soul", "thesis", "promise", "# Title")
        writer.append(EntryKind.READER_REQUEST, Actor.CONTROLLER, request)
        writer.append(EntryKind.READER_ANSWER, Actor.READER, ReaderQuestion("Café?"), refs=(2,))
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n") and text.count("\n") == 3
    first, second, third = lines_of(path)
    assert list(first) == ["seq", "time", "kind", "actor", "data", "refs"]
    assert first == {
        "seq": 1,
        "time": "2026-12-20T14:03:07.123456Z",
        "kind": "run_start",
        "actor": "controller",
        "data": {"type": "persuasive", "n": 1.5},
        "refs": [],
    }
    assert second["time"] == "2026-12-20T14:03:08.123456Z"
    assert ReaderRequest.from_dict(second["data"]) == request
    assert third["data"] == {"question": "Café?"} and third["refs"] == [2]
    assert "Café" in text  # written as UTF-8, not escaped


def test_times_are_utc(tmp_path):
    eastern = timezone(timedelta(hours=-5))
    clock = FixedClock(datetime(2026, 12, 20, 9, 0, 0, tzinfo=eastern))
    with RecordWriter(tmp_path / "r.jsonl", clock) as writer:
        writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {})
    entry = read_record(tmp_path / "r.jsonl").entries[0]
    assert entry.time == "2026-12-20T14:00:00.000000Z"
    assert entry.moment == datetime(2026, 12, 20, 14, 0, tzinfo=UTC)
    with pytest.raises(RecordError, match="naive"):
        format_time(datetime(2026, 12, 20, 9, 0, 0))


def test_the_default_clock_gives_the_current_utc_time(tmp_path):
    before = datetime.now(UTC)
    with RecordWriter(tmp_path / "r.jsonl") as writer:
        writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {})
    moment = read_record(tmp_path / "r.jsonl").entries[0].moment
    assert before - timedelta(seconds=1) <= moment <= datetime.now(UTC) + timedelta(seconds=1)


def test_each_entry_is_on_disk_as_soon_as_it_is_appended(tmp_path):
    path = tmp_path / "record.jsonl"
    writer = write_some(path, 1)
    assert len(read_record(path).entries) == 1
    writer.append(EntryKind.SELECTION, Actor.WRITER, {"benefit": "b1"})
    assert len(read_record(path).entries) == 2  # flushed, not held in a buffer
    writer.close()


def test_starting_a_run_on_a_used_file_is_an_error(tmp_path):
    path = tmp_path / "record.jsonl"
    write_some(path).close()
    before = path.read_bytes()
    with pytest.raises(RecordError, match="already has entries"):
        RecordWriter(path, FixedClock())
    assert path.read_bytes() == before  # left exactly as it was
    # A file holding only a cut-short line is used too.
    torn = tmp_path / "torn.jsonl"
    torn.write_bytes(b'{"seq": 1, "ti')
    with pytest.raises(RecordError, match="already has entries"):
        RecordWriter(torn)


def test_an_existing_empty_file_and_a_missing_folder_are_fine(tmp_path):
    empty = tmp_path / "empty.jsonl"
    empty.touch()
    with RecordWriter(empty, FixedClock()) as writer:
        assert writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {}) == 1
    with RecordWriter(tmp_path / "run" / "deeper" / "record.jsonl") as writer:
        assert writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {}) == 1


@pytest.mark.skipif(os.name != "posix", reason="file modes are POSIX")
def test_a_new_record_is_readable_by_its_owner_only(tmp_path):
    path = tmp_path / "record.jsonl"
    write_some(path).close()
    assert path.stat().st_mode & 0o777 == RECORD_MODE == 0o600


def test_refs_must_name_earlier_entries(tmp_path):
    path = tmp_path / "record.jsonl"
    with write_some(path, 2) as writer:
        for refs in ([3], [0], [-1], ["1"], [True]):
            with pytest.raises(RecordError):
                writer.append(EntryKind.FAULT, Actor.CONTROLLER, {}, refs=refs)
        assert writer.append(EntryKind.FAULT, Actor.CONTROLLER, {}, refs=[1, 2]) == 3
    assert len(read_record(path).entries) == 3  # the refused appends wrote nothing


def test_append_refuses_bad_kinds_actors_and_data_and_writes_nothing(tmp_path):
    path = tmp_path / "record.jsonl"
    with RecordWriter(path, FixedClock()) as writer:
        with pytest.raises(RecordError, match="unknown entry kind"):
            writer.append("diary", Actor.CONTROLLER, {})
        with pytest.raises(RecordError, match="unknown actor"):
            writer.append(EntryKind.RUN_START, "editor", {})
        with pytest.raises(RecordError, match="comes from reader, not writer"):
            writer.append(EntryKind.READER_ANSWER, Actor.WRITER, {})
        with pytest.raises(RecordError, match="not JSON"):
            writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {"x": object()})
        with pytest.raises(RecordError, match="not JSON"):
            writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {"x": float("nan")})
        with pytest.raises(RecordError, match="mapping or a message"):
            writer.append(EntryKind.RUN_START, Actor.CONTROLLER, ["a", "list"])
        assert writer.last_seq == 0
        assert writer.append(EntryKind.RUN_START, Actor.CONTROLLER, {}) == 1
    assert path.read_text(encoding="utf-8").count("\n") == 1


def test_a_closed_writer_refuses_to_append(tmp_path):
    writer = write_some(tmp_path / "record.jsonl", 1)
    writer.close()
    assert writer.closed
    with pytest.raises(RecordError, match="closed"):
        writer.append(EntryKind.RUN_END, Actor.CONTROLLER, {"outcome": "rejected"})


# ---------------------------------------------------------------------- append-only (RC-2)


def test_the_writer_has_no_way_to_change_or_remove_an_entry():
    public = {name for name in dir(RecordWriter) if not name.startswith("_")}
    assert public == {"append", "close", "closed", "last_seq"}


def test_the_writer_opens_the_file_for_appending_only(tmp_path, monkeypatch):
    calls = []
    real_open = os.open

    def spying_open(path, flags, *args, **kwargs):
        calls.append(flags)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(record.os, "open", spying_open)
    write_some(tmp_path / "record.jsonl").close()
    assert len(calls) == 1
    flags = calls[0]
    assert flags & os.O_APPEND and flags & os.O_WRONLY
    assert not flags & os.O_TRUNC and not flags & os.O_RDWR


def test_no_code_path_opens_the_record_for_anything_but_appending_or_reading():
    """Every way record.py opens a file: one ``os.open`` with O_APPEND (writing), the
    ``fdopen`` of that descriptor in mode "ab", and ``read_bytes`` (reading)."""
    tree = ast.parse(inspect.getsource(record))
    opens = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = ast.unparse(node.func)
            if name.endswith(("open", "write_text", "write_bytes", "truncate", "unlink")):
                opens.append(ast.unparse(node))
            if name.endswith(("replace", "rename", "remove")) and name.startswith(("os", "self")):
                opens.append(ast.unparse(node))
    assert opens == [
        "os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, RECORD_MODE)",
        "os.fdopen(descriptor, 'ab')",
    ]
    assert "read_bytes()" in inspect.getsource(record.read_record)


def test_a_rewrite_is_a_new_entry_that_names_the_one_it_replaces(tmp_path):
    path = tmp_path / "record.jsonl"
    with write_some(path, 1) as writer:
        first = writer.append(EntryKind.SEGMENT, Actor.WRITER, Segment("p1", "Old.", ("t1",)))
        snapshot = path.read_bytes()
        writer.append(
            EntryKind.REWRITE,
            Actor.WRITER,
            {"part": "p1", "cause": "revision", "heading": None, "text": "New.", "truths": ["t1"]},
            refs=[first],
        )
    after = path.read_bytes()
    assert after.startswith(snapshot)  # Invariant 5: earlier entries are untouched
    contents = read_record(path)
    assert contents.entries[-1].refs == (first,)
    assert contents.entry(first).data["text"] == "Old."


# ---------------------------------------------------------------------- reading


def test_read_record_returns_the_entries(tmp_path):
    path = tmp_path / "record.jsonl"
    with write_some(path, 1) as writer:
        writer.append(EntryKind.READER_REQUEST, Actor.CONTROLLER, {"kind": "thesis"})
        writer.append(EntryKind.READER_ANSWER, Actor.READER, ReaderVerdict.no("Rust."), refs=[2])
    contents = read_record(path)
    assert contents.complete and contents.cut_short is None
    assert contents.last_seq == 3
    assert [e.kind for e in contents.entries] == [
        EntryKind.RUN_START,
        EntryKind.READER_REQUEST,
        EntryKind.READER_ANSWER,
    ]
    answer = contents.of_kind("reader_answer")[0]
    assert answer.actor is Actor.READER and answer.refs == (2,)
    assert ReaderVerdict.from_dict(answer.data) == ReaderVerdict.no("Rust.")
    assert Entry.from_dict(answer.to_dict()) == answer
    with pytest.raises(KeyError):
        contents.entry(4)


def test_an_empty_record_has_no_entries_and_a_missing_one_is_an_error(tmp_path):
    (tmp_path / "empty.jsonl").touch()
    assert read_record(tmp_path / "empty.jsonl").entries == ()
    with pytest.raises(RecordError, match="no such record"):
        read_record(tmp_path / "missing.jsonl")


@pytest.mark.parametrize(
    "cut", [b'{"seq": 4, "time": "2026-', b"{", b'{"seq": 4}', b"\xc3"], ids=repr
)
def test_a_last_line_cut_short_is_reported_not_a_crash(tmp_path, cut):
    path = tmp_path / "record.jsonl"
    write_some(path).close()
    with open(path, "ab") as handle:  # what an interrupted run leaves behind
        handle.write(cut)
    contents = read_record(path)
    assert [e.seq for e in contents.entries] == [1, 2, 3]
    assert not contents.complete
    assert contents.cut_short == cut.decode("utf-8", errors="replace")


def test_a_whole_entry_without_its_line_ending_is_still_cut_short(tmp_path):
    path = tmp_path / "record.jsonl"
    write_some(path, 2).close()
    whole = path.read_bytes()
    path.write_bytes(whole[:-1])  # the line ending of entry 2 never reached the disk
    contents = read_record(path)
    assert [e.seq for e in contents.entries] == [1]
    assert json.loads(contents.cut_short)["seq"] == 2


def test_two_reads_of_a_growing_file_agree_on_the_entries_they_share(tmp_path):
    path = tmp_path / "record.jsonl"
    writer = write_some(path, 2)
    early = read_record(path)
    writer.append(EntryKind.SELECTION, Actor.WRITER, {"benefit": "b1"})
    middle = read_record(path)
    # Half of the next entry has reached the disk, as a reader may see mid-write.
    next_line = b'{"seq": 4, "time": "2026-12-20T14:03:10.000000Z", "kind": "dr'
    with open(path, "ab") as handle:
        handle.write(next_line)
    torn = read_record(path)
    with open(path, "ab") as handle:
        handle.write(b'aw", "actor": "controller", "data": {}, "refs": []}\n')
    late = read_record(path)
    writer.close()

    reads = [early, middle, torn, late]
    assert [len(r.entries) for r in reads] == [2, 3, 3, 4]
    assert [r.complete for r in reads] == [True, True, False, True]
    for one in reads:
        for other in reads:
            shared = min(len(one.entries), len(other.entries))
            assert one.entries[:shared] == other.entries[:shared]


def test_a_break_in_the_sequence_is_an_error(tmp_path):
    path = tmp_path / "record.jsonl"
    write_some(path).close()
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(lines[0] + lines[2])  # entry 2 is missing
    with pytest.raises(RecordError, match="line 2: sequence breaks: expected 2, found 3"):
        read_record(path)
    path.write_bytes(lines[1] + lines[2])  # entry 1 is missing
    with pytest.raises(RecordError, match="expected 1, found 2"):
        read_record(path)
    path.write_bytes(lines[0] + lines[0])  # a repeated entry
    with pytest.raises(RecordError, match="expected 2, found 1"):
        read_record(path)


@pytest.mark.parametrize(
    "bad, message",
    [
        (b"not json\n", "not a JSON entry"),
        (b"\n", "not a JSON entry"),
        (b"[1, 2]\n", "JSON object"),
        (b'{"seq": 3}\n', "missing"),
        (b'{"seq": 3, "time": "t", "kind": "diary", "actor": "controller", "data": {}, '
         b'"refs": []}\n', "unknown kind"),
        (b'{"seq": 3, "time": "t", "kind": "gap", "actor": "editor", "data": {}, '
         b'"refs": []}\n', "unknown actor"),
        (b'{"seq": 3, "time": "t", "kind": "gap", "actor": "writer", "data": [], '
         b'"refs": []}\n', "data must be"),
        (b'{"seq": 3, "time": "t", "kind": "gap", "actor": "writer", "data": {}, '
         b'"refs": [3]}\n', "not an earlier entry"),
    ],
)
def test_a_line_that_is_not_an_entry_is_an_error(tmp_path, bad, message):
    path = tmp_path / "record.jsonl"
    write_some(path, 2).close()
    with open(path, "ab") as handle:
        handle.write(bad)
    with pytest.raises(RecordError, match=message) as caught:
        read_record(path)
    assert "line 3" in str(caught.value)
