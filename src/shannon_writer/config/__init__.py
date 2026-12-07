"""Settings and credentials: where they live, how they are read and written, and their defaults.

Settings files are TOML. Run records are JSON and are not part of this package.

Start with ``shannon_writer.config.settings.load_settings()``, which returns one typed
``Settings`` object. Every default, including every model name, is in ``defaults.py``.
"""
