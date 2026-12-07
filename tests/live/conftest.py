"""Live tests need the real provider keys from the environment, so they switch off the
isolation that every other test gets. They never read or write the settings folder."""

import pytest


@pytest.fixture(autouse=True)
def isolated_settings():
    yield None
