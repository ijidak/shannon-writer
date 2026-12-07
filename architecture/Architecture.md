# Architecture

How the `shannon` program is laid out. The behaviour is defined by the specification,
`system-design/shannon-ghostwriter-design-spec.pdf`; this page only says where each part lives.
Keep it current whenever a package gains a module.

## Components of the specification (its Table 3)

The specification's nine components are roles, not modules. This is the package each one will
live in.

| Component | Nature | Package | Notes |
|---|---|---|---|
| Planner | Generating | `shannon_writer.modes` (`planner`) | Calls a writing model from `models` |
| Drafter | Generating | `shannon_writer.modes` (`drafter`) | Calls a writing model from `models` |
| Segmenter | Deterministic | `shannon_writer.core` | Paragraphs and sentences |
| Utility Scorer | Judging | `shannon_writer.modes` (`measure`) | Calls the scoring model from `models` |
| Disjointedness Scorer | Judging | `shannon_writer.modes` (`measure`) | Calls the scoring model from `models` |
| Restructurer | Deterministic | `shannon_writer.core` | The only component that changes the structure |
| Controller | Deterministic | `shannon_writer.core` | Runs the modes, validates, stops, keeps the run record |
| Stitcher | Generating, constrained | `shannon_writer.modes` (`finalize`) | Calls a writing model from `models` |
| Humanizer | Generating, constrained | `shannon_writer.modes` (`finalize`) | Calls a writing model from `models` |

Outside the specification's components:

| Package | Holds |
|---|---|
| `shannon_writer.core` | The data model (structure, brief, outline, run record) plus the deterministic components above |
| `shannon_writer.models` | Clients for the writing models and the scoring model, and the fake clients used in tests |
| `shannon_writer.modes` | The four modes: planner, drafter, measure, finalize |
| `shannon_writer.config` | Settings and credentials: defaults, the TOML files, environment overrides, key lookup, `shannon config` |
| `shannon_writer.tui` | The interactive terminal screen (prompt_toolkit and rich) |
| `shannon_writer.cli` | The `shannon` entry point and its commands: (none), `setup`, `doctor`, `config`, `run`, `check` |

## Rules of the split

- Generating and judging components are models, and their output is not trusted: the Controller
  checks every output against a range or an invariant before using it.
- Only the Restructurer changes the structure of the work. A model proposes text and gives
  opinions; it never edits the structure directly (specification, GL-2).
- `core` does not import from `modes`, `models` or `tui`. `modes` use `core` and `models`.
  `tui` and `cli` sit on top.

## The interactive harness (`shannon_writer.tui`)

Typing `shannon` with no command opens the harness in the current folder (see ADR 0003).

| Module | Holds |
|---|---|
| `tui.session` | `Session`: the project, the model names for the status line, the run state, the command registry and the handler for plain text. `Session.handle(line)` is the only entry point. Also `RunState` (Ready plus the states of the specification's Figure 3) and `ModelNames` |
| `tui.commands` | `CommandRegistry` and the built-in slash commands with their one-line descriptions. A command with no handler answers "Not built yet."; later work calls `registry.attach(name, handler)` |
| `tui.builtins` | Handlers that exist so far: `/help`, `/status`, `/clear`, `/quit` |
| `tui.output` | The `Output` protocol the Session writes to (text, streamed text, tables, an in-place progress line, clear), `RichOutput` for the terminal and `RecordingOutput` for tests and non-interactive runs |
| `tui.project` | `Project`: `brief.toml`, `final.md`, `report.md` in the folder; everything else under `.shannon/`, each run in `.shannon/runs/<date>_<time>/` |
| `tui.app` | `Harness`: the prompt_toolkit loop (history, paste, slash completion, status line, Ctrl-C) around a Session; `start()` is what `cli` calls |

The screen never decides anything: it reads a line, calls `Session.handle`, and the Session
writes to its `Output`. Tests drive a `Session` directly, and drive `Harness` with keystrokes
through a prompt_toolkit pipe input.

## Settings and credentials (`shannon_writer.config`)

| Module | Holds |
|---|---|
| `defaults.py` | Every default: providers, one writing and one scoring model each, key variables, roles, review, Table 2 parameters. The only place that names models |
| `schema.py` | The table of every setting (name, type, bounds, environment variable) and value checking |
| `paths.py` | Where `config.toml`, `credentials.toml` and `.shannon/config.toml` live |
| `settings.py` | The typed `Settings` object and `load_settings()`. Precedence: defaults, user file, project file, environment |
| `credentials.py` | Key lookup (environment, then `credentials.toml`), the permission check, `store_key` |
| `edit.py` | Changes one setting in a TOML file and keeps its comments |
| `commands.py` | `shannon config path`, `show`, `get`, `set` |
| `errors.py` | `SettingsError`, the one error, worded for a person |

Other packages get models, keys and tuning values only from `load_settings()`. See ADR 0004.

## The writing-model clients (`shannon_writer.models`)

Every generating component reaches a language model through one interface, `Writer`
(`models/writer.py`): a system prompt and messages in, text out, whole (`write`) or streamed
(`stream`), with an optional temperature, output-token limit and JSON schema. Replies carry input
and output token counts, and the parsed value for a JSON request. Calls block, and one Writer can be
shared by many threads (the scorer's thread pool).

| Module | Holds |
|---|---|
| `writer.py` | `Writer`, `Message`, `WriterReply`, `WriterStream`, JSON-reply parsing |
| `errors.py` | The typed errors: `AuthenticationError`, `InsufficientCreditError`, `UnknownModelError`, `RateLimitError`, `NetworkError` (`UnavailableError`), `RequestError`, `InvalidJSONError` |
| `_http.py` | What the adapters share: httpx client, retry with a growing delay, server-sent events, error mapping, logging without text or keys |
| `openai_compat.py` | The OpenAI-style chat-completions protocol |
| `openrouter.py` | `OpenRouterWriter` (optional `providers=["cerebras"]` routing) and `list_openrouter_models()` |
| `anthropic.py` | `AnthropicWriter` (Messages API) |
| `gemini.py` | `GeminiWriter` (`generateContent`) |
| `cerebras.py` | `CerebrasWriter` |
| `factory.py` | `build_writer(provider, model, api_key, ...)` and `PROVIDERS` |
| `fake.py` | `FakeWriter`, the scripted Writer for tests |

The clients hold no model names and do not read settings; `shannon_writer.config` passes the
provider, model and key to `build_writer`. ADR 0005 records the choices (httpx rather than
provider SDKs, Gemini's `generateContent`, how JSON and temperature are handled).

## Status

Built: the package layout, the `shannon` command surface, the interactive harness screen with
its command registry (`/help`, `/status`, `/clear`, `/quit` work; the other commands and the
plain-text handler are stubs), settings and credentials with `shannon config`, the
writing-model clients, tests and CI. The other subcommands still print "Not built yet." and exit
with code 2.

## Decisions

See `architecture/adrs/`. 0001 records the Python stack. 0003 records how the harness screen is
split from the Session and where a project keeps its files. 0004 records settings and
credentials. 0005 records the writing-model clients.
