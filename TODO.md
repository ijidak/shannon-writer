# To-dos: things to come back to

Follow-ups the author has parked. Nothing here is being worked on. Each item says what the question
is and where to look, so it can be picked up cold. Add new items at the end of a section, with the
date. When an item is done or dropped, delete it and say so in the commit.

This is not the changelog ([`CHANGELOG.md`](CHANGELOG.md)) and not a build plan (those are
roadmaps; see [`AGENTS.md`](AGENTS.md)).

## Do first: test the persuasive type

None of the persuasive flow has been run with real models. Everything below this section waits on
what the first runs show.

- [ ] **Make the first real persuasive run.** Follow
  [`docs/first-persuasive-run.md`](docs/first-persuasive-run.md). Run `--estimate` first: it sends
  nothing and says how many requests the run can make. *(2026-12-20)*
- [ ] **Read the two sample soul documents before trusting a run on them.** They are drafts:
  [`induction-cook.md`](examples/persuasive-cast-iron/personas/induction-cook.md) and
  [`weekend-searer.md`](examples/persuasive-cast-iron/personas/weekend-searer.md). *(2026-12-20)*
- [ ] **Run the live end-to-end test once.** It has never been run. In the repo:
  `SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_persuasive_live.py -v -rs -s`. It makes real
  requests on a tiny made-up project. *(2026-12-20)*
- [ ] **Try the attended pause in a real terminal.** In the harness (`shannon`, `/type persuasive`,
  `/run`) the pause question has only been tested with piped keystrokes. *(2026-12-20)*
- [ ] **Check the request estimate against a real run.** The Writer's "at most" figure is derived,
  not from the specification (ADR 0033), and the edit loop's requests are not bounded in the
  estimate. Compare both with what a run actually sends. *(2026-12-20)*

## Theory paper: "An Adversarial Workflow for Persuasive Writing"

Source: [`theory/persuasive-writing/`](theory/persuasive-writing/README.md).

- [ ] **Come back to Proposition 1 (Section 7.1).** It now says the draft is *logical* in two
  tiers. A paragraph written for a question the Reader asked is logical by construction. A
  paragraph that carries a proof step has a weaker warrant: the Reader's earlier agreement to the
  order, not a question asked at that point. Decide whether that is the right statement, whether
  the weaker tier should be strengthened (for example by an explicit assumption), and whether the
  abstract and conclusion say it the right way. Left as written for now. *(2026-12-20)*
- [ ] **Ask the Reader several times at each point (sampling).** The author likes this idea. Today
  each consultation is one draw from the Reader's questions. Asking several times and taking the
  question that comes up most consistently would make the choice less of an accident, and it would
  estimate the Reader's distribution of questions, so a run could report the surprisal of each
  paragraph and the perplexity of a draft (Section 4.4). It multiplies the Reader's requests, and
  it touches the theory (Assumption 1, Proposition 1), the specification (the Reader's rules and
  the request bound of Proposition 3), the settings and the estimate. Wait for real runs before
  designing it. *(2026-12-20)*
- [ ] **Test cohesion.** The method does not guarantee or test the link from each paragraph to the
  one before it; the Writer is left to write it (Sections 7.1 and 8). One idea in the paper: ask a
  reader shown only one paragraph what it expects next. See first whether real drafts have jumps
  that read badly. *(2026-12-20)*
- [ ] **Read and accept the paper.** It has been revised since the author last read it whole: the
  unit is a segment, cohesive is local, logical is global, and the paper now says plainly that
  cohesion is not guaranteed. *(2026-12-20)*

## Design specification: "The Persuasive Writing Flow"

Source: [`system-design/persuasive-writing/`](system-design/persuasive-writing/README.md). It is a
draft until the author has read and accepted it.

- [ ] **Read and accept the specification.** *(2026-12-20)*
- [ ] **Decide the places where the program departs from the specification's wording.** Each was a
  builder's choice and is recorded in the ADR named. *(2026-12-20)*
  - A revision pass in which the Writer rewrites nothing does not ask the Reader again
    (ADR 0028).
  - `persuasive.max_revisions` cannot be 0, so every run gets at least one revision pass.
  - After a negotiation's last "no" the Writer is still asked for its decision: one extra request
    (ADR 0026).
  - A record entry kind the specification does not list, `redraft` (ADR 0029).
  - The `plan-spread` check is "not applicable" to a persuasive run (ADR 0029).
  - The Reader is not shown truth identifiers, and a failed Reader request is repeated unchanged
    (ADR 0024).
  - A project is incomplete if any persona's soul document is empty (ADR 0020).
- [ ] **Should the conclusion be protected from the edit loop?** If every sentence of the
  conclusion scores as noise, the edit loop removes it whole. The run notices and says so in the
  report, and does not put it back (ADRs 0023 and 0029). *(2026-12-20)*
- [ ] **A record that cannot be altered unnoticed.** `shannon check` catches a changed record
  entry only with an earlier copy (`--earlier`). A hash chain in the record would close that, at
  the cost of a change to the record format (ADR 0031). *(2026-12-20)*
- [ ] **Segment headings.** Only a segment added for an accepted question can carry a heading; a
  proof step never does (ADR 0025). Check on real articles whether that reads well.
  *(2026-12-20)*

## Program

- [ ] **Tests for Strengthen and revision on a conforming run.** The scripted stand-in models
  cannot produce a Strengthen ruling or a revision pass, so those paths of the conformance check
  have no test on a run that should pass (ADR 0031). *(2026-12-20)*
- [ ] **Conformance imports two private helpers** from the persuasive package (ADR 0031). Make
  them public or move them. *(2026-12-20)*
