"""Collect what the "today" screen shows from Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.const import (
    ATTR_ICON,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_HOME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import CONF_CALENDARS, CONF_HOME_ENTITIES, CONF_LIGHTS, CONF_PEOPLE, CONF_WEATHER
from .render import Event, ForecastDay, Tile, TodayData, WeatherNow
from .render.i18n import screen_language, strings

_LOGGER = logging.getLogger(__name__)

EVENT_DAYS = 30
MAX_EVENTS = 8

DOMAIN_ICONS = {
    "binary_sensor": "checkbox-blank-circle-outline",
    "climate": "thermostat",
    "cover": "window-shutter",
    "device_tracker": "account",
    "fan": "fan",
    "input_boolean": "toggle-switch-outline",
    "light": "lightbulb-outline",
    "lock": "lock",
    "media_player": "cast",
    "person": "account",
    "sensor": "eye",
    "switch": "toggle-switch-outline",
    "vacuum": "robot-vacuum",
    "water_heater": "thermometer",
}
DEVICE_CLASS_ICONS = {
    "battery": "battery",
    "carbon_dioxide": "molecule-co2",
    "door": "door",
    "energy": "lightning-bolt",
    "humidity": "water-percent",
    "illuminance": "brightness-5",
    "moisture": "water",
    "motion": "motion-sensor",
    "occupancy": "home-account",
    "pm25": "blur",
    "power": "flash",
    "pressure": "gauge",
    "temperature": "thermometer",
    "window": "window-closed",
}
WORDED_STATES = {"open", "closed", "locked", "unlocked"}  # cover, door and lock states with screen words
ON_OFF_DOMAINS = {"binary_sensor", "fan", "input_boolean", "light", "switch", "automation", "siren"}


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _number(value: float) -> str:
    if abs(value) >= 100 or value == int(value):
        return str(round(value))
    return f"{value:.1f}"


def _icon(state: State) -> str:
    if icon := state.attributes.get(ATTR_ICON):
        return icon
    if (dc := state.attributes.get("device_class")) in DEVICE_CLASS_ICONS:
        return DEVICE_CLASS_ICONS[dc]
    if state.domain == "light" and state.state == STATE_ON:
        return "lightbulb-on-outline"
    return DOMAIN_ICONS.get(state.domain, "information-outline")


def entity_tile(state: State, t: dict[str, Any]) -> Tile:
    """One tile for any entity: its icon, name and state, as the screen words it."""
    label, icon, value, unit = state.name, _icon(state), state.state, None
    if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        value = "–"
    elif state.domain == "climate":
        if state.state == STATE_OFF:
            value = t["off"]
        else:
            value = t["hvac"].get(state.state, state.state)
            target = _float(state.attributes.get("temperature"))
            if target is not None:
                value = f"{value} {_number(target)}°"
    elif state.domain in ON_OFF_DOMAINS and state.state in (STATE_ON, STATE_OFF):
        value = t[state.state]
    elif state.domain in ("person", "device_tracker"):
        value = t["home"] if state.state == STATE_HOME else t["away"]
    elif state.state in WORDED_STATES:
        value = t[state.state]
    elif (number := _float(state.state)) is not None:
        value = _number(number)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit in ("°C", "°F"):
            value, unit = f"{value}°", None
    return Tile(icon=icon, label=label, value=value, unit=unit)


def _parse_day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return dt_util.as_local(value).date()
    if isinstance(value, str):
        if (dt := dt_util.parse_datetime(value)) is not None:
            return dt_util.as_local(dt).date()
        return dt_util.parse_date(value)
    return None


def _parse_start(value: Any) -> datetime | date | None:
    if isinstance(value, str) and len(value) == 10:
        return dt_util.parse_date(value)
    if isinstance(value, str):
        value = dt_util.parse_datetime(value)
    return dt_util.as_local(value) if isinstance(value, datetime) else None


async def _forecast(hass: HomeAssistant, entity_id: str) -> list[dict[str, Any]]:
    try:
        response = await hass.services.async_call(
            "weather",
            "get_forecasts",
            {"type": "daily"},
            target={"entity_id": entity_id},
            blocking=True,
            return_response=True,
        )
    except HomeAssistantError as err:
        _LOGGER.debug("No daily forecast from %s: %s", entity_id, err)
        return []
    return list((response or {}).get(entity_id, {}).get("forecast") or [])


async def _events(hass: HomeAssistant, calendars: list[str], now: datetime) -> list[Event]:
    try:
        response = await hass.services.async_call(
            "calendar",
            "get_events",
            {"start_date_time": now, "end_date_time": now + timedelta(days=EVENT_DAYS)},
            target={"entity_id": calendars},
            blocking=True,
            return_response=True,
        )
    except HomeAssistantError as err:
        _LOGGER.debug("No events from %s: %s", calendars, err)
        return []
    events: list[Event] = []
    for entity_id, result in (response or {}).items():
        state = hass.states.get(entity_id)
        name = state.name if state else entity_id
        for item in (result or {}).get("events") or []:
            start = _parse_start(item.get("start"))
            if start is not None:
                events.append(Event(start=start, summary=item.get("summary") or "", calendar=name))

    def sort_key(ev: Event) -> datetime:
        if isinstance(ev.start, datetime):
            return ev.start
        return dt_util.start_of_local_day(ev.start)

    return sorted(events, key=sort_key)[:MAX_EVENTS]


async def async_today_data(
    hass: HomeAssistant, options: dict[str, Any], battery: int | None
) -> TodayData:
    """Read everything the screen needs. Missing entities just leave their block out."""
    now = dt_util.now()
    lang = screen_language(hass.config.language)
    t = strings(lang)
    data = TodayData(now=now, lang=lang, battery=battery)

    if (weather_id := options.get(CONF_WEATHER)) and (state := hass.states.get(weather_id)):
        if state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            data.weather = WeatherNow(
                condition=state.state,
                temperature=_float(state.attributes.get("temperature")),
                humidity=_float(state.attributes.get("humidity")),
            )
            data.precipitation_unit = state.attributes.get("precipitation_unit") or "mm"
            for item in await _forecast(hass, weather_id):
                day = _parse_day(item.get("datetime"))
                if day is not None:
                    data.forecast.append(
                        ForecastDay(
                            day=day,
                            condition=item.get("condition") or "exceptional",
                            high=_float(item.get("temperature")),
                            low=_float(item.get("templow")),
                            precipitation=_float(item.get("precipitation")),
                        )
                    )

    for entity_id in options.get(CONF_HOME_ENTITIES) or []:
        if (state := hass.states.get(entity_id)) is not None:
            data.tiles.append(entity_tile(state, t))

    if lights := options.get(CONF_LIGHTS):
        on = sum(1 for e in lights if (s := hass.states.get(e)) and s.state == STATE_ON)
        data.tiles.append(
            Tile(
                icon="lightbulb-on-outline" if on else "lightbulb-outline",
                label=t["lights"],
                value=t["n_on"].format(n=on) if on else t["all_off"],
            )
        )

    if people := options.get(CONF_PEOPLE):
        home = [s.name for e in people if (s := hass.states.get(e)) and s.state == STATE_HOME]
        data.tiles.append(
            Tile(icon="account", label=t["at_home"], value=", ".join(home) or t["nobody"], wide=True)
        )

    if calendars := options.get(CONF_CALENDARS):
        data.events = await _events(hass, calendars, now)

    return data
