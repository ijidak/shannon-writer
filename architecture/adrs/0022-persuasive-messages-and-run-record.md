# 0022. The persuasive flow's messages and its run record

Status: accepted (2026-12-20)

## Context

The persuasive writing flow specification (`system-design/persuasive-writing/`) lists the
messages that pass between the Writer, the Reader and the Controller (Table 9), says which of
their faults make an output "not well formed" (PI-1), and requires an append-only record of every
turn (RC-1 to RC-5, Table 10). It says the field names are illustrative and leaves open how
things are identified, what the record looks like on disk, and which checks belong to a message
and which to the Controller. Every other part of the flow writes and reads these, so the choices
are recorded here. The full contract for the record is `docs/run-record.md`.

## Decision

- **One frozen dataclass per message of Table 9** in `shannon_writer.persuasive.messages`, each
  a `JsonRecord` with `to_dict` and `from_dict`, as the shared types of `core` are. A message
  checks, when it is built, everything PI-1 asks that needs no knowledge of the run, and raises
  one error, `MessageError` (a `ValueError`), saying what is wrong. Checks that need the run's
  state (that an identifier exists, that an ordering is a permutation of `S`, that an Accept adds
  at most `g` parts, that a Planned part is still planned) are the Controller's.
- **A ruling carries what its kind needs and nothing else.** A `reject` with an `earlier`
  question, or a `planned` with new parts, is refused, not ignored, so a confused Writer output
  is caught and retried. `none` is a ruling too, with the Controller's reason, so every
  consultation has exactly one `ruling` entry.
- **"More than one question"** is counted by question marks that end a sentence (followed by
  white space or the end of the text). A question mark inside a quotation does not count, and a
  list of two questions is refused. This is a heuristic: a Reader that asks two things in one
  sentence ("is it heavy and does it rust?") passes, which the rulings can cope with.
- **Identifiers are strings.** Project items keep their own. The Controller names parts `p1`,
  `p2`, ... and questions `q1`, `q2`, ... in order of creation. A ruling names questions and
  parts by identifier; the question's text is in the `reader_answer` entry the ruling refers to.
- **The title and the conclusion are segments of the reserved parts `title` and `conclusion`.**
  The title rests on no truth and has no heading (WL-1); every other segment rests on at least one
  truth. This keeps one `Segment` type and one `segment` entry kind for all three, which Table 10
  implies, and lets a revision rewrite the conclusion by naming it. The title can never be
  rewritten (EN-5).
- **The record is one JSON Lines file**, `record.jsonl` in the run's folder by default. Each
  line has `seq`, `time` (UTC, ISO 8601), `kind`, `actor`, `data` and `refs`. For kinds that
  carry a message, `data` is exactly the message's `to_dict()`. The Controller writes the entries
  for the kinds Table 10 adds plus `retry` (PI-2) and `edit_pass` (the base pass records in their
  place); the full list is twenty kinds.
- **Append-only is enforced by construction.** `RecordWriter` opens the file with `O_APPEND`,
  never `O_TRUNC`, flushes after each entry, and has no method that changes an entry. It refuses
  a file that already holds anything, so a run cannot write over or after another's record;
  resuming a run is left for later. New files are created with mode `0600` (PI-6).
- **Each kind has a fixed set of actors**, and `append` refuses any other: a `reader_answer`
  comes only from the reader, a `pause` from the human or (when nobody answered) the
  controller. `refs` must name earlier entries.
- **A request and its answer are two entries.** The request is written before it is sent, so an
  interrupted call is visible. A retried request is not written again; each failed attempt adds
  a `retry` entry with the error and the refused output, and a request that fails for good adds a
  `fault`.
- **A last line without a line ending is cut short**, even if its text happens to be a whole
  entry. `read_record` leaves it out and reports it in `cut_short`; any other bad line, or a break
  in the sequence, is an error naming the line. This way two reads of a growing file always agree
  on the entries they share.
- **The writer flushes but does not `fsync`.** A killed process loses nothing it wrote; a power
  failure may lose the last entries. That keeps every entry cheap, and RC-5 is about runs that
  end, not about the machine.

## Consequences

- Other parts of the flow import the messages and `RecordWriter` from `shannon_writer.persuasive`
  and write entries as `docs/run-record.md` says. A change to an entry's data is a change to that
  page.
- A Writer or Reader adapter parses a model's output with `from_dict` and treats a
  `MessageError` as a failed request (PI-1), recording a `retry`.
- `read_record` checks the envelope of each entry, not its `data`. Checking data against the
  shapes, and replay (RC-4), are for the conformance checks of the persuasive flow.
