"""Check that a built wheel carries everything the installed program reads at run time.

Usage: python scripts/check_wheel.py PATH/TO/shannon_writer-VERSION-py3-none-any.whl

The program reads its prompts from files next to its code, so a wheel that leaves one out
installs cleanly and then fails the first time it plans, drafts or scores. This checks that every
file under ``src/shannon_writer/modes/prompts/``, ``src/shannon_writer/models/prompts/`` and
``src/shannon_writer/persuasive/prompts/`` is in the wheel, and that the ``shannon`` command is
declared. It exits 0 when all is well and 1 otherwise. Run it from anywhere; it finds the repo
from its own location.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PACKAGE = REPO / "src" / "shannon_writer"
PROMPT_FOLDERS = ("modes/prompts", "models/prompts", "persuasive/prompts")


def problems(wheel: Path) -> list[str]:
    found: list[str] = []
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        entry_points = [n for n in names if n.endswith(".dist-info/entry_points.txt")]
        if not entry_points:
            found.append("the wheel has no entry_points.txt, so it installs no `shannon` command")
        elif b"shannon = shannon_writer.cli:main" not in archive.read(entry_points[0]):
            found.append("entry_points.txt does not declare shannon = shannon_writer.cli:main")
    for folder in PROMPT_FOLDERS:
        files = sorted(p for p in (PACKAGE / folder).iterdir() if p.is_file())
        if not files:
            found.append(f"no prompt files found in the source folder {PACKAGE / folder}")
        for path in files:
            if f"shannon_writer/{folder}/{path.name}" not in names:
                found.append(f"missing from the wheel: shannon_writer/{folder}/{path.name}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) == 2 else 2
    wheel = Path(argv[1])
    if not wheel.is_file():
        print(f"check_wheel: no such file: {wheel}", file=sys.stderr)
        return 2
    found = problems(wheel)
    for line in found:
        print(f"check_wheel: {line}", file=sys.stderr)
    if found:
        return 1
    count = sum(len(list((PACKAGE / folder).iterdir())) for folder in PROMPT_FOLDERS)
    print(f"{wheel.name}: all {count} prompt files and the shannon command are in the wheel.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
