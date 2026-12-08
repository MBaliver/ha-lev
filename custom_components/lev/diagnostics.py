"""Diagnostics download for a Lev (the token and pairing code are redacted)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import LevConfigEntry
from .const import CONF_PAIR_CODE, CONF_TOKEN

REDACT = {CONF_TOKEN, CONF_PAIR_CODE}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: LevConfigEntry) -> dict[str, Any]:
    """Everything the integration knows about this Lev."""
    device = entry.runtime_data
    frame = device.frame
    return {
        "entry": async_redact_data(entry.as_dict(), REDACT),
        "state": device.state,
        "online": device.online,
        "art_dir": str(device.art_dir),
        "images": len(device.images),
        "frame": None
        if frame is None
        else {
            "id": frame.id,
            "kind": frame.kind,
            "bytes": len(frame.data),
            "format": frame.fmt,
            "size": [frame.width, frame.height],
            "rotate": frame.rotate,
            "created": frame.created.isoformat(),
        },
    }
