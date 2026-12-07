"""Shannon Writer: a harness for LLM-based writing.

Implements the specification in ``system-design/`` ("The Shannon Ghostwriter: A Harness for
LLM-Based Writing"). Start it from the terminal with ``shannon``.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("shannon-writer")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0.0.0+unknown"

__all__ = ["__version__"]
