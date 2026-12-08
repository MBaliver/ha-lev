"""Pair a Lev with Home Assistant, and set what its screen shows.

A Lev without a token shows a 6-digit code and posts it to /api/lev/pair. It is
paired when the user types that code here: from the "Discovered" card (started by
the request itself or by DHCP), or by adding the integration by hand.
"""

from __future__ import annotations

import hmac
from pathlib import PurePosixPath
import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import async_register_views
from .const import (
    CONF_ART_FOLDER,
    CONF_CALENDARS,
    CONF_CODE,
    CONF_DEVICE_ID,
    CONF_HOME_ENTITIES,
    CONF_LIGHTS,
    CONF_MODEL,
    CONF_PAIR_CODE,
    CONF_PEOPLE,
    CONF_SCHEDULE,
    CONF_SERIAL,
    CONF_TOKEN,
    CONF_TOKEN_DELIVERED,
    CONF_WEATHER,
    DEFAULT_ART_FOLDER,
    DOMAIN,
)
from .pairing import PendingPair, get_pairing

CODE_SCHEMA = vol.Schema({vol.Required(CONF_CODE): str})


def _title(device_id: str) -> str:
    return f"Lev {device_id[-5:].replace(':', '').upper()}"


def _code(user_input: dict[str, Any]) -> str:
    return "".join(c for c in str(user_input[CONF_CODE]) if c.isdigit())


class LevConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pair a Lev."""

    VERSION = 1

    def __init__(self) -> None:
        """Start without a device."""
        self._device_id: str | None = None

    def _check(self, user_input: dict[str, Any]) -> tuple[PendingPair | None, str | None]:
        """Match the typed code against the Lev this flow is about."""
        pending = get_pairing(self.hass).get(self._device_id)
        if pending is None:
            return None, "not_connected"
        if not hmac.compare_digest(pending.code, _code(user_input)):
            return None, "invalid_code"
        return pending, None

    @callback
    def _create(self, pending: PendingPair) -> ConfigFlowResult:
        return self.async_create_entry(
            title=_title(pending.device_id),
            data={
                CONF_DEVICE_ID: pending.device_id,
                CONF_TOKEN: secrets.token_urlsafe(32),
                CONF_PAIR_CODE: pending.code,
                CONF_TOKEN_DELIVERED: False,
                CONF_MODEL: pending.model,
                CONF_SERIAL: pending.serial,
            },
            options={CONF_ART_FOLDER: DEFAULT_ART_FOLDER},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Added by hand: type the code the Lev shows."""
        async_register_views(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            pending = get_pairing(self.hass).find_code(_code(user_input))
            if pending is None:
                errors["base"] = "code_not_found"
            else:
                await self.async_set_unique_id(pending.device_id, raise_on_progress=False)
                self._abort_if_unique_id_configured()
                return self._create(pending)
        return self.async_show_form(step_id="user", data_schema=CODE_SCHEMA, errors=errors)

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """A Lev joined the network (its DHCP hostname starts with "lev-")."""
        async_register_views(self.hass)
        await self.async_set_unique_id(format_mac(discovery_info.macaddress))
        self._abort_if_unique_id_configured()
        return await self._async_discovered()

    async def async_step_integration_discovery(self, discovery_info: dict[str, Any]) -> ConfigFlowResult:
        """A Lev asked to be paired."""
        await self.async_set_unique_id(discovery_info[CONF_DEVICE_ID])
        self._abort_if_unique_id_configured()
        return await self._async_discovered()

    async def _async_discovered(self) -> ConfigFlowResult:
        self._device_id = self.unique_id
        self.context["title_placeholders"] = {"name": _title(self._device_id or "")}
        return await self.async_step_pair()

    async def async_step_pair(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm a discovered Lev with the code on its screen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            pending, error = self._check(user_input)
            if pending is not None:
                return self._create(pending)
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="pair",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"name": _title(self._device_id or "")},
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """A paired Lev lost its token and asked to pair again."""
        self._device_id = self._get_reauth_entry().unique_id
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm with the new code; the old token stops working."""
        errors: dict[str, str] = {}
        if user_input is not None:
            pending, error = self._check(user_input)
            if pending is not None:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    data_updates={
                        CONF_TOKEN: secrets.token_urlsafe(32),
                        CONF_PAIR_CODE: pending.code,
                        CONF_TOKEN_DELIVERED: False,
                    },
                )
            errors["base"] = error or "unknown"
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"name": _title(self._device_id or "")},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LevOptionsFlow:
        """What the screen shows."""
        return LevOptionsFlow()


OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_SCHEDULE): EntitySelector(EntitySelectorConfig(domain="schedule")),
        vol.Optional(CONF_WEATHER): EntitySelector(EntitySelectorConfig(domain="weather")),
        vol.Optional(CONF_CALENDARS): EntitySelector(EntitySelectorConfig(domain="calendar", multiple=True)),
        vol.Optional(CONF_HOME_ENTITIES): EntitySelector(EntitySelectorConfig(multiple=True)),
        vol.Optional(CONF_LIGHTS): EntitySelector(EntitySelectorConfig(domain=["light", "switch"], multiple=True)),
        vol.Optional(CONF_PEOPLE): EntitySelector(EntitySelectorConfig(domain="person", multiple=True)),
        vol.Required(CONF_ART_FOLDER, default=DEFAULT_ART_FOLDER): TextSelector(),
    }
)


def _clean_folder(folder: str) -> str | None:
    """A folder inside the media folder ("lev", "/frames/" -> "frames"), None if it escapes it."""
    folder = folder.strip().strip("/")
    if not folder or ".." in PurePosixPath(folder).parts:
        return None
    return folder


class LevOptionsFlow(OptionsFlow):
    """Choose the work schedule, what the dashboard shows and where the art lives."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The only step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if folder := _clean_folder(user_input.get(CONF_ART_FOLDER, "")):
                return self.async_create_entry(data={**user_input, CONF_ART_FOLDER: folder})
            errors[CONF_ART_FOLDER] = "invalid_folder"
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )
