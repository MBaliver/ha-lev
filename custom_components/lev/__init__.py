"""The Lev e-ink frame integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import async_register_views
from .const import DOMAIN
from .device import LevDevice

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.IMAGE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type LevConfigEntry = ConfigEntry[LevDevice]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the API the Levs talk to."""
    async_register_views(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LevConfigEntry) -> bool:
    """Set up one paired Lev."""
    device = LevDevice(hass, entry)
    await device.async_setup()
    entry.runtime_data = device
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: LevConfigEntry) -> None:
    """Options only change what gets drawn; re-read the art folder in case it moved."""
    await entry.runtime_data.async_refresh_images()


async def async_unload_entry(hass: HomeAssistant, entry: LevConfigEntry) -> bool:
    """Unload a Lev."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_unload()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: LevConfigEntry) -> None:
    """Forget a Lev's saved state when it is deleted."""
    device = LevDevice(hass, entry)
    await device.async_remove()
