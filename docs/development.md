# Developing the program

This page is for people who change the code. To use the program, see the
[README](../README.md). The rules for coding agents working here are in
[`AGENTS.md`](../AGENTS.md), and the design specification the program implements is
[`system-design/shannon-ghostwriter-design-spec.pdf`](../system-design/shannon-ghostwriter-design-spec.pdf).

## Set up, test, lint

You need [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```bash
git clone https://github.com/ijidak/shannon-writer.git
cd shannon-writer
uv sync                 # creates .venv and installs the program and its dev tools
uv run shannon --help
uv run shannon --version
uv run pytest           # the tests
uv run ruff check       # the linter
```

The tests never call a real model or the network. `tests/test_end_to_end.py` runs a whole piece
through the harness and through `shannon run` with fake models, and `tests/test_install_script.py`
runs `install.sh` against stand-in programs. Every test uses a temporary settings folder and made-up
keys, so none touches your real `~/.config/shannon`.

## Live tests

The tests in `tests/live/` call real providers. They are skipped unless `SHANNON_LIVE_TESTS=1` and
the provider's key (`OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` or
`CEREBRAS_API_KEY`) are set. Keep them tiny: they use made-up text and each provider's cheapest
suitable model. Add `-s` to see what the models said.

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live -v -rs                       # all of them
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_end_to_end_live.py -v -rs -s   # one short piece, start to finish
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_writer_live.py -v -rs   # three tiny requests per provider
# choose a model: SHANNON_LIVE_ANTHROPIC_MODEL, SHANNON_LIVE_GOOGLE_MODEL,
#                 SHANNON_LIVE_CEREBRAS_MODEL, SHANNON_LIVE_OPENROUTER_MODEL
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_scoring_live.py -v -rs
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_planner_live.py -v -rs
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_measure_live.py -v -rs -s
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_second_look_live.py -v -rs -s
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_order_recovery_live.py -v -rs -s
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_finalize_live.py -v -rs
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_review_live.py -v -rs -s
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_persuasive_live.py -v -rs -s   # a whole persuasive run on a tiny made-up project
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_default_models_exist.py -v -rs   # lists models; spends no tokens
```

## Testing an install without touching your own setup

Never run a plain `uv tool install` or `pipx install` of a work in progress on your own machine
just to try it: it would replace the copy you use. Put the tools in a throwaway folder instead:

```bash
T=$(mktemp -d)
export UV_TOOL_DIR=$T/tools UV_TOOL_BIN_DIR=$T/bin SHANNON_CONFIG_DIR=$T/config
uv tool install "git+file://$PWD"        # the git-address form, from this checkout (commit first)
uv tool install .                        # or straight from the folder
$T/bin/shannon --version
$T/bin/shannon doctor --help
```

`SHANNON_CONFIG_DIR` keeps the installed copy away from `~/.config/shannon`. Do not run `shannon
setup` or `shannon doctor` there against real keys. To check that the built wheel carries every
prompt file the program reads at run time:

```bash
uv build --out-dir $T/dist
python3 scripts/check_wheel.py $T/dist/*.whl
sh scripts/smoke-test.sh $T/bin/shannon     # --version, --help, doctor --help, check --help and more
```

## Continuous integration

`.github/workflows/ci.yml` has two jobs.

- **`test`** runs the linter and the tests on the oldest supported Python (3.11) and the newest.
- **`install`** builds the package, then installs it the ways a user would, each into a fresh
  environment, and runs `shannon --version`, `shannon --help`, `shannon doctor --help` and
  `shannon check --help`: from the built wheel with uv and with pipx, from a git address with uv
  and with pipx, and with `install.sh` once with uv present and once with only pipx. It also
  checks the wheel for the prompt files. On a push to `main` it installs from the real GitHub
  address too, which is the command the README gives.

## Making a release

1. Change `version` in `pyproject.toml`. The program reads it from the installed package, so
   `shannon --version` follows.
2. Add the version to `CHANGELOG.md`.
3. Merge to `main`. The README's install commands install whatever is on `main`; there is no
   package index release yet.
