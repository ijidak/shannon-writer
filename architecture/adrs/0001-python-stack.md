# 0001. Python stack

Status: accepted (2026-12-06)

## Context

The repo held two papers. The specification is implementation-independent and picks no
technology, so the program needs a stack. Several agents will build parts of it in parallel,
so the layout and tools must be fixed first.

## Decision

- **Language:** Python 3.11 or newer.
- **Layout:** `src/shannon_writer/`, distribution name `shannon-writer`, console script
  `shannon = shannon_writer.cli:main`. Subpackages: `core`, `models`, `modes`, `config`, `tui`.
- **Packaging and development:** uv (`uv sync`, `uv run pytest`, `uv run ruff check`), with
  `uv.lock` committed. Build backend: hatchling.
- **Terminal screen:** prompt_toolkit and rich, not Textual.
- **HTTP:** httpx.
- **Files:** TOML for settings, JSON for run records.
- **Starting dependencies:** rich, prompt_toolkit, platformdirs, httpx. Development: pytest, ruff.
- **CI:** GitHub Actions runs ruff and pytest on every push and pull request, on Python 3.11 and
  the newest Python.

## Reasons

- uv gives one command to set up, run and lock, which keeps parallel agents' environments equal.
- prompt_toolkit and rich are small and work in any terminal and over SSH. They give a line
  editor and styled output without the weight of a full-screen application framework.
- httpx has a clean sync and async API and is easy to fake in tests.
- TOML is easy for a person to edit and comment, which suits settings. JSON suits run records
  because they are written and read by the program, and other tools read it without a library.
- Hatchling is a plain, widely supported backend for a `src` layout.

## Consequences

- Every model client goes through httpx, so tests can replace it with a fake and never touch
  the network.
- No provider SDKs are dependencies at the start; adding one needs a new ADR.
- Departing from the specification is a separate matter and also needs an ADR.
