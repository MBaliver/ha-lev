"""Pairing requests from Levs that do not have a token yet.

A Lev without a token shows a 6-digit code on its screen and keeps posting it to
/api/lev/pair. The request waits here until the user types the same code into a
config flow, which then creates the config entry and its token.
"""

from __future__ import annotations

from dataclasses import dataclass
import time

from homeassistant.core import HomeAssistant
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, PAIR_MAX, PAIR_TTL


@dataclass
class PendingPair:
    """A Lev waiting to be paired."""

    device_id: str
    code: str
    model: str | None
    serial: str | None
    version: str | None
    last_seen: float
    flow_started: bool = False


class PairingRegistry:
    """Pending pairing requests, in memory only."""

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self._pending: dict[str, PendingPair] = {}

    def _expire(self) -> None:
        cutoff = time.monotonic() - PAIR_TTL
        for device_id in [d for d, p in self._pending.items() if p.last_seen < cutoff]:
            del self._pending[device_id]

    def seen(
        self,
        device_id: str,
        code: str,
        model: str | None,
        serial: str | None,
        version: str | None,
    ) -> PendingPair | None:
        """Record a poll. Returns None when too many other Levs are already waiting."""
        self._expire()
        pending = self._pending.get(device_id)
        if pending is None:
            if len(self._pending) >= PAIR_MAX:
                return None
            pending = PendingPair(device_id, code, model, serial, version, time.monotonic())
            self._pending[device_id] = pending
        else:
            # A Lev that restarted pairing shows a new code: follow it.
            pending.code = code
            pending.model, pending.serial, pending.version = model, serial, version
            pending.last_seen = time.monotonic()
        return pending

    def get(self, device_id: str | None) -> PendingPair | None:
        """Return the request from this Lev, if it is still polling."""
        self._expire()
        return self._pending.get(device_id) if device_id else None

    def find_code(self, code: str) -> PendingPair | None:
        """Return the request showing this code."""
        self._expire()
        return next((p for p in self._pending.values() if p.code == code), None)

    def remove(self, device_id: str) -> None:
        """Forget a request (the Lev got its token)."""
        self._pending.pop(device_id, None)


DATA_PAIRING: HassKey[PairingRegistry] = HassKey(f"{DOMAIN}_pairing")


def get_pairing(hass: HomeAssistant) -> PairingRegistry:
    """Return the registry, creating it on first use."""
    return hass.data.setdefault(DATA_PAIRING, PairingRegistry())
