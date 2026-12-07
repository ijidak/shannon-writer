"""Allow ``python -m shannon_writer`` as a synonym for ``shannon``."""

import sys

from shannon_writer.cli import main

if __name__ == "__main__":
    sys.exit(main())
