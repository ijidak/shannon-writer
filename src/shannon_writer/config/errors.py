"""The one error the settings code raises."""

from __future__ import annotations


class SettingsError(Exception):
    """A settings or credentials problem, worded for a person.

    The message names the file (or environment variable) and the setting. It never contains an
    API key.
    """
