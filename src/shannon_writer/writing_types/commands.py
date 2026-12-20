"""``shannon types``: list the writing types, what each does and what it needs (WT-7)."""

from __future__ import annotations

import argparse
import sys
from typing import TextIO

from shannon_writer.writing_types import DEFAULT_TYPE, PROJECT_FILE, REGISTRY

EPILOG = f"""\
A run has exactly one writing type, chosen before anything else happens: `shannon run --type
NAME`, or `/type NAME` in the harness; otherwise the type key of {PROJECT_FILE} in the project
folder (type = "NAME"); otherwise {DEFAULT_TYPE}.

examples:
  shannon types
  shannon run --type {DEFAULT_TYPE}
"""


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = EPILOG


def run(args: argparse.Namespace, file: TextIO | None = None) -> int:
    out = file if file is not None else sys.stdout
    types = list(REGISTRY)
    width = max(len(wtype.name) for wtype in types)
    print("Writing types:", file=out)
    for wtype in types:
        print(f"  {wtype.name:<{width}}  {wtype.description}.", file=out)
        print(f"  {'':<{width}}  Needs {wtype.requires}.", file=out)
    print(
        f"\nChoose one with `shannon run --type NAME`, `/type NAME` in the harness, or "
        f'type = "NAME" in {PROJECT_FILE}. Without one, a run is {DEFAULT_TYPE}.',
        file=out,
    )
    return 0
