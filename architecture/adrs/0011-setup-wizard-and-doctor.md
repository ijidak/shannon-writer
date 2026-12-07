# 0011. The setup wizard and the doctor

Status: accepted (2026-12-07)

## Context

The specification says nothing about installation or first run. A new user has to get from
nothing to working models with their own keys, without opening a settings file, and the same
steps must be scriptable. `shannon doctor` has to say which configured model does not work, and
why, without ever printing a key.

## Decision

- **A package of its own, `shannon_writer.setup`.** It sits above `config` and `models` (it uses
  both), so neither of those has to know about the other. The CLI (`setup`, `doctor`, and bare
  `shannon` when nothing is configured) and the harness's `/model` use it.
- **The wizard talks through an `Asker`** (say, ask, ask for a secret). `ConsoleAsker` uses
  prompt_toolkit in a terminal, so OpenRouter's model list (several hundred names) filters as the
  person types, and `getpass` for keys. `ScriptedAsker` answers from a list in the tests. The
  wizard also filters by itself when the typed text is not a full model name: one match is taken,
  several are listed.
- **Everything that reaches a provider goes through `Clients`** (build a Writer, list OpenRouter's
  models, a clock). Tests pass fakes built on `FakeWriter`; nothing in the tests reaches the
  network.
- **One tiny request per check**: a fixed system prompt, "Reply with OK.", temperature 0, at most
  16 output tokens, 30 seconds. A temporary failure (provider busy or down, rate limited, network
  failure) is tried twice more, 2 seconds apart. Success means the provider answered; the reply's
  text is not checked, because a reasoning model may spend those few tokens thinking and return
  nothing.
- **Only a refused key, no credit or an unknown model blocks setup.** A check that still fails
  for a temporary reason is a warning: with `--yes` or a flag, setup prints "Could not check
  <model> just now (<reason>). Keeping it; run 'shannon doctor' later." and writes the settings;
  asked interactively, it offers keep it (the default), try again, or choose another. A
  provider's outage at setup time says nothing about whether the choice is right. Any other
  failure (a refused request, an unexpected error) still stops a scripted setup and asks
  "Keep it anyway?" interactively.
- **The key is checked before the model is chosen** (the task's order), with the provider's
  default *scoring* model, the cheapest one in `defaults.py`. An "unknown model" answer counts as
  an accepted key, because the provider checked the key first; so a retired default model name
  cannot block setup. Each chosen model is then checked with its own tiny request.
- **Keys.** A key already found (environment, then `credentials.toml`) is offered first. A typed
  key is stored with `store_key` in the owner-only `credentials.toml` under the provider's usual
  variable name. If that variable is already set in the environment (the person declined it),
  the environment would win over the stored key, so the typed key is stored as
  `SHANNON_<PROVIDER>_API_KEY` and `key_env` names that. A key named by an environment variable
  is not copied unless `--store-keys` is given. Keys are never accepted on the command line, only
  the name of a variable that holds one, so they never reach shell history.
- **What is written.** Setup changes only the model settings of the user's `config.toml`
  (`writers.primary`, `writers.secondary`, and the scorer's `provider`, `model`, `key_env`) and
  keeps every other setting and comment, using `config.edit.set_in_text` plus a small remover. The
  whole result must load before anything is written; keys are stored, then the file replaced.
  When the person accepts the default scoring model, no scorer model is written, so the scorer
  keeps following the primary writer's provider as ADR 0004 describes. "Same as the primary
  writer" writes the primary writer's provider, model and key variable into `[scorer]`.
- **The second writer on OpenRouter** shares the primary's key. Its default is the first of
  `OPENROUTER_SECOND_WRITER_MODELS` (in `defaults.py`) whose maker differs from the primary
  writer's, because a review is worth more from another maker. Choosing the same maker is allowed
  with a note.
- **Bare `shannon` runs setup first** when there is no user file, no project file and no
  `SHANNON_` setting variable, and only in a terminal. A cancelled setup does not open the
  harness.
- **Doctor** checks each configured slot (primary writer, secondary writer if set, scoring model,
  even when the scorer repeats a writer's model) and prints one row each, then one problem line
  and one hint per failure. A missing key skips the request and counts as a failure. Error text
  from a provider passes through `models.errors.redact` with the key itself, because some
  providers echo part of a key. `--offline` only looks for keys.
- **`/model` in the harness** takes `/model <slot> [<provider>] <model>` and writes the user file,
  because the harness has no way to ask follow-up questions yet. Changing a provider also sets
  that provider's usual key variable (for the scorer, the primary's variable when it is the same
  provider). It warns when a project file or environment variable still overrides the change, or
  when no key is found. The status line's model names are read from the settings when the harness
  starts and after each `/config` or `/model`.

## Consequences

- Setup is idempotent: running it again replaces the model settings and nothing else.
- A scripted setup (`--yes`) fails with exit code 1 and writes nothing if a key or model does not
  work, unless `--no-check` is given.
- The probe costs a few tokens per model per run of setup or doctor.
