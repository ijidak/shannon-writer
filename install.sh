#!/bin/sh
# Install the `shannon` program, for people who have neither uv nor pipx set up already.
#
# What this script does, and all it does:
#   1. looks for Python 3.11 or newer,
#   2. picks uv if you have it, otherwise pipx, otherwise tells you how to get one of them,
#   3. runs ONE command: `uv tool install` or `pipx install`, with the program's GitHub address.
#
# It installs nothing else, never asks for an API key, never uses sudo, never downloads and runs
# another script, and writes nothing itself: the only files created are the ones uv or pipx
# create for the program. Read it before you run it; it is short.
#
# Usage: sh install.sh [--help]

set -eu

PACKAGE="shannon-writer"
DEFAULT_SOURCE="git+https://github.com/ijidak/shannon-writer"
UV_URL="https://docs.astral.sh/uv/getting-started/installation/"
PIPX_URL="https://pipx.pypa.io/stable/installation/"
PYTHON_URL="https://www.python.org/downloads/"

USAGE="Install the shannon program with uv or pipx.

Usage: sh install.sh [options]

Options:
  --use uv|pipx   install with this tool instead of choosing (default: uv if found, else pipx)
  --source SPEC   install from SPEC instead of $DEFAULT_SOURCE
                  (a git address, or the path of a checkout of the repo)
  --dry-run       say what would be run, and run nothing
  -h, --help      show this help and stop

What it does:
  1. Looks for Python 3.11 or newer. uv can fetch one for itself; pipx cannot.
  2. Uses uv if it is installed, otherwise pipx. If you have neither it stops and tells you
     how to get one. It never installs uv or pipx for you.
  3. Runs one command: 'uv tool install --force SOURCE' or 'pipx install --force SOURCE'.

It installs nothing else, never asks for a key, never uses sudo and writes no file of its own.
Run it again at any time to reinstall the latest version.

Next steps, after it finishes:
  shannon setup     choose your models and give your API key
  shannon doctor    check that they answer

To upgrade later: uv tool upgrade $PACKAGE   or   pipx upgrade $PACKAGE
To uninstall:     uv tool uninstall $PACKAGE   or   pipx uninstall $PACKAGE"

say() { printf '%s\n' "$*"; }
fail() {
    printf 'install.sh: %s\n' "$*" >&2
    exit 1
}
bad_option() {
    printf 'install.sh: %s\nTry: sh install.sh --help\n' "$*" >&2
    exit 2
}

use=""
source_spec="$DEFAULT_SOURCE"
dry_run=0

while [ $# -gt 0 ]; do
    case "$1" in
    -h | --help)
        say "$USAGE"
        exit 0
        ;;
    --dry-run) dry_run=1 ;;
    --use)
        [ $# -ge 2 ] || bad_option "--use needs a value: uv or pipx"
        use="$2"
        shift
        ;;
    --source)
        [ $# -ge 2 ] || bad_option "--source needs a value"
        source_spec="$2"
        shift
        ;;
    *) bad_option "unknown option: $1" ;;
    esac
    shift
done

case "$use" in
"" | uv | pipx) ;;
*) bad_option "--use must be uv or pipx, not '$use'" ;;
esac

# ---------------------------------------------------------------- 1. Python 3.11 or newer

python_ok() {
    "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

python_path=""
for candidate in python3 python3.14 python3.13 python3.12 python3.11 python; do
    if command -v "$candidate" >/dev/null 2>&1 && python_ok "$candidate"; then
        python_path=$(command -v "$candidate")
        break
    fi
done

if [ -n "$python_path" ]; then
    say "Found Python 3.11 or newer: $python_path"
else
    say "No Python 3.11 or newer found on this machine."
fi

# ---------------------------------------------------------------- 2. uv, else pipx

tool=""
if [ -n "$use" ]; then
    if ! command -v "$use" >/dev/null 2>&1; then
        how="$PIPX_URL"
        [ "$use" = uv ] && how="$UV_URL"
        fail "you asked for $use but it is not installed. How to get it: $how"
    fi
    tool="$use"
elif command -v uv >/dev/null 2>&1; then
    tool="uv"
elif command -v pipx >/dev/null 2>&1; then
    tool="pipx"
fi

if [ -z "$tool" ]; then
    {
        say "install.sh: neither uv nor pipx is installed, and this script does not install either."
        say ""
        say "Get one of them, then run this script again:"
        say "  uv (recommended; it can also fetch Python for you): $UV_URL"
        say "      on a Mac with Homebrew: brew install uv"
        say "  pipx: $PIPX_URL"
        say "      on a Mac with Homebrew: brew install pipx"
        if [ -z "$python_path" ]; then
            say ""
            say "pipx also needs Python 3.11 or newer ($PYTHON_URL); uv does not."
        fi
    } >&2
    exit 1
fi

if [ "$tool" = "pipx" ] && [ -z "$python_path" ]; then
    {
        say "install.sh: pipx needs Python 3.11 or newer, and none was found."
        say "Get Python from $PYTHON_URL, or use uv, which fetches Python itself: $UV_URL"
    } >&2
    exit 1
fi

if [ "$tool" = "uv" ] && [ -z "$python_path" ]; then
    say "uv will fetch a suitable Python for the program."
fi

# ---------------------------------------------------------------- 3. the one install command

say "Installing $PACKAGE with $tool from $source_spec"
if [ "$tool" = "uv" ]; then
    if [ "$dry_run" -eq 1 ]; then
        say "Would run: uv tool install --force $source_spec"
    else
        uv tool install --force "$source_spec"
    fi
else
    if [ "$dry_run" -eq 1 ]; then
        say "Would run: pipx install --force --python $python_path $source_spec"
    else
        pipx install --force --python "$python_path" "$source_spec"
    fi
fi

if [ "$dry_run" -eq 1 ]; then
    say "Dry run: nothing was installed."
    exit 0
fi

# ---------------------------------------------------------------- 4. is it on the PATH?

if ! command -v shannon >/dev/null 2>&1; then
    say ""
    say "The program is installed, but your shell cannot find 'shannon' yet: the folder that"
    say "holds it is not on your PATH."
    if [ "$tool" = "uv" ]; then
        say "Run 'uv tool update-shell' and open a new terminal window. To see the folder, run:"
        say "  uv tool dir --bin"
    else
        say "Run 'pipx ensurepath' and open a new terminal window."
    fi
    say ""
fi

say 'Installed. Run `shannon setup` next.'
