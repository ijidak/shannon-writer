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
| `shannon_writer.config` | Reading and writing settings (TOML) |
| `shannon_writer.tui` | The interactive terminal screen (prompt_toolkit and rich) |
| `shannon_writer.cli` | The `shannon` entry point and its commands: (none), `setup`, `doctor`, `config`, `run`, `check` |

## Rules of the split

- Generating and judging components are models, and their output is not trusted: the Controller
  checks every output against a range or an invariant before using it.
- Only the Restructurer changes the structure of the work. A model proposes text and gives
  opinions; it never edits the structure directly (specification, GL-2).
- `core` does not import from `modes`, `models` or `tui`. `modes` use `core` and `models`.
  `tui` and `cli` sit on top.

## Status

Only the skeleton exists: the package layout, the `shannon` command surface (every command
prints "Not built yet." and exits with code 2), tests and CI.

## Decisions

See `architecture/adrs/`. 0001 records the Python stack.
