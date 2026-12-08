"""Images: what the Lev shows now, and what it would show if it woke now."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import LevConfigEntry
from .device import LevDevice
from .entity import LevEntity

PREVIEW_REFRESH = timedelta(minutes=5)


async def async_setup_entry(
    hass: HomeAssistant, entry: LevConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the Lev's pictures."""
    device = entry.runtime_data
    async_add_entities([LevScreen(device, "screen"), LevPreview(device, "preview")])


class LevImage(LevEntity, ImageEntity):
    """A PNG drawn for the Lev's panel."""

    _attr_content_type = "image/png"

    def __init__(self, device: LevDevice, key: str) -> None:
        """Image entities need hass at construction."""
        ImageEntity.__init__(self, device.hass)
        LevEntity.__init__(self, device, key)


class LevScreen(LevImage):
    """The last picture handed to the Lev."""

    @property
    def image_last_updated(self) -> datetime | None:
        """When that picture was drawn."""
        return self.device.frame.created if self.device.frame else None

    async def async_image(self) -> bytes | None:
        """The picture."""
        return self.device.frame.png if self.device.frame else None


class LevPreview(LevImage):
    """What the Lev would show if it woke now, with the current settings."""

    def __init__(self, device: LevDevice, key: str) -> None:
        """Start dated now so the frontend asks for it."""
        super().__init__(device, key)
        self._attr_image_last_updated = dt_util.utcnow()

    async def async_added_to_hass(self) -> None:
        """Redraw now and then: the dashboard changes with the time and the house."""
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, PREVIEW_REFRESH))

    @callback
    def _tick(self, _now: datetime) -> None:
        self._handle_update()

    @callback
    def _handle_update(self) -> None:
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Draw it."""
        return await self.device.async_preview_png()
