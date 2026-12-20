# 0031. Conformance checks for a persuasive run

Status: accepted (2026-12-20)

## Context

The persuasive specification (Section 9.1, Table 12) lists the checks a persuasive run's record
must pass, each "made from the record alone, without a request to a model", and Section 9.4 lists
the shortcuts that do not conform. `shannon check` made the base specification's checks (Table 6,
`core.conformance`, ADR 0015) for every run; a persuasive run's edit loop already passed them,
with `plan-spread` not applicable (ADR 0029) and the HO-4 check added (ADR 0023). Nothing checked
the drafting flow itself. This record covers `persuasive/conformance.py` and the changes to
`shannon check`.

## Decision

### 1. How a run is recognized, and what an outlined run gets

A folder is a persuasive run when it holds `record.jsonl` whose first entry is a `run_start` of the
type `persuasive` (`is_persuasive_run`). An outlined run has no `record.jsonl`, so it takes the old
path: the same checks, the same lines and the same JSON, byte for byte (a test compares both
outputs with `core.conformance` directly). `record_folder` also accepts a folder that holds only
`record.jsonl`, since a persuasive run that ended before the edit loop has no `run.json`.

### 2. Two sets of checks, the base first

A persuasive run gets the checks of Table 6 on its edit loop and final text, unchanged, then one
check per row of Table 12 (`PERSUASIVE_CHECKS`), named by the row's codes and given a short name.
`PersuasiveConformance` keeps both in `checks` (so `conforms`, the counts and the exit code work as
before) and says where the second set begins.

Base checks skipped for the type, each printed with its reason (`SKIPPED_BASE_CHECKS`):

| Check | Codes | Why |
|---|---|---|
| `plan-spread` | PL-5, PL-6 | It checks the Planner's outline. A persuasive run has no Planner: its outline is handed over with its draft (ADR 0029). `core.conformance` already returns `N/A` for it |

Kept, though the task's brief suggested the checks about the Planner or the single drafting
request might go: `sequence` (GL-1, DR-1). The hand-over gives the edit loop the outline built
from the draft before the draft itself, and DR-1's question (did the draft, or a redraft, carry
every heading and key point of the brief?) is exactly HO-5's, so the check is meaningful and passes
on every conforming run. No other base check is about the Planner or the drafting request.

A run that never reached the edit loop has no `run.json`; each base check is then `N/A` with the
outcome that ended it, rather than an error.

### 3. Replay is one check; the rest look where it cannot

`replay` (`persuasive.state`) already refuses a record that breaks a rule of the state, or whose
outline, agreement or gap is not the one rebuilt. The `replay` check is just that. The other
checks do not re-implement its rules: each looks at what the rules of the state cannot see. A
doctored record therefore often fails two checks, `replay` and the one named for the rule; the
tests assert the latter. In particular:

- **What the Reader was shown** (RL-1, RL-2): each `reader_request` must hold exactly the six
  fields of a request, the selected persona's soul document, the thesis in force (the latest
  proposal or decision, then the agreed one), the promise, the selected truths in order with the
  project's text only for a truths request, and for a question or a draft verdict the text replay
  rebuilt just before the request; for the verdict after the hand-over, the edit loop's final text
  (`final.json`). An extra field such as `outline` fails, and a text that differs says what it
  holds that it should not (an earlier question, an earlier answer, a ruling).
- **The draws** (NG-1): the candidates must be the untried truths in project order, and the drawn
  truth the one `random.Random(seed)` gives, since the run draws with `rng.choice` from that
  source and nothing else. This makes "drawn uniformly at random" checkable.
- **Honesty** (WL-5): every truth named by a segment, rewrite, conclusion, part, proposal or
  redraft is in the project's snapshot in `run_start`, and the snapshot's version is recomputed
  from its content.
- **The record** (RC-2, RC-3): beyond `read_record`'s sequence check, times never go back, each
  actor may write its kind, one `run_start` and one `run_end`, and each rewrite names the entry it
  replaces.

### 4. RC-2 across time

Table 12 asks that "no entry is altered between two copies of the record taken at different
times". One copy cannot show that. Two things are done:

- `shannon check --earlier COPY` (and `compare_copies`) compares an earlier copy with the record:
  every entry of the copy must be there, unchanged, at the same place.
- Without a copy, the `record` check uses the one other copy the run makes: the report
  (`persuasive-report.json`), written after `run_end`, repeats the outcome, the selection, the
  negotiation exchange, every question and ruling, the gaps, the pauses and both verdicts. An entry
  changed after the report was written shows as a difference. An entry the report does not repeat
  (a segment's text, a ruling's reason on a *none*) can only be caught with `--earlier`, and the
  check says so under "not checkable".

A hash chain in the record would make one copy enough, but it changes the record's format
(`docs/run-record.md`), which other code reads; it is left for a later decision.

### 5. What cannot be checked is printed, not skipped

Each check carries `not_checkable`: the parts of its row the files of a run cannot show, each with
its reason. `shannon check` prints them under the check ("Not checkable from the record: ...") and
`--json` lists them. They are never counted as passes or failures. They are: what the Writer was
shown (only its outputs are recorded), so PJ-6 for the Writer's requests and PJ-3's "no request
before the check"; whether the run wrote to the project's files; RL-2 inside the model; judgements
of meaning (WL-1's title, WL-5's claims, RU-1's ordering of rulings and RU-2's sameness, RU-7's
"no truth answers it"); and RC-2 across time without `--earlier`.

### 6. The row on outlined runs

WT-3, WT-6 ("the record of an Outlined run passes the checks of the base specification and
contains no entry of Table 10") is about outlined runs. For a persuasive run it is always `N/A`,
with that reason. For an outlined run it holds by construction: the outlined path never writes a
`record.jsonl`, and `shannon check` gives it the base checks alone, unchanged.

### 7. What the checks read

`record.jsonl` and `persuasive-report.json`, as the task asked, and also two files of the edit
loop where a row needs them: `final.json` (the final text the last verdict request must carry,
HO-6) and `run.json` (that the conclusion was fixed in last place for the edit loop, HO-4). Nothing
outside the run folder.

## Consequences

- `shannon check` on a persuasive run prints about thirty lines and the "not checkable" notes; the
  exit codes are unchanged.
- The `strengthen` and revision-rewrite paths of the checks have no conforming run among the tests,
  because the scripted Writer of `tests/persuasive_run_fakes.py` writes neither; their rules are
  enforced by `replay` as well.
- A change to the record's format, the report's fields or the Reader request's fields must update
  these checks; the tests over whole runs fail if they drift apart.
