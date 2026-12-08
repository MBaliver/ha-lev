"""Fixtures."""

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/lev."""
    return


@pytest.fixture(autouse=True)
def media_dir(hass, tmp_path):
    """Keep each test's art folder in its own temporary directory."""
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    return tmp_path / "media"
