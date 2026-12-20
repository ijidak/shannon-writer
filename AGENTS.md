# Rules for working in this repo

Shannon Writer is a Python program (`shannon`) that implements the design specification in
`system-design/`. This file is read by every coding agent (Claude Code, Codex and others);
`CLAUDE.md` only imports it.

## Rules

- **The specification is the source of truth.** It is `system-design/shannon-ghostwriter-design-spec.pdf`
  (LaTeX source beside it). Codes such as RS-1 or FD-4 are its numbered requirements (Section 2.3).
  A departure from it needs an ADR in `architecture/adrs/`.
- **The companion specification is the source of truth for projects, writing types and the
  persuasive flow.** It is `system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf`
  (LaTeX source beside it). Codes such as PJ-3, WT-1 or RU-6 are its numbered requirements
  (Section 2.2). A departure from it needs an ADR too.
- **This is the author's personal work, with no organization behind it.** The author is Ayo
  Ijidakinro. Never add a company, organization or affiliation to the papers, the licenses,
  `CITATION.cff`, the package metadata or the docs.
- **Each task gets its own branch and its own git worktree.** Its author commits there and does
  not merge. A reviewer checks the branch, merges it into `main` and pushes. There are no pull
  requests.
- **Link every roadmap into `roadmaps/`.** Roadmaps for this repo are kept outside it, one folder
  each, at `~/roadmaps/shannon-writer/<date>-<name>/roadmap.html`. Whenever you create a roadmap
  for shannon-writer, or work on one that has no link yet, add a symlink to its `roadmap.html` in
  the `roadmaps/` folder at the root of the main checkout, named after the roadmap's folder:
  `ln -s ~/roadmaps/shannon-writer/<date>-<name>/roadmap.html roadmaps/<date>-<name>.html`.
  Create `roadmaps/` if it is missing. It is git-ignored, so the links exist only on the author's
  machine: put them in the main checkout, not in a task worktree that is removed when the task ends.
- **Tests never call a real model or the network.** Use the fake clients. A live test must skip
  itself when no key is set.
- **Never commit, print or log an API key.** Never write the user's text to a log at the default
  log level.
- **Parked follow-ups go in `TODO.md`.** When the author defers a question or a choice ("let's come
  back to this"), or you leave a decision open for them, add an item to `TODO.md` at the top of
  the repo: what the question is, where to look, and the date. Delete an item when it is done or
  dropped.
- **Every command has `--help`.** Keep `README.md`, `docs/` and `architecture/Architecture.md` up
  to date in the same change. The README is the user guide (a new user reads only that); detail and
  developer material go in `docs/`. `docs/settings.md` must list every setting, and
  `tests/test_config_docs.py` checks it. Add a line to `CHANGELOG.md` for anything a user would
  notice.
- **Never install a work in progress into your own environment to test it.** Use throwaway
  `UV_TOOL_DIR` / `UV_TOOL_BIN_DIR` / `SHANNON_CONFIG_DIR` folders (`docs/development.md`).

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
- `tests/` holds the tests. `architecture/adrs/` holds the decision records. `docs/` holds the
  documentation behind the README. `install.sh` is the installer for people without uv or pipx;
  `scripts/` holds the wheel check and the install smoke test that CI uses.
- `system-design/` and `theory/` are the two papers.
- `roadmaps/` holds symlinks to the roadmaps for this repo. It is git-ignored and exists only on
  the author's machine.
