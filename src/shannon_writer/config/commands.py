"""``shannon config``: show where settings live, print them, read one, change one."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping
from pathlib import Path

from shannon_writer.config import paths
from shannon_writer.config.edit import set_in_text
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import SPEC_BY_NAME, SPECS, coerce, format_value
from shannon_writer.config.settings import Settings, load_settings, spec_for

SUMMARY = "show or change settings"


def _names_epilog() -> str:
    width = max(len(spec.name) for spec in SPECS)
    lines = [
        "settings (what each one means: docs/settings.md in the repo,",
        "https://github.com/ijidak/shannon-writer/blob/main/docs/settings.md):",
    ]
    lines += [f"  {spec.name:<{width}}  {spec.env_var}" for spec in SPECS]
    return "\n".join(lines)


def configure_parser(parser: argparse.ArgumentParser) -> None:
    """Add the config subcommands to the ``shannon config`` parser."""
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = (
        "Settings come from, lowest to highest: built-in defaults, the user file, the project\n"
        "file (.shannon/config.toml), environment variables.\n\n"
        "examples:\n"
        "  shannon config path\n"
        "  shannon config show\n"
        "  shannon config get scorer.model\n"
        "  shannon config set scorer.model gemini-3.5-flash-lite\n"
        "  shannon config set --project writers.primary.provider anthropic"
    )
    sub = parser.add_subparsers(dest="config_command", metavar="<subcommand>", required=True)

    path = sub.add_parser(
        "path",
        prog="shannon config path",
        description="Print where the settings files are.",
        help="print where the settings files are",
    )
    which = path.add_mutually_exclusive_group()
    which.add_argument("--user", action="store_true", help="print only the user settings file")
    which.add_argument("--credentials", action="store_true", help="print only the credentials file")
    which.add_argument(
        "--project", action="store_true", help="print only the project file found from here"
    )

    sub.add_parser(
        "show",
        prog="shannon config show",
        description=(
            "Print every setting, where its value came from, and whether each API key was "
            "found and where. Never prints a key."
        ),
        help="print every setting and whether each key was found",
    )

    get = sub.add_parser(
        "get",
        prog="shannon config get",
        description="Print the effective value of one setting, or of every setting in a table.",
        help="print one setting",
        epilog=_names_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    get.add_argument("name", help="a setting such as scorer.model, or a table such as scorer")

    set_ = sub.add_parser(
        "set",
        prog="shannon config set",
        description=(
            "Change one setting in the user file (or, with --project, the project file). "
            "Comments in the file are kept. Lists are comma-separated: "
            "shannon config set parameters.windows 3,9"
        ),
        help="change one setting in a settings file",
        epilog=_names_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    set_.add_argument(
        "--project",
        action="store_true",
        help="write to .shannon/config.toml of the project instead of the user file",
    )
    set_.add_argument("name", help="a setting such as scorer.model")
    set_.add_argument("value", help="the new value")


def run(args: argparse.Namespace, environ: Mapping[str, str] | None = None) -> int:
    """Run a parsed ``shannon config`` command and return its exit code."""
    environ = os.environ if environ is None else environ
    try:
        handler = {"path": _path, "show": _show, "get": _get, "set": _set}[args.config_command]
        return handler(args, environ)
    except SettingsError as problem:
        print(f"shannon: {problem}", file=sys.stderr)
        return 1


def _path(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    user = paths.user_file(environ)
    credentials = paths.credentials_file(environ)
    project = paths.find_project_file()
    if args.user:
        print(user)
    elif args.credentials:
        print(credentials)
    elif args.project:
        if project is None:
            print(
                "shannon: no .shannon/config.toml found here or in a folder above.", file=sys.stderr
            )
            return 1
        print(project)
    else:
        print(f"user settings:     {user}")
        print(f"credentials:       {credentials}")
        print(f"project settings:  {project if project else '(none found from here)'}")
    return 0


def _state(path: Path | None) -> str:
    if path is None:
        return "none"
    return "found" if path.is_file() else "not created yet"


def _show(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    settings = load_settings(environ=environ)
    width = max(len(spec.name) for spec in SPECS)
    print("Settings (a later source overrides an earlier one)")
    for spec in SPECS:
        value = format_value(settings.value(spec.name))
        print(f"  {spec.name:<{width}} = {value:<30} [{settings.source_of(spec.name)}]")
    print()
    print("Files")
    print(f"  user settings:     {settings.paths.user_file} ({_state(settings.paths.user_file)})")
    project = settings.paths.project_file
    print(f"  project settings:  {project if project else '(none found from here)'}")
    print(
        f"  credentials:       {settings.paths.credentials_file} "
        f"({_state(settings.paths.credentials_file)})"
    )
    print()
    print("API keys (the keys themselves are never shown)")
    for line in _key_lines(settings):
        print(f"  {line}")
    if settings.warnings:
        print()
        print("Warnings")
        for warning in settings.warnings:
            print(f"  {warning}")
    return 0


def _key_lines(settings: Settings) -> list[str]:
    """One line per configured model: whether its key was found, and where. Never the key."""
    credentials = settings.paths.credentials_file
    lines = []
    try:
        lookups = settings.key_lookups()
    except SettingsError as problem:
        return [f"could not check: {problem}"]
    for label, model, lookup in lookups:
        if lookup.found:
            verdict = f"found in {lookup.where}"
        else:
            verdict = f"NOT FOUND: set {model.key_env}, or add it to {credentials}"
        lines.append(f"{label:<18} {model.provider:<11} {model.key_env:<19} {verdict}")
    return lines


def _get(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    settings = load_settings(environ=environ)
    name = args.name.strip()
    if name in SPEC_BY_NAME:
        print(format_value(settings.value(name)))
        return 0
    members = [spec.name for spec in SPECS if spec.name.startswith(name + ".")]
    if not members:
        spec_for(name)  # raises the "no setting named" message with suggestions
    for member in members:
        print(f"{member} = {format_value(settings.value(member))}")
    return 0


def _set(args: argparse.Namespace, environ: Mapping[str, str]) -> int:
    spec = spec_for(args.name.strip())
    try:
        value = coerce(spec, args.value, from_text=True)
    except ValueError as reason:
        raise SettingsError(f"setting '{spec.name}' {reason}.") from None

    if args.project:
        target = paths.find_project_file() or paths.project_file_in(Path.cwd())
    else:
        target = paths.user_file(environ)
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    updated = set_in_text(existing, spec.name, value, source=str(target))

    # Make sure the whole result still loads (a change can conflict with another setting).
    if args.project:
        loaded = load_settings(
            project_file=target,
            file_texts={target: updated},
            environ=environ,
            use_environment=False,
            user_file=paths.user_file(environ),
        )
    else:
        loaded = load_settings(
            user_file=target, file_texts={target: updated}, environ=environ, use_environment=False
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(updated, encoding="utf-8")
    os.replace(temporary, target)
    print(f"Set {spec.name} = {format_value(value)} in {target}")
    for warning in loaded.warnings:
        if warning.startswith(f"{spec.name} "):  # such as review on with no second writer
            print(f"Warning: {warning}", file=sys.stderr)
    if environ.get(spec.env_var, "").strip():
        print(
            f"Note: environment variable {spec.env_var} is set, so it overrides this value.",
            file=sys.stderr,
        )
    return 0
