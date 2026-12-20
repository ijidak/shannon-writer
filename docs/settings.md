# Settings reference

Nothing about a provider, a model or a tuning value is hard-wired. Each is a default that a
settings file or an environment variable can change.

## Where settings come from

From lowest to highest precedence:

1. **Built-in defaults** (`src/shannon_writer/config/defaults.py`).
2. **The user file**, `config.toml` in the per-user config folder. Run `shannon config path` to
   see it. On macOS and Linux it is `~/.config/shannon/config.toml`, or
   `$XDG_CONFIG_HOME/shannon/config.toml` when `XDG_CONFIG_HOME` is set to an absolute path. On
   other systems it is the folder [platformdirs](https://pypi.org/project/platformdirs/) gives for
   the app name `shannon`. Set `SHANNON_CONFIG_DIR` to use another folder (for both `config.toml`
   and `credentials.toml`).
3. **The project file**, `.shannon/config.toml` in a writing project. It is found from the current
   folder, then the folders above it.
4. **Environment variables**, one per setting (the table below).

Each setting takes the value from the highest source that sets it, so a project file can change
one setting and leave the rest of the user file alone. A missing or malformed setting stops the
program with a plain message that names the file (or environment variable) and the setting, for
example:

```
shannon: /Users/me/.config/shannon/config.toml: setting 'scorer.max_concurrency' must be a whole number of 1 or more (got 0).
```

## An example `config.toml`

```toml
[writers.primary]            # does the planning, drafting, stitching and humanizing
provider = "anthropic"
model = "claude-sonnet-5-5"  # optional: the provider's default writing model is used if left out
key_env = "ANTHROPIC_API_KEY"

[writers.secondary]          # optional second writer, so one model can review the other
provider = "google"

[scorer]                     # a small, fast, cheap model: the edit loop makes a hundred or more requests
provider = "cerebras"
max_concurrency = 8

[roles]
reviewer = "secondary"
reader = "secondary"         # the persuasive type's simulated Reader; see "The persuasive type" below

[review]
enabled = true
stages = ["outline", "draft"]
rounds = 1

[parameters]                 # the specification's Table 2
k_max = 5
windows = [3, 9]
```

Notes:

- **Providers** are `openrouter` (the default), `anthropic`, `google` and `cerebras`. The writers
  and the scorer may each use any of them, and need not match.
- **Models.** Leave `model` out and the provider's default is used: one writing model and one small
  scoring model per provider, listed in `defaults.py`. Model names change often, so check there
  (and the provider's own documentation) if a request fails with "model not found".
- **The scorer** is kept apart from the writers. If there is no `[scorer]` section, it uses the
  primary writer's provider and key, with that provider's default *scoring* model (the small fast
  one in `defaults.py`), not the primary writer's own model. Any of `scorer.provider`,
  `scorer.model` and `scorer.key_env` overrides its part. Setting `scorer.provider` also switches
  the key to that provider's usual variable. `shannon config show` says where each value came
  from, for example `[default scoring model for openrouter]`.
- **Roles.** Each job is done by `primary` or `secondary`. The default is primary for all, secondary
  for the reviewer. With no second writer configured, the default reviewer falls back to primary.
  Choosing `secondary` for any role needs `writers.secondary`. Turning review on without it is
  allowed, but runs go on without review and say so.
- **Review stages** are `outline`, `draft` and `final`; the default is `outline` and `draft`. At
  `outline` and `draft` the first writer revises after the reviewer's critique. At `final` the
  reviewer's notes only go into the report, so it is opt-in. The edit loop only moves and removes
  sentences, so there is no new prose in it to review. See
  [Review by a second writer](review.md).
- **Lists** in an environment variable or on the command line are comma-separated:
  `SHANNON_PARAM_WINDOWS=3,9`.


## The persuasive type

These settings are for the persuasive writing type (specification: `system-design/persuasive-writing/`). An
`outlined` run, which is the default, ignores them, and a user who never writes persuasively is never
warned about them.

- **Limits.** The eight `persuasive.*` settings are Table 3 of the specification. `max_starts` is
  N_s, `max_rounds` N_r, `answers_per_question` g, `pause_every` X_max, `max_revisions` N_v, `length`
  n\*, `accept_rate` the share of questions expected to be accepted, and `min_truths` n_min. Each
  is a whole number of 1 or more, except `accept_rate`, which runs from 0 up to but not including 1.
  The number of retries of a failed request is the existing `parameters.t_max`.
- **Three places can set a limit, and the nearest wins** (PJ-5): a value given when the run is started
  beats the project's default, which beats the settings above. `PersuasiveParameters.resolve(run,
  project, settings)` in `src/shannon_writer/persuasive/parameters.py` does the choosing.
- **The starting outline.** `length` and `accept_rate` size it with Equation 1:
  `min(m, max(min_truths, round(length * (1 - accept_rate) - accept_rate)))`, where `m` is the number
  of truths in the project. With the defaults, 8 x 0.6 - 0.4 = 4.4, so the outline starts with 4
  truths. Halves round up.
- **The two models.** `roles.persuasive_writer` (default `primary`) says which writer plays the Writer
  and `roles.reader` (default `secondary`) says which plays the simulated Reader. They should be
  different models. If `roles.reader` or `roles.persuasive_writer` names the secondary writer and none is
  configured, the primary writer plays the role instead of the run failing, and a note says that
  one model plays both roles, as separate requests that share no context. `shannon config show`
  then lists the role as `primary (no second writer configured)`. `shannon doctor` says which model
  plays each role and warns when it is the same one. A persuasive run records the note and which
  provider and model played each role.

## Every setting

| Setting | Environment variable | Default | Meaning |
|---|---|---|---|
| `writers.primary.provider` | `SHANNON_WRITER_PRIMARY_PROVIDER` | openrouter | Provider of the main writing model: openrouter, anthropic, google, cerebras. |
| `writers.primary.model` | `SHANNON_WRITER_PRIMARY_MODEL` | the provider's default writing model | Model name for the primary writer. |
| `writers.primary.key_env` | `SHANNON_WRITER_PRIMARY_KEY_ENV` | the provider's usual variable | Name of the environment variable that holds the primary writer's API key. |
| `writers.secondary.provider` | `SHANNON_WRITER_SECONDARY_PROVIDER` | not set (no second writer) | Provider of the second writing model, which can review the first one's work: openrouter, anthropic, google, cerebras. |
| `writers.secondary.model` | `SHANNON_WRITER_SECONDARY_MODEL` | the provider's default writing model | Model name for the secondary writer. |
| `writers.secondary.key_env` | `SHANNON_WRITER_SECONDARY_KEY_ENV` | the provider's usual variable | Name of the environment variable that holds the secondary writer's API key. |
| `scorer.provider` | `SHANNON_SCORER_PROVIDER` | the primary writer's provider | Provider of the model that scores sentences and paragraphs in the edit loop. May differ from both writers'. |
| `scorer.model` | `SHANNON_SCORER_MODEL` | the default scoring model of the scorer's provider | Scoring model. Pick a small, fast, inexpensive one: the edit loop makes hundreds of small requests per piece. |
| `scorer.key_env` | `SHANNON_SCORER_KEY_ENV` | the primary writer's key variable (the scorer provider's usual one if scorer.provider is set) | Name of the environment variable that holds the scorer's API key. |
| `scorer.max_concurrency` | `SHANNON_SCORER_MAX_CONCURRENCY` | 8 | Most scoring requests in flight at once. |
| `roles.planner` | `SHANNON_ROLE_PLANNER` | primary | Which writer acts as the planner: primary or secondary. |
| `roles.drafter` | `SHANNON_ROLE_DRAFTER` | primary | Which writer acts as the drafter: primary or secondary. |
| `roles.stitcher` | `SHANNON_ROLE_STITCHER` | primary | Which writer acts as the stitcher: primary or secondary. |
| `roles.humanizer` | `SHANNON_ROLE_HUMANIZER` | primary | Which writer acts as the humanizer: primary or secondary. |
| `roles.reviewer` | `SHANNON_ROLE_REVIEWER` | secondary | Which writer acts as the reviewer: primary or secondary. |
| `roles.persuasive_writer` | `SHANNON_ROLE_PERSUASIVE_WRITER` | primary | Which writer plays the Writer of the persuasive type, which writes the article: primary or secondary. |
| `roles.reader` | `SHANNON_ROLE_READER` | secondary | Which writer plays the Reader of the persuasive type, a simulated person who questions the article: primary or secondary. It should not be the model that plays the Writer. With no second writer configured, the primary writer plays both, and a note says so. |
| `review.enabled` | `SHANNON_REVIEW_ENABLED` | false | Whether the reviewer checks the other writer's work. Needs writers.secondary. |
| `review.stages` | `SHANNON_REVIEW_STAGES` | outline, draft | Where review happens: any of outline, draft, final. At outline and draft the first writer revises after the critique; at final the notes only go into the report. |
| `review.rounds` | `SHANNON_REVIEW_ROUNDS` | 1 | Most review rounds per stage. |
| `parameters.eps_plan` | `SHANNON_PARAM_EPS_PLAN` | 0.10 | Largest allowed gap between a section's share of planned utility and its share of length (epsilon_plan). |
| `parameters.rho_open` | `SHANNON_PARAM_RHO_OPEN` | 0.20 | Largest share of planned utility in the opening (rho_open). |
| `parameters.theta_lo` | `SHANNON_PARAM_THETA_LO` | 0.5 | Merge threshold, as a multiple of the median paragraph signal (theta_lo). |
| `parameters.theta_hi` | `SHANNON_PARAM_THETA_HI` | 2 | Split threshold, as a multiple of the median paragraph signal (theta_hi). |
| `parameters.delta_lo` | `SHANNON_PARAM_DELTA_LO` | 0.1 | Lower edge of the preferred disjointedness band for a body paragraph (delta_lo). |
| `parameters.delta_hi` | `SHANNON_PARAM_DELTA_HI` | 0.7 | Upper edge of that band (delta_hi). |
| `parameters.windows` | `SHANNON_PARAM_WINDOWS` | 3, 9 | Lengths of the n-sentence windows reported (W). |
| `parameters.eps_d` | `SHANNON_PARAM_EPS_D` | 0.02 | Stability tolerance for mean disjointedness (epsilon_D). |
| `parameters.eps_gamma` | `SHANNON_PARAM_EPS_GAMMA` | 0.05 | Stability tolerance for signal smoothness (epsilon_Gamma). |
| `parameters.nu_max` | `SHANNON_PARAM_NU_MAX` | 0 | Noise sentences tolerated in a stable measurement (nu_max). |
| `parameters.k_max` | `SHANNON_PARAM_K_MAX` | 5 | Largest number of reshuffles (K_max). |
| `parameters.r_max` | `SHANNON_PARAM_R_MAX` | 2 | Largest number of re-plans or redrafts (R_max). |
| `parameters.t_max` | `SHANNON_PARAM_T_MAX` | 2 | Largest number of retries of a failed request (T_max). |
| `parameters.r_exact` | `SHANNON_PARAM_R_EXACT` | 8 | Largest section for which the best order is required (r_exact). |
| `parameters.eps_r` | `SHANNON_PARAM_EPS_R` | 0.3 | Reorder margin: a section is reordered only if its total disjointedness falls by more than this (epsilon_R; not in the specification's Table 2, see [ADR 0019](../architecture/adrs/0019-markdown-emphasis-and-reorder-margin.md)). 0 reorders on any fall, as the specification says. |
| `parameters.eps_f` | `SHANNON_PARAM_EPS_F` | 0.05 | Tolerance of the final check (epsilon_F). |
| `persuasive.max_starts` | `SHANNON_PERSUASIVE_MAX_STARTS` | 3 | Most attempts at an agreement on a thesis, each from a different starting truth (N_s). |
| `persuasive.max_rounds` | `SHANNON_PERSUASIVE_MAX_ROUNDS` | 3 | Most rounds in each negotiation of an attempt (N_r). |
| `persuasive.answers_per_question` | `SHANNON_PERSUASIVE_ANSWERS_PER_QUESTION` | 1 | Most segments that may answer one question of the Reader (g). |
| `persuasive.pause_every` | `SHANNON_PERSUASIVE_PAUSE_EVERY` | 20 | Number of accepted questions between pauses (X_max). |
| `persuasive.max_revisions` | `SHANNON_PERSUASIVE_MAX_REVISIONS` | 2 | Most revision passes after the Reader says no to the draft (N_v). |
| `persuasive.length` | `SHANNON_PERSUASIVE_LENGTH` | 8 | Requested length of the article, in body segments (n*). A segment is one paragraph with its heading, if it has one. |
| `persuasive.accept_rate` | `SHANNON_PERSUASIVE_ACCEPT_RATE` | 0.4 | Share of the Reader's questions expected to be accepted, from 0 up to but not including 1. Used only to size the starting outline (alpha-hat). |
| `persuasive.min_truths` | `SHANNON_PERSUASIVE_MIN_TRUTHS` | 3 | Smallest starting outline, and the fewest truths a project may have (n_min). |

## API keys

A settings file holds only the *name* of the variable that holds a key (`key_env`), never the key.
Keys are looked up in this order:

1. The environment variable the setting names. By default: `OPENROUTER_API_KEY`,
   `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` (Google) and `CEREBRAS_API_KEY`.
2. `credentials.toml`, in the same folder as `config.toml`:

   ```toml
   OPENROUTER_API_KEY = "paste-your-key-here"
   ```

Create `credentials.toml` readable by you only (`chmod 600`). `shannon setup` creates it that way, and
loading settings warns if the file is readable by other users. A key in a settings file is an
error, and the message does not repeat it.

## The `shannon config` commands

```bash
shannon config path                      # where the user file, credentials and project file are
shannon config path --user               # just one bare path: --user, --credentials or --project
shannon config show                      # every setting, where each value came from, and which keys were found
shannon config get scorer.model          # one effective value (or a whole table: shannon config get scorer)
shannon config set scorer.model gemini-3.5-flash-lite
shannon config set --project writers.primary.provider anthropic    # into .shannon/config.toml
shannon config set parameters.windows 3,9
```

`show` never prints a key. For each configured model it says whether the key was found and where
(`found in environment variable ANTHROPIC_API_KEY`, `found in <path>/credentials.toml`, or
`NOT FOUND`). `set` checks the whole result before it saves, keeps the comments already in the
file, and warns if an environment variable currently overrides the new value. Every subcommand
has `--help`.

## Using settings from code

```python
from shannon_writer.config.settings import load_settings

settings = load_settings()                   # raises SettingsError with a plain message
settings.writer_for("drafter")               # ModelSetting(provider, model, key_env)
settings.persuasive_models()                 # (Writer's ModelSetting, Reader's ModelSetting)
settings.persuasive.max_starts               # 3
settings.scorer.max_concurrency              # 8
key = settings.key_for(settings.scorer)      # KeyLookup: .found, .where, .value (hidden from repr)
```

The tests set `SHANNON_CONFIG_DIR` to a temporary folder and use made-up keys, so they never touch
the real settings folder.
