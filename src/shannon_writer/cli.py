"""Command-line entry point: the ``shannon`` program.

Every command in ``COMMANDS`` works. A command added to the list before its code exists
prints "Not built yet." and exits with code 2. ``shannon`` with no command opens the
interactive harness, after running setup first if nothing is configured yet.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from shannon_writer import __version__
from shannon_writer.check import commands as check_commands
from shannon_writer.config import commands as config_commands
from shannon_writer.setup import commands as setup_commands

NOT_BUILT_EXIT_CODE = 2

# (name, one-line help). The order here is the order shown by ``shannon --help``.
COMMANDS: tuple[tuple[str, str], ...] = (
    ("setup", "choose the writing and scoring models and store their keys"),
    ("doctor", "check the installation, the settings and the model connections"),
    ("config", "show or change settings"),
    ("run", "write a piece from a brief without the interactive screen"),
    ("types", "list the writing types, what each does and what it needs"),
    ("check", "verify a finished run against the specification"),
    ("project", "check, show or start a project's truths, benefits and personas"),
    ("record", "print the record of a persuasive run, one turn to a line"),
)


def _epilog() -> str:
    width = max(len(name) for name, _ in COMMANDS)
    lines = ["commands:", f"  {'(none)':<{width + 2}}start the interactive harness"]
    lines += [f"  {name:<{width + 2}}{summary}" for name, summary in COMMANDS]
    lines += ["", "Run 'shannon <command> --help' for the options of one command."]
    return "\n".join(lines)


def not_built_yet() -> int:
    """Report that a command has no implementation yet."""
    print("Not built yet.")
    return NOT_BUILT_EXIT_CODE


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shannon",
        usage="shannon [-h] [--version] [<command>] [options]",
        description="The Shannon Ghostwriter: a harness for LLM-based writing.",
        epilog=_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"shannon {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="<command>", help=argparse.SUPPRESS)
    for name, summary in COMMANDS:
        command_parser = subparsers.add_parser(
            name,
            prog=f"shannon {name}",
            description=summary[0].upper() + summary[1:] + ".",
        )
        if name == "config":
            config_commands.configure_parser(command_parser)
        elif name == "setup":
            setup_commands.configure_setup_parser(command_parser)
        elif name == "doctor":
            setup_commands.configure_doctor_parser(command_parser)
        elif name == "check":
            check_commands.configure_parser(command_parser)
        elif name == "project":
            from shannon_writer.projects import commands as project_commands

            project_commands.configure_parser(command_parser)
        elif name == "run":
            from shannon_writer.tui import run_command

            run_command.configure_run_parser(command_parser)
        elif name == "types":
            from shannon_writer.writing_types import commands as types_commands

            types_commands.configure_parser(command_parser)
        elif name == "record":
            from shannon_writer.persuasive import show

            show.configure_parser(command_parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the program and return its exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "config":
        return config_commands.run(args)
    if args.command == "setup":
        return setup_commands.run_setup(args)
    if args.command == "doctor":
        return setup_commands.run_doctor_command(args)
    if args.command == "check":
        return check_commands.run(args)
    if args.command == "project":
        from shannon_writer.projects import commands as project_commands

        return project_commands.run(args)
    if args.command == "run":
        from shannon_writer.tui import run_command

        return run_command.run(args)
    if args.command == "types":
        from shannon_writer.writing_types import commands as types_commands

        return types_commands.run(args)
    if args.command == "record":
        from shannon_writer.persuasive import show

        return show.run(args)
    if args.command is None:
        from shannon_writer.tui.app import is_interactive, start

        if is_interactive():
            from shannon_writer.setup.wizard import SetupOptions, needs_setup

            if needs_setup():
                print("No settings yet, so setup runs first.\n")
                code = setup_commands.run_setup_wizard(
                    SetupOptions(), clients=setup_commands.Clients()
                )
                if code != 0:
                    return code
                print()
        return start(print_help=parser.print_help)
    return not_built_yet()


if __name__ == "__main__":
    sys.exit(main())
