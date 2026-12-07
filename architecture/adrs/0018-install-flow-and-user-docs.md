# 0018. The install flow and the user documentation

Status: accepted (2026-12-07)

## Context

Until now the program worked for its author: `uv sync` in a clone, `uv run shannon`. The task was
to make it something a stranger can install from the public GitHub repository, set up with their
own keys and use without reading the source. That raised three questions the specification does
not answer: how it is installed and upgraded, how that is tested, and how the documentation is
arranged for someone who has never seen the repository. The README had also grown to over 1,100
lines because each earlier task added a section for developers (Python examples, internals).

## Decision

1. **Three supported ways in, none of which touches the system Python.**
   `uv tool install git+https://github.com/ijidak/shannon-writer`,
   `pipx install git+https://github.com/ijidak/shannon-writer`, and `install.sh` for people with
   neither. All three put the program in its own environment and put `shannon` on the PATH.
   There is no release on a package index. The repository is the distribution, so `main` is what
   people get, and `CHANGELOG.md` says what changed. A package index release can follow without
   changing any of this.
2. **`install.sh` does the least it can.** POSIX `sh` with `set -eu`. It looks for Python 3.11 or
   newer, uses uv if present, otherwise pipx, otherwise prints how to get one and stops. With uv a
   missing Python is not an error, because uv fetches one; with pipx it is. It runs exactly one
   command, `uv tool install --force SOURCE` or `pipx install --force --python PYTHON SOURCE`,
   so running it again reinstalls the newest version. It never installs uv or pipx (that would
   mean fetching and running another script), never asks for a key, never uses elevated rights,
   and writes no file itself. When `shannon` is not yet on the PATH it says how to fix that
   (`uv tool update-shell`, `pipx ensurepath`) and does not edit any shell file itself. Its last
   line is "Installed. Run `shannon setup` next." `--use`, `--source` and `--dry-run` exist so the
   tests and CI can choose a tool and install from a checkout. `tests/test_install_script.py`
   runs it against stand-in programs.
3. **Upgrade is `uv tool upgrade shannon-writer` or `pipx upgrade shannon-writer`**, with a forced
   reinstall as the fallback, because the version number changes only on a release while `main`
   moves on every merge. uv's upgrade was checked to pick up a newer commit of a git install;
   pipx's could not be tried on the machine where this was built, which is why the README gives
   the forced reinstall as well. Uninstall is the matching command plus removing the settings
   folder, which the README names, after `shannon config path` has printed it.
4. **CI installs the program every way it documents.** A new job, `install`, builds the package,
   checks with `scripts/check_wheel.py` that the wheel carries every prompt file (the program
   reads them at run time, so a wheel without them installs cleanly and then fails), installs it
   with uv and with pipx from the wheel and from a git address of this checkout, runs `install.sh`
   with each tool, and runs `scripts/smoke-test.sh` (`--version`, `--help`, `doctor --help`,
   `check --help` and others) on every installed copy. It runs on Linux and macOS, on the oldest
   supported Python and the newest. On a push to `main`, a second job installs from the real
   GitHub address, which is the command the README gives. Every install uses temporary tool
   folders and a temporary `SHANNON_CONFIG_DIR`, and uses no key.
5. **The README is the user guide; the developer material moves to `docs/`.** After the author's
   own opening sections (kept word for word) it holds: what the program does, install, first run,
   quick start, the harness, `shannon run`, a short settings summary, the providers table, the
   scoring model, review, what to expect, what leaves your machine, troubleshooting, and upgrade
   and uninstall. Python API examples, component internals, how to run tests, the full settings
   reference, the brief format, the details of setup, the harness, review and `shannon check` moved
   to `docs/` and are linked from the README. Nothing was deleted. The README states the program's
   limits plainly: scoring costs more tokens than writing, two runs of one brief can differ,
   Partial and Bounded are normal, the OpenRouter route has only been tested against recorded
   replies, and review is off by default.
6. **Tests keep the documentation honest.** `tests/test_config_docs.py` now reads
   `docs/settings.md` for every setting and environment variable and checks that the README
   links to it, that its settings count is the real one, that its providers table names every
   default key variable and model, that its sections are in order and that the pages it links
   to exist. The brief example is still loaded and checked, from `docs/brief.md`.
7. **"What leaves your machine" is checked against the code.** The only network addresses in the
   program are the four providers' (`openrouter.ai`, `api.anthropic.com`,
   `generativelanguage.googleapis.com`, `api.cerebras.ai`). OpenRouter requests carry the
   application name in an `X-Title` header, and `shannon setup` reads OpenRouter's public model
   list. The README says so.

## Consequences

- A change to a setting, a provider default or a command needs the matching change in
  `docs/settings.md` or the README, and the tests say when it was missed.
- Anyone who installs from `main` gets whatever is on `main`. There is no pinned release until a
  tag and a package index release are added.
- Windows has not been tried: `install.sh` needs a Unix shell and CI has no Windows job. The
  README says so.
- pipx's upgrade of a git install is untested here. CI covers the install; the upgrade path
  relies on pipx's documented behaviour and on the forced reinstall.
