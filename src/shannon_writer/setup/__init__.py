"""First run: ``shannon setup`` (the guided questions) and ``shannon doctor`` (the health check).

- ``wizard.py`` asks for the route (OpenRouter or the user's own provider keys), the keys, the
  primary writer, an optional secondary writer and the scoring model, checks each with one tiny
  request, then writes ``config.toml`` and stores typed-in keys in the owner-only
  ``credentials.toml``. Every question can also be answered with a flag (``--yes`` accepts the
  rest), so setup can be scripted.
- ``doctor.py`` prints one line per configured model: slot, provider, model, whether its key was
  found, whether a tiny request succeeded and how long it took.
- ``asker.py`` is how the wizard talks to a person: ``ConsoleAsker`` in a terminal,
  ``ScriptedAsker`` in tests.
- ``probe.py`` makes the tiny request. ``Clients`` bundles the functions that reach the network,
  so tests swap them for fakes.
- ``configfile.py`` changes several settings in ``config.toml`` at once and keeps its comments.

Nothing here prints, logs or stores a key anywhere but ``credentials.toml``.
"""
