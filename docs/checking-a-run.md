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
