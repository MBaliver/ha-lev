"""Base entity for a Lev."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.entity import Entity

from .device import LevDevice


class LevEntity(Entity):
    """Something about one Lev. Updates whenever the Lev checks in or a setting changes."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, device: LevDevice, key: str) -> None:
        """Name it by translation key, tie it to the Lev's device."""
        self.device = device
        self._attr_translation_key = key
        self._attr_unique_id = f"{device.device_id}_{key}"
        self._attr_device_info = device.device_info

    async def async_added_to_hass(self) -> None:
        """Follow the Lev's updates."""
        await super().async_added_to_hass()
        self.async_on_remove(self.device.async_add_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
