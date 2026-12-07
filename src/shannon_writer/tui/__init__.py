"""The terminal screen of the interactive harness, built with prompt_toolkit and rich.

- :mod:`~shannon_writer.tui.session`: the Session, which holds the project state and does the
  work. Tests and non-interactive runs drive it without a terminal.
- :mod:`~shannon_writer.tui.commands`: the registry of slash commands.
- :mod:`~shannon_writer.tui.output`: where the Session sends what it shows (rich, or a recorder).
- :mod:`~shannon_writer.tui.project`: the files of a writing project.
- :mod:`~shannon_writer.tui.app`: the prompt_toolkit screen around the Session.
"""
