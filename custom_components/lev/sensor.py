"""Sensors: battery, check-ins, signal and what is on screen."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LevConfigEntry
from .const import KINDS
from .device import LevDevice
from .entity import LevEntity


@dataclass(frozen=True, kw_only=True)
class LevSensorDescription(SensorEntityDescription):
    """A sensor and where its value comes from."""

    value_fn: Callable[[LevDevice], Any]


SENSORS = (
    LevSensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: d.state["battery"],
    ),
    LevSensorDescription(
        key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.last_seen,
    ),
    LevSensorDescription(
        key="next_wake",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.next_wake,
    ),
    LevSensorDescription(
        key="showing",
        device_class=SensorDeviceClass.ENUM,
        options=KINDS,
        value_fn=lambda d: d.state["showing"],
    ),
    LevSensorDescription(
        key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.state["rssi"],
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's sensors."""
    async_add_entities(LevSensor(entry.runtime_data, d) for d in SENSORS)


class LevSensor(LevEntity, SensorEntity):
    """A reading the Lev reports on each wake."""

    entity_description: LevSensorDescription

    def __init__(self, device: LevDevice, description: LevSensorDescription) -> None:
        """Bind the description."""
        super().__init__(device, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Current value."""
        return self.entity_description.value_fn(self.device)
