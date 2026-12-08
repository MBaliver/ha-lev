"""Button: next picture."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LevConfigEntry
from .entity import LevEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's buttons."""
    async_add_entities([LevNextArt(entry.runtime_data, "next_art")])


class LevNextArt(LevEntity, ButtonEntity):
    """Pick another random picture; the Lev shows it on its next wake."""

    async def async_press(self) -> None:
        """Pick it."""
        self.device.async_next_art()
