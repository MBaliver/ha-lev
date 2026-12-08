"""HTTP API the Lev talks to. See docs/PROTOCOL.md."""

from __future__ import annotations

from http import HTTPStatus
import hmac
from ipaddress import ip_address
import json
import logging
import re
from typing import TYPE_CHECKING, Any

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_INTEGRATION_DISCOVERY
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import discovery_flow
from homeassistant.helpers.device_registry import format_mac
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.network import is_local

from .const import (
    API_PREFIX,
    CONF_DEVICE_ID,
    CONF_MODEL,
    CONF_PAIR_CODE,
    CONF_SERIAL,
    CONF_TOKEN,
    CONF_TOKEN_DELIVERED,
    DOMAIN,
)
from .pairing import get_pairing

if TYPE_CHECKING:
    from .device import LevDevice

_LOGGER = logging.getLogger(__name__)

DATA_VIEWS: HassKey[bool] = HassKey(f"{DOMAIN}_views")
MAX_BODY = 4096
MAC_RE = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
CODE_RE = re.compile(r"\d{6}")


@callback
def async_register_views(hass: HomeAssistant) -> None:
    """Register the API once. Also called from the config flow, before any entry exists."""
    if hass.data.get(DATA_VIEWS) or hass.http is None:
        return
    hass.data[DATA_VIEWS] = True
    hass.http.register_view(LevPairView())
    hass.http.register_view(LevWakeView())
    hass.http.register_view(LevFrameView())


async def _read_json(request: web.Request) -> dict[str, Any] | None:
    if request.content_length is not None and request.content_length > MAX_BODY:
        return None
    raw = await request.read()
    if len(raw) > MAX_BODY:
        return None
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def from_lan(request: web.Request) -> bool:
    """The Lev lives on the local network; nothing from outside may pair or pose as one."""
    try:
        return is_local(ip_address(request.remote or ""))
    except ValueError:
        return False


def _short_str(value: Any) -> str | None:
    return str(value)[:64] if value not in (None, "") else None


def authenticate(hass: HomeAssistant, request: web.Request) -> LevDevice | None:
    """Return the Lev whose token is in the Authorization header."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header[7:].strip()
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        known = entry.data.get(CONF_TOKEN)
        if known and hmac.compare_digest(known, token):
            return entry.runtime_data
    return None


class LevPairView(HomeAssistantView):
    """A Lev without a token asks to be paired, and later collects its token."""

    url = f"{API_PREFIX}/pair"
    name = "api:lev:pair"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        """Handle a pairing poll."""
        hass = request.app[KEY_HASS]
        if not from_lan(request):
            return self.json_message("Local network only", HTTPStatus.FORBIDDEN)
        body = await _read_json(request)
        if body is None:
            return self.json_message("Invalid JSON", HTTPStatus.BAD_REQUEST)
        device_id = format_mac(str(body.get("id", "")))
        code = str(body.get("code", ""))
        if not MAC_RE.fullmatch(device_id) or not CODE_RE.fullmatch(code):
            return self.json_message("Need id (MAC) and a 6-digit code", HTTPStatus.BAD_REQUEST)
        model, serial, version = (_short_str(body.get(k)) for k in ("model", "serial", "version"))
        registry = get_pairing(hass)

        entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, device_id)
        if entry is not None and entry.source == SOURCE_IGNORE:
            return self.json({"status": "ignored"}, HTTPStatus.FORBIDDEN)

        if entry is not None:
            data = entry.data
            pair_code = data.get(CONF_PAIR_CODE)
            if (
                not data.get(CONF_TOKEN_DELIVERED)
                and pair_code
                and hmac.compare_digest(pair_code, code)
            ):
                hass.config_entries.async_update_entry(
                    entry,
                    data={**data, CONF_TOKEN_DELIVERED: True, CONF_PAIR_CODE: None},
                )
                registry.remove(device_id)
                _LOGGER.info("Lev %s collected its token", device_id)
                return self.json({"status": "paired", "token": data[CONF_TOKEN]})

        if registry.seen(device_id, code, model, serial, version) is None:
            return self.json_message("Too many pairing requests", HTTPStatus.TOO_MANY_REQUESTS)

        if entry is not None:
            # A Lev we know lost its token (reset, new card): the user has to confirm it.
            entry.async_start_reauth(hass)
        else:
            pending = registry.get(device_id)
            if pending is not None and not pending.flow_started:
                pending.flow_started = True
                discovery_flow.async_create_flow(
                    hass,
                    DOMAIN,
                    context={"source": SOURCE_INTEGRATION_DISCOVERY},
                    data={
                        CONF_DEVICE_ID: device_id,
                        CONF_MODEL: model,
                        CONF_SERIAL: serial,
                    },
                )
        return self.json({"status": "pending"}, HTTPStatus.ACCEPTED)


class LevWakeView(HomeAssistantView):
    """A Lev woke up: take its report, answer with what to show and how long to sleep."""

    url = f"{API_PREFIX}/wake"
    name = "api:lev:wake"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        """Handle a wake report."""
        hass = request.app[KEY_HASS]
        if not from_lan(request):
            return self.json_message("Local network only", HTTPStatus.FORBIDDEN)
        device = authenticate(hass, request)
        if device is None:
            return self.json_message("Unknown token", HTTPStatus.UNAUTHORIZED)
        body = await _read_json(request)
        if body is None:
            return self.json_message("Invalid JSON", HTTPStatus.BAD_REQUEST)
        return self.json(await device.async_wake(body))


class LevFrameView(HomeAssistantView):
    """The picture a wake response pointed at, ready for the framebuffer."""

    url = API_PREFIX + "/frame/{frame_id}"
    name = "api:lev:frame"
    requires_auth = False

    async def get(self, request: web.Request, frame_id: str) -> web.Response:
        """Serve one frame."""
        hass = request.app[KEY_HASS]
        if not from_lan(request):
            return self.json_message("Local network only", HTTPStatus.FORBIDDEN)
        device = authenticate(hass, request)
        if device is None:
            return self.json_message("Unknown token", HTTPStatus.UNAUTHORIZED)
        frame = device.get_frame(frame_id)
        if frame is None:
            return self.json_message("Unknown frame", HTTPStatus.NOT_FOUND)
        return web.Response(
            body=frame.data,
            content_type="application/octet-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Lev-Format": frame.fmt,
                "X-Lev-Width": str(frame.width),
                "X-Lev-Height": str(frame.height),
                "X-Lev-Rotate": str(frame.rotate),
            },
        )
