# 0004. Settings and credentials

Status: accepted (2026-12-06)

## Context

The specification names no provider and no model, and its Table 2 values are "illustrative, not
required". The program must run for anyone with their own accounts, so nothing about a provider,
a model or a tuning value may be fixed in code. Several tasks build on one settings object, so
its shape had to be fixed early.

## Decision

- **Files.** `config.toml` in the per-user folder, and an optional `.shannon/config.toml` found
  from the current folder upward. Precedence, low to high: built-in defaults, user file, project
  file, environment variables. Merging is per setting, not per file or per table.
- **The per-user folder** is `~/.config/shannon` on macOS and Linux, or `$XDG_CONFIG_HOME/shannon`
  when `XDG_CONFIG_HOME` is an absolute path. On other systems it is the folder
  `platformdirs.user_config_dir("shannon")` gives. `SHANNON_CONFIG_DIR` overrides all of these.
  `credentials.toml` sits in the same folder.
- **One table of settings** (`config/schema.py`) holds every setting's name, type, bounds,
  default text and environment variable. File reading, environment overrides, `shannon config`
  and a test that the README lists every setting all use it. Environment variables are
  `SHANNON_` plus the name: `WRITER_PRIMARY_*`, `WRITER_SECONDARY_*`, `SCORER_*`, `ROLE_*`,
  `REVIEW_*`, `PARAM_*`.
- **Models live in `config/defaults.py` only.** Per provider: one writing model, one small scoring
  model, and the usual key variable. Names were checked against each provider's documentation and
  model list on 2026-12-06. Cerebras served only two models, so both roles use the faster one,
  `gpt-oss-120b`.
- **The scorer is separate from the writers.** Its provider may be any allowed one. With no
  scorer settings it uses the primary writer's provider and key and that provider's default
  scoring model (the small, fast one), not the primary writer's own model: the edit loop makes
  hundreds of small requests, so it should not run on the big model. Any of provider, model and
  key_env set in a file or variable overrides its part. `shannon config show` reports where each
  scorer value came from, for example "default scoring model for openrouter".
- **Keys are never in settings files.** A settings file names a variable (`key_env`). A key is
  read from that environment variable first, then from `credentials.toml` beside `config.toml`,
  a flat file of `NAME = "key"` lines. Loading settings warns when that file is readable by
  anyone but its owner, and `store_key` creates it with mode 0600.
- **No key in any output.** A key lookup hides its value from `repr` and `str`. `shannon config
  show` reports only whether and where each key was found. Error messages about `key_env` never
  repeat the value, because a person may have pasted the key there. `key_env` must look like a
  variable name in capitals.
- **Errors are plain.** `SettingsError` messages start with the file path (or `environment
  variable NAME`) and name the setting. A bad value in a lower source is reported even when a
  higher source overrides it.
- **`shannon config set` edits the text of the file** so that comments survive. It checks that
  the whole result still loads and that the file holds exactly the new value, otherwise it
  refuses and leaves the file alone. It does not need a TOML writer dependency.

## Departures and choices the task left open

- **Config folder.** The task first said platformdirs gives `~/.config/shannon` on a Mac. It
  does not: it gives `~/Library/Application Support/shannon`. The owner chose `~/.config/shannon`
  on macOS and Linux (honouring `XDG_CONFIG_HOME`), with platformdirs only for other systems.
- **Review stages** are `outline`, `draft` and `final`, and the default is `outline` and `draft`.
  At `outline` and `draft` the first writer revises after the reviewer's critique, so review
  changes the work. At `final` the reviewer's notes only go into the report, so it is opt-in. The
  edit loop is not a stage: it only moves and removes sentences, so there is no new prose to
  review. The specification does not say where review happens.
- **Default reviewer with one writer.** The default role table makes the secondary writer the
  reviewer. With no second writer configured the default reviewer becomes the primary instead of
  an error, so a one-writer setup needs no extra settings. An explicit `roles.* = "secondary"`, or
  `review.enabled = true`, with no second writer is an error.
- **`parameters.windows`** is the specification's set W, with default `[3, 9]`.
- **No new dependencies.** TOML is read with the standard library's `tomllib`.

## Consequences

- Later tasks read models and tuning values only through `load_settings()`.
- A new setting means one new entry in `config/schema.py` (and a default in `defaults.py`, a field
  in `settings.py`). The README test fails until the README lists it.
- Default model names go stale. `tests/live/test_default_models_exist.py` checks them against the
  providers' model lists when run with `SHANNON_LIVE_TESTS=1` and the keys set.
