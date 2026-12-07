# Rules for working in this repo

Shannon Writer is a Python program (`shannon`) that implements the design specification in
`system-design/`. This file is read by every coding agent (Claude Code, Codex and others);
`CLAUDE.md` only imports it.

## Rules

- **The specification is the source of truth.** It is `system-design/shannon-ghostwriter-design-spec.pdf`
  (LaTeX source beside it). Codes such as RS-1 or FD-4 are its numbered requirements (Section 2.3).
  A departure from it needs an ADR in `architecture/adrs/`.
- **Each task gets its own branch and its own git worktree.** Its author commits there and does
  not merge. A reviewer checks the branch, merges it into `main` and pushes. There are no pull
  requests.
- **Tests never call a real model or the network.** Use the fake clients. A live test must skip
  itself when no key is set.
- **Never commit, print or log an API key.** Never write the user's text to a log at the default
  log level.
- **Every command has `--help`.** Keep `README.md` and `architecture/Architecture.md` up to date
  in the same change.

## How to run

```bash
uv sync            # create .venv and install everything
uv run pytest      # run the tests
uv run ruff check  # lint
uv run shannon --help
```

## Layout

- `src/shannon_writer/` is the package: `core`, `models`, `modes`, `config`, `tui`, and `cli.py`
  (the `shannon` entry point). `architecture/Architecture.md` maps the specification's
  components to these packages.
- `tests/` holds the tests. `architecture/adrs/` holds the decision records.
- `system-design/` and `theory/` are the two papers.
