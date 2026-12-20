#!/bin/sh
# Smoke-test an installed copy of the program: does `shannon` start and describe itself?
#
# Usage: sh scripts/smoke-test.sh PATH-TO-SHANNON
#
# It runs `shannon --version`, `--help`, `doctor --help` and `check --help` (and the help of the
# other commands) and checks that each answers with what it should. It sends no request and needs
# no key. It points SHANNON_CONFIG_DIR at a temporary folder, so it never reads or writes your
# own settings. The CI "install" job runs it after every way of installing the program.

set -eu

if [ $# -ne 1 ] || [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
    printf 'Usage: sh scripts/smoke-test.sh PATH-TO-SHANNON\n\n'
    printf 'Runs the help and version commands of an installed shannon and checks the answers.\n'
    printf 'Sends no request, needs no key, and leaves your own settings alone.\n'
    [ $# -eq 1 ] && exit 0
    exit 2
fi

shannon="$1"
[ -x "$shannon" ] || {
    printf 'smoke-test: not an executable file: %s\n' "$shannon" >&2
    exit 2
}

SHANNON_CONFIG_DIR=$(mktemp -d)
export SHANNON_CONFIG_DIR
trap 'rm -rf "$SHANNON_CONFIG_DIR"' EXIT

expect() { # expect WORD COMMAND...: run COMMAND, which must succeed and mention WORD
    word="$1"
    shift
    output=$("$@" 2>&1) || {
        printf 'smoke-test: failed: %s\n%s\n' "$*" "$output" >&2
        exit 1
    }
    case "$output" in
    *"$word"*) printf 'ok: %s\n' "$*" ;;
    *)
        printf 'smoke-test: "%s" is not in the output of: %s\n%s\n' "$word" "$*" "$output" >&2
        exit 1
        ;;
    esac
}

expect "shannon " "$shannon" --version
expect "usage: shannon" "$shannon" --help
expect "--offline" "$shannon" doctor --help
expect "Table 6" "$shannon" check --help
expect "persona" "$shannon" project --help
expect "--route" "$shannon" setup --help
expect "--brief" "$shannon" run --help
expect "<subcommand>" "$shannon" config --help
expect "user settings" "$shannon" config path
printf 'smoke-test: %s passed\n' "$shannon"
