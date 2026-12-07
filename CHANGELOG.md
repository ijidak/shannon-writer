# Changelog

All notable changes to Shannon Writer are listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). To upgrade, see
[Upgrade and uninstall](README.md#upgrade-and-uninstall) in the README.

## 0.1.0 - 2026-12-07

The first version: a program that implements the design specification
([`system-design/`](system-design/README.md)) and that a stranger can install, set up with their
own keys and use.

### Installing

- Install with `uv tool install git+https://github.com/ijidak/shannon-writer` or
  `pipx install git+https://github.com/ijidak/shannon-writer`.
- `install.sh` for people who have neither: it checks for Python 3.11 or newer, uses uv if
  present, otherwise pipx, otherwise says how to get one, and installs nothing else.
- CI builds the package, checks that the wheel carries every prompt file, installs it with uv
  and with pipx (from the wheel, from a git address and through `install.sh`), and runs
  `shannon --help` and `shannon doctor --help` on each copy.

### Using

- `shannon`: the interactive harness. Describe a piece, answer the planner's seven questions,
  approve the outline, and get `final.md` and `report.md`. The slash commands `/new`, `/brief`,
  `/plan`, `/draft`, `/edit`, `/final`, `/run`, `/status`, `/report`, `/config`, `/model`,
  `/help`, `/clear` and `/quit` all work.
- `shannon setup`: a guided choice of the writing and scoring models and their keys, through
  OpenRouter (recommended) or direct Anthropic, Google and Cerebras keys. Keys go in a
  `credentials.toml` readable only by you, or stay in your environment variables.
- `shannon doctor`: one tiny request to each configured model, with plain explanations of what
  failed. `--offline` only looks for the keys.
- `shannon config path | show | get | set`: every setting, where each value came from, and which
  keys were found. Settings come from built-in defaults, a user file, a project file and
  environment variables.
- `shannon run --brief brief.toml`: the same run without the interactive screen, with exit
  codes for Converged or Bounded (0), Partial (1) and Rejected or no run (2).
- `shannon check`: the conformance checks of the specification's Table 6, made from a run's
  record alone, with no model call.
- Optional review by a second writing model at the outline, draft and final stages, off by
  default (`review.enabled`, `shannon run --review`).

### How a piece is written

- The brief interview and the Planner (outline checks PL-4 to PL-6), the Drafter, the measure
  stage with its Utility and Disjointedness Scorers, the Restructurer, the Controller with the
  four outcomes (Converged, Bounded, Partial, Rejected), the Stitcher, the Humanizer and the
  final check. Each run leaves a complete record under `.shannon/runs/`.

### Known limits

- Scoring makes hundreds of small requests per piece, and some scoring models reason before they
  answer, so a run costs more in scoring tokens than in writing tokens.
- Two runs of the same brief can differ.
- The OpenRouter route has been tested only against recorded replies, not against the live
  service.
- Developed on macOS and tested on Linux in CI. Windows has not been tried.
