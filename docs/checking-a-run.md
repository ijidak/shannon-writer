# Checking a run: `shannon check`

`shannon check` tells you whether a finished run did what the specification says. The specification (Section 9.1, Table 6) lists the checks a run's record must pass, and every one of them can be made from the record alone, so no model is called and nothing costs money. It is how we know the program behaves as specified, and how you can trust a particular result.

```bash
shannon check                                   # the most recent run of the project in this folder
shannon check .shannon/runs/2026-12-07_10-15-00 # one run's record folder
shannon check --verbose                         # every finding, and what each check looked at
shannon check --json > conformance.json         # the same results as JSON
```

With no folder it checks the newest run under `.shannon/runs/` of the project in the current folder. It prints one line per check: `PASS`, `FAIL` or `N/A`, the requirement codes, and what the check looks at. A failed line says where the record is wrong, what was expected and what was found:

```
PASS  GL-1, DR-1              The outline came before the draft, a pass before the final text, and the draft covered every heading and key point
PASS  GL-2                    Replaying each pass through the Restructurer gives the recorded next structure
...
FAIL  LP-1, LP-2, LP-3        The stopping condition worked out from the record matches the recorded outcome: run.json reshuffles: expected 1 (from the passes); found 2
...
12 checks: 11 passed, 1 failed, 0 not applicable. The run does not conform.
```

The exit code is 0 when no check failed, 1 when one did, and 2 when there was no record to check.

| Codes | What is checked |
|---|---|
| GL-1, DR-1 | Planning came before drafting, at least one pass before the final text, and the draft held every heading in order and every key point (or a redraft wrote it) |
| GL-2 | Replay: the Restructurer, given each pass's recorded structure, scores and pair table, gives the recorded next structure exactly, and so do the recorded operations |
| GL-3, IF-1 | Every utility is on the metric's scale, every disjointedness in [0, 1], the title's 1; the pair tables are complete; the recorded statistics match the scores |
| PL-3, RS-5 | Every structure has the brief's headings, in order; every sentence is one the draft or a redraft wrote, with the same text, in its own section |
| PL-5, PL-6 | Each section's share of planned utility is within `eps_plan` of its share of length; the opening holds at most `rho_open`; every section states its part of the thought |
| ME-2, ME-3 | Every score of zero or less has a reason; a repeat names a sentence that came before it |
| RS-1 | Recomputed from the pair table, reordering never raised a section's cost, a section was reordered only when its cost fell by more than `eps_r` (ADR 0019), and a section of at most `r_exact` paragraphs that was reordered got its cheapest order |
| RS-2 | After pruning no noise sentence is left, except a repeat whose original now comes after it |
| RS-3, RS-4 | The median and thresholds recomputed; each split at the balancing boundary, each merge with the neighbour of the lower link, and no others |
| LP-1 to LP-3 | Algorithm 1 walked again over the recorded scores: where it should stop, after how many reshuffles, and with which outcome; all match the record. A pass with a key point still missing and no redraft left must be listed in `run.json` under `carried_on`, must go on to the stability test and the reshuffle, and makes the outcome Partial (ADR 0016) |
| FD-1 to FD-4 | The final text has the edited structure's paragraphs in order, with its title and headings, and its measurement is within `eps_F` or the report notes the fallback |
| GL-4, FD-5 | The run ended with one of the four outcomes, and the report holds every pass and the final structure |

A run that kept its last paragraph in last place gets a thirteenth check. No run does that today; it is for the persuasive writing flow, whose draft ends with a conclusion ([ADR 0023](../architecture/adrs/0023-fixed-last-paragraph-and-no-headings.md)).

| Codes | What is checked |
|---|---|
| HO-4 | Only for a run whose `run.json` names a `fixed_paragraph`: in every structure of the edit loop that paragraph is the last one, and the only one marked as fixed. It may lose noise sentences, and is gone only if pruning removed its last one. The RS-1 and RS-3, RS-4 checks then expect it to be neither moved, divided nor merged |

A work with no heading has one section, the opening. The PL-5, PL-6 check does not apply the cap on the opening's share to it, since the opening is then the whole work.

`N/A` means the run never reached what the check is about, and is not a failure. A run Rejected while planning has no passes to replay; a run whose pair table could not be scored made no reshuffle; a cancelled run delivers its edited structure as it stood, so there is no stitched text to measure. The check's summary (`--verbose`) says why.

The checks follow the program as built where it departs from the letter of the specification (ADRs 0002, 0007, 0008, 0010, 0012, 0013 and 0023), and say so. ADR 0015 records how each line of Table 6 is read and what the record cannot show (the requests themselves, and whether the text kept its meaning, which only a model can judge). From Python:

```python
from shannon_writer.core.conformance import check_record

result = check_record("path/to/record-folder")
print(result.conforms)
for check in result.checks:
    print(check.status, check.code_text, check.title, [f.line() for f in check.findings])
```

## Checking a persuasive run

A run of the `persuasive` type has a second record beside the edit loop's: `record.jsonl`, one entry per turn ([`run-record.md`](run-record.md)). `shannon check` recognizes such a run by that file (its first entry is a `run_start` of the type `persuasive`) and makes two sets of checks, in this order:

1. **The checks above (Table 6), on its edit loop and final text**, exactly as for any run, including the HO-4 check that the conclusion stayed last. One does not apply and is printed as skipped, with the reason: `plan-spread` (PL-5, PL-6), which checks the Planner's outline, and a persuasive run has no Planner: its outline is handed over with its draft ([ADR 0029](../architecture/adrs/0029-handover-to-editing.md)). A run that ended before the hand-over (an incomplete project, no agreement, a stop before any paragraph) has no `run.json`, and every check of Table 6 is `N/A` for it.
2. **One check per row of the persuasive specification's Table 12** (Section 9.1), made from `record.jsonl`, `persuasive-report.json`, and the edit loop's `final.json` and `run.json`. No model is called.

```
A persuasive run. The base specification, Table 6 (its edit loop and final text):
  Skipped for this type: plan-spread (PL-5, PL-6), because it checks the Planner's outline, ...
PASS  GL-1, DR-1                    The outline came before the draft, ...
...
The persuasive specification, Table 12 (from record.jsonl):
PASS  PJ-1, PJ-3, WT-1              The first entry names the project, its version and the type; ...
      Not checkable from the record: That no request reached a model before the completeness check: ...
FAIL  RL-1, RL-2                    Every Reader request holds exactly its kind's content: ...: entry 17 (reader_request): expected only the content of a question request (Table 6); found also outline
...
```

| Codes | Name | What is checked |
|---|---|---|
| PJ-1, PJ-3, WT-1 | `run-start` | The first and only `run_start` names the type `persuasive`, the project's name, and a version that is the version of the content recorded beside it. If that content is not complete for the type, nothing but a `run_end` Rejected for an *incomplete project* follows |
| PJ-4 | `unattended` | No entry from a human but a pause; in an unattended run every pause is the controller's, with no choice (so *wrap up*) |
| PJ-6, PJ-7 | `project-content` | Every soul document and truth shown to the Reader or handed over is the project's recorded text; the selection's benefit and persona and every truth named anywhere are the project's; the report names the same project and version |
| WT-3, WT-6 | `outlined-type` | Always `N/A` here: the row is about outlined runs, which have no `record.jsonl` and are checked as before |
| RL-1, RL-2 | `reader-isolation` | Every `reader_request` holds exactly its kind's fields (Table 6): the selected persona's soul document, the thesis in force and the promise; the truths in order only for a truths request; the text only for a question (the article so far, as replay rebuilds it) or a verdict (the whole draft, or the final text of `final.json`). Anything more, such as an outline, an earlier question, a ruling or an earlier answer, fails. One answer per request |
| RL-5, RC-4 | `replay` | `replay` of `persuasive.state` applies every entry under the rules of the run and rebuilds the outline and the article after each; it refuses a record that breaks a rule or whose outline, agreement or gap is not the one rebuilt |
| NG-1, NG-7 | `starts` | Each start has a `draw` of a truth not tried before, from the untried truths in project order, and it is the truth `random.Random(seed)` draws; at most `max_starts` starts; *no agreement* only when they ran out |
| NG-3 to NG-6 | `negotiation` | Per start, at most `max_rounds` thesis requests, then at most `max_rounds` truths requests; every *no* has reasons and is followed by the Writer's decision (thesis) or ordering (truths); the thesis does not change across the truths requests |
| NG-8, WL-1 | `agreement` | Nothing of the writing loop before the agreement; the starting outline is one proof step per agreed truth, in order; the first segment is the title, written once |
| WL-2, WL-3 | `consulting` | While consulting, exactly one question request between the title and the first body segment, between body segments, and after the last; none once consulting ended (wrap up, stop, a fault) or after the conclusion |
| WL-4, RU-5, RU-6 | `outline-changes` | In every `outline_change` the written parts are the same, in the same order; an added or moved part is directly after the pointer and the other planned parts keep their order; an accept adds at most `answers_per_question` parts, each an answer to its question |
| WL-5, WL-6, EN-3 | `segments` | Every body segment, rewrite and the conclusion names at least one truth, all of them the project's; every body segment comes from a part of the outline with a purpose; the conclusion rests only on truths the body rests on |
| RU-1 to RU-3 | `rulings` | Every question has exactly one ruling, with a reason, unless a fault left it unruled; a *none* only where the Reader had no question; a strengthen names an earlier question ruled accept or planned, at most once, and its rewrite follows |
| RU-7 | `gaps` | Every gap ruling has its `gap` entry; every gap is in the report; no part of any outline answers a question ruled a gap |
| WL-10, WL-11 | `pause` | A pause, with the right `x`, follows each accept that brings `x` to a multiple of `pause_every`, and only then; no question request after a wrap up; nothing but `run_end` after a stop |
| EN-4 to EN-6 | `verdicts` | A verdict request follows the conclusion; at most `max_revisions` revision passes; a pass only rewrites segments already written, after a *no*; no verdict after a *yes*; the title is never rewritten; the report does not call a draft convincing when its last verdict was *no* |
| HO-1 to HO-5 | `handover` | The `handover` holds exactly the fields of Table 8, built from the draft: the agreed thesis, the benefit, the form, the soul document, the title, the headings in order, one key point per body segment, `fixed_last` the conclusion (and `run.json` fixes it for the edit loop, whose HO-4 check above follows it), the project's truths; every redraft rests on truths and refers to the hand-over |
| HO-6, RC-6 | `final-verdict-and-report` | After the last `edit_pass`, a verdict request on the final text, answered or with a fault; `persuasive-report.json` holds every item of RC-6, and its counts agree with the record |
| RC-2, RC-3 | `record` | Sequence numbers run 1, 2, 3 ... with no break; times never go back; each entry by an actor that may write it; one `run_start` first and one `run_end` last; every rewrite names the entry it replaces; the report, written at the end of the run, still agrees with every entry it repeats (the questions, rulings, negotiation, gaps, pauses, verdicts, outcome) |

`replay` already refuses a record that breaks the rules of the state. The other checks do not repeat it: they look at what replay cannot see, so a doctored record often fails two checks, replay and the one that names the rule.

Some of what a row asks is not in the files of a run. Each such part is printed under its check as **Not checkable from the record**, with the reason, and is never counted as a pass:

- what the Writer was shown (only its outputs are recorded), and so whether a request reached a model before the completeness check;
- whether the run wrote to the project's files on disk (`tests/test_persuasive_run.py` compares the corpus before and after a run);
- whether the Reader model kept anything between requests (RL-2 inside the model);
- judgements of meaning: that the title states the promise, that a segment's claims rest on its truths, that a question is fundamental or the same as an earlier one, that no truth answers a gap;
- with one copy of the record, that no entry changed after it was written. Keep a copy part-way through (or of a finished run) and give it with `--earlier`: every entry in it must still be in the record, unchanged.

```bash
cp .shannon/runs/2026-12-20_14-03-07/record.jsonl /tmp/record-copy.jsonl
shannon check .shannon/runs/2026-12-20_14-03-07 --earlier /tmp/record-copy.jsonl
```

`--earlier` is refused (exit 2) for a run of the outlined type. From Python:

```python
from shannon_writer.persuasive.conformance import check_persuasive_run, is_persuasive_run

if is_persuasive_run(folder):
    result = check_persuasive_run(folder)        # earlier="copy.jsonl" for RC-2 across time
    for check in result.own_checks:              # result.base_checks are Table 6's
        print(check.status, check.code_text, check.title, check.not_checkable)
```

[ADR 0031](../architecture/adrs/0031-persuasive-conformance.md) records how each row is read and what was decided. The tests are `tests/test_persuasive_conformance.py`: a conforming run of each kind passes every check, and for each behaviour Section 9.4 calls non-conforming a doctored copy of a good record fails the check that names it.
