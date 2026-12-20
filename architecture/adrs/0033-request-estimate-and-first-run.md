# 0033. The request estimate, and getting ready for a first run

Status: accepted (2026-12-20)

## Context

A persuasive run asks the Reader about every paragraph, so it makes many more requests than the
outlined type's two or so. The author wanted to know how many before the first real run, and to
find out that a project is incomplete before sending anything. The specification gives the pieces
(Section 9.3, Equations 1 to 4 and Proposition 3) but no program printed them, and it states a
bound for the Reader's requests only. This record covers the estimate, the guide, the live test,
and what the specification left open.

## Decision

### 1. `--estimate` is an option of the persuasive type

`shannon run --type persuasive --estimate` is added with the type's other options (`--persona`,
`--length`, `--attended`), so it is shown under "options for --type persuasive" and refused for
another type. Its run function loads the project, resolves the limits exactly as a run does (the
same `_check_options` and `_parameters`), checks completeness with the same `check_complete`, and
prints. It builds no model: the components factory is never called, so no key is needed and none
is read. An unknown `--persona`, `--benefit` or `--truth`, limits that are not usable, and an
incomplete project are reported in the words a run uses (the incomplete-project lines are one
shared function, `incomplete_lines`) and exit 2 with no estimate. A complete project exits 0. A
test gives `shannon run` writers that raise when called, and a builder that fails the test if it
is asked to build them.

The same estimate is printed when a real run starts (`shannon run`, and `/run` in the harness,
after what the harness already shows). It is not printed for an incomplete project, which the run
reports itself.

### 2. What is counted

- **The starting outline** `n_0` is Equation 1 (`PersuasiveParameters.starting_outline_size`).
- **Expected body segments** is Equation 4, `(n_0 + alpha) / (1 - alpha)`, which assumes `g = 1`;
  with another `answers_per_question` the estimate says it is rough.
- **Expected requests** are Equation 3 with one attempt and `r = 3`, as Section 9.3 does:
  `R = r + (n + 1) + 2` for the Reader, `W = r + 2n + 3` for the Writer. At `n_0 = 5` they give 32,
  39 and 54 for accept rates of 0.2, 0.4 and 0.6, as the specification says, and the test compares
  them with `system-design/persuasive-writing/worked-example.py`.
- **The Reader's most** is Proposition 3 (Equation 2) at the starting outline's size, `2 N_s N_r
  + (n_0 + g X_max + 1) + (N_v + 1)`, and one more for the final verdict: 47 and 48 at the
  defaults with five truths. The agreed outline can hold more truths than the starting outline
  (negotiation adds and removes them, up to every truth the project has), so the estimate also
  gives the most at that ceiling.
- **The Writer's most is not in the specification.** The specification calls `W` an estimate
  ("about") and gives no bound. The estimate gives one, counted as Equation 3 counts it, from how
  the flow asks the Writer for things, at the worst case of every limit: the selection (1);
  negotiation at most `2 N_r + 1` in each of `N_s` attempts (a proposal, a decision after each
  *no* to the thesis, and an ordering before each truths round and one after the last *no*);
  the title (1); at most `n_0 + g X_max` segments; a ruling and a strengthening rewrite at each of
  at most `n_0 + g X_max + 1` consultations; the conclusion (1); at most `N_v` revision passes;
  and one request to name the gaps. This is generous (a strengthening at every consultation is
  not something a run does), and the text of the estimate says that it is derived and generous.
  Scripted runs, which are not worst cases, stay below it in the tests. If the specification gains
  a bound, replace this one.
- **Retries are not counted.** A reply that cannot be read is asked for again up to `t_max` times;
  the estimate says so.

### 3. The edit loop gets no figure

Neither the existing code nor the base specification bounds the edit loop's scoring requests
for a run: Section 9.3 of the base specification counts them for an article of a given size
(about 270 a pass for 1,500 words, and at most `k_max` reshuffles). The size of a persuasive
article is not known until it is written, so the estimate says that the edit loop and the final
draft add their own requests, that no figure is given, and quotes the base specification's example
for scale only, with `k_max` and `t_max` from the settings.

### 4. A first-run guide, and a live test that is never run by the ordinary tests

`docs/first-persuasive-run.md` is the guide. Every command in it is one that needs no model and
was run, or one whose `--help` was read (`shannon doctor` without `--offline` sends a tiny request
to each configured model; the guide says so).

`tests/live/test_persuasive_live.py` writes a four-truth, one-benefit, one-persona project in a
temporary folder, runs the whole flow with `--length 2`, and checks that the run was not
Rejected, that `shannon check` passes, that the corpus files are unchanged and that the Reader's
requests did not exceed the estimate's most. It skips itself unless `SHANNON_LIVE_TESTS=1` is set
and a key is present, as the other live tests do. Two choices the task left open:

- The task asked for no revision passes. `max_revisions` cannot be 0 (the limit's range is 1 or
  more, Table 3), so the test uses 1, which makes no pass when the Reader says yes to the draft.
- The "cheapest suitable models" are those of the first provider with a key among Google,
  Cerebras, Anthropic and OpenRouter, using the models the other live tests use
  (`SHANNON_LIVE_<PROVIDER>_MODEL` overrides). The Writer and the Reader are the same model, as
  separate requests; the scoring model is the provider's default one.

## Consequences

- A person sees the number of requests, the models and any problem with the project before any
  request is made. The Writer's bound is an addition to the specification, not a departure from it.
- `run.py` gains two functions and a shared function for the incomplete-project lines; its
  behaviour for a run is unchanged except for the estimate printed first.
- The live test has never been run by the person who wrote it. Its first run is the author's,
  with keys, and spends a few cents.
