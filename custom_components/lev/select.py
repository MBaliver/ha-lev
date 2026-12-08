"""Selects: what to show, how art rotates, which picture, and one-off requests."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import LevConfigEntry
from .const import ACTIONS, MODES, ROTATIONS
from .device import LevDevice
from .entity import LevEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's selects."""
    device = entry.runtime_data
    async_add_entities(
        [
            LevSettingSelect(device, "mode", "mode", MODES),
            LevSettingSelect(device, "art_rotation", "rotation", ROTATIONS),
            LevArtImageSelect(device, "art_image"),
            LevSettingSelect(device, "next_wake_action", "pending_action", ACTIONS, EntityCategory.CONFIG),
        ]
    )


class LevSettingSelect(LevEntity, SelectEntity):
    """A setting with a fixed list of choices, applied on the next wake."""

    def __init__(
        self,
        device: LevDevice,
        key: str,
        setting: str,
        options: list[str],
        category: EntityCategory | None = None,
    ) -> None:
        """Bind to one setting."""
        super().__init__(device, key)
        self._setting = setting
        self._attr_options = options
        self._attr_entity_category = category

    @property
    def current_option(self) -> str | None:
        """Current choice."""
        return self.device.state[self._setting]

    async def async_select_option(self, option: str) -> None:
        """Change it."""
        self.device.async_set(self._setting, option)


class LevArtImageSelect(LevEntity, SelectEntity):
    """The picture shown in art mode, from the art folder."""

    @property
    def options(self) -> list[str]:
        """Pictures in the folder."""
        return self.device.images

    @property
    def current_option(self) -> str | None:
        """Picture in use."""
        current = self.device.state["art_image"]
        return current if current in self.device.images else None

    async def async_select_option(self, option: str) -> None:
        """Show this picture from the next wake on."""
        self.device.async_set("art_image", option)
