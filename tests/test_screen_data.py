"""What the "today" screen reads from Home Assistant."""

from datetime import date, datetime, timedelta

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.lev.render import render_today
from custom_components.lev.screen_data import async_today_data


async def test_today_data(hass: HomeAssistant) -> None:
    """Weather, forecast, tiles, lights, people and events come out as the screen words them."""
    await hass.config.async_set_time_zone("America/Sao_Paulo")
    now = dt_util.now()
    tomorrow = (now + timedelta(days=1)).date()

    hass.states.async_set("weather.home", "partlycloudy", {"temperature": 28.4, "humidity": 64, "precipitation_unit": "mm"})
    hass.states.async_set("sensor.bedroom_temperature", "27.46", {"unit_of_measurement": "°C", "device_class": "temperature", "friendly_name": "Bedroom"})
    hass.states.async_set("sensor.bedroom_humidity", "58", {"unit_of_measurement": "%", "device_class": "humidity"})
    hass.states.async_set("climate.ac", "cool", {"temperature": 23, "friendly_name": "AC"})
    hass.states.async_set("fan.fan", "off", {"friendly_name": "Fan"})
    hass.states.async_set("sensor.gone", "unavailable")
    hass.states.async_set("light.lamp", "on")
    hass.states.async_set("switch.light", "off")
    hass.states.async_set("person.a", "home", {"friendly_name": "Ana"})
    hass.states.async_set("person.b", "not_home", {"friendly_name": "Bia"})
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Family"})

    async def forecasts(call: ServiceCall):
        return {
            "weather.home": {
                "forecast": [
                    {"datetime": (now + timedelta(days=i)).replace(hour=12).isoformat(), "condition": "rainy", "temperature": 30 + i, "templow": 20, "precipitation": 1.5}
                    for i in range(6)
                ]
            }
        }

    async def events(call: ServiceCall):
        assert call.data["end_date_time"] - call.data["start_date_time"] == timedelta(days=30)
        return {
            "calendar.family": {
                "events": [
                    {"start": tomorrow.isoformat(), "end": tomorrow.isoformat(), "summary": "All day"},
                    {"start": (now + timedelta(hours=2)).isoformat(), "end": (now + timedelta(hours=3)).isoformat(), "summary": "Soon"},
                ]
            }
        }

    hass.services.async_register("weather", "get_forecasts", forecasts, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("calendar", "get_events", events, supports_response=SupportsResponse.ONLY)

    options = {
        "weather": "weather.home",
        "home_entities": ["sensor.bedroom_temperature", "sensor.bedroom_humidity", "climate.ac", "fan.fan", "sensor.gone", "sensor.missing"],
        "lights": ["light.lamp", "switch.light"],
        "people": ["person.a", "person.b"],
        "calendars": ["calendar.family"],
    }
    data = await async_today_data(hass, options, battery=86)

    assert data.lang == "en"
    assert data.weather.condition == "partlycloudy" and data.weather.temperature == 28.4
    assert len(data.forecast) == 6 and data.forecast[0].day == now.date()
    tiles = [(t.label, t.value, t.unit, t.icon) for t in data.tiles]
    assert tiles == [
        ("Bedroom", "27.5°", None, "thermometer"),
        ("sensor.bedroom_humidity".split(".")[1].replace("_", " "), "58", "%", "water-percent"),
        ("AC", "Cool 23°", None, "thermostat"),
        ("Fan", "Off", None, "fan"),
        ("gone", "–", None, "eye"),
        ("Lights", "1 on", None, "lightbulb-on-outline"),
        ("At home", "Ana", None, "account"),
    ]
    assert data.tiles[-1].wide
    assert [e.summary for e in data.events] == ["Soon", "All day"]
    assert isinstance(data.events[0].start, datetime) and isinstance(data.events[1].start, date)

    image = render_today(data, 758, 1024)
    assert image.size == (758, 1024) and image.mode == "P"

    hass.config.language = "pt-BR"
    data = await async_today_data(hass, {"people": ["person.b"]}, battery=None)
    assert data.lang == "pt" and data.tiles[0].value == "Ninguém" and data.events is None and data.weather is None
