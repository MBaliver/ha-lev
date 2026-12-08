"""Binary sensors: charging, and whether the Lev checks in on time."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LevConfigEntry
from .entity import LevEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's binary sensors."""
    device = entry.runtime_data
    async_add_entities([LevCharging(device, "charging"), LevOnline(device, "online")])


class LevCharging(LevEntity, BinarySensorEntity):
    """On while the Lev is charging (as of its last check-in)."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING

    @property
    def is_on(self) -> bool | None:
        """Charging."""
        return self.device.state["charging"]


class LevOnline(LevEntity, BinarySensorEntity):
    """On while the Lev keeps to its schedule, off once it is late for a wake."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool:
        """Checked in when expected."""
        return self.device.online
