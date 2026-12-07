"""``shannon check``: verify a run's record against the specification's conformance checks.

- ``commands.py`` is the command line: it finds the record folder (the one given, or the most
  recent run of the project in the current folder), runs every check and prints one line per
  check, or JSON with ``--json``.

The checks themselves are plain functions of the record and live in
``shannon_writer.core.conformance``, so they can be used without the command line.
"""
