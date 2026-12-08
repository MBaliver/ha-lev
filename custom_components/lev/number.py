"""Numbers: how often the Lev wakes, and how long a picture stays."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LevConfigEntry
from .device import LevDevice
from .entity import LevEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's intervals."""
    device = entry.runtime_data
    async_add_entities(
        [
            LevInterval(device, "refresh_interval", "refresh_minutes", 5, 240),
            LevInterval(device, "art_interval", "art_minutes", 5, 1440),
        ]
    )


class LevInterval(LevEntity, NumberEntity):
    """An interval in minutes, applied on the next wake."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, device: LevDevice, key: str, setting: str, low: int, high: int) -> None:
        """Bind to one setting."""
        super().__init__(device, key)
        self._setting = setting
        self._attr_native_min_value = low
        self._attr_native_max_value = high

    @property
    def native_value(self) -> float:
        """Minutes."""
        return self.device.state[self._setting]

    async def async_set_native_value(self, value: float) -> None:
        """Change it."""
        self.device.async_set(self._setting, int(value))
